"""Status stays readable during a long launch; camera streams cannot use up the server."""
import http.client
import json
import tempfile
import threading
import time
import unittest

import server


class BusyServerTests(unittest.TestCase):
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

    def request(self, path, body=None):
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=10)
        try:
            headers = {'Content-Type': 'application/json', 'X-Atelier-CSRF': self.app.csrf}
            c.request('GET' if body is None else 'POST', path, body=None if body is None else json.dumps(body), headers=headers)
            response = c.getresponse()
            return response.status, json.loads(response.read())
        finally:
            c.close()

    def test_refresh_returns_last_state_while_a_launch_holds_the_lock(self):
        held, release = threading.Event(), threading.Event()
        def launch():
            with self.app.lock:
                held.set()
                release.wait(10)
        worker = threading.Thread(target=launch)
        worker.start()
        held.wait(5)
        try:
            started = time.monotonic()
            status, data = self.request('/api/refresh', {})
            self.assertLess(time.monotonic() - started, 5)
            self.assertEqual(status, 200)
            self.assertEqual(data['refresh'], 'busy')
            self.assertIn('age_seconds', data)
        finally:
            release.set()
            worker.join()

    def test_camera_streams_are_capped_below_the_server_limit(self):
        self.app.camera_config = {'host': '10.42.7.21'}
        for _ in range(4):
            self.assertTrue(self.app.camera_streams.acquire(blocking=False))
        try:
            status, data = self.request('/camera/stream')
            self.assertEqual(status, 503)
            self.assertIn('caméra', data['error'])
        finally:
            for _ in range(4):
                self.app.camera_streams.release()


if __name__ == '__main__':
    unittest.main()
