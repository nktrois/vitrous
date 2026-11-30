import base64
import io
import http.client
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

import printer
import server
from storage import Store, filename, inspect_file

def state(**changes):
    raw={'model':'Creator 5 Pro','status':'ready','nozzleTemps':[21,22,23,24], 'nozzleTargetTemps':[0,0,0,0],
         'matlStationInfo':{'slotInfos':[{'slotId':1,'materialName':'PLA','materialColor':'#FF0000','hasFilament':True},
                                        {'slotId':3,'materialName':'PETG','materialColor':'#00FF00','hasFilament':True}]}}
    raw.update(changes)
    return printer.normalise(raw)

def three_mf(path, plates=1, tools=True):
    with zipfile.ZipFile(path,'w') as z:
        for i in range(plates):z.writestr(f'Metadata/plate_{i+1}.gcode','; synthetic test only\nG1 X1 Y1\n')
        if tools:z.writestr('Metadata/slice_info.config','<config><plate><filament id="1" type="PLA" color="#112233"/><filament id="3" type="PETG" color="#445566"/></plate></config>')

class StorageTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.store=Store(self.root)
    def tearDown(self):self.tmp.cleanup()
    def test_filename_rejects_paths_and_header_injection(self):
        for name in ('../a.stl','a\\b.stl','a\r\nx.stl','/tmp/a.stl','.env','a.py','a:stream.stl'):
            with self.subTest(name=name),self.assertRaises(ValueError):filename(name)
        self.assertEqual(filename('pièce-test.stl'),'pièce-test.stl')
    def test_archive_tools_keep_nonconsecutive_indices(self):
        p=self.root/'a.3mf';three_mf(p);info=inspect_file(p,'a.3mf')
        self.assertTrue(info['sliced']);self.assertEqual([t['tool'] for t in info['tools']],[0,2])
    def test_multi_plate_is_not_sendable(self):
        p=self.root/'a.3mf';three_mf(p,2);self.assertFalse(inspect_file(p,'a.3mf')['sliced'])
    def test_invalid_archive_not_registered(self):
        p=self.root/'invalid';p.write_bytes(b'not a zip')
        with self.assertRaises(ValueError):self.store.register(p,'a.3mf')
        self.assertEqual(self.store.list_files(),[])
    def test_model_and_bytes_survive_restart(self):
        p=self.root/'new';p.write_bytes(b'solid synthetic\nendsolid\n');identifier=self.store.register(p,'pièce.stl')
        row,stored=Store(self.root).file(identifier)
        self.assertFalse(row['info']['sliced']);self.assertEqual(stored.read_bytes(),b'solid synthetic\nendsolid\n')
    def test_job_completion_only_when_observed(self):
        self.store.observe(state(status='printing',printFileName='test.3mf',printDuration=30,printProgress=.1))
        self.store.observe(state(status='completed',printFileName='test.3mf',printDuration=300,printProgress=1))
        self.assertEqual(self.store.history()['jobs'][0]['state'],'completed')
    def test_disappearing_job_not_falsely_completed(self):
        self.store.observe(state(status='printing',printFileName='test.3mf',printDuration=30))
        self.store.observe(state(status='ready'))
        self.assertEqual(self.store.history()['jobs'][0]['state'],'interrupted')

class ProtocolTests(unittest.TestCase):
    def test_only_local_ipv4(self):
        self.assertEqual(printer.private_ip('10.42.7.21'),'10.42.7.21')
        for address in ('127.0.0.1','8.8.8.8','169.254.169.254','localhost','10.42.7.1:8080','::1','https://10.42.7.1'):
            with self.subTest(address=address),self.assertRaises(ValueError):printer.private_ip(address)
    def test_unknown_and_zero_are_distinct(self):
        value=state(chamberTemp=-108,platTemp=0,printProgress=0,estimatedTime=3600,printDuration=1800)
        self.assertIsNone(value['chamber']);self.assertEqual(value['bed'],0);self.assertEqual(value['progress'],0)
        self.assertEqual(value['remaining'],3600);self.assertEqual(value['elapsed'],1800)
        self.assertEqual(value['nozzles'],[21,22,23,24])
    def test_wrong_model_rejected(self):
        client=printer.Printer({'host':'10.42.7.21','serial':'SYNTHETIC','code':'synthetic-only'})
        with patch.object(client,'post',return_value={'detail':{'model':'Guider 3 Ultra'}}),self.assertRaises(printer.PrinterError):client.detail()
    def test_multipart_transfer_never_sends_mappings(self):
        records={}
        class Response:
            status=200
            def read(self,n):return b'{"code":0}'
        class Connection:
            def __init__(self,*a,**k):records['headers']={};records['body']=b''
            def putrequest(self,*args):records['request']=args
            def putheader(self,key,value):records['headers'][key]=value
            def endheaders(self):pass
            def send(self,data):records['body']+=data
            def getresponse(self):return Response()
            def close(self):pass
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'a';p.write_bytes(b'SYNTHETIC FILE')
            client=printer.Printer({'host':'10.42.7.21','serial':'SYNTHETIC','code':'synthetic-only'})
            with patch('printer.http.client.HTTPConnection',Connection):
                client.upload(p,'test.3mf',False,mappings=[{'toolId':0}])
                self.assertNotIn('materialMappings',records['headers']);self.assertEqual(records['headers']['printNow'],'false')
                self.assertIn(b'name="gcodeFile"',records['body']);self.assertIn(b'SYNTHETIC FILE',records['body'])
                self.assertEqual(int(records['headers']['Content-Length']),len(records['body']))
                mappings=[{'toolId':0,'slotId':1}]
                client.upload(p,'test.3mf',True,mappings=mappings)
                self.assertEqual(json.loads(base64.b64decode(records['headers']['materialMappings'])),mappings)
                self.assertEqual(records['headers']['printNow'],'true')
                self.assertEqual(records['headers']['levelingBeforePrint'],'true');self.assertEqual(records['headers']['flowCalibration'],'false')
                client.upload(p,'test.3mf',True,mappings=mappings,leveling=False,flow_calibration=True)
                self.assertEqual(records['headers']['levelingBeforePrint'],'false');self.assertEqual(records['headers']['flowCalibration'],'true')

class ActionTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.app=server.App(self.tmp.name,False)
    def tearDown(self):self.app.stopping.set();self.tmp.cleanup()
    def test_mapping_respects_all_tools_and_real_slots(self):
        row={'info':{'tools':[{'tool':0,'material':'PLA','color':'#112233'},{'tool':2,'material':'PETG','color':'#445566'}]}}
        body={'mappings':[{'tool':0,'slot':1},{'tool':2,'slot':3}]}
        result=self.app.mappings(row,body,state())
        self.assertEqual([(r['toolId'],r['slotId']) for r in result],[(0,1),(2,3)])
        self.assertEqual(result[1]['toolMaterialColor'],'#445566')
        with self.assertRaises(ValueError):self.app.mappings(row,{'mappings':[{'tool':0,'slot':1}]},state())
        with self.assertRaises(ValueError):self.app.mappings(row,{'mappings':[{'tool':0,'slot':3},{'tool':2,'slot':1}]},state())
    def test_no_invented_mapping_for_missing_metadata(self):
        with self.assertRaises(ValueError):self.app.mappings({'info':{'tools':[]}}, {'mappings':[{'tool':0,'slot':1,'color':'#112233'}]},state())
    def test_job_change_invalidates_confirmation(self):
        with patch.object(self.app,'poll',side_effect=[state(status='printing',printFileName='A.3mf',printDuration=30),state(status='printing',printFileName='B.3mf',printDuration=3)]):
            challenge=self.app.challenge({'action':'cancel'})
            with self.assertRaises(ValueError):self.app.action(challenge)
        self.assertFalse(self.app.challenges)
    def test_control_ack_is_not_state_confirmation(self):
        current=state(status='printing',printFileName='A.3mf',printDuration=30)
        with patch.object(self.app,'poll',return_value=current),patch.object(self.app,'client') as factory,patch('server.time.sleep'):
            challenge=self.app.challenge({'action':'pause'});result=self.app.action(challenge)
            self.assertFalse(result['confirmed']);factory.return_value.control.assert_called_once_with('jobCtl_cmd',{'action':'pause','jobID':''})
            with self.assertRaises(ValueError):self.app.action(challenge)

class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.app=server.App(cls.tmp.name,False);cls.http=server.Server(('127.0.0.1',0),cls.app)
        cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True);cls.thread.start();cls.base='http://127.0.0.1:'+str(cls.http.server_port)
    @classmethod
    def tearDownClass(cls):cls.http.shutdown();cls.http.server_close();cls.thread.join();cls.tmp.cleanup()
    def call(self,path,body=None,headers=None):
        connection=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=4)
        try:
            connection.request('POST' if body is not None else 'GET',path,body=body,headers=headers or {})
            response=connection.getresponse()
            return response.status,response.read(),response.headers
        finally:connection.close()
    def test_unconfigured_is_honest(self):
        code,data,_=self.call('/api/status');value=json.loads(data)
        self.assertEqual(code,200);self.assertFalse(value['configured']);self.assertIsNone(value['state'])
    def test_mutations_require_csrf(self):
        code,_,_=self.call('/api/challenge',b'{"action":"cancel"}',{'Content-Type':'application/json'})
        self.assertEqual(code,403)
    def test_cross_origin_rejected_even_with_token(self):
        code,_,_=self.call('/api/challenge',b'{"action":"cancel"}',{'Content-Type':'application/json','X-Atelier-CSRF':self.app.csrf,'Origin':'https://example.com'})
        self.assertEqual(code,403)
    def test_no_commands_before_printer_arrives(self):
        code,_,_=self.call('/api/challenge',b'{"action":"start"}',{'Content-Type':'application/json','X-Atelier-CSRF':self.app.csrf,'Origin':self.base})
        self.assertEqual(code,409)
    def test_upload_download_roundtrip_and_unprintable_model(self):
        body=b'solid synthetic\nendsolid\n'
        code,data,_=self.call('/api/upload?name=synthetic.stl',body,{'Content-Type':'application/octet-stream','X-Atelier-CSRF':self.app.csrf})
        self.assertEqual(code,201);identifier=json.loads(data)['id']
        code,data,_=self.call('/api/download/'+identifier);self.assertEqual(data,body)
        self.assertFalse(self.app.store.file(identifier)[0]['info']['sliced'])
    def test_secret_and_traversal_routes_absent(self):
        for path in ('/api/config','/../printer.py','/config/printer.json','/api/raw','/api/console'):
            with self.subTest(path=path):self.assertEqual(self.call(path)[0],404)
    def test_security_headers_and_real_ui(self):
        code,data,headers=self.call('/')
        self.assertEqual(code,200);self.assertIn(b'Vitrous',data);self.assertIn("frame-ancestors 'self';",headers['Content-Security-Policy'])

if __name__=='__main__':unittest.main()
