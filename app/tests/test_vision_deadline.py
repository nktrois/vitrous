"""Local vision timeout, validation and failures remain advisory and image-local."""
import json,tempfile,unittest
from unittest.mock import patch
import server
from fixture_jpeg import JPEG

class VisionDeadlineTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.app=server.App(self.tmp.name,False)
    def tearDown(self):self.app.close();self.tmp.cleanup()
    def run_analysis(self,response=None,error=None):
        worker=self.app.automations;worker.vision_lock.acquire()
        with patch.object(self.app.camera_hub,'frame_after',return_value=(JPEG,1,0)),patch('automation.local_request',return_value=response,side_effect=error) as request,patch.object(self.app,'client') as printer:
            worker.analyze('synthetic-vl')
        printer.assert_not_called();self.assertFalse(worker.vision_lock.locked())
        return request
    def test_default_and_configured_deadlines_are_applied(self):
        for timeout in (300,450):
            self.app.store.update_settings({'vision_timeout':timeout})
            request=self.run_analysis({'response':json.dumps({'status':'ok','reason':'Synthetic observation'}),'total_duration':12,'eval_count':5})
            self.assertEqual(request.call_args.kwargs['timeout'],timeout)
            self.assertEqual(self.app.automations.vision['result']['metrics']['eval_count'],5)
    def test_deadline_is_persisted_and_invalid_values_are_refused(self):
        self.assertEqual(self.app.store.settings()['vision_timeout'],300)
        for value in (True,29,901,float('nan')):
            with self.subTest(value=value),self.assertRaises(ValueError):self.app.store.update_settings({'vision_timeout':value})
        self.app.store.update_settings({'vision_timeout':450})
        from library import Store
        self.assertEqual(Store(self.tmp.name).settings()['vision_timeout'],450)
    def test_timeout_clears_old_success_and_records_failure_without_fake_anomaly(self):
        self.app.automations.vision['result']={'status':'ok','reason':'Old observation'}
        self.run_analysis(error=TimeoutError())
        self.assertEqual(self.app.automations.vision['error_code'],'timeout');self.assertIsNone(self.app.automations.vision['result'])
        self.assertEqual(self.app.store.alerts()['items'],[])
    def test_invalid_json_and_nonobject_results_are_not_normal_observations(self):
        for raw in ('not json','[]','{"status":"ok","reason":""}'):
            with self.subTest(raw=raw):
                self.run_analysis({'response':raw})
                self.assertEqual(self.app.automations.vision['error_code'],'invalid_response');self.assertIsNone(self.app.automations.vision['result'])
        self.assertEqual(self.app.store.alerts()['items'],[])
