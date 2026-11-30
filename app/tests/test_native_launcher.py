import http.client
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest

ROOT=Path(__file__).resolve().parents[2]


class NativeLauncherTests(unittest.TestCase):
    def start(self,data,port):
        return subprocess.Popen([sys.executable,'-B',str(ROOT/'tools/start.py'),'--data',str(data),'--port',str(port),'--no-browser'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)

    def request(self,port,path,body=None,csrf=None):
        c=http.client.HTTPConnection('127.0.0.1',port,timeout=1)
        try:
            headers={'Content-Type':'application/json'}
            if csrf:headers['X-Atelier-CSRF']=csrf
            c.request('GET' if body is None else 'POST',path,body=None if body is None else json.dumps(body),headers=headers)
            response=c.getresponse();return response.status,json.loads(response.read())
        finally:c.close()

    def ready(self,p,port):
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            if p.poll() is not None:self.fail('Launcher exited before health check.')
            try:return self.request(port,'/api/bootstrap')[1]
            except OSError:time.sleep(.05)
        self.fail('Launcher health check timed out.')

    def stop(self,p):
        if p.poll() is None:p.terminate()
        p.communicate(timeout=10)

    def test_empty_install_and_settings_survive_process_restart(self):
        with tempfile.TemporaryDirectory() as data:
            with socket.socket() as probe:probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
            p=self.start(data,port)
            try:
                boot=self.ready(p,port);self.assertFalse(boot['status']['configured']);self.assertIsNone(boot['status']['state'])
                self.assertEqual(self.request(port,'/api/settings',{'theme':'dark'},boot['csrf'])[0],200)
            finally:self.stop(p)
            p=self.start(data,port)
            try:self.assertEqual(self.ready(p,port)['settings']['theme'],'dark')
            finally:self.stop(p)

    def test_occupied_port_is_reported_without_starting_another_listener(self):
        with tempfile.TemporaryDirectory() as data, socket.socket() as occupied:
            occupied.bind(('127.0.0.1',0));occupied.listen(1)
            p=self.start(data,occupied.getsockname()[1]);out,error=p.communicate(timeout=10)
            self.assertEqual(p.returncode,1)
            self.assertIn('Check that the port is free',error)
