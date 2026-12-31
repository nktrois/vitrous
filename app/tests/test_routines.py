"""Scheduled prints and lights off after a print, with a fake printer only."""
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import server
import routines
from printer import PrinterError
from test_workshop import sliced, state


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = server.App(self.tmp.name, False)
        path = Path(self.tmp.name) / 'synthetic.3mf'
        sliced(path)
        self.fid = self.app.store.register(path, 'synthetic.3mf')
        self.remote = self.app.store.file(self.fid)[0]['remote_name']
        self.fake = Mock()
        self.printer = state()
        self.fake.detail.side_effect = lambda: self.printer
        self.patch = patch.object(self.app, 'client', return_value=self.fake)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.app.close()
        self.tmp.cleanup()

    def schedule(self, start_at=None, **extra):
        start_at = start_at or time.time() + 3600
        challenge = self.app.challenge({'action': 'start', 'file_id': self.fid, 'start_at': start_at, **extra})
        return self.app.action({'challenge': challenge['challenge'], 'plate_checked': True, 'mappings': [{'tool': 0, 'slot': 1}]})


class ScheduledPrintTests(Base):
    def test_scheduling_sends_nothing_and_is_listed(self):
        result = self.schedule()
        self.assertTrue(result['scheduled'])
        self.fake.upload.assert_not_called()
        self.fake.control.assert_not_called()
        current = self.app.status()['scheduled_print']
        self.assertEqual(current['id'], result['schedule_id'])
        self.assertEqual(current['state'], 'scheduled')
        self.assertNotIn('mappings', current)

    def test_scheduling_still_needs_plate_and_materials(self):
        challenge = self.app.challenge({'action': 'start', 'file_id': self.fid, 'start_at': time.time() + 3600})
        with self.assertRaises(ValueError):
            self.app.action({'challenge': challenge['challenge'], 'mappings': [{'tool': 0, 'slot': 1}]})
        challenge = self.app.challenge({'action': 'start', 'file_id': self.fid, 'start_at': time.time() + 3600})
        with self.assertRaises(ValueError):
            self.app.action({'challenge': challenge['challenge'], 'plate_checked': True, 'mappings': [{'tool': 0, 'slot': 4}]})
        self.assertIsNone(self.app.routines.current())

    def test_times_are_bounded(self):
        for body in ({'start_at': time.time() + 10}, {'start_at': time.time() + 8 * 86400}, {'start_at': 'demain'},
                     {'start_at': time.time() + 3600, 'finish_at': time.time() + 60}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.app.challenge({'action': 'start', 'file_id': self.fid, **body})
        with self.assertRaises(ValueError):
            self.app.challenge({'action': 'pause', 'start_at': time.time() + 3600})

    def test_one_schedule_at_a_time_and_it_blocks_manual_launches(self):
        self.schedule()
        for action in ('start', 'transfer'):
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.app.challenge({'action': action, 'file_id': self.fid})

    def test_cancel_needs_the_owner_and_frees_the_printer(self):
        sid = self.schedule()['schedule_id']
        with self.assertRaises(ValueError):
            self.app.routines.cancel({'id': sid})
        self.assertTrue(self.app.routines.cancel({'id': sid, 'requested_by_user': True})['cancelled'])
        self.assertIsNone(self.app.routines.current())
        with self.assertRaises(ValueError):
            self.app.routines.cancel({'id': sid, 'requested_by_user': True})
        self.app.challenge({'action': 'start', 'file_id': self.fid})

    def test_nothing_happens_before_the_time(self):
        start = time.time() + 3600
        self.schedule(start)
        self.assertIsNone(self.app.routines.run_due(now=start - 30))
        self.fake.upload.assert_not_called()

    def test_due_schedule_launches_once_after_fresh_checks(self):
        start = time.time() + 3600
        sid = self.schedule(start)['schedule_id']

        def upload(*args, **kwargs):
            self.printer = state('printing', self.remote)
        self.fake.upload.side_effect = upload
        with patch('time.sleep'):
            result = self.app.routines.run_due(now=start + 5)
        self.assertTrue(result['started'])
        self.assertEqual(self.fake.upload.call_count, 1)
        self.assertTrue(self.fake.upload.call_args.kwargs['start'])
        self.assertEqual(self.fake.upload.call_args.kwargs['mappings'][0]['slotId'], 1)
        with self.app.store.db() as c:
            self.assertEqual(c.execute('SELECT state FROM schedules WHERE id=?', (sid,)).fetchone()[0], 'launched')
        self.assertIsNone(self.app.routines.run_due(now=start + 10))
        self.assertEqual(self.fake.upload.call_count, 1)

    def test_busy_printer_or_changed_material_sends_nothing(self):
        for printer in (state('printing', 'other.3mf'),
                        {**state(), 'slots': [{'slot': 1, 'loaded': True, 'material': 'PETG', 'color': '#223344'}]}):
            with self.subTest(printer=printer['state']):
                self.printer = state()
                start = time.time() + 3600
                sid = self.schedule(start)['schedule_id']
                self.printer = printer
                result = self.app.routines.run_due(now=start + 5)
                self.assertFalse(result['started'])
                self.fake.upload.assert_not_called()
                with self.app.store.db() as c:
                    self.assertEqual(c.execute('SELECT state FROM schedules WHERE id=?', (sid,)).fetchone()[0], 'failed')
                self.assertIsNone(self.app.store.pending_launch())

    def test_late_schedule_is_dropped_not_caught_up(self):
        start = time.time() + 3600
        sid = self.schedule(start)['schedule_id']
        self.assertIsNone(self.app.routines.run_due(now=start + routines.GRACE_SECONDS + 1))
        self.fake.upload.assert_not_called()
        with self.app.store.db() as c:
            self.assertEqual(c.execute('SELECT state FROM schedules WHERE id=?', (sid,)).fetchone()[0], 'missed')

    def test_lost_transfer_is_reported_and_never_retried(self):
        start = time.time() + 3600
        sid = self.schedule(start)['schedule_id']
        self.fake.upload.side_effect = PrinterError('Synthetic response lost.')
        result = self.app.routines.run_due(now=start + 5)
        self.assertFalse(result['started'])
        self.assertEqual(self.fake.upload.call_count, 1)
        self.assertIsNotNone(self.app.store.pending_launch())
        with self.app.store.db() as c:
            self.assertEqual(c.execute('SELECT state FROM schedules WHERE id=?', (sid,)).fetchone()[0], 'unconfirmed')
        self.app.routines.run_due(now=start + 10)
        self.assertEqual(self.fake.upload.call_count, 1)

    def test_schedule_survives_a_restart_but_an_interrupted_launch_is_not_resumed(self):
        start = time.time() + 3600
        sid = self.schedule(start)['schedule_id']
        self.patch.stop()
        self.app.close()
        self.app = server.App(self.tmp.name, False)
        self.patch = patch.object(self.app, 'client', return_value=self.fake)
        self.patch.start()
        self.assertEqual(self.app.routines.current()['id'], sid)
        with self.app.store.db() as c:
            c.execute("UPDATE schedules SET state='running' WHERE id=?", (sid,))
        self.patch.stop()
        self.app.close()
        self.app = server.App(self.tmp.name, False)
        self.patch = patch.object(self.app, 'client', return_value=self.fake)
        self.patch.start()
        with self.app.store.db() as c:
            self.assertEqual(c.execute('SELECT state FROM schedules WHERE id=?', (sid,)).fetchone()[0], 'unconfirmed')
        self.assertIsNone(self.app.routines.run_due(now=start + 5))
        self.fake.upload.assert_not_called()


class LightTests(Base):
    def observe(self, printer, now):
        self.printer = printer
        self.app.poll()
        return self.app.routines.lights(now=now)

    def test_light_goes_off_after_the_delay_once_a_print_ends(self):
        self.app.store.update_settings({'light_off_delay': 2})
        now = time.time()
        self.observe(state('printing', self.remote, light='open'), now)
        self.assertIsNone(self.observe(state('completed', self.remote, light='open'), now + 5))
        self.fake.control.assert_not_called()
        self.assertTrue(self.observe(state('ready', '', light='open'), now + 5 + 121))
        self.fake.control.assert_called_once_with('lightControl_cmd', {'status': 'close'})
        self.assertIsNone(self.observe(state('ready', '', light='close'), now + 300))
        self.assertEqual(self.fake.control.call_count, 1)

    def test_nothing_when_disabled_or_light_already_off_or_never_printed(self):
        now = time.time()
        self.assertIsNone(self.observe(state('ready', '', light='open'), now))
        self.app.store.update_settings({'light_off_after_print': False})
        self.observe(state('printing', self.remote), now)
        self.assertIsNone(self.observe(state('ready', '', light='open'), now + 3600))
        self.app.store.update_settings({'light_off_after_print': True, 'light_off_delay': 0})
        self.observe(state('printing', self.remote), now)
        self.assertIsNone(self.observe(state('ready', '', light='close'), now + 3600))
        self.fake.control.assert_not_called()

    def test_a_new_print_cancels_the_pending_switch_off(self):
        self.app.store.update_settings({'light_off_delay': 5})
        now = time.time()
        self.observe(state('printing', self.remote), now)
        self.observe(state('ready', '', light='open'), now + 10)
        self.observe(state('printing', self.remote, light='open'), now + 60)
        self.assertIsNone(self.observe(state('printing', self.remote, light='open'), now + 400))
        self.fake.control.assert_not_called()

    def test_settings_are_validated(self):
        for body in ({'light_off_delay': 31}, {'light_off_delay': -1}, {'light_off_after_print': 'oui'}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.app.store.update_settings(body)


if __name__ == '__main__':
    unittest.main()
