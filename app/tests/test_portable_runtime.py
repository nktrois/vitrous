import http.client
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import agent
import runtime
import server


class PortableSettingsTests(unittest.TestCase):
    def test_command_allowlists_remain_active_with_python_optimization(self):
        code = """
from printer import Printer
from agent import Bridge
from automation import local_request
p = Printer.__new__(Printer)
b = Bridge.__new__(Bridge)
checks = [lambda: p.post('/raw'), lambda: p.control('raw', {}),
          lambda: p.upload(None, '../escape'), lambda: b.request('/api/config'),
          lambda: local_request(9999, '/')]
for check in checks:
    try:
        check()
    except ValueError:
        continue
    raise RuntimeError('Allowlist bypassed')
"""
        subprocess.run([sys.executable, '-O', '-B', '-c', code], cwd=Path(__file__).resolve().parents[1], check=True, capture_output=True)

    def test_custom_port_private_origin_and_service_ports(self):
        config = runtime.settings_from({'ATELIER_PORT':'8881', 'ATELIER_PUBLIC_URL':'https://printer.example',
            'ATELIER_EMBED_ORIGIN':'https://dashboard.example', 'ATELIER_NTFY_URL':'http://127.0.0.1:8123'})
        self.assertEqual(config['API_URL'], 'http://127.0.0.1:8881')
        self.assertEqual(config['LOCAL_SERVICES'][2586], 'http://127.0.0.1:8123')
        self.assertEqual(config['FRAME_ANCESTORS'], "'self' https://dashboard.example")
        self.assertIn('printer.example', config['ALLOWED_HOSTS'])

    def test_local_services_cannot_be_repointed_to_cloud_or_credentials(self):
        for key in ('ATELIER_API_URL', 'ATELIER_NTFY_URL', 'ATELIER_OLLAMA_URL'):
            for value in ('https://example.org', 'http://127.0.0.1.evil.example', 'http://user:pass@127.0.0.1', 'http://127.0.0.1/path', 'http://127.0.0.1/#fragment'):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    runtime.settings_from({key:value})

    def test_csp_and_host_inputs_reject_injection(self):
        for value in ("https://example.org; frame-ancestors *", '*', 'https://example.org/allow', 'https://example.org?query=1'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                runtime.settings_from({'ATELIER_EMBED_ORIGIN':value})
        for host in ('example.org', 'localhost.evil.org', 'localhost@evil.org', 'localhost/path', 'localhost:invalid', 'localhost\r\nX: y'):
            self.assertFalse(runtime.valid_host(host), host)
        self.assertTrue(runtime.valid_host('localhost:8771'))

    def test_bridge_pin_refuses_modified_code(self):
        path = Path(__file__).resolve().parents[1] / 'agents/server.py'
        spec = importlib.util.spec_from_file_location('portable_adapter', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertTrue(hasattr(module.load_core(), 'Bridge'))
        with patch.object(module.hashlib, 'sha256') as sha:
            sha.return_value.hexdigest.return_value = '0'*64
            with self.assertRaises(ValueError):
                module.load_core()


class PortableMCPHTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = server.App(self.tmp.name, False)
        self.http = server.Server(('127.0.0.1', 0), self.app)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.pin = patch.object(runtime, 'API_URL', f'http://127.0.0.1:{self.http.server_port}')
        self.pin.start()

    def tearDown(self):
        self.pin.stop()
        self.app.close()
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        self.tmp.cleanup()

    def test_loopback_api_used_by_bridge_and_no_configuration_in_status(self):
        status = agent.Bridge().call('atelier_status', {})
        self.assertFalse(status['configured'])
        self.assertIsNone(status['state'])
        self.assertNotIn('serial', json.dumps(status))

    def test_widget_origin_and_csp_are_configuration_driven(self):
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port)
        try:
            c.request('GET', '/api/ui-config')
            response = c.getresponse()
            self.assertEqual(json.loads(response.read()), {'embed_origin':None})
            self.assertIn("frame-ancestors 'self';", response.getheader('Content-Security-Policy'))
        finally:
            c.close()

    def test_mcp_help_resources_readonly_and_status_roundtrip(self):
        path = Path(__file__).resolve().parents[1] / 'agents/server.py'
        spec = importlib.util.spec_from_file_location('http_portable_adapter', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        client = module.Adapter(module.load_core(), read_only=True)
        init = client.dispatch({'jsonrpc':'2.0','id':1,'method':'initialize', 'params':{'protocolVersion':'2025-11-25'}})
        self.assertEqual(init['result']['serverInfo']['name'], 'vitrous')
        self.assertNotIn('atelier_print', {t['name'] for t in client.tools})
        self.assertIn('atelier_files', {t['name'] for t in client.tools})
        self.assertIn('guide', client.call('atelier_help', {}))
        self.assertIn('stdio', client.resource('atelier://capabilities'))
        self.assertFalse(client.call('atelier_context', {})['status']['configured'])
        self.assertEqual(client.resource('atelier://connections').count('mcp-local.json'), 1)
        with self.assertRaises(ValueError):
            client.call('atelier_control', {'action':'light-on', 'requested_by_user':True})
