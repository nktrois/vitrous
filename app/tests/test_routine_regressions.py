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

    def ended(self, now):
        self.app.store.update_settings({'light_off_delay': 0})
        self.observe(state('printing', self.remote, light='open'), now)
        self.observe(state('ready', '', light='open'), now + 1)

    def events(self, action='light-off'):
        with self.app.store.db() as c:
            return [r[0] for r in c.execute('SELECT result FROM events WHERE action=? ORDER BY id', (action,))]

    def light_alerts(self):
        with self.app.store.db() as c:
            return c.execute("SELECT count(*) FROM alerts WHERE kind='light'").fetchone()[0]

    def test_switch_off_is_read_back(self):
        now = time.time()
        self.ended(now)
        self.observe(state('ready', '', light='close'), now + 6)
        self.observe(state('ready', '', light='close'), now + 60)
        self.assertEqual(self.fake.control.call_count, 1)
        self.assertEqual(self.events(), ['automatic', 'confirmed'])

    def test_ignored_switch_off_is_repeated_then_reported(self):
        now = time.time()
        self.ended(now)
        for seconds in range(6, 120, 5):
            self.observe(state('ready', '', light='open'), now + seconds)
        self.assertEqual(self.fake.control.call_count, 3)
        self.assertEqual(self.light_alerts(), 1)
        self.fake.upload.assert_not_called()

    def test_lost_switch_off_response_is_repeated(self):
        now = time.time()
        self.fake.control.side_effect = PrinterError('Synthetic lost light response')
        self.ended(now)
        self.fake.control.side_effect = None
        self.observe(state('ready', '', light='open'), now + 12)
        self.observe(state('ready', '', light='close'), now + 17)
        self.assertEqual(self.events(), ['unconfirmed', 'automatic', 'confirmed'])
        self.assertEqual(self.light_alerts(), 0)

    def test_new_print_stops_the_repeated_switch_off(self):
        now = time.time()
        self.ended(now)
        self.observe(state('printing', 'new.3mf', light='open'), now + 12)
        self.observe(state('printing', 'new.3mf', light='open'), now + 60)
        self.assertEqual(self.fake.control.call_count, 1)

    def test_owner_turning_the_light_on_stops_the_switch_off(self):
        now = time.time()
        self.ended(now)
        challenge = self.app.challenge({'action': 'light-on'})
        self.app.action({'challenge': challenge['challenge']})
        for seconds in (12, 30, 60):
            self.observe(state('ready', '', light='open'), now + seconds)
        self.assertEqual([c.args[1]['status'] for c in self.fake.control.call_args_list], ['close', 'open'])

    def test_light_turned_on_again_elsewhere_is_noted_and_left_alone(self):
        now = time.time()
        self.ended(now)
        self.observe(state('ready', '', light='close'), now + 6)
        self.observe(state('ready', '', light='open'), now + 60)
        self.observe(state('ready', '', light='open'), now + 300)
        self.assertEqual(self.fake.control.call_count, 1)
        self.assertEqual(self.events('light-on'), ['external'])

    def test_unknown_light_at_the_end_is_read_again(self):
        self.app.store.update_settings({'light_off_delay': 0})
        now = time.time()
        self.observe(state('printing', self.remote, light='open'), now)
        self.observe(state('ready', '', light=None), now + 1)
        self.fake.control.assert_not_called()
        self.observe(state('ready', '', light='open'), now + 6)
        self.fake.control.assert_called_once_with('lightControl_cmd', {'status': 'close'})

    def test_light_switched_off_during_a_print_stays_off_when_its_clock_restarts(self):
        now = time.time()
        self.observe(state('ready', '', light='open'), now)
        self.observe(state('heating', self.remote, light='open', elapsed=120), now + 5)
        self.observe(state('heating', self.remote, light='close', elapsed=125), now + 10)
        self.observe(state('printing', self.remote, light='close', elapsed=0), now + 15)
        self.observe(state('printing', self.remote, light='close', elapsed=5), now + 20)
        self.fake.control.assert_not_called()
        self.assertEqual(self.events(), ['external'])


class RefusedStartTests(Base):
    def events(self):
        with self.app.store.db() as c:
            return [tuple(r) for r in c.execute('SELECT action,result FROM events ORDER BY id')]

    def start(self, **body):
        challenge = self.app.challenge({'action': 'start', 'file_id': self.fid})
        return self.app.action({'challenge': challenge['challenge'], **body})

    def test_a_start_stopped_before_sending_leaves_its_reason(self):
        with self.assertRaises(ValueError):
            self.start(plate_checked=False)
        action, result = self.events()[-1]
        self.assertEqual(action, 'start')
        self.assertTrue(result.startswith('refused: Confirme que le plateau'))
        self.fake.upload.assert_not_called()

    def test_an_expired_check_leaves_its_reason(self):
        challenge = self.app.challenge({'action': 'start', 'file_id': self.fid})['challenge']
        self.app.challenges[challenge]['until'] = 0
        with self.assertRaises(ValueError):
            self.app.action({'challenge': challenge, 'plate_checked': True})
        self.assertIn('expiré', self.events()[-1][1])

    def test_an_uncertain_upload_is_not_called_refused(self):
        self.fake.upload.side_effect = PrinterError('Synthetic lost upload response')
        with patch('time.sleep'), self.assertRaises(PrinterError):
            self.start(plate_checked=True, mappings=[{'tool': 0, 'slot': 1}])
        self.assertEqual(self.events()[-1], ('start', 'unconfirmed'))

    def test_declined_request_is_logged_but_not_a_plain_queue_entry(self):
        plain = self.app.store.add_queue({'file_id': self.fid})['id']
        self.app.store.update_queue({'id': plain, 'remove': True})
        self.assertEqual(self.events(), [])
        request = self.app.store.request_print({'file_id': self.fid, 'requested_by_user': True, 'mappings': [{'tool': 0, 'slot': 1}]})
        self.app.store.update_queue({'id': request['queue_id'], 'remove': True})
        self.assertEqual(self.events(), [('print-request', 'declined')])
