"""Launch option contract, using synthetic files, state and network only."""
from pathlib import Path
import json,os,sys,tempfile,unittest
os.environ.pop('SSLKEYLOGFILE',None)
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import agent,server
from test_workshop import sliced,state

class CalibrationTests(unittest.TestCase):
 def test_bridge_defaults_and_explicit_choices_reach_owner_request(self):
  for options in ({},{'leveling':False,'flow_calibration':True}):
   bridge=agent.Bridge();body={'file_id':'a'*32,'mappings':[{'tool':0,'slot':1}],'requested_by_user':True,'plate_clear':True,'profile_confirmed':True,**options}
   with patch.object(bridge,'request',return_value={'awaiting_owner_confirmation':True,'started':False}) as request:
    self.assertFalse(bridge.call('atelier_print',body)['started'])
   self.assertEqual(request.call_count,1);self.assertEqual(request.call_args.args[0],'/api/print-requests')
   sent=request.call_args_list[0].args[1]
   self.assertEqual(sent['leveling'],options.get('leveling',True));self.assertEqual(sent['flow_calibration'],options.get('flow_calibration',False))
 def test_bridge_refuses_ambiguous_boolean_before_network(self):
  bridge=agent.Bridge();body={'file_id':'a'*32,'mappings':[{'tool':0,'slot':1}],'requested_by_user':True,'plate_clear':True,'profile_confirmed':True}
  with patch.object(bridge,'request') as request:
   for key in ('leveling','flow_calibration'):
    for bad in (None,0,1,'false',[]):
     with self.subTest(key=key,bad=bad),self.assertRaises(ValueError):bridge.call('atelier_print',{**body,key:bad})
   request.assert_not_called()
 def test_backend_binds_choice_to_challenge_and_cannot_change_it_at_action(self):
  for options in ({},{'leveling':False,'flow_calibration':True}):
   with tempfile.TemporaryDirectory() as root:
    app=server.App(root,False)
    try:
     source=Path(root)/'fixture';sliced(source);fid=app.store.register(source,'synthetic.3mf');row,_=app.store.file(fid)
     with patch.object(app,'poll',side_effect=[state(),state(),state('printing',row['remote_name'])]),patch.object(app,'client') as factory:
      challenge=app.challenge({'action':'start','file_id':fid,**options})
      factory.return_value.upload.assert_not_called()
      result=app.action({'challenge':challenge['challenge'],'plate_checked':True,'mappings':[{'tool':0,'slot':1}],'leveling':not options.get('leveling',True)})
      self.assertTrue(result['confirmed']);kwargs=factory.return_value.upload.call_args.kwargs
      self.assertEqual(kwargs['leveling'],options.get('leveling',True));self.assertEqual(kwargs['flow_calibration'],options.get('flow_calibration',False))
     app.store.observe(state('printing',row['remote_name']))
     self.assertEqual(app.store.history()['jobs'][0]['print_options'],{'leveling':options.get('leveling',True),'flow_calibration':options.get('flow_calibration',False)})
    finally:app.close()
 def test_backend_rejects_bad_choices_without_issuing_challenge_or_upload(self):
  with tempfile.TemporaryDirectory() as root:
   app=server.App(root,False)
   try:
    source=Path(root)/'fixture';sliced(source);fid=app.store.register(source,'synthetic.3mf')
    with patch.object(app,'poll',return_value=state()),patch.object(app,'client') as client:
     for key in ('leveling','flow_calibration'):
      with self.subTest(key=key),self.assertRaises(ValueError):app.challenge({'action':'start','file_id':fid,key:'false'})
     client.assert_not_called();self.assertEqual(app.challenges,{})
   finally:app.close()

if __name__=='__main__':unittest.main()
