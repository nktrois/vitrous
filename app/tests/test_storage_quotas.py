"""Temporary fixtures only; exercise persisted limits and recovery at the quota."""
from pathlib import Path
import sys,tempfile,time,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import server
from library import Store
from test_workshop import state
from test_replay import fixture,JOB
from replay import Replay
from fixture_jpeg import JPEG

class QuotaTests(unittest.TestCase):
 def test_larger_media_settings_persist_and_invalid_update_is_atomic(self):
  with tempfile.TemporaryDirectory() as root:
   store=Store(root);store.update_settings({'capture_limit_mb':2048,'media_limit_mb':51200})
   self.assertEqual(Store(root).settings()['media_limit_mb'],51200)
   for key,bad in [('capture_limit_mb',2049),('media_limit_mb',102401),('media_limit_mb',float('nan')),('capture_limit_mb',True)]:
    with self.subTest(key=key,bad=bad),self.assertRaises(ValueError):store.update_settings({'media_limit_mb':64000,key:bad})
    self.assertEqual(store.settings()['media_limit_mb'],51200)
 def test_raising_replay_quota_resumes_without_losing_existing_samples(self):
  with tempfile.TemporaryDirectory() as root:
   replay=Replay(root);self.assertTrue(replay.sample(fixture(),JOB));replay.quota=replay.usage()
   self.assertFalse(replay.sample(fixture(1020),JOB));replay.quota=1024**3
   self.assertTrue(replay.sample(fixture(1040),JOB))
   self.assertEqual([r['at'] for r in replay.rows(JOB['id'])],[1000,1040])
 def test_raising_timelapse_quota_keeps_saved_frame_and_continues(self):
  with tempfile.TemporaryDirectory() as root:
   app=server.App(root,False)
   try:
    current=state('printing','synthetic.3mf');app.store.observe(current)
    settings={**app.store.settings(),'timelapse':True}
    with patch.object(app.camera_hub,'frame_after',return_value=(JPEG,1,time.time())):
     app.media.tick(current,settings);capture=app.media.status()['items'][0];jid=capture['job_id']
     app.media.last_capture=0;app.media.tick(current,{**settings,'capture_limit_mb':len(JPEG)/1024**2})
     self.assertEqual(app.media.status()['items'][0]['state'],'limit')
     app.media.last_capture=0;app.media.tick(current,{**settings,'capture_limit_mb':2048,'media_limit_mb':51200})
    self.assertEqual(app.media.status()['items'][0]['frames'],2)
    self.assertEqual(app.media.frame(jid,0).read_bytes(),JPEG)
   finally:app.close()

if __name__=='__main__':unittest.main()
