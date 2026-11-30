import io
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
import zipfile
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
from library import Store,estimates
from printer import normalise
from storage import Store as OriginalStore


def sliced(path, material='PLA'):
    with zipfile.ZipFile(path,'w') as archive:
        archive.writestr('Metadata/plate_1.gcode','; estimated printing time (normal mode) = 1h 2m 3s\n; filament used [g] = 12.5\nG1 X1 Y1\n')
        archive.writestr('Metadata/plate_1.json',json.dumps({'prediction':3723,'filament':[{'id':1,'used_g':'12.5'}]}))
        archive.writestr('Metadata/slice_info.config',f'<config><filament id="1" type="{material}" color="#223344"/></config>')


def state(status='ready',file='',at=None,**extra):
    return {**normalise({'model':'Creator 5 Pro','status':status,'printFileName':file,'printDuration':0,'nozzleTemps':[20]*4,
                         'nozzleTargetTemps':[0]*4,'platTemp':20,'platTargetTemp':0,'chamberTemp':20,'chamberTargetTemp':0,
                         'matlStationInfo':{'slotInfos':[{'slotId':1,'hasFilament':True,'materialName':'PLA','materialColor':'#223344'}]}}),
            'observed_at':at or time.time(),**extra}


class WorkshopTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.app=server.App(self.tmp.name,False);self.store=self.app.store
    def tearDown(self):self.app.close();self.tmp.cleanup()
    def file(self):
        source=Path(self.tmp.name)/'upload.3mf';sliced(source)
        return self.store.register(source,'fixture.3mf')
    def test_existing_library_migrates_without_changing_blob_or_id(self):
        with tempfile.TemporaryDirectory() as root:
            source=Path(root)/'source';source.write_bytes(b'solid test\nendsolid\n')
            old=OriginalStore(root);fid=old.register(source,'existing.stl');before=old.file(fid)[1].read_bytes()
            migrated=Store(root)
            self.assertEqual(migrated.file(fid)[1].read_bytes(),before)
            self.assertEqual(migrated.list_files()[0]['id'],fid)
            self.assertIsNone(migrated.list_files()[0]['info']['estimated_seconds'])
    def test_slicer_estimates_are_extracted_without_guessing_materials(self):
        fid=self.file();row,_=self.store.file(fid)
        self.assertEqual(row['info']['estimated_seconds'],3723)
        self.assertEqual(row['info']['filaments'],[{'tool':0,'grams':12.5}])
        self.assertEqual(row['info']['tools'][0]['material'],'PLA')
    def test_trash_is_recoverable_and_still_counts_in_quota(self):
        fid=self.file();before=self.store.usage()['bytes'];self.store.trash(fid)
        self.assertEqual(self.store.list_files(),[]);self.assertEqual(self.store.usage()['bytes'],before)
        self.assertEqual(self.store.usage()['count'],0)
        with self.assertRaises(ValueError):self.store.file(fid)
        self.store.trash(fid,True);self.assertEqual(self.store.file(fid)[0]['id'],fid)
    def test_annotations_and_part_links_survive_reload(self):
        fid=self.file();pid=self.store.save_part({'name':'Support','notes':'Fixture'})['id']
        self.store.annotate(fid,{'title':'Version 2','favorite':True,'verified':True,'part_id':pid,'notes':'Réglage testé'})
        row=Store(self.tmp.name).list_files()[0]
        self.assertEqual(row['part_name'],'Support');self.assertTrue(row['favorite']);self.assertTrue(row['verified'])
    def test_annotation_sql_fields_are_whitelisted(self):
        fid=self.file()
        with self.assertRaises(ValueError):self.store.annotate(fid,{'size=0':1})
        self.assertGreater(self.store.file(fid)[0]['size'],0)
    def test_queue_order_requires_complete_current_snapshot(self):
        fid=self.file();first=self.store.add_queue({'file_id':fid})['id'];second=self.store.add_queue({'file_id':fid})['id']
        with self.assertRaises(ValueError):self.store.update_queue({'order':[first]})
        self.store.update_queue({'order':[second,first]})
        self.assertEqual([q['id'] for q in self.store.queue()],[second,first])
    def test_unconfirmed_queue_needs_explicit_resolution(self):
        qid=self.store.add_queue({'file_id':self.file()})['id']
        with self.store.db() as c:c.execute("UPDATE queue SET state='unconfirmed' WHERE id=?",(qid,))
        with self.assertRaises(ValueError):self.store.update_queue({'id':qid,'remove':True})
        self.store.update_queue({'id':qid,'checked':True,'remove':False})
        self.assertEqual(self.store.queue()[0]['state'],'waiting')
    def test_queue_never_automatically_calls_printer(self):
        with patch.object(self.app,'client') as client:
            self.store.add_queue({'file_id':self.file()});self.app.automations.tick()
        client.assert_not_called()
    def test_clear_filename_terminal_report_updates_history(self):
        now=time.time();self.store.observe(state('printing','external.3mf',now));self.store.observe(state('completed','',now+50,elapsed=50))
        self.assertEqual(self.store.history()['jobs'][0]['state'],'completed')
    def test_idle_without_terminal_report_is_not_a_success(self):
        self.store.observe(state('printing','external.3mf'));self.store.observe(state('ready',''))
        self.assertEqual(self.store.history()['jobs'][0]['state'],'interrupted')
    def test_alert_keys_deduplicate_polling_and_read_state_persists(self):
        self.assertTrue(self.store.alert('print','unique','Finished'))
        self.assertFalse(self.store.alert('print','unique','Finished'))
        self.assertEqual(self.store.alerts()['unread'],1);self.store.read_alerts();self.assertEqual(self.store.alerts()['unread'],0)
    def test_no_error_code_zero_is_reported_as_an_error(self):
        for code in (0,'0','E0000',None):self.assertEqual(normalise({'errorCode':code})['error'],'')
        self.assertEqual(normalise({'errorCode':'E0162'})['error'],'E0162')
    def test_stock_uses_launch_snapshot_and_debits_once(self):
        fid=self.file();row,_=self.store.file(fid)
        original=self.store.save_spool({'material':'PLA','color':'#223344','price_kg':20})['id']
        self.store.assign_slot({'slot':1,'spool_id':original})
        self.store.record_launch(fid,[{'toolId':0,'slotId':1,'materialName':'PLA','slotMaterialColor':'#223344'}])
        now=time.time();self.store.observe(state('printing',row['remote_name'],now))
        replacement=self.store.save_spool({'material':'PLA','color':'#223344','price_kg':80})['id']
        self.store.assign_slot({'slot':1,'spool_id':replacement})
        self.store.observe(state('completed',row['remote_name'],now+60,elapsed=60))
        job=self.store.history()['jobs'][0];self.store.account_usage({'id':job['id']})
        inventory={s['id']:s for s in self.store.spools()['spools']}
        self.assertEqual(inventory[original]['remaining_g'],987.5);self.assertEqual(inventory[replacement]['remaining_g'],1000)
        self.assertAlmostEqual(self.store.history()['jobs'][0]['estimated_cost'],.25)
        with self.assertRaises(ValueError):self.store.account_usage({'id':job['id']})
    def test_spool_nonfinite_and_negative_values_are_rejected(self):
        for value in (-1,float('nan'),float('inf'),True):
            with self.subTest(value=value),self.assertRaises(ValueError):self.store.save_spool({'material':'PLA','remaining_g':value})
    def test_temperature_limits_and_payload_sent_at_confirmation_only(self):
        current=state();confirmed=state(nozzle_targets=[0,210,0,0],bed_target=0,chamber_target=0)
        with patch.object(self.app,'poll',side_effect=[current,current,confirmed]),patch.object(self.app,'client') as factory:
            challenge=self.app.challenge({'action':'set-temperatures','targets':{'t1':0,'t2':210,'bed':0,'chamber':0}})
            factory.return_value.control.assert_not_called()
            result=self.app.action(challenge)
        self.assertTrue(result['confirmed'])
        factory.return_value.control.assert_called_once_with('temperatureCtl_cmd',{'platform':-100,'chamber':-100,'rightNozzle':-200,'leftNozzle':-200,'nozzles':[0,210,-200,-200]})
    def test_temperature_limits_reject_before_any_control(self):
        with patch.object(self.app,'poll',return_value=state()),patch.object(self.app,'client') as factory:
            for targets in ({'t1':321},{'bed':111},{'chamber':66},{'t1':float('nan')},{'gcode':'M112'}):
                with self.subTest(targets=targets),self.assertRaises(ValueError):self.app.challenge({'action':'set-temperatures','targets':targets})
            factory.return_value.control.assert_not_called()
    def test_clear_platform_requires_physical_acknowledgement(self):
        with patch.object(self.app,'poll',return_value=state('completed','x.3mf')),patch.object(self.app,'client') as factory:
            challenge=self.app.challenge({'action':'clear-platform'})
            with self.assertRaises(ValueError):self.app.action(challenge)
            factory.return_value.control.assert_not_called()


if __name__=='__main__':unittest.main()
