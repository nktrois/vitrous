import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import agent
import server
from test_workshop import sliced,state
from fixture_jpeg import JPEG


class WorkshopHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.app=server.App(cls.tmp.name,False)
        cls.http=server.Server(('127.0.0.1',0),cls.app);cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True);cls.thread.start()
    @classmethod
    def tearDownClass(cls):cls.app.close();cls.http.shutdown();cls.http.server_close();cls.thread.join();cls.tmp.cleanup()
    def call(self,path,body=None,csrf=True,origin=None):
        connection=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        headers={}
        if body is not None:
            headers['Content-Type']='application/json'
            if csrf:headers['X-Atelier-CSRF']=self.app.csrf
        if origin:headers['Origin']=origin
        try:
            connection.request('POST' if body is not None else 'GET',path,body=json.dumps(body).encode() if body is not None else None,headers=headers)
            response=connection.getresponse();data=response.read()
            return response.status,data,response.headers
        finally:connection.close()
    def test_all_new_assets_and_readonly_endpoints_are_served(self):
        for path in ('/','/theme.css','/application.mjs','/view-model.mjs','/viewer.mjs','/manifest.webmanifest','/icon.svg','/widget.html','/api/overview','/api/settings','/api/queue','/api/parts','/api/spools','/api/alerts','/api/automations','/api/connection'):
            with self.subTest(path=path):self.assertEqual(self.call(path)[0],200)
    def test_every_mutation_requires_csrf(self):
        paths=('/api/vision/worker','/api/slicer/worker','/api/print-requests','/api/settings','/api/parts','/api/files/meta','/api/files/trash','/api/queue/add','/api/queue/update','/api/spools/save','/api/spools/slot','/api/jobs/feedback','/api/jobs/account','/api/alerts/read','/api/notifications/config','/api/notifications/test','/api/vision/analyze','/api/timelapse/delete','/api/discover')
        for path in paths:
            with self.subTest(path=path):self.assertEqual(self.call(path,{},False)[0],403)
    def test_legacy_agent_cannot_mint_or_use_a_start_challenge_without_owner_origin(self):
        with patch.object(self.app,'challenge',return_value={'challenge':'synthetic'}) as challenge:
            self.assertEqual(self.call('/api/challenge',{'action':'start','file_id':'a'*32})[0],403)
            challenge.assert_not_called()
            self.assertEqual(self.call('/api/challenge',{'action':'start','file_id':'a'*32},origin='http://127.0.0.1:'+str(self.http.server_port))[0],200)
        self.app.challenges['synthetic']={'action':'start'}
        try:
            with patch.object(self.app,'action') as action:
                self.assertEqual(self.call('/api/action',{'challenge':'synthetic','plate_checked':True})[0],403)
                action.assert_not_called()
        finally:self.app.challenges.pop('synthetic',None)

    def test_new_mutation_rejects_other_origin_with_valid_csrf(self):
        self.assertEqual(self.call('/api/settings',{'theme':'dark'},origin='https://example.com')[0],403)
    def test_no_generic_file_or_command_api_is_added(self):
        for path in ('/config/notifications.json','/config/camera.json','/config/printer.json','/agent.py','/api/read-file','/api/exec','/api/raw','/api/timelapse/../../etc/passwd'):
            with self.subTest(path=path):self.assertEqual(self.call(path)[0],404)
    def test_library_queue_and_settings_work_while_printer_is_absent(self):
        path=Path(self.tmp.name)/'upload-http';sliced(path);fid=self.app.store.register(path,'http-fixture.3mf')
        code,data,_=self.call('/api/queue/add',{'file_id':fid});self.assertEqual(code,200)
        self.assertTrue(json.loads(data)['id']);self.assertFalse(self.app.status()['configured'])
        self.assertEqual(self.call('/api/settings',{'theme':'light','timelapse':False})[0],200)
    def test_pairing_discovers_serial_without_returning_credentials(self):
        with patch('server.discover',return_value={'host':'10.42.7.21','serial':'SYNTHETIC-HIDDEN-SERIAL','mode':0}),patch('server.Printer.detail',return_value=state()):
            code,data,_=self.call('/api/config',{'host':'10.42.7.21','code':'SYNTHETIC-HIDDEN-CODE'})
        self.assertEqual(code,200)
        for path in ('/api/status','/api/bootstrap','/api/connection','/api/overview'):
            content=self.call(path)[1]
            self.assertNotIn(b'SYNTHETIC-HIDDEN-SERIAL',content);self.assertNotIn(b'SYNTHETIC-HIDDEN-CODE',content)
        self.app.config=None;self.app.connected=False;self.app.state=None
    def test_notification_credentials_are_hidden_from_every_public_payload(self):
        self.assertEqual(self.call('/api/notifications/config',{'enabled':False,'topic':'synthetic-secret-topic','token':'tk_SYNTHETIC_SECRET'})[0],200)
        for path in ('/api/settings','/api/automations','/api/overview','/api/bootstrap'):
            content=self.call(path)[1]
            self.assertNotIn(b'synthetic-secret-topic',content);self.assertNotIn(b'tk_SYNTHETIC_SECRET',content)
    def test_csv_formula_cells_are_escaped(self):
        self.app.store.observe(state('printing','=SYNTHETIC.3mf'));self.app.store.observe(state('completed','=SYNTHETIC.3mf'))
        code,data,headers=self.call('/api/history/export.csv')
        self.assertEqual(code,200);self.assertIn(b"'=SYNTHETIC.3mf",data);self.assertIn('text/csv',headers['Content-Type'])


class AgentTests(unittest.TestCase):
    def test_readonly_tool_cannot_request_other_endpoint(self):
        bridge=agent.Bridge()
        with self.assertRaises(ValueError):bridge.request('/api/config',{})
        with self.assertRaises(ValueError):bridge.call('execute_shell',{'cmd':'not executed'})
    def test_print_requires_explicit_request_plate_and_profile(self):
        bridge=agent.Bridge()
        with patch.object(bridge,'request') as request:
            for body in ({'file_id':'a'*32,'mappings':[{'tool':0,'slot':1}]},
                         {'file_id':'a'*32,'mappings':[{'tool':0,'slot':1}],'requested_by_user':True,'plate_clear':False,'profile_confirmed':True}):
                with self.assertRaises(ValueError):bridge.call('atelier_print',body)
            request.assert_not_called()
    def test_print_bridge_creates_owner_request_without_a_machine_action(self):
        bridge=agent.Bridge()
        body={'file_id':'a'*32,'mappings':[{'tool':0,'slot':1}],'requested_by_user':True,'plate_clear':True,'profile_confirmed':True}
        with patch.object(bridge,'request',return_value={'started':False,'awaiting_owner_confirmation':True}) as request:
            result=bridge.call('atelier_print',body)
        self.assertFalse(result['started']);self.assertTrue(result['awaiting_owner_confirmation']);self.assertEqual(request.call_count,1)
        self.assertEqual(request.call_args.args[0],'/api/print-requests')
        self.assertNotIn('plate_clear',request.call_args.args[1]);self.assertNotIn('profile_confirmed',request.call_args.args[1])
    def test_rpc_tool_list_is_constrained_and_protocol_initializes(self):
        initialized=agent.rpc(Mock(),{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-11-25'}})
        self.assertEqual(initialized['result']['protocolVersion'],'2025-11-25')
        tools=agent.rpc(Mock(),{'id':2,'method':'tools/list'})['result']['tools']
        self.assertTrue(any(t['name']=='atelier_print' for t in tools));self.assertFalse(any('shell' in t['name'] for t in tools))
    def test_stdio_notifications_do_not_get_responses(self):
        self.assertIsNone(agent.rpc(Mock(),{'jsonrpc':'2.0','method':'notifications/initialized'}))
    def test_repeated_rpc_command_id_does_not_execute_twice(self):
        bridge=Mock();bridge.call.return_value={'confirmed':True}
        message={'id':42,'method':'tools/call','params':{'name':'atelier_control','arguments':{'action':'pause','requested_by_user':True}}}
        first=agent.rpc(bridge,message);second=agent.rpc(bridge,message)
        self.assertEqual(first,second);bridge.call.assert_called_once()
    def test_platform_tool_requires_user_confirmation(self):
        bridge=agent.Bridge()
        with patch.object(bridge,'request') as request,self.assertRaises(ValueError):bridge.call('atelier_clear_platform',{'requested_by_user':True,'plate_clear':False})
        request.assert_not_called()
    def test_bad_tool_arguments_are_errors_not_unhandled_rpc_crashes(self):
        result=agent.rpc(agent.Bridge(),{'id':1,'method':'tools/call','params':{'name':'atelier_control','arguments':{'action':'arbitrary','requested_by_user':True}}})
        self.assertTrue(result['result']['isError'])


if __name__=='__main__':unittest.main()
