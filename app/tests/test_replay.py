import json
from pathlib import Path
import sqlite3,sys,tempfile,unittest,zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from replay import Replay,gcode,frames

def fixture(at=1000,connected=True):
    return {'connected':connected,'age_seconds':0 if connected else 80,'server_time':at,
            'state':{'observed_at':at,'file':'fixture.3mf','state':'printing','layer':2,'layers':30,'progress':.1,'elapsed':20,
            'model':'Synthetic','firmware':'test','nozzles':[20,21,250,23],'nozzle_targets':[0,0,255,0],
            'bed':80,'bed_target':85,'chamber':26,'chamber_target':0}}
JOB={'id':'a'*32,'file':'fixture.3mf','started':995,'state':'printing','file_id':'b'*32}

class ReplayTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.replay=Replay(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def test_records_only_allowed_measured_fields_and_no_app_database(self):
        state=fixture();state['token']='SYNTHETIC-HIDDEN';state['state']['serial']='SYNTHETIC-HIDDEN'
        self.assertTrue(self.replay.sample(state,JOB));rows=list(self.replay.rows(JOB['id']))
        self.assertEqual(rows[0]['t3'],250);self.assertEqual(rows[0]['target3'],255)
        self.assertNotIn('SYNTHETIC-HIDDEN',json.dumps(rows)+json.dumps(self.replay.status())+json.dumps(self.replay.summary(JOB['id'])))
        self.assertFalse((Path(self.tmp.name)/'atelier.sqlite').exists())
    def test_duplicate_observations_and_interval_are_bounded(self):
        self.assertTrue(self.replay.sample(fixture(),JOB));self.assertFalse(self.replay.sample(fixture(),JOB))
        self.assertFalse(self.replay.sample(fixture(1005),JOB));self.assertTrue(self.replay.sample(fixture(1010),JOB))
        self.assertEqual(self.replay.summary(JOB['id'])['samples'],2)
    def test_disconnection_does_not_relabel_stale_temperatures_as_new(self):
        self.replay.sample(fixture(),JOB);self.replay.sample(fixture(1020,False),JOB)
        row=list(self.replay.rows(JOB['id']))[-1]
        self.assertEqual(row['connected'],0);self.assertEqual(row['machine_state'],'offline');self.assertIsNone(row['t3'])
    def test_rejects_bad_values_and_wrong_job(self):
        status=fixture();status['state']['nozzles']=[True,float('nan'),float('inf'),-100]
        self.replay.sample(status,JOB);self.assertTrue(all(list(self.replay.rows(JOB['id']))[0]['t'+str(i)] is None for i in range(1,5)))
        status=fixture(1020);status['state']['file']='different.3mf';self.assertFalse(self.replay.sample(status,JOB))
        self.assertFalse(self.replay.sample(fixture(),{**JOB,'id':'../escape'}))
    def test_partial_coverage_is_explicit_and_first_sample_is_preserved(self):
        self.replay.sample(fixture(1200),JOB);self.replay.sample(fixture(1300),JOB)
        summary=self.replay.summary(JOB['id']);self.assertTrue(summary['partial']);self.assertEqual(summary['first_at'],1200)
    def test_terminal_state_is_saved_once_and_old_history_is_not_backfilled(self):
        done={**JOB,'state':'completed'};self.assertFalse(self.replay.sample(fixture(),done))
        self.replay.sample(fixture(),JOB);self.assertTrue(self.replay.sample(fixture(1020),done))
        self.assertFalse(self.replay.sample(fixture(1040),done));self.assertEqual(self.replay.summary(JOB['id'])['samples'],2)
    def test_quota_stops_recording_without_deleting_samples(self):
        self.replay.sample(fixture(),JOB);self.replay.quota=self.replay.usage()
        self.assertFalse(self.replay.sample(fixture(1020),JOB));self.assertEqual(self.replay.summary(JOB['id'])['samples'],1)
        self.assertIn('Limite',self.replay.status()['error'])
    def test_downsampling_retains_short_temperature_peak(self):
        with self.replay.db() as c:
            for i in range(150):
                values=[1000+i*10,1,'printing',i,200,.5,1,1,20,20,399 if i==73 else 250,20,0,0,255,0,85,85,26,0]
                c.execute('INSERT INTO samples VALUES('+','.join('?' for _ in range(21))+')',(JOB['id'],*values))
            c.execute('INSERT INTO sessions VALUES(?,?,?,?,?,?)',(JOB['id'],json.dumps(JOB),'printing',1000,2490,0))
        rows=self.replay.chart(JOB['id'],42)
        self.assertLessEqual(len(rows),42);self.assertTrue(any(row['t3']==399 for row in rows));self.assertEqual(rows[0]['at'],1000);self.assertEqual(rows[-1]['at'],2490)
    def test_csv_has_units_in_documented_fields_and_real_missing_values(self):
        self.replay.sample(fixture(),JOB);data=b''.join(self.replay.csv(JOB['id'])).decode('utf-8-sig')
        self.assertIn('utc_iso8601,at,connected,machine_state',data);self.assertIn('+00:00',data);self.assertNotIn('None',data)
    def test_frames_use_recording_times_without_loading_images(self):
        directory=Path(self.tmp.name)/'timelapses'/JOB['id'];directory.mkdir(parents=True)
        (directory/'000002.jpg').write_bytes(b'not-read-as-image');(directory/'ignored.txt').write_text('ignore')
        result=frames(self.tmp.name,JOB['id']);self.assertEqual(result[0]['index'],2);self.assertGreater(result[0]['at'],0)
    def test_csv_does_not_turn_untrusted_state_text_into_a_spreadsheet_formula(self):
        status=fixture();status['state']['state']='\t=UNTRUSTED()';self.replay.sample(status,JOB)
        data=b''.join(self.replay.csv(JOB['id'])).decode('utf-8-sig');self.assertIn("'\t=UNTRUSTED()",data)
    def test_gcode_streaming_rejects_multiple_plates_and_bad_content(self):
        path=Path(self.tmp.name)/'test.3mf'
        with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as archive:archive.writestr('Metadata/plate_1.gcode','G1 X10 Y10 E1\n')
        with gcode(path) as (length,stream):self.assertEqual(stream.read(),b'G1 X10 Y10 E1\n');self.assertEqual(length,14)
        with zipfile.ZipFile(path,'a') as archive:archive.writestr('Metadata/plate_2.gcode','G1 X1\n')
        with self.assertRaises(ValueError):
            with gcode(path):pass

if __name__=='__main__':unittest.main()
