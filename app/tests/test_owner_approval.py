"""Owner review is required for MCP print requests; no agent boolean starts a machine."""
from pathlib import Path
import tempfile,unittest
from unittest.mock import patch
import agent,server
from library import Store
from test_workshop import sliced,state


class OwnerApprovalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.app=server.App(self.tmp.name,False)
        path=Path(self.tmp.name)/'source';sliced(path)
        self.fid=self.app.store.register(path,'synthetic.3mf')
        self.body={'file_id':self.fid,'requested_by_user':True,'mappings':[{'tool':0,'slot':1}], 'leveling':False,'flow_calibration':True}
    def tearDown(self):self.app.close();self.tmp.cleanup()

    def test_invented_true_confirmations_only_prepare_a_request(self):
        bridge=agent.Bridge()
        def request(path,body):
            self.assertEqual(path,'/api/print-requests')
            return self.app.store.request_print(body)
        with patch.object(bridge,'request',side_effect=request),patch.object(self.app,'client') as client:
            result=bridge.call('atelier_print',{**self.body,'plate_clear':True,'profile_confirmed':True})
        client.assert_not_called();self.assertFalse(result['started']);self.assertEqual(result['printer_commands'],0)
        self.assertTrue(result['awaiting_owner_confirmation']);self.assertIsNone(self.app.store.pending_launch())
        self.assertEqual(self.app.store.history()['jobs'],[])

    def test_request_is_durable_and_preserves_options_and_mapping(self):
        result=self.app.store.request_print(self.body)
        queued=Store(self.tmp.name).queue()[0]
        self.assertEqual(queued['id'],result['queue_id']);self.assertTrue(queued['owner_approval_required'])
        self.assertEqual(queued['print_options'],{'leveling':False,'flow_calibration':True})
        self.assertEqual(queued['requested_mappings'],[{'tool':0,'slot':1}])

    def test_retry_of_same_request_is_deduplicated_and_existing_queue_is_reused(self):
        first=self.app.store.request_print(self.body);second=self.app.store.request_print(self.body)
        self.assertEqual(first['request_id'],second['request_id']);self.assertEqual(len(self.app.store.queue()),1)
        third=self.app.store.request_print({**self.body,'queue_id':first['queue_id']})
        self.assertEqual(first['request_id'],third['request_id'])

    def test_wrong_queue_file_and_nonwaiting_queue_are_rejected(self):
        result=self.app.store.request_print(self.body)
        with self.app.store.db() as db:db.execute("UPDATE queue SET state='printing' WHERE id=?",(result['queue_id'],))
        with self.assertRaises(ValueError):self.app.store.request_print({**self.body,'queue_id':result['queue_id']})
        with self.assertRaises(ValueError):self.app.store.request_print({**self.body,'queue_id':'f'*32})

    def test_bad_parameters_and_unsliced_files_never_create_a_request(self):
        path=Path(self.tmp.name)/'model';path.write_bytes(b'solid test\nendsolid\n')
        model=self.app.store.register(path,'synthetic.stl')
        cases=[{**self.body,'requested_by_user':False},{**self.body,'file_id':model},{**self.body,'leveling':'true'},
               {**self.body,'mappings':[{'tool':True,'slot':1}]},{**self.body,'mappings':[{'tool':0,'slot':0}]},
               {**self.body,'mappings':[{'tool':0,'slot':1},{'tool':0,'slot':2}]},{**self.body,'plate_clear':True}]
        for case in cases:
            with self.subTest(case=case),self.assertRaises(ValueError):self.app.store.request_print(case)
        self.assertEqual(self.app.store.queue(),[])

    def test_bridge_cannot_request_a_start_challenge_even_directly(self):
        bridge=agent.Bridge()
        with patch.object(bridge.opener,'open') as network:
            with self.assertRaises(ValueError):bridge.request('/api/challenge',{'action':'start','file_id':self.fid})
        network.assert_not_called()

    def test_owner_dialogue_must_still_check_the_plate_and_revalidate_material(self):
        result=self.app.store.request_print(self.body)
        row,_=self.app.store.file(self.fid)
        with patch.object(self.app,'poll',return_value=state()),patch.object(self.app,'client') as client:
            challenge=self.app.challenge({'action':'start','file_id':self.fid,'queue_id':result['queue_id'],'leveling':False,'flow_calibration':True})
            with self.assertRaises(ValueError):self.app.action({'challenge':challenge['challenge'],'plate_checked':False,'mappings':[{'tool':0,'slot':1}]})
            client.return_value.upload.assert_not_called()
        with patch.object(self.app,'poll',side_effect=[state(),state(),state('printing',row['remote_name'])]),patch.object(self.app,'client') as client:
            challenge=self.app.challenge({'action':'start','file_id':self.fid,'queue_id':result['queue_id'],'leveling':False,'flow_calibration':True})
            launched=self.app.action({'challenge':challenge['challenge'],'plate_checked':True,'mappings':[{'tool':0,'slot':1}]})
            self.assertTrue(launched['confirmed']);self.assertEqual(client.return_value.upload.call_count,1)
            self.assertFalse(client.return_value.upload.call_args.kwargs['leveling']);self.assertTrue(client.return_value.upload.call_args.kwargs['flow_calibration'])
        self.assertFalse(self.app.store.queue()[0]['owner_approval_required'])
