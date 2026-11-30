"""Lost-response guard and explicit reconciliation, using a fake printer only."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch
import server
from printer import PrinterError
from test_workshop import sliced,state


class UncertainLaunchRegression(unittest.TestCase):
    def test_lost_upload_response_blocks_a_new_launch(self):
        with tempfile.TemporaryDirectory() as folder:
            app=server.App(folder,False)
            try:
                path=Path(folder)/'synthetic.3mf';sliced(path)
                fid=app.store.register(path,'synthetic.3mf')
                fake=Mock();fake.detail.side_effect=lambda:state()
                fake.upload.side_effect=PrinterError('Synthetic response lost.')
                with patch.object(app,'client',return_value=fake):
                    challenge=app.challenge({'action':'start','file_id':fid})
                    with self.assertRaises(PrinterError):
                        app.action({'challenge':challenge['challenge'],'plate_checked':True,'mappings':[{'tool':0,'slot':1}]})
                    self.assertEqual(fake.upload.call_count,1)
                    with self.assertRaises(ValueError):
                        app.challenge({'action':'start','file_id':fid})
            finally:app.close()

    def test_guard_survives_reopen_and_requires_owner_idle_confirmation(self):
        with tempfile.TemporaryDirectory() as folder:
            app=server.App(folder,False)
            path=Path(folder)/'synthetic.3mf';sliced(path);fid=app.store.register(path,'synthetic.3mf')
            lid=app.store.record_launch(fid,[],reserve=True);app.close()
            app=server.App(folder,False)
            try:
                self.assertEqual(app.store.pending_launch()['id'],lid)
                fake=Mock();fake.detail.side_effect=lambda:state()
                with patch.object(app,'client',return_value=fake):
                    with self.assertRaises(ValueError):app.challenge({'action':'start','file_id':fid})
                    for body in ({'launch_id':lid},{'launch_id':lid,'requested_by_user':True,'plate_clear':False},
                                 {'launch_id':'a'*32,'requested_by_user':True,'plate_clear':True}):
                        with self.subTest(body=body),self.assertRaises(ValueError):app.resolve_launch(body)
                    fake.detail.side_effect=lambda:state('printing','synthetic.3mf')
                    with self.assertRaises(ValueError):app.resolve_launch({'launch_id':lid,'requested_by_user':True,'plate_clear':True})
                    fake.detail.side_effect=lambda:state()
                    self.assertTrue(app.resolve_launch({'launch_id':lid,'requested_by_user':True,'plate_clear':True})['resolved'])
                    self.assertIsNone(app.store.pending_launch())
                    app.challenge({'action':'start','file_id':fid})
                    fake.upload.assert_not_called();fake.control.assert_not_called()
            finally:app.close()

    def test_observing_the_reserved_job_releases_the_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            app=server.App(folder,False)
            try:
                path=Path(folder)/'synthetic.3mf';sliced(path);fid=app.store.register(path,'synthetic.3mf')
                app.store.record_launch(fid,[],reserve=True)
                app.store.observe(state('printing','unrelated.3mf'))
                self.assertIsNotNone(app.store.pending_launch())
                row,_=app.store.file(fid);app.store.observe(state('printing',row['remote_name']))
                self.assertIsNone(app.store.pending_launch())
            finally:app.close()

    def test_two_store_instances_cannot_reserve_the_same_machine(self):
        from library import Store
        with tempfile.TemporaryDirectory() as folder:
            first=Store(folder);second=Store(folder)
            path=Path(folder)/'synthetic.3mf';sliced(path);fid=first.register(path,'synthetic.3mf')
            first.record_launch(fid,[],reserve=True)
            with self.assertRaises(ValueError):second.record_launch(fid,[],reserve=True)
            with second.db() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM launches').fetchone()[0],1)

    def test_slow_upload_is_still_matched_to_the_job_it_started(self):
        clock=[1_800_000_000.0];sent=[False]
        def upload(*args,**kwargs):clock[0]+=240;sent[0]=True
        with tempfile.TemporaryDirectory() as folder, patch('time.time',lambda:clock[0]), patch('time.sleep'):
            app=server.App(folder,False)
            try:
                path=Path(folder)/'synthetic.3mf';sliced(path);fid=app.store.register(path,'synthetic.3mf')
                remote=app.store.file(fid)[0]['remote_name']
                fake=Mock();fake.detail.side_effect=lambda:state('printing',remote) if sent[0] else state()
                fake.upload.side_effect=upload
                with patch.object(app,'client',return_value=fake):
                    challenge=app.challenge({'action':'start','file_id':fid})
                    result=app.action({'challenge':challenge['challenge'],'plate_checked':True,'mappings':[{'tool':0,'slot':1}]})
                self.assertTrue(result['confirmed'])
                self.assertIsNone(app.store.pending_launch())
                with app.store.db() as c:self.assertIsNotNone(c.execute('SELECT job_id FROM launches').fetchone()['job_id'])
            finally:app.close()
