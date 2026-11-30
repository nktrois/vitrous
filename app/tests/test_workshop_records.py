import hashlib,io,json,os,sqlite3,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import server
from test_workshop import state,sliced
from fixture_jpeg import JPEG
from diagnostics import Diagnostics


class RecordsTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.app=server.App(self.tmp.name,False);self.root=Path(self.tmp.name)
    def tearDown(self):self.app.close();self.tmp.cleanup()
    def context(self):
        return self.app.calibrations.update({'action':'context','confirmed_by_user':True,'expected_revision':0,'context':{'plate':'PEI fixture','nozzles':['0.4 hardened']*4}})
    def record(self,**extra):
        return self.app.calibrations.update({'action':'confirm','confirmed_by_user':True,'expected_revision':self.app.calibrations.context()['revision'],'record':{'kind':'leveling','bed':60,**extra}})['records'][0]
    def job(self):
        path=self.root/'fixture';sliced(path);fid=self.app.store.register(path,'synthetic.3mf');row,_=self.app.store.file(fid)
        self.app.store.record_launch(fid,[{'toolId':0,'slotId':1,'materialName':'PLA','slotMaterialColor':'#223344'}])
        now=time.time();self.app.store.observe(state('printing',row['remote_name'],now-100));self.app.store.observe(state('completed',row['remote_name'],now,elapsed=100))
        return self.app.store.history()['jobs'][0]['id'],row
    def archive(self,row):
        source=b'solid synthetic\nendsolid\n';folder=self.root/'print-preparations'/'fixture';folder.mkdir(parents=True)
        contents={'ready.3mf':(self.root/'files'/row['id']).read_bytes(),'source.stl':source,'recipe.json':json.dumps({'source_sha256':hashlib.sha256(source).hexdigest()}).encode(),'validation.json':b'{"synthetic":true}'}
        for n,v in contents.items():(folder/n).write_bytes(v)
        (folder/'manifest.json').write_text(json.dumps({'hashes':{n:hashlib.sha256(v).hexdigest() for n,v in contents.items()}}))
        (folder/'receipt.json').write_text(json.dumps({'file_id':row['id'],'sha256':row['sha256']}))
        cad=self.root/'cad'/'synthetic'/'v1';cad.mkdir(parents=True);(cad/'source.stl').write_bytes(source);(cad/'piece.scad').write_text('cube(2);')
        receipts=self.root/'cad/receipts';receipts.mkdir();data={'project':'synthetic','version':'v1','files':{n:hashlib.sha256((cad/n).read_bytes()).hexdigest() for n in ('source.stl','piece.scad')}}
        (receipts/'synthetic-v1.json').write_text(json.dumps(data));return cad,receipts/'synthetic-v1.json'

    def test_unknown_context_cannot_be_presented_as_reusable(self):
        record=self.record();self.assertFalse(record['same_declared_context']);self.assertFalse(record['automatically_verified'])
        with self.assertRaises(ValueError):self.app.calibrations.references([record['id']])
    def test_owner_confirmation_is_required_and_not_inferred_from_a_print(self):
        self.context();self.job();self.assertEqual(self.app.calibrations.status()['records'],[])
        for confirmation in (False,1,'true',None):
            with self.subTest(confirmation=confirmation),self.assertRaises(ValueError):self.app.calibrations.update({'action':'confirm','confirmed_by_user':confirmation,'expected_revision':1,'record':{'kind':'leveling','bed':60}})
    def test_configuration_change_preserves_old_conditions_and_invalidates_reference(self):
        self.context();record=self.record();self.assertTrue(record['same_declared_context'])
        self.app.calibrations.update({'action':'context','confirmed_by_user':True,'expected_revision':1,'context':{'plate':'Other fixture plate','nozzles':['0.4 hardened']*4}})
        old=self.app.calibrations.status()['records'][0];self.assertEqual(old['conditions']['machine_context']['plate'],'PEI fixture');self.assertFalse(old['same_declared_context'])
        with self.assertRaises(ValueError):self.app.calibrations.references([record['id']])
    def test_stale_context_revisions_and_false_temperatures_are_rejected(self):
        self.context()
        with self.assertRaises(ValueError):self.app.calibrations.update({'action':'context','confirmed_by_user':True,'expected_revision':0,'context':{'plate':'stale','nozzles':['x']*4}})
        for bed in (True,111,float('nan')):
            with self.subTest(bed=bed),self.assertRaises(ValueError):self.record(bed=bed)
    def test_flow_grade_head_temperature_and_explicit_invalidation_survive_reopen(self):
        self.context();record=self.record(kind='flow',head=3,material_grade='Synthetic PLA grade',nozzle_temperature=210)
        self.app.calibrations.update({'action':'invalidate','confirmed_by_user':True,'expected_revision':1,'id':record['id'],'reason':'Nozzle replaced'})
        from calibration import CalibrationBook
        old=CalibrationBook(self.app.store).status()['records'][0];self.assertEqual(old['conditions']['head'],3);self.assertIsNotNone(old['invalidated'])
    def test_export_stream_contains_verified_sources_recipe_csv_and_video(self):
        jid,row=self.job();self.archive(row)
        folder=self.root/'timelapses'/jid;folder.mkdir(parents=True);(folder/'000000.jpg').write_bytes(JPEG)
        with self.app.store.db() as db:db.execute('INSERT INTO captures VALUES(?,?,?,?,?,?)',(jid,time.time(),time.time(),1,len(JPEG),'finished'))
        self.app.replay.sample({'connected':True,'age_seconds':0,'server_time':time.time(),'state':state('printing',row['remote_name'])},{'id':jid,'file':row['remote_name'],'started':time.time(),'state':'printing'})
        class Sink:
            def __init__(self):self.data=bytearray()
            def write(self,b):self.data.extend(b);return len(b)
            def flush(self):pass
        sink=Sink();writer=self.app.dossiers.export(jid,sink);self.assertFalse(sink.data);writer()
        with zipfile_open(sink.data) as z:
            self.assertEqual(z.read('sources/piece.scad'),b'cube(2);');self.assertIn('mesures/sondes.csv',z.namelist());self.assertEqual(z.read('timelapse.avi')[:4],b'RIFF')
            self.assertTrue(json.loads(z.read('export-status.json'))['complete']);self.assertEqual(json.loads(z.read('dossier.json'))['source_association']['basis'],'exact_source_sha256')
        self.assertFalse(list(self.root.glob('*.zip')))
    def test_missing_sources_are_explicit_and_active_export_is_refused(self):
        jid,row=self.job();description=self.app.dossiers.describe(jid);self.assertIn('sources_CAO_modifiables',description['metadata']['missing'])
        with self.app.store.db() as db:db.execute("UPDATE jobs SET state='printing' WHERE id=?",(jid,))
        with self.assertRaises(ValueError):self.app.dossiers.export(jid,io.BytesIO())
    def test_unsafe_archive_paths_and_changed_source_hashes_never_produce_zip_bytes(self):
        jid,row=self.job();cad,receipt=self.archive(row);data=json.loads(receipt.read_text());data['files']['../../config/printer.json']='0'*64;receipt.write_text(json.dumps(data))
        with self.assertRaises(ValueError):self.app.dossiers.export(jid,io.BytesIO())
        del data['files']['../../config/printer.json'];receipt.write_text(json.dumps(data));(cad/'piece.scad').write_text('changed')
        sink=io.BytesIO()
        with self.assertRaises(ValueError):self.app.dossiers.export(jid,sink)
        self.assertEqual(sink.getvalue(),b'')


def zipfile_open(data):
    import zipfile
    return zipfile.ZipFile(io.BytesIO(data))


class DiagnosticTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.app=server.App(self.tmp.name,False)
    def tearDown(self):self.app.close();self.tmp.cleanup()
    def test_idle_camera_is_not_an_incident_and_metrics_exclude_private_fields(self):
        report=self.app.diagnostics.snapshot();camera=next(c for c in report['checks'] if c['key']=='camera');self.assertEqual(camera['level'],'disabled')
        metrics=self.app.diagnostics.metrics();self.assertTrue(all(isinstance(v,(int,float)) for v in metrics.values()));self.assertNotIn('file',metrics);self.assertNotIn('serial',metrics)
    @patch('diagnostics.shutil.disk_usage',return_value=SimpleNamespace(total=100*1024**3,free=80*1024**3))
    def test_persistent_failure_alerts_once_survive_restart_and_recover_once(self,_disk):
        now=time.time();self.app.store.observe(state('printing','synthetic.3mf',now-500));self.app.store.update_settings({'timelapse':True})
        jid=self.app.store.history()['jobs'][0]['id'];current=state('printing','synthetic.3mf',now);status={**self.app.status(),'connected':True,'age_seconds':0,'state':current}
        self.app.diagnostics.started=now-500
        with patch.object(self.app,'status',return_value=status),patch('diagnostics.time.time',return_value=now):self.app.diagnostics.tick()
        self.assertEqual(len(self.app.store.alerts()['items']),0)
        with patch.object(self.app,'status',return_value=status),patch('diagnostics.time.time',return_value=now+61):self.app.diagnostics.tick()
        first=len(self.app.store.alerts()['items']);self.assertEqual(first,3)
        replacement=Diagnostics(self.app);replacement.started=now-500
        with patch.object(self.app,'status',return_value=status),patch('diagnostics.time.time',return_value=now+95):replacement.tick()
        self.assertEqual(len(self.app.store.alerts()['items']),first)
        with self.app.store.db() as db:db.execute('INSERT INTO captures VALUES(?,?,?,?,?,?)',(jid,now,now+130,1,100,'recording'))
        replay={**self.app.replay.status(),'sessions':[{'id':jid,'last_at':now+130}]}
        with patch.object(self.app,'status',return_value=status),patch.object(self.app.camera_hub,'health',return_value={'frame_age':1,'viewers':1}),patch.object(self.app.replay,'status',return_value=replay),patch('diagnostics.time.time',return_value=now+130):replacement.tick()
        self.assertEqual(len(self.app.store.alerts()['items']),first*2)
    def test_ntfy_failure_retries_with_backoff_without_duplicate_success(self):
        now=time.time();a=self.app.automations;a.configure_push({'enabled':True,'topic':'synthetic','token':'synthetic'})
        self.app.store.alert('recording','synthetic-incident','Synthetic recording alert')
        with patch('automation.local_request',side_effect=OSError()),patch('automation.time.time',return_value=now):a.deliver()
        with self.app.store.db() as db:row=dict(db.execute('SELECT * FROM alerts').fetchone())
        self.assertEqual(row['push_state'],'failed');self.assertEqual(row['push_attempts'],1)
        with patch('automation.local_request',return_value={'id':'synthetic'}) as send,patch('automation.time.time',return_value=now+31):a.deliver()
        self.assertEqual(send.call_count,1)
        with patch('automation.local_request') as send,patch('automation.time.time',return_value=now+70):a.deliver()
        send.assert_not_called()


if __name__=='__main__':unittest.main()
