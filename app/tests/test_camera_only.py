import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from printer import Camera, PrinterError
from server import App


class CameraOnlyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = App(self.tmp.name, False)

    def tearDown(self):
        self.app.stopping.set()
        self.tmp.cleanup()

    def connect(self):
        response = Mock()
        with patch('server.Camera.camera', return_value=(response, 'multipart/x-mixed-replace; boundary=frame')):
            result = self.app.configure_camera({'host': '10.42.7.21', 'code': 'IGNORED-SYNTHETIC', 'serial': 'IGNORED'})
        response.close.assert_called_once()
        return result

    def test_camera_only_does_not_claim_telemetry_or_allow_commands(self):
        result = self.connect()
        status = self.app.status()
        self.assertEqual(result['mode'], 'camera')
        self.assertFalse(result['controls_available'])
        self.assertEqual(status['connection_mode'], 'camera')
        self.assertTrue(status['camera_configured'])
        self.assertFalse(status['configured'])
        self.assertFalse(status['connected'])
        self.assertIsNone(status['state'])
        with self.assertRaises(ValueError):
            self.app.challenge({'action': 'light-on'})
        self.assertFalse(self.app.challenges)

    def test_camera_configuration_has_no_credentials_and_survives_restart(self):
        self.connect()
        path = Path(self.tmp.name)/'config/camera.json'
        self.assertEqual(json.loads(path.read_text()), {'host': '10.42.7.21'})
        if os.name != 'nt':
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        restarted = App(self.tmp.name, False)
        self.assertEqual(restarted.status()['connection_mode'], 'camera')
        self.assertIsInstance(restarted.camera_client(), Camera)
        self.assertFalse(hasattr(restarted.camera_client(), 'control'))
        status = json.dumps(restarted.status())
        for value in ('10.42.7.21', 'IGNORED', 'serial', 'checkCode'):
            self.assertNotIn(value, status)

    def test_failed_camera_validation_preserves_configuration(self):
        self.connect()
        path = Path(self.tmp.name)/'config/camera.json'
        before = path.read_bytes()
        with patch('server.Camera.camera', side_effect=PrinterError('Synthetic offline')):
            with self.assertRaises(PrinterError):
                self.app.configure_camera({'host': '10.42.7.22'})
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.app.camera_config['host'], '10.42.7.21')

    def test_camera_cannot_replace_existing_control_configuration(self):
        self.app.config = {'host': '10.42.7.23', 'serial': 'SYNTHETIC', 'code': 'synthetic-only'}
        with patch('server.Camera.camera') as camera:
            with self.assertRaises(ValueError):
                self.app.configure_camera({'host': '10.42.7.21'})
        camera.assert_not_called()
        self.assertFalse((Path(self.tmp.name)/'config/camera.json').exists())
        self.assertEqual(self.app.camera_client().host, '10.42.7.23')

    def test_camera_rejects_public_and_non_ip_destinations(self):
        for host in ('8.8.8.8', '127.0.0.1', '169.254.169.254', 'localhost', '10.42.7.21:8080'):
            with self.subTest(host=host), self.assertRaises(ValueError):
                self.app.configure_camera({'host': host})

    def test_wrong_media_type_is_not_accepted_as_camera(self):
        camera = Camera({'host': '10.42.7.21'})
        response = Mock(headers={'Content-Type': 'text/html'})
        with patch.object(camera.opener, 'open', return_value=response):
            with self.assertRaises(PrinterError):
                camera.camera()
        response.close.assert_called_once()


if __name__ == '__main__':
    unittest.main()
