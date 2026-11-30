"""Optional access token: open without it, closed to every API and camera route with it."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import access
import agent
import server


class AccessTokenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = server.App(self.tmp.name, False)
        self.http = server.Server(('127.0.0.1', 0), self.app)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.app.close()
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        self.tmp.cleanup()

    def request(self, path, body=None, headers=None, csrf=True):
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=10)
        try:
            sent = {'Content-Type': 'application/json', **(headers or {})}
            if csrf:
                sent['X-Atelier-CSRF'] = self.app.csrf
            c.request('GET' if body is None else 'POST', path, body=None if body is None else json.dumps(body), headers=sent)
            response = c.getresponse()
            return response.status, response.read(), response.getheader('Set-Cookie')
        finally:
            c.close()

    def test_without_token_file_nothing_changes(self):
        self.assertEqual(self.request('/api/status')[0], 200)
        self.assertEqual(self.request('/api/login', {'token': 'x' * 40})[0], 409)

    def test_token_closes_api_and_camera_but_not_health_or_pages(self):
        token = access.write_token(self.tmp.name)
        for path in ('/api/status', '/api/bootstrap', '/api/files', '/camera/snapshot', '/api/thumbnail/' + 'a' * 32):
            with self.subTest(path=path):
                self.assertEqual(self.request(path)[0], 401)
        self.assertEqual(self.request('/api/settings', {'theme': 'dark'})[0], 401)
        for path in ('/api/health', '/', '/login.html', '/login.js', '/login.css', '/i18n.js', '/i18n-en.js'):
            with self.subTest(path=path):
                self.assertEqual(self.request(path)[0], 200)
        self.assertEqual(self.request('/api/status', headers={'Authorization': 'Bearer ' + token})[0], 200)
        self.assertEqual(self.request('/api/status', headers={'Authorization': 'Bearer ' + 'y' * 43})[0], 401)

    def test_login_sets_a_session_cookie_that_does_not_contain_the_token(self):
        token = access.write_token(self.tmp.name)
        with patch('time.sleep'):
            self.assertEqual(self.request('/api/login', {'token': 'z' * 43}, csrf=False)[0], 401)
        self.assertEqual(self.request('/api/login', {'token': token}, headers={'Origin': 'http://elsewhere.test'}, csrf=False)[0], 403)
        status, _, cookie = self.request('/api/login', {'token': token}, csrf=False)
        self.assertEqual(status, 200)
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Strict', cookie)
        self.assertNotIn(token, cookie)
        session = cookie.split(';', 1)[0]
        self.assertEqual(self.request('/api/status', headers={'Cookie': session})[0], 200)
        # CSRF is still required on top of the session.
        self.assertEqual(self.request('/api/settings', {'theme': 'dark'}, headers={'Cookie': session}, csrf=False)[0], 403)
        self.assertEqual(self.request('/api/settings', {'theme': 'dark'}, headers={'Cookie': session})[0], 200)
        # A new token signs every browser out.
        access.write_token(self.tmp.name)
        self.assertEqual(self.request('/api/status', headers={'Cookie': session})[0], 401)

    def test_mcp_bridge_sends_the_token_from_the_data_folder(self):
        token = access.write_token(self.tmp.name)
        with patch.dict('os.environ', {'ATELIER_DATA': self.tmp.name}), \
                patch.object(agent.runtime, 'API_URL', f'http://127.0.0.1:{self.http.server_port}'):
            bridge = agent.Bridge()
            self.assertEqual(bridge.auth(), {'Authorization': 'Bearer ' + token})
            self.assertFalse(bridge.call('atelier_status', {})['configured'])
            access.token_path(self.tmp.name).unlink()
            self.assertEqual(bridge.auth(), {})

    def test_embedded_dashboard_cookie_only_over_https(self):
        self.assertIn('SameSite=Strict', access.set_cookie('t' * 40, False, True))
        self.assertIn('SameSite=Strict', access.set_cookie('t' * 40, True, False))
        cookie = access.set_cookie('t' * 40, True, True)
        self.assertIn('SameSite=None', cookie)
        self.assertIn('Secure', cookie)

    def test_token_file_is_private_and_long(self):
        token = access.write_token(self.tmp.name)
        self.assertGreaterEqual(len(token), 40)
        self.assertEqual(access.read_token(self.tmp.name), token)
        self.assertIsNone(access.read_token(Path(self.tmp.name) / 'missing'))



class RemoteDefaultTests(unittest.TestCase):
    def test_token_is_created_only_for_remote_access(self):
        import io
        with tempfile.TemporaryDirectory() as data:
            quiet = io.StringIO()
            self.assertFalse(access.ensure_for_remote(data, {'localhost', '127.0.0.1'}, quiet))
            self.assertIsNone(access.read_token(data))
            self.assertTrue(access.ensure_for_remote(data, {'localhost', '127.0.0.1', 'printer.home.arpa'}, quiet))
            token = access.read_token(data)
            self.assertIsNotNone(token)
            self.assertNotIn(token, quiet.getvalue())
            self.assertFalse(access.ensure_for_remote(data, {'printer.home.arpa'}, quiet))
            self.assertEqual(access.read_token(data), token)


if __name__ == '__main__':
    unittest.main()
