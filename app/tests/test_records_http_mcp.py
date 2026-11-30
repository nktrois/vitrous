import http.client,importlib.util,io,json,tempfile,threading,time,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
import agent,server
from test_workshop import sliced,state

spec=importlib.util.spec_from_file_location('records_adapter',Path(__file__).resolve().parents[1]/'agents/server.py')
adapter=importlib.util.module_from_spec(spec);spec.loader.exec_module(adapter)


class RecordsHTTPTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.app=server.App(self.tmp.name,False);self.http=server.Server(('127.0.0.1',0),self.app)
  self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
 def tearDown(self):self.app.close();self.http.shutdown();self.http.server_close();self.thread.join();self.tmp.cleanup()
 def request(self,path,body=None,csrf=True):
  c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=15)
  try:
   headers={'Content-Type':'application/json'}
   if csrf:headers['X-Atelier-CSRF']=self.app.csrf
   c.request('POST' if body is not None else 'GET',path,body=json.dumps(body).encode() if body is not None else None,headers=headers)
   response=c.getresponse();return response.status,response.read(),dict(response.headers)
  finally:c.close()
 def test_new_read_endpoints_and_assets_are_available_without_private_fields(self):
  for path in ('/api/calibrations','/api/diagnostics','/api/diagnostics/metrics','/workshop-ui.mjs'):
   with self.subTest(path=path):self.assertEqual(self.request(path)[0],200)
  data=json.loads(self.request('/api/diagnostics/metrics')[1]);self.assertTrue(all(type(v) in (float,int) for v in data.values()));self.assertNotIn('file',data)
 def test_calibration_mutation_requires_csrf_owner_confirmation_and_revision(self):
  body={'action':'context','confirmed_by_user':True,'expected_revision':0,'context':{'plate':'Fixture','nozzles':['0.4']*4}}
  self.assertEqual(self.request('/api/calibrations',body,False)[0],403)
  self.assertEqual(self.request('/api/calibrations',{**body,'confirmed_by_user':False})[0],409)
  self.assertEqual(self.request('/api/calibrations',body)[0],200)
  self.assertEqual(self.request('/api/calibrations',{**body,'context':{'plate':'stale','nozzles':['0.4']*4}})[0],409)
 def test_private_zip_download_is_a_valid_archive_with_explicit_missing_sources(self):
  p=Path(self.tmp.name)/'upload';sliced(p);fid=self.app.store.register(p,'synthetic.3mf');row,_=self.app.store.file(fid)
  self.app.store.observe(state('printing',row['remote_name'],time.time()-100));self.app.store.observe(state('completed',row['remote_name'],elapsed=100))
  jid=self.app.store.history()['jobs'][0]['id'];code,data,headers=self.request('/api/dossiers/job/'+jid+'/download')
  self.assertEqual(code,200);self.assertEqual(headers['Content-Type'],'application/zip')
  with zipfile.ZipFile(io.BytesIO(data)) as z:
   self.assertTrue(json.loads(z.read('export-status.json'))['complete']);self.assertIn('sources_CAO_modifiables',json.loads(z.read('dossier.json'))['missing'])
  self.assertEqual(self.request('/api/dossiers/job/'+jid+'?source_id=../../outside')[0],400)


class RecordsMCPTests(unittest.TestCase):
 def test_readonly_profile_exposes_metadata_without_calibration_mutation(self):
  client=adapter.Adapter(agent,read_only=True);names={t['name'] for t in client.tools}
  self.assertIn('atelier_calibrations',names);self.assertIn('atelier_diagnostics',names);self.assertIn('atelier_bundle',names)
  self.assertNotIn('atelier_calibration_record',names)
  with self.assertRaises(ValueError):client.call('atelier_calibration_record',{'action':'confirm','confirmed_by_user':True,'expected_revision':0,'record':{'kind':'leveling','bed':60}})
 def test_export_tool_never_fetches_zip_or_images(self):
  bridge=agent.Bridge()
  with patch.object(bridge,'request',return_value={'download_url':'/api/dossiers/job/'+'a'*32+'/download','images_in_export':True}) as request:
   bridge.call('atelier_bundle',{'job_id':'a'*32});request.assert_called_once_with('/api/dossiers/job/'+'a'*32)
  with self.assertRaises(ValueError):bridge.call('atelier_bundle',{'job_id':'../outside'})
 def test_owner_boolean_type_is_strict_in_adapter(self):
  client=adapter.Adapter(agent)
  with patch.object(client.bridge,'request') as request:
   with self.assertRaises(ValueError):client.call('atelier_calibration_record',{'action':'confirm','confirmed_by_user':1,'expected_revision':0,'record':{'kind':'leveling','bed':60}})
   request.assert_not_called()


if __name__=='__main__':unittest.main()
