"""Flashforge family: identification, state, commands and the monitoring-only rule."""
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import MagicMock, Mock, patch

import machines
import printer
import server
from test_workshop import sliced


def detail_5m(status='ready', file='', pid='0023', **extra):
    return {'pid': pid, 'status': status, 'printFileName': file, 'printDuration': 0,
            'rightTemp': 24.5, 'rightTargetTemp': 0, 'leftTemp': 0, 'leftTargetTemp': 0,
            'platTemp': 22, 'platTargetTemp': 0, 'chamberTemp': 0, 'chamberTargetTemp': 0,
            'rightFilamentType': 'PLA', 'lightStatus': 'open', **extra}


def state_of(detail):
    return {**printer.normalise(detail), 'observed_at': time.time()}


class IdentificationTests(unittest.TestCase):
    def test_pid_from_detail_or_discovery(self):
        self.assertEqual(machines.identify({'pid': '0023'}), 'adventurer-5m')
        self.assertEqual(machines.identify({'pid': '0024'}), 'adventurer-5m-pro')
        self.assertEqual(machines.identify({'pid': 38}), 'ad5x')
        self.assertEqual(machines.identify({'pid': '0029'}), 'creator-5-pro')
        self.assertIsNone(machines.identify({'pid': 'zz'}))

    def test_model_name_fallback_prefers_the_longest_match(self):
        self.assertEqual(machines.identify({'model': 'Creator 5 Pro'}), 'creator-5-pro')
        self.assertEqual(machines.identify({'model': 'Flashforge Adventurer 5M Pro'}), 'adventurer-5m-pro')
        self.assertEqual(machines.identify({'model': 'Adventurer 5M'}), 'adventurer-5m')
        self.assertIsNone(machines.identify({'model': 'Guider 3 Ultra'}))

    def test_only_the_creator_is_verified(self):
        self.assertEqual([k for k, p in machines.PROFILES.items() if p['verified']], ['creator-5-pro'])


class StateTests(unittest.TestCase):
    def test_single_nozzle_temperatures_and_short_status_names(self):
        state = state_of(detail_5m('pause', 'cube.gcode'))
        self.assertEqual(state['machine'], 'adventurer-5m')
        self.assertEqual(state['state'], 'paused')
        self.assertEqual(state['nozzles'][0], 24.5)
        self.assertIsNone(state['nozzles'][1])
        self.assertIsNone(state['chamber'])
        self.assertEqual(state['filament'], 'PLA')
        self.assertEqual(state['model'], 'Adventurer 5M')
        self.assertEqual(state_of(detail_5m('calibrate_doing'))['state'], 'calibrating')

    def test_ad5x_slots_counted_from_zero_are_shifted(self):
        rows = [{'slotId': i, 'hasFilament': True, 'materialName': 'PLA', 'materialColor': '#112233'} for i in range(4)]
        state = state_of(detail_5m(pid='0026', matlStationInfo={'slotInfos': rows}))
        self.assertEqual([s['slot'] for s in state['slots']], [1, 2, 3, 4])
        self.assertEqual(state['filament'], '')

    def test_creator_slots_counted_from_one_are_unchanged(self):
        rows = [{'slotId': i, 'hasFilament': True, 'materialName': 'PLA', 'materialColor': '#112233'} for i in (1, 2)]
        state = state_of({'model': 'Creator 5 Pro', 'status': 'ready', 'matlStationInfo': {'slotInfos': rows},
                          'chamberTemp': 31, 'nozzleTemps': [20, 21, 22, 23]})
        self.assertEqual([s['slot'] for s in state['slots']], [1, 2])
        self.assertEqual(state['chamber'], 31)
        self.assertEqual(state['nozzles'], [20, 21, 22, 23])

    def test_unknown_device_is_refused(self):
        client = printer.Printer({'host': '10.42.7.21', 'serial': 'SYNTHETIC', 'code': 'synthetic-only'})
        with patch.object(client, 'post', return_value={'detail': {'pid': '0099', 'model': 'Other'}}), \
                self.assertRaises(printer.PrinterError):
            client.detail()
        with patch.object(client, 'post', return_value={'detail': detail_5m()}):
            self.assertEqual(client.detail()['machine'], 'adventurer-5m')


class DiscoveryTests(unittest.TestCase):
    def packet(self, pid):
        data = bytearray(276)
        data[0x88:0x8a] = pid.to_bytes(2, 'big')
        data[0x90] = 0
        data[0x92:0x92 + 9] = b'SYNTHETIC'
        return bytes(data)

    def discover(self, pid):
        sock = MagicMock()
        sock.__enter__.return_value = sock
        sock.recvfrom.return_value = (self.packet(pid), ('10.42.7.21', 48899))
        with patch('socket.socket', return_value=sock):
            return printer.discover('10.42.7.21')

    def test_family_pids_are_discovered(self):
        self.assertEqual(self.discover(0x26)['machine'], 'ad5x')
        self.assertEqual(self.discover(0x29)['machine'], 'creator-5-pro')
        with self.assertRaises(printer.PrinterError):
            self.discover(0x07)


class CommandTests(unittest.TestCase):
    def test_temperature_command_per_machine(self):
        self.assertEqual(machines.temperature_command('adventurer-5m', {'t1': 210, 'bed': 0}),
                         {'platform': -100, 'rightNozzle': 210, 'leftNozzle': -200, 'chamber': -200})
        creator = machines.temperature_command('creator-5-pro', {'t2': 220, 'chamber': 40})
        self.assertEqual(creator['nozzles'], [-200, 220, -200, -200])
        self.assertEqual(creator['chamber'], 40)
        self.assertEqual(machines.temperature_keys('ad5x'), ['t1', 'bed'])

    def test_single_material_upload_sends_no_mapping_headers(self):
        sent = {}
        connection = Mock()
        connection.putheader.side_effect = lambda key, value: sent.__setitem__(key, value)
        connection.getresponse.return_value = Mock(status=200, read=Mock(return_value=b'{"code":0}'))
        with tempfile.TemporaryDirectory() as folder, patch('http.client.HTTPConnection', return_value=connection):
            path = Path(folder) / 'part.gcode'
            path.write_bytes(b'G1 X1\n')
            client = printer.Printer({'host': '10.42.7.21', 'serial': 'SYNTHETIC', 'code': 'synthetic-only'})
            client.upload(path, 'part.gcode', start=True, mappings=[], machine='adventurer-5m')
            self.assertEqual(sent['printNow'], 'true')
            self.assertNotIn('materialMappings', sent)
            with self.assertRaises(ValueError):
                client.upload(path, 'part.gcode', start=True, mappings=[{'toolId': 0}], machine='adventurer-5m')
            mapping = [{'toolId': 0, 'slotId': 2, 'materialName': 'PLA', 'toolMaterialColor': '#112233', 'slotMaterialColor': '#112233'}]
            sent.clear()
            client.upload(path, 'part.gcode', start=True, mappings=mapping, machine='ad5x')
            self.assertEqual(sent['useMatlStation'], 'true')
            self.assertEqual(sent['gcodeToolCnt'], '1')
            self.assertIn('materialMappings', sent)


class ServerRuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = server.App(self.tmp.name, False)
        self.app.config = {'host': '10.42.7.21', 'serial': 'SYNTHETIC', 'code': 'synthetic-only', 'machine': 'adventurer-5m'}
        self.fake = Mock()
        self.fake.detail.side_effect = lambda: state_of(detail_5m())

    def tearDown(self):
        self.app.close()
        self.tmp.cleanup()

    def file(self, material='PLA'):
        path = Path(self.tmp.name) / 'upload.3mf'
        sliced(path, material)
        return self.app.store.register(path, 'part.3mf')

    def test_unverified_model_is_monitoring_only(self):
        fid = self.file()
        with patch.object(self.app, 'client', return_value=self.fake):
            with self.assertRaisesRegex(ValueError, 'surveillance'):
                self.app.challenge({'action': 'start', 'file_id': fid})
            with self.assertRaisesRegex(ValueError, 'surveillance'):
                self.app.challenge({'action': 'pause'})
            self.app.challenge({'action': 'light-off'})
        status = self.app.status()
        self.assertEqual(status['machine']['name'], 'Adventurer 5M')
        self.assertFalse(status['machine']['controls_enabled'])
        self.fake.upload.assert_not_called()

    def test_opt_in_control_uses_machine_limits_and_single_material(self):
        fid = self.file()
        with patch.object(server.runtime, 'UNVERIFIED_CONTROL', True), patch.object(self.app, 'client', return_value=self.fake), patch('time.sleep'):
            for targets in ({'t2': 200}, {'t1': 300}, {'chamber': 40}):
                with self.subTest(targets=targets), self.assertRaises(ValueError):
                    self.app.challenge({'action': 'set-temperatures', 'targets': targets})
            challenge = self.app.challenge({'action': 'start', 'file_id': fid})
            with self.assertRaisesRegex(ValueError, 'multi-matières'):
                self.app.action({'challenge': challenge['challenge'], 'plate_checked': True, 'mappings': [{'tool': 0, 'slot': 1}]})
            challenge = self.app.challenge({'action': 'start', 'file_id': fid})
            self.app.action({'challenge': challenge['challenge'], 'plate_checked': True})
        args, kwargs = self.fake.upload.call_args
        self.assertEqual(kwargs['mappings'], [])
        self.assertEqual(kwargs['machine'], 'adventurer-5m')

    def test_wrong_single_filament_is_refused(self):
        fid = self.file('PETG')
        with patch.object(server.runtime, 'UNVERIFIED_CONTROL', True), patch.object(self.app, 'client', return_value=self.fake):
            challenge = self.app.challenge({'action': 'start', 'file_id': fid})
            with self.assertRaisesRegex(ValueError, 'PETG'):
                self.app.action({'challenge': challenge['challenge'], 'plate_checked': True})
        self.fake.upload.assert_not_called()


if __name__ == '__main__':
    unittest.main()
