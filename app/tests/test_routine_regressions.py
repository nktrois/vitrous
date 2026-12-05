"""Regression scenarios for owner-scheduled prints; no real printer or network."""
import math
import time
from unittest.mock import patch

from test_workshop import state
import routines
import server
from printer import PrinterError
from test_routines import Base


class ScheduleRegressionTests(Base):
    def test_non_finite_finish_times_are_rejected(self):
        now = time.time()
        for finish in (math.nan, math.inf, -math.inf):
            with self.subTest(finish=finish), self.assertRaises(ValueError):
                routines.Routines.check_time(now + 3600, finish, now)

    def test_finish_target_uses_the_stored_slicer_estimate(self):
        now = time.time()
        self.schedule(now + 3600, finish_at=now + 7200, preparation_minutes=0)
        scheduled = self.app.routines.current()
        self.assertAlmostEqual(scheduled['start_at'], scheduled['finish_at'] - 3723)
        self.fake.upload.assert_not_called()

    def test_finish_target_without_an_estimate_is_rejected(self):
        row, path = self.app.store.file(self.fid)
        row = {**row, 'info': {**row['info'], 'estimated_seconds': None}}
        with patch.object(self.app.store, 'file', return_value=(row, path)):
            with self.assertRaises(ValueError):
                self.schedule(time.time() + 3600, finish_at=time.time() + 7200)
        self.fake.upload.assert_not_called()

    def test_same_polymer_different_spool_colour_blocks_scheduled_start(self):
        start = time.time() + 3600
        self.schedule(start)
        self.printer = state()
        self.printer['slots'][0]['color'] = '#FFFFFF'
        result = self.app.routines.run_due(now=start + 1)
        self.assertFalse(result['started'])
        self.fake.upload.assert_not_called()
        self.assertIsNone(self.app.store.pending_launch())

    def test_an_uncertain_launch_blocks_the_schedule_without_retry(self):
        start = time.time() + 3600
        self.schedule(start)
        with patch.object(self.app.store, 'pending_launch', return_value={'id': 'synthetic'}):
            result = self.app.routines.run_due(now=start + 1)
        self.assertFalse(result['started'])
        self.assertIsNone(self.app.routines.run_due(now=start + 2))
        self.fake.upload.assert_not_called()

    def test_an_older_schedule_without_verified_materials_is_not_sent(self):
        start = time.time() + 3600
        self.schedule(start)
        with self.app.store.db() as c:
            c.execute('UPDATE schedules SET verified_context=NULL')
        result = self.app.routines.run_due(now=start + 1)
        self.assertFalse(result['started'])
        self.fake.upload.assert_not_called()

    def test_existing_schedule_schema_is_migrated_without_authorizing_a_launch(self):
        start = time.time() + 3600
        sid = self.schedule(start)['schedule_id']
        with self.app.store.db() as c:
            c.execute('ALTER TABLE schedules DROP COLUMN verified_context')
        self.patch.stop()
        self.app.close()
        self.app = server.App(self.tmp.name, False)
        self.patch = patch.object(self.app, 'client', return_value=self.fake)
        self.patch.start()
        self.assertEqual(self.app.routines.current()['id'], sid)
        with self.app.store.db() as c:
            row = c.execute('SELECT verified_context FROM schedules WHERE id=?', (sid,)).fetchone()
        self.assertIsNone(row['verified_context'])
        self.assertFalse(self.app.routines.run_due(now=start + 1)['started'])
        self.fake.upload.assert_not_called()


class LightRegressionTests(Base):
    def observe(self, printer, now):
        self.printer = printer
        self.app.poll()
        return self.app.routines.lights(now=now)

    def test_zero_delay_switches_off_after_a_terminal_error_with_a_file(self):
        self.app.store.update_settings({'light_off_delay': 0})
        now = time.time()
        self.observe(state('printing', self.remote, light='open'), now)
        self.assertTrue(self.observe(state('error', self.remote, light='open'), now + 1))
        self.fake.control.assert_called_once_with('lightControl_cmd', {'status': 'close'})

    def test_zero_delay_switches_off_after_a_cancel(self):
        self.app.store.update_settings({'light_off_delay': 0})
        now = time.time()
        self.observe(state('printing', self.remote, light='open'), now)
        self.assertTrue(self.observe(state('cancelled', self.remote, light='open'), now + 1))
        self.fake.control.assert_called_once_with('lightControl_cmd', {'status': 'close'})

    def test_a_new_print_since_the_cached_observation_cancels_the_switch_off(self):
        now = time.time()
        self.observe(state('printing', self.remote, light='open'), now)
        self.observe(state('ready', '', light='open'), now + 1)
        # The cache still says ready; the printer has since started a different job.
        self.printer = state('printing', 'new.3mf', light='open')
        self.assertIsNone(self.app.routines.lights(now=now + 62))
        self.fake.control.assert_not_called()
        self.assertIsNone(self.app.routines.light_due)

    def test_a_failed_fresh_read_sends_no_light_command(self):
        now = time.time()
        self.observe(state('printing', self.remote, light='open'), now)
        self.observe(state('ready', '', light='open'), now + 1)
        self.fake.detail.side_effect = PrinterError('Synthetic disconnect')
        with self.assertRaises(PrinterError):
            self.app.routines.lights(now=now + 62)
        self.fake.control.assert_not_called()

    def test_pending_launch_prevents_light_switch_off(self):
        now = time.time()
        self.observe(state('printing', self.remote, light='open'), now)
        self.observe(state('ready', '', light='open'), now + 1)
        with patch.object(self.app.store, 'pending_launch', return_value={'id': 'synthetic'}):
            self.assertIsNone(self.app.routines.lights(now=now + 62))
        self.fake.control.assert_not_called()

    def test_an_unknown_state_is_not_treated_as_a_print_end(self):
        self.app.store.update_settings({'light_off_delay': 0})
        now = time.time()
        self.observe(state('printing', self.remote, light='open'), now)
        unknown = {**state(light='open'), 'state': 'unknown'}
        self.assertIsNone(self.observe(unknown, now + 1))
        self.fake.control.assert_not_called()

    def test_disabling_discards_an_already_pending_switch_off(self):
        now = time.time()
        self.observe(state('printing', self.remote, light='open'), now)
        self.observe(state('ready', '', light='open'), now + 1)
        self.app.store.update_settings({'light_off_after_print': False})
        self.observe(state('ready', '', light='open'), now + 30)
        self.app.store.update_settings({'light_off_after_print': True})
        self.assertIsNone(self.observe(state('ready', '', light='open'), now + 62))
        self.fake.control.assert_not_called()
