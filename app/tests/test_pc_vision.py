"""Vision workers pull bounded frames, return advisory data and cannot control the printer."""
from pathlib import Path
import importlib.util,json,tempfile,time,unittest
from unittest.mock import patch
import server
from fixture_jpeg import JPEG

class PcVisionTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.app=server.App(self.tmp.name,False);self.auto=self.app.automations;self.pc=self.auto.pc;self.pc.burst_gap=0
    def tearDown(self):self.app.close();self.tmp.cleanup()
    def poll(self):return self.pc.call({'action':'poll','models':[{'name':'synthetic-pc-vl','bytes':None}]})
    def task(self):
        self.poll();self.app.store.update_settings({'vision_provider':'pc','vision_model':'synthetic-pc-vl'})
        with patch('automation.local_request') as ollama,patch.object(self.app,'client') as printer:
            self.auto.request_vision()
        ollama.assert_not_called();printer.assert_not_called()
        with patch.object(self.app.camera_hub,'frame_after',return_value=(JPEG,1,1234)):
            answer=self.poll()
        return answer['task']
    def test_task_sends_a_burst_of_frames_and_keeps_the_single_image_field(self):
        task=self.task()
        self.assertEqual(len(task['images']),self.pc.burst);self.assertEqual(task['image'],task['images'][0])
    def test_worker_advertises_loaded_models_without_receiving_an_image_when_idle(self):
        reply=self.poll();self.assertIsNone(reply['task']);self.assertEqual(self.auto.models('pc')['models'][0]['name'],'synthetic-pc-vl')
        with self.assertRaises(ValueError):self.pc.call({'action':'start'})
    def test_task_is_leased_once_and_frame_is_not_exposed_in_public_state(self):
        task=self.task();self.assertTrue(task['image']);self.assertEqual(task['timeout'],300)
        self.assertIsNone(self.poll()['task']);self.assertNotIn('image',json.dumps(self.auto.public()))
        self.assertEqual(self.pc.task['image_at'],1234)
    def test_observation_is_validated_persisted_and_can_warn_without_any_machine_call(self):
        task=self.task()
        with patch.object(self.app,'client') as printer:
            self.pc.call({'action':'complete','id':task['id'],'result':{'status':'check','reason':'Synthetic loose strand'},'metrics':{'wall_seconds':3}})
        printer.assert_not_called();self.assertFalse(self.auto.vision['running']);self.assertEqual(self.auto.vision['result']['status'],'check')
        self.assertEqual(self.app.store.alerts()['items'][0]['kind'],'vision')
        from vision_pc import PcVision
        journal=PcVision(self.auto).history();self.assertEqual(journal[0]['provider'],'pc');self.assertEqual(journal[0]['outcome'],'check')
        self.assertNotIn('image',journal[0]['payload'])
    def test_wrong_task_or_malformed_observation_cannot_overwrite_a_result(self):
        task=self.task()
        for body in ({'action':'complete','id':'wrong','result':{'status':'ok','reason':'x'}},
                     {'action':'complete','id':task['id'],'result':{'status':'ok','reason':''}},
                     {'action':'complete','id':task['id'],'result':{'status':'execute','reason':'x'}}):
            with self.subTest(body=body),self.assertRaises(ValueError):self.pc.call(body)
        self.assertIsNone(self.auto.vision['result']);self.assertTrue(self.auto.vision['running'])
    def test_timeout_releases_worker_lock_and_late_answers_are_refused(self):
        task=self.task();self.pc.task['deadline']=time.time()-1;self.pc.expire()
        self.assertFalse(self.auto.vision_lock.locked());self.assertEqual(self.auto.vision['error_code'],'worker_timeout')
        with self.assertRaises(ValueError):self.pc.call({'action':'complete','id':task['id'],'result':{'status':'ok','reason':'late'}})
        self.assertEqual(self.pc.history()[0]['outcome'],'error')
    def test_worker_failures_and_uncertainty_do_not_claim_an_anomaly(self):
        task=self.task();self.pc.call({'action':'complete','id':task['id'],'error':'unavailable'})
        self.assertEqual(self.app.store.alerts()['items'],[])
        task=self.task();self.pc.call({'action':'complete','id':task['id'],'result':{'status':'uncertain','reason':'Synthetic obscured view'}})
        self.assertEqual(self.app.store.alerts()['items'],[])
    def test_diagnostic_distinguishes_disconnected_worker_from_an_uncertain_observation(self):
        from test_workshop import state
        self.app.store.update_settings({'vision_provider':'pc','vision_model':'synthetic-pc-vl','vision_auto':True})
        snapshot={**self.app.status(),'connected':True,'age_seconds':0,'state':state('printing','synthetic.3mf')}
        with patch.object(self.app,'status',return_value=snapshot):
            check=next(row for row in self.app.diagnostics.snapshot()['checks'] if row['key']=='vision')
            self.assertEqual(check['level'],'warning')
            self.poll();self.auto.vision['result']={'status':'uncertain','reason':'Synthetic view'}
            check=next(row for row in self.app.diagnostics.snapshot()['checks'] if row['key']=='vision')
            self.assertEqual(check['level'],'ok')
            # The worker keeps polling but the chosen model was unloaded: monitoring is down.
            self.pc.call({'action':'poll','models':[]})
            check=next(row for row in self.app.diagnostics.snapshot()['checks'] if row['key']=='vision')
            self.assertEqual(check['level'],'warning')

    def test_missing_or_disconnected_worker_cannot_accept_a_request(self):
        self.app.store.update_settings({'vision_provider':'pc','vision_model':'synthetic-pc-vl'})
        with self.assertRaises(ValueError):self.auto.request_vision()
        self.poll();self.pc.seen=time.time()-60
        with self.assertRaises(ValueError):self.auto.request_vision()

class PcWorkerClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(__file__).resolve().parents[2]
        spec=importlib.util.spec_from_file_location('pc_worker_client_test',root/'tools/vision_worker.py');cls.worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(cls.worker)
    def test_model_endpoint_is_loopback_only(self):
        self.assertEqual(self.worker.local_root('http://127.0.0.1:1234'),'http://127.0.0.1:1234')
        for url in ('https://example.com','http://10.42.7.21:1234','http://127.0.0.1:1234/path','http://user:secret@localhost:1234'):
            with self.subTest(url=url),self.assertRaises(ValueError):self.worker.local_root(url)
    def test_only_loaded_vision_models_are_used_and_no_tools_or_integrations_are_sent(self):
        catalog={'models':[{'type':'llm','key':'vision','capabilities':{'vision':True},'loaded_instances':[{}]},
                           {'type':'llm','key':'unloaded','capabilities':{'vision':True},'loaded_instances':[]},
                           {'type':'llm','key':'text','capabilities':{'vision':False},'loaded_instances':[{}]}]}
        answer={'choices':[{'message':{'content':'{"status":"uncertain","reason":"Synthetic view"}'}}],'usage':{'completion_tokens':5}}
        task={'task':{'id':'synthetic','model':'vision','image':'YQ==','timeout':300}}
        with patch.object(self.worker,'http',side_effect=[catalog,answer]) as http,patch.object(self.worker,'exchange',side_effect=[task,{'accepted':True}]) as transport:
            result=self.worker.cycle({'transport':['synthetic']},object())
        self.assertTrue(result['completed']);self.assertEqual(transport.call_args_list[0].args[1]['models'],[{'name':'vision','bytes':None}])
        body=http.call_args_list[1].args[3];self.assertNotIn('tools',body);self.assertNotIn('integrations',body)
        self.assertEqual(transport.call_args_list[1].args[1]['result']['status'],'uncertain')
    def test_a_burst_reaches_the_model_as_several_images_with_the_burst_note(self):
        catalog={'models':[{'type':'llm','key':'vision','capabilities':{'vision':True},'loaded_instances':[{}]}]}
        answer={'choices':[{'message':{'content':'{"status":"ok","reason":"Synthetic view"}'}}]}
        task={'task':{'id':'synthetic','model':'vision','image':'YQ==','images':['YQ==','Yg==','Yw=='],'timeout':300}}
        with patch.object(self.worker,'http',side_effect=[catalog,answer]) as http,patch.object(self.worker,'exchange',side_effect=[task,{'accepted':True}]):
            self.worker.cycle({'transport':['synthetic']},object())
        content=http.call_args_list[1].args[3]['messages'][0]['content']
        self.assertEqual(sum(1 for part in content if part['type']=='image_url'),3);self.assertIn('quelques secondes',content[0]['text'])
