"""No stalled-print warning during zero-counter heating/levelling or gaps in observation."""
import tempfile
import unittest
from unittest.mock import patch
import server
from test_workshop import state
from automation import printing_counters


class ProgressWatchdogTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.app=server.App(self.tmp.name,False)

    def tearDown(self):
        self.app.close()
        self.tmp.cleanup()

    def tick(self,at=10000,status='printing',progress=0,layer=0,fresh=True,file='synthetic.3mf'):
        snapshot=state(status,file,at,progress=progress,layer=layer)
        with patch('automation.time.time',return_value=at):
            if fresh:self.app.store.observe(snapshot)
            current={'state':snapshot,'connected':fresh,'configured':True,'age_seconds':0 if fresh else 80}
            with patch.object(self.app,'status',return_value=current),patch.object(self.app.media,'tick'):
                self.app.automations.tick()
        self.assertIsNone(self.app.automations.last_tick_error)

    def alerts(self):
        return [row for row in self.app.store.alerts()['items'] if row['kind']=='progress']

    def test_zero_counters_are_not_a_stall_even_when_firmware_reports_printing(self):
        self.tick();self.tick(at=15000)
        self.assertEqual(self.alerts(),[])
        self.assertIsNone(self.app.automations.progress_changed)

    def test_countdown_starts_at_first_positive_counter_and_stall_notifies_once(self):
        self.tick();self.tick(at=15000,progress=.1,layer=10)
        self.tick(at=16199,progress=.1,layer=10)
        self.assertEqual(self.alerts(),[])
        self.tick(at=16201,progress=.1,layer=10)
        self.assertEqual(len(self.alerts()),1)
        self.tick(at=17000,progress=.1,layer=10)
        self.assertEqual(len(self.alerts()),1)

    def test_layer_advance_resets_timer_when_progress_percentage_is_rounded(self):
        self.tick(progress=.1,layer=10)
        self.tick(at=11000,progress=.1,layer=11)
        self.tick(at=11500,progress=.1,layer=11)
        self.assertEqual(self.alerts(),[])

    def test_preparation_pause_and_calibration_do_not_count_as_stall_time(self):
        for index,phase in enumerate(('paused','calibrating','heating','preparing')):
            with self.subTest(phase=phase):
                start=10000+index*5000
                self.tick(at=start,progress=.1,layer=10)
                self.tick(at=start+2000,status=phase,progress=.1,layer=10)
                self.tick(at=start+4000,progress=.1,layer=10)
                self.assertEqual(self.alerts(),[])
                self.assertEqual(self.app.automations.progress_changed,start+4000)

    def test_offline_gap_does_not_become_twenty_minutes_of_observed_stall(self):
        self.tick(progress=.1,layer=10)
        self.tick(at=11000,progress=.1,layer=10,fresh=False)
        self.tick(at=13000,progress=.1,layer=10)
        self.assertEqual(self.alerts(),[])
        self.assertEqual(self.app.automations.progress_changed,13000)

    def test_either_reported_layer_or_progress_can_enable_monitoring(self):
        for progress,layer in ((None,1),(.01,None)):
            with self.subTest(progress=progress,layer=layer):
                self.assertEqual(printing_counters({'state':'printing','progress':progress,'layer':layer}),(progress,layer))
        for value in (None,False,-1,float('nan'),float('inf'),'1'):
            with self.subTest(value=value):
                self.assertIsNone(printing_counters({'state':'printing','progress':value,'layer':value}))

    def test_switching_job_restarts_the_timer(self):
        self.tick(progress=.1,layer=10)
        self.tick(at=13000,progress=.1,layer=10,file='another-synthetic.3mf')
        self.assertEqual(self.alerts(),[])
        self.assertEqual(self.app.automations.progress_changed,13000)

    def test_worker_error_clears_the_timer_before_a_later_valid_read(self):
        self.tick(progress=.1,layer=10)
        with patch.object(self.app,'status',side_effect=ValueError('synthetic read failure')):
            self.app.automations.tick()
        self.assertIsNone(self.app.automations.progress_changed)
        self.tick(at=15000,progress=.1,layer=10)
        self.assertEqual(self.alerts(),[])
