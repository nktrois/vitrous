import http.client,json
from pathlib import Path
import sys,tempfile,threading,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
from test_workshop import sliced,state

class ReplayHTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.app=server.App(self.tmp.name,False)
        path=Path(self.tmp.name)/'fixture-upload';sliced(path);self.fid=self.app.store.register(path,'replay-fixture.3mf')
        file,_=self.app.store.file(self.fid);self.machine=state('printing',file['remote_name'])
        self.app.store.observe(self.machine);self.job=self.app.store.history()['jobs'][0]
        status={'state':self.machine,'connected':True,'age_seconds':0,'server_time':self.machine['observed_at']}
        self.app.replay.sample(status,self.job)
        self.http=server.Server(('127.0.0.1',0),self.app);self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):self.app.close();self.http.shutdown();self.http.server_close();self.thread.join();self.tmp.cleanup()
    def get(self,path):
        connection=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        try:
            connection.request('GET',path);response=connection.getresponse();return response.status,response.read(),response.headers
        finally:connection.close()
    def test_metadata_and_exports_never_call_the_printer_or_return_configuration(self):
        self.app.config={'serial':'SYNTHETIC-SECRET','code':'SYNTHETIC-SECRET','host':'10.42.7.21'}
        with patch('server.Printer.detail',side_effect=AssertionError('Read-only replay must not poll the printer')):
            for path in ('/api/replay/status','/api/replay/job/'+self.job['id'],'/api/replay/job/'+self.job['id']+'/export.csv','/api/replay/job/'+self.job['id']+'/export.json'):
                code,body,_=self.get(path);self.assertEqual(code,200);self.assertNotIn(b'SYNTHETIC-SECRET',body);self.assertNotIn(b'10.42.7.21',body)
    def test_metadata_is_bound_to_the_actual_job_file_and_marks_part_temperature_unknown(self):
        code,body,_=self.get('/api/replay/job/'+self.job['id']);data=json.loads(body)
        self.assertEqual(code,200);self.assertEqual(data['file']['id'],self.fid);self.assertFalse(data['part_temperature_measured']);self.assertEqual(len(data['samples']),1)
    def test_json_export_contains_complete_measured_samples(self):
        code,body,headers=self.get('/api/replay/job/'+self.job['id']+'/export.json');data=json.loads(body)
        self.assertEqual(code,200);self.assertEqual(len(data['samples']),1);self.assertIn('attachment',headers['Content-Disposition'])
    def test_gcode_is_streamed_from_the_saved_3mf_without_an_extraction_directory(self):
        code,body,headers=self.get('/api/replay/file/'+self.fid+'/gcode')
        self.assertEqual(code,200);self.assertEqual(int(headers['Content-Length']),len(body));self.assertIn(b';',body)
        self.assertFalse((Path(self.tmp.name)/'extracted').exists())
    def test_unknown_jobs_paths_and_files_cannot_escape_storage(self):
        for path in ('/api/replay/job/../../config/printer.json','/api/replay/file/../gcode','/replay.py','/replay_collector.py','/replay/telemetry.sqlite'):
            self.assertEqual(self.get(path)[0],404)
        self.assertEqual(self.get('/api/replay/job/'+'f'*32)[0],400)
    def test_all_worker_and_view_assets_are_served_with_private_headers(self):
        for name in ('replay.mjs','replay-core.mjs','replay-worker.mjs','replay-viewer.mjs','replay.css'):
            code,body,headers=self.get('/'+name);self.assertEqual(code,200);self.assertTrue(body);self.assertEqual(headers['Cross-Origin-Resource-Policy'],'same-origin');self.assertIn("default-src 'self'",headers['Content-Security-Policy'])
            self.assertIn('javascript' if name.endswith('.mjs') else 'text/css',headers['Content-Type'])

if __name__=='__main__':unittest.main()
