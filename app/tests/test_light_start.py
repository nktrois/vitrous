"""Light at print start, with a synthetic printer only."""
import time
from unittest.mock import patch

from test_workshop import state
import routines
from printer import PrinterError
from test_routines import Base


class LightStartTests(Base):
    def observe(self, status='ready', name='', **extra):
        self.printer = state(status, name, light='close', **extra)
        self.app.poll()
        return self.app.routines.lights()

    def assert_light_on_once(self):
        self.fake.control.assert_called_once_with('lightControl_cmd', {'status': 'open'})
        self.fake.upload.assert_not_called()

    def test_on_by_default_and_setting_is_a_persisted_boolean(self):
        self.assertTrue(self.app.store.settings()['light_on_print_start'])
        self.app.store.update_settings({'light_on_print_start': False})
        self.assertFalse(self.app.store.settings()['light_on_print_start'])
        with self.assertRaises(ValueError):
            self.app.store.update_settings({'light_on_print_start': 'oui'})

    def test_start_is_lit_during_calibration_then_only_once(self):
        self.observe()
        self.assertTrue(self.observe('calibrating', self.remote))
        self.observe('heating', self.remote)
        self.observe('printing', self.remote)
        self.assert_light_on_once()

    def test_startup_during_an_existing_print_does_not_change_its_light(self):
        self.observe('printing', self.remote, elapsed=120)
        self.app.routines = routines.Routines(self.app)
        self.observe('printing', self.remote, elapsed=125)
        self.fake.control.assert_not_called()

    def test_disabled_start_does_not_turn_on_when_enabled_mid_print(self):
        self.app.store.update_settings({'light_on_print_start': False})
        self.observe()
        self.observe('printing', self.remote)
        self.app.store.update_settings({'light_on_print_start': True})
        self.observe('printing', self.remote)
        self.fake.control.assert_not_called()
        self.observe('ready')
        self.observe('printing', self.remote)
        self.assert_light_on_once()

    def test_start_and_end_settings_are_independent(self):
        self.app.store.update_settings({'light_off_after_print': False})
        self.observe()
        self.observe('printing', self.remote)
        self.assert_light_on_once()

    def test_an_already_lit_start_and_later_manual_off_are_respected(self):
        self.observe()
        self.printer = state('printing', self.remote, light='open')
        self.app.poll()
        self.app.routines.lights()
        self.observe('paused', self.remote)
        self.observe('resuming', self.remote)
        self.observe('printing', self.remote)
        self.fake.control.assert_not_called()

    def test_empty_filename_during_preparation_waits_for_the_job(self):
        self.observe()
        self.observe('preparing')
        self.fake.control.assert_not_called()
        self.observe('calibrating', self.remote)
        self.assert_light_on_once()

    def test_an_unobserved_start_after_connection_loss_is_not_replayed(self):
        self.observe()
        self.app.connected = False
        self.app.routines.lights()
        self.observe('printing', self.remote)
        self.observe('printing', self.remote)
        self.fake.control.assert_not_called()

    def test_fresh_read_prevents_a_light_command_after_the_job_has_ended(self):
        self.observe()
        self.printer = state('calibrating', self.remote, light='close')
        self.app.poll()
        self.printer = state('completed', self.remote, light='close')
        self.app.routines.lights()
        self.fake.control.assert_not_called()

    def test_an_uncertain_light_command_is_not_repeated_for_the_job(self):
        self.observe()
        self.fake.control.side_effect = PrinterError('Synthetic lost light response')
        with self.assertRaises(PrinterError):
            self.observe('printing', self.remote)
        self.observe('printing', self.remote)
        self.assert_light_on_once()

    def test_a_new_job_without_an_observed_idle_is_lit_once(self):
        self.observe()
        self.observe('printing', self.remote, elapsed=120)
        self.observe('calibrating', 'second-synthetic.3mf')
        self.assertEqual(self.fake.control.call_count, 2)
        self.fake.upload.assert_not_called()

    def test_a_scheduled_start_has_the_same_light_behaviour(self):
        self.observe()
        start = time.time() + 3600
        self.schedule(start)

        def upload(*args, **kwargs):
            self.printer = state('calibrating', self.remote, light='close')
        self.fake.upload.side_effect = upload
        with patch('time.sleep'):
            self.assertTrue(self.app.routines.run_due(now=start + 1)['started'])
        self.app.routines.lights()
        self.fake.control.assert_called_once_with('lightControl_cmd', {'status': 'open'})
        self.assertEqual(self.fake.upload.call_count, 1)

    def test_first_manual_start_is_lit_before_any_routine_tick(self):
        challenge = self.app.challenge({'action': 'start', 'file_id': self.fid})

        def upload(*args, **kwargs):
            self.printer = state('preparing', self.remote, light='close')
        self.fake.upload.side_effect = upload
        with patch('time.sleep'):
            result = self.app.action({'challenge': challenge['challenge'], 'plate_checked': True,
                                      'mappings': [{'tool': 0, 'slot': 1}]})
        self.assertTrue(result['confirmed'])
        self.app.routines.lights()
        self.fake.control.assert_called_once_with('lightControl_cmd', {'status': 'open'})
        self.assertEqual(self.fake.upload.call_count, 1)

    def test_due_schedule_after_restart_is_lit_without_a_prior_routine_tick(self):
        start = time.time() + 3600
        self.schedule(start)
        self.app.routines = routines.Routines(self.app)

        def upload(*args, **kwargs):
            self.printer = state('preparing', self.remote, light='close')
        self.fake.upload.side_effect = upload
        with patch('time.sleep'):
            self.assertTrue(self.app.routines.run_due(now=start + 1)['started'])
        self.app.routines.lights()
        self.fake.control.assert_called_once_with('lightControl_cmd', {'status': 'open'})
        self.assertEqual(self.fake.upload.call_count, 1)

    def test_failed_poll_then_a_new_job_does_not_replay_a_missed_start(self):
        self.observe()
        self.fake.detail.side_effect = PrinterError('Synthetic disconnect')
        with self.assertRaises(PrinterError):
            self.app.poll()
        self.printer = state('printing', self.remote, light='close')
        self.fake.detail.side_effect = lambda: self.printer
        self.app.poll()
        self.app.routines.lights()
        self.fake.control.assert_not_called()

    def test_reprinting_the_same_file_after_elapsed_reset_is_a_new_job(self):
        self.observe()
        self.observe('printing', self.remote, elapsed=120)
        self.observe('calibrating', self.remote, elapsed=0)
        self.assertEqual(self.fake.control.call_count, 2)
        self.fake.upload.assert_not_called()

    def test_manual_off_before_the_first_routine_tick_is_respected(self):
        self.observe()
        self.printer = state('printing', self.remote, light='open')
        self.app.poll()
        challenge = self.app.challenge({'action': 'light-off'})

        def control(*args):
            self.printer['light'] = 'close'
        self.fake.control.side_effect = control
        self.assertTrue(self.app.action({'challenge': challenge['challenge']})['confirmed'])
        self.app.routines.lights()
        self.fake.control.assert_called_once_with('lightControl_cmd', {'status': 'close'})

    def test_monitoring_only_does_not_send_automatic_light_commands(self):
        self.app.store.update_settings({'light_off_delay': 0})
        with patch.object(self.app, 'controls_enabled', return_value=False):
            self.observe()
            self.observe('printing', self.remote)
            self.printer = state('completed', self.remote, light='open')
            self.app.poll()
            self.app.routines.lights()
        self.fake.control.assert_not_called()

    def test_failed_fresh_read_before_light_send_is_recovered(self):
        self.observe()
        self.printer = state('calibrating', self.remote, light='close')
        self.app.poll()
        self.fake.detail.side_effect = PrinterError('Synthetic busy read before any lamp command')
        with self.assertRaises(PrinterError):
            self.app.routines.lights()
        self.fake.control.assert_not_called()
        self.fake.detail.side_effect = lambda: self.printer
        self.app.poll()
        self.app.routines.lights()
        self.app.routines.lights()
        self.assert_light_on_once()

    def test_unknown_light_during_preparation_waits_for_a_known_state(self):
        self.observe()
        self.printer = state('preparing', self.remote, light=None)
        self.app.poll()
        self.app.routines.lights()
        self.fake.control.assert_not_called()
        self.printer = state('calibrating', self.remote, light='close')
        self.app.poll()
        self.app.routines.lights()
        self.app.routines.lights()
        self.assert_light_on_once()

    def test_manual_light_change_cancels_the_pending_read_recovery(self):
        self.observe()
        self.printer = state('calibrating', self.remote, light='close')
        self.app.poll()
        self.fake.detail.side_effect = PrinterError('Synthetic temporary read failure')
        with self.assertRaises(PrinterError):
            self.app.routines.lights()
        self.fake.detail.side_effect = lambda: self.printer
        self.app.routines.manual_light(self.printer)
        self.app.poll()
        self.app.routines.lights()
        self.fake.control.assert_not_called()

    def test_read_recovery_expires_without_a_late_light_command(self):
        self.observe()
        self.printer = state('calibrating', self.remote, light='close')
        self.app.poll()
        self.fake.detail.side_effect = PrinterError('Synthetic temporary read failure')
        with self.assertRaises(PrinterError):
            self.app.routines.lights()
        self.fake.detail.side_effect = lambda: self.printer
        with patch('routines.time.time', return_value=time.time() + 121):
            self.printer = state('calibrating', self.remote, light='close')
            self.app.poll()
            self.app.routines.lights()
        self.app.routines.lights()
        self.fake.control.assert_not_called()

    def test_scheduled_launch_lights_and_verifies_before_upload(self):
        self.observe()
        start = time.time() + 3600
        self.schedule(start)
        order = []
        def control(*args):
            self.assertEqual(self.printer['state'], 'ready')
            order.append('light')
            self.printer['light'] = 'open'
        def upload(*args, **kwargs):
            order.append('upload')
            self.assertEqual(self.printer['light'], 'open')
            self.printer = state('calibrating', self.remote, light='open')
        self.fake.control.side_effect = control
        self.fake.upload.side_effect = upload
        self.assertTrue(self.app.routines.run_due(now=start + 1)['started'])
        self.app.routines.lights()
        self.assertEqual(order, ['light', 'upload'])

    def test_immediate_launch_lights_and_verifies_before_upload(self):
        self.observe()
        challenge = self.app.challenge({'action': 'start', 'file_id': self.fid})
        order = []
        def control(*args):
            self.assertEqual(self.printer['state'], 'ready')
            order.append('light')
            self.printer['light'] = 'open'
        def upload(*args, **kwargs):
            order.append('upload')
            self.printer = state('preparing', self.remote, light='open')
        self.fake.control.side_effect = control
        self.fake.upload.side_effect = upload
        result = self.app.action({'challenge': challenge['challenge'], 'plate_checked': True,
                                  'mappings': [{'tool': 0, 'slot': 1}]})
        self.assertTrue(result['confirmed'])
        self.app.routines.lights()
        self.assertEqual(order, ['light', 'upload'])

    def test_unconfirmed_prestart_light_warns_and_is_never_retried(self):
        self.observe()
        start = time.time() + 3600
        self.schedule(start)
        self.fake.control.side_effect = PrinterError('Synthetic lost light response before upload')
        self.fake.upload.side_effect = lambda *a, **k: setattr(self, 'printer', state('calibrating', self.remote, light='close'))
        self.assertTrue(self.app.routines.run_due(now=start + 1)['started'])
        self.app.routines.lights()
        self.app.routines.lights()
        self.assertEqual(self.fake.control.call_count, 1)
        self.assertEqual(self.fake.upload.call_count, 1)
        with self.app.store.db() as c:
            event = c.execute("SELECT 1 FROM events WHERE action='light-on' AND result='unconfirmed-before-start'").fetchone()
            alert = c.execute("SELECT 1 FROM alerts WHERE kind='light'").fetchone()
        self.assertIsNotNone(event)
        self.assertIsNotNone(alert)

    def test_light_is_not_turned_on_when_only_a_future_launch_is_confirmed(self):
        self.observe()
        self.schedule(time.time() + 3600)
        self.fake.control.assert_not_called()
        self.fake.upload.assert_not_called()

    def test_disabled_start_light_is_not_sent_before_upload(self):
        self.observe()
        self.app.store.update_settings({'light_on_print_start': False})
        start = time.time() + 3600
        self.schedule(start)
        self.fake.upload.side_effect = lambda *a, **k: setattr(self, 'printer', state('calibrating', self.remote, light='close'))
        self.assertTrue(self.app.routines.run_due(now=start + 1)['started'])
        self.app.routines.lights()
        self.fake.control.assert_not_called()
        self.assertEqual(self.fake.upload.call_count, 1)

    def test_external_start_during_prestart_light_prevents_file_send(self):
        self.observe()
        start = time.time() + 3600
        self.schedule(start)
        def control(*args):
            self.printer = state('printing', 'another-synthetic.3mf', light='open')
        self.fake.control.side_effect = control
        result = self.app.routines.run_due(now=start + 1)
        self.assertFalse(result['started'])
        self.fake.upload.assert_not_called()
        self.assertIsNone(self.app.store.pending_launch())
        with self.app.store.db() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM launches').fetchone()[0], 0)

    def test_manual_light_failure_records_uncertainty_without_an_automatic_retry(self):
        self.printer = state('printing', self.remote, light='close')
        self.app.poll()
        self.app.routines.lights()
        challenge = self.app.challenge({'action': 'light-on'})
        self.fake.control.side_effect = PrinterError('Synthetic lost manual light response')
        with self.assertRaises(PrinterError):
            self.app.action({'challenge': challenge['challenge']})
        self.app.poll()
        self.app.routines.lights()
        self.assertEqual(self.fake.control.call_count, 1)
        with self.app.store.db() as c:
            self.assertIsNotNone(c.execute("SELECT 1 FROM events WHERE action='light-on' AND result='unconfirmed'").fetchone())
