import contextlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import automation
import server
from media import CameraHub,avi_stream,jpeg_dimensions
from printer import PrinterError
from fixture_jpeg import JPEG
from test_workshop import state


class MediaTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.app=server.App(self.tmp.name,False)
    def tearDown(self):self.app.close();self.tmp.cleanup()
    def test_jpeg_dimensions_and_invalid_input(self):
        self.assertEqual(jpeg_dimensions(JPEG),(8,8))
        for data in (b'',b'not jpeg',b'\xff\xd8\xff\xd9'):
            with self.assertRaises(ValueError):jpeg_dimensions(data)
    def test_multiple_viewers_share_a_single_cached_frame(self):
        hub=CameraHub(Mock());hub.frame=JPEG;hub.at=time.time();hub.version=1
        with patch.object(hub,'start'),contextlib.ExitStack() as stack:
            for _ in range(4):stack.enter_context(hub.viewer())
            self.assertEqual(hub.health()['viewers'],4)
            with self.assertRaises(PrinterError):
                with hub.viewer():pass
            self.assertEqual(hub.frame_after()[0],JPEG)
            hub.factory.assert_not_called()
        self.assertEqual(hub.health()['viewers'],0)
    def test_stale_cached_image_is_not_served_as_fresh(self):
        hub=CameraHub(Mock());hub.frame=JPEG;hub.at=time.time()-60;hub.version=1
        with patch.object(hub,'start'),self.assertRaises(PrinterError):hub.frame_after(timeout=.01)
    def test_timelapse_is_opt_in_and_does_not_record_idle(self):
        self.app.media.hub=Mock();self.app.store.observe(state('printing','piece.3mf'))
        self.app.media.tick(state('printing','piece.3mf'),self.app.store.settings())
        self.app.media.hub.frame_after.assert_not_called()
        enabled={**self.app.store.settings(),'timelapse':True}
        self.app.media.tick(state('ready',''),enabled)
        self.app.media.hub.frame_after.assert_not_called()
    def test_capture_finalization_and_avi_export(self):
        current=state('printing','piece.3mf');self.app.store.observe(current)
        with patch.object(self.app.camera_hub,'frame_after',return_value=(JPEG,1,time.time())):
            self.app.media.tick(current,{**self.app.store.settings(),'timelapse':True})
        capture=self.app.media.status()['items'][0]
        self.assertEqual(capture['frames'],1)
        self.assertEqual(self.app.media.frame(capture['job_id'],0).read_bytes(),JPEG)
        self.app.media.tick(None,self.app.store.settings())
        self.assertEqual(self.app.media.status()['items'][0]['state'],'finished')
        length,chunks=self.app.media.export(capture['job_id']);data=b''.join(chunks)
        self.assertEqual(len(data),length);self.assertEqual(data[:4],b'RIFF');self.assertEqual(data[8:12],b'AVI ')
        self.assertEqual(struct.unpack('<I',data[4:8])[0],length-8);self.assertIn(JPEG,data);self.assertIn(b'idx1',data)
    def test_quota_stops_capture_and_deduplicates_warning(self):
        current=state('printing','piece.3mf');self.app.store.observe(current);settings={**self.app.store.settings(),'timelapse':True,'capture_limit_mb':.00001}
        with patch.object(self.app.camera_hub,'frame_after',return_value=(JPEG,1,time.time())):
            self.app.media.tick(current,settings);self.app.media.last_capture=0;self.app.media.tick(current,settings)
        self.assertEqual(self.app.media.status()['items'][0]['state'],'limit')
        self.assertEqual(self.app.media.status()['bytes'],0)
        self.assertEqual(len(self.app.store.alerts()['items']),1)
    def test_media_path_traversal_is_rejected(self):
        for jid,index in (('../outside',0),('a'*32,-1),('a'*32,10000)):
            with self.assertRaises(ValueError):self.app.media.frame(jid,index)
    def test_delete_requires_confirmation_and_refuses_unknown_entries(self):
        current=state('printing','piece.3mf');self.app.store.observe(current)
        with patch.object(self.app.camera_hub,'frame_after',return_value=(JPEG,1,time.time())):self.app.media.tick(current,{**self.app.store.settings(),'timelapse':True})
        capture=self.app.media.status()['items'][0];jid=capture['job_id']
        with self.assertRaises(ValueError):self.app.media.delete(jid,True)
        self.app.media.tick(None,self.app.store.settings())
        with self.assertRaises(ValueError):self.app.media.delete(jid)
        foreign=self.app.media.root/jid/'not-a-frame.txt';foreign.write_text('owned fixture')
        with self.assertRaises(ValueError):self.app.media.delete(jid,True)
        self.assertTrue(self.app.media.frame(jid,0).exists());foreign.unlink()
        self.app.media.delete(jid,True);self.assertEqual(self.app.media.status()['bytes'],0)


class AutomationTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.app=server.App(self.tmp.name,False)
    def tearDown(self):self.app.close();self.tmp.cleanup()
    def test_existing_short_private_channel_preserves_publisher_token(self):
        self.app.automations.configure_push({'enabled':True,'topic':'synthetic-original','token':'synthetic-not-a-secret'})
        self.app.automations.configure_push({'enabled':True,'topic':'print'})
        self.assertEqual(self.app.automations.push['topic'],'print')
        self.assertEqual(self.app.automations.push['token'],'synthetic-not-a-secret')
        for topic in ('a'*65,'../outside','https://example.com/print','with space','with\nnewline'):
            with self.subTest(topic=topic),self.assertRaises(ValueError):
                self.app.automations.configure_push({'enabled':True,'topic':topic})
    def test_private_notification_secrets_are_not_returned(self):
        self.app.automations.configure_push({'enabled':True,'topic':'synthetic-private-topic','token':'tk_synthetic_not_real'})
        public=json.dumps(self.app.automations.public())
        self.assertNotIn('synthetic-private-topic',public);self.assertNotIn('tk_synthetic',public)
        path=Path(self.tmp.name)/'config/notifications.json';self.assertTrue(path.exists())
        self.app.automations.configure_push({'enabled':False,'topic':'','token':''})
        self.assertFalse(self.app.automations.public()['notifications']['configured'])
    def test_push_uses_only_fixed_local_service(self):
        self.app.automations.configure_push({'enabled':True,'topic':'synthetic-topic','token':'tk_synthetic'})
        with patch('automation.local_request',return_value={'id':'synthetic'}) as request:
            self.app.automations.send_push('Impression terminée','Pièce test')
        args,kwargs=request.call_args
        self.assertEqual(args[:2],(2586,'/'));self.assertEqual(args[2]['topic'],'synthetic-topic')
        self.assertNotIn('attach',args[2]);self.assertNotIn('actions',args[2])
    def test_finish_alerts_are_deduplicated_without_machine_commands(self):
        now=time.time();active=state('printing','test.3mf',now)
        self.app.store.observe(active);self.app.state=active;self.app.config={'host':'10.42.7.21','serial':'SYNTHETIC','code':'synthetic'};self.app.connected=True
        with patch.object(self.app,'client') as client:
            self.app.automations.tick();done=state('completed','test.3mf',now+10);self.app.store.observe(done);self.app.state=done
            self.app.automations.tick();self.app.automations.tick()
        client.assert_not_called()
        self.assertEqual(sum(a['title']=='Impression terminée' for a in self.app.store.alerts()['items']),1)
    def test_vision_models_exclude_remote_configured_aliases_and_oversized(self):
        rows=[{'name':'local-vl','size':3*1024**3,'details':{'family':'qwen3vl'}},
              {'name':'excluded-vl','size':3*1024**3,'details':{'family':'qwen3vl'}},
              {'name':'remote:cloud','size':3*1024**3,'details':{'family':'qwen3vl'}},
              {'name':'giant','size':20*1024**3,'details':{'family':'qwen3vl'}}]
        with patch('automation.local_request',return_value={'models':rows}),patch('runtime.EXCLUDED_MODELS',frozenset({'excluded-vl'})):
            self.assertEqual([m['name'] for m in self.app.automations.models()['models']],['local-vl'])
    def test_vision_cannot_load_when_another_model_is_active(self):
        self.app.store.update_settings({'vision_model':'local-vl'})
        with patch.object(self.app.automations,'validate_model'),patch('automation.local_request',return_value={'models':[{'name':'other-model'}]}),patch('automation.threading.Thread') as worker:
            with self.assertRaises(ValueError):self.app.automations.request_vision()
        worker.assert_not_called();self.assertFalse(self.app.automations.vision_lock.locked())
    def test_vision_response_is_advisory_and_never_calls_control(self):
        self.app.automations.vision_lock.acquire()
        with patch.object(self.app.camera_hub,'frame_after',return_value=(JPEG,1,time.time())),patch('automation.local_request',return_value={'response':'{"status":"check","reason":"À vérifier sur la caméra."}'}),patch.object(self.app,'client') as client:
            self.app.automations.analyze('local-vl')
        client.assert_not_called();self.assertEqual(self.app.automations.vision['result']['status'],'check')
        self.assertEqual(self.app.store.alerts()['items'][0]['kind'],'vision')


if __name__=='__main__':unittest.main()
