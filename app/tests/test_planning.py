"""Preparation allowances with synthetic telemetry only; never a real printer."""
import math
import time
from unittest.mock import patch

from planning import estimate, thermal_relation
from test_routines import Base
from test_workshop import state


class PreparationEstimates(Base):
    def test_slicer_time_alone_does_not_invent_preparation(self):
        plan = estimate(3723, {'bed': 20}, [])
        self.assertIsNone(plan['preparation_allowance_seconds'])
        self.assertIsNone(plan['total_max_seconds'])
        self.assertFalse(plan['finish_target_available'])
        self.assertFalse(plan['guaranteed_deadline'])

    def test_owner_allowance_is_separate_from_a_measured_duration(self):
        plan = estimate(3723, {}, [], 20)
        self.assertEqual(plan['budget_seconds'], 4923)
        self.assertEqual(plan['allowance_source'], 'owner')
        self.assertEqual(plan['observed_starts'], 0)
        self.assertIsNone(plan['preparation_min_seconds'])

    def test_invalid_allowances_are_refused(self):
        for value in (True, -1, 121, '20', math.nan, math.inf):
            with self.subTest(value=value), self.assertRaises(ValueError):
                estimate(3723, {}, [], value)

    def test_warmer_conditions_only_supply_a_conservative_upper_allowance(self):
        record = {'temperatures': {'bed': 20, 'chamber': 20, 't2': 20},
                  'lower_seconds': 1190, 'upper_seconds': 1200}
        plan = estimate(3723, {'bed': 110, 'chamber': 60, 't2': 270}, [record])
        self.assertEqual(plan['method'], 'observed-warmer')
        self.assertEqual(plan['preparation_min_seconds'], 0)
        self.assertGreater(plan['preparation_allowance_seconds'], 1200)

    def test_colder_conditions_are_not_extrapolated_from_one_warm_start(self):
        record = {'temperatures': {'bed': 110}, 'lower_seconds': 90, 'upper_seconds': 100}
        plan = estimate(3723, {'bed': 20}, [record])
        self.assertEqual(plan['method'], 'unknown')
        self.assertIsNone(plan['budget_seconds'])

    def test_missing_temperatures_do_not_become_zero(self):
        self.assertIsNone(thermal_relation({'bed': None}, {'bed': 20}))
        self.assertIsNone(thermal_relation({}, {'bed': 20}))

    def test_finish_target_requires_an_allowance_when_no_start_is_measured(self):
        with self.assertRaises(ValueError):
            self.schedule(time.time() + 3600, finish_at=time.time() + 7200)
        self.fake.control.assert_not_called()
        self.fake.upload.assert_not_called()

    def test_server_subtracts_slicer_time_and_owner_preparation_allowance(self):
        finish = time.time() + 7200
        self.schedule(time.time() + 6000, finish_at=finish, preparation_minutes=20)
        planned = self.app.routines.current()
        self.assertAlmostEqual(planned['start_at'], finish - 3723 - 1200)
        self.assertEqual(planned['planning']['preparation_allowance_seconds'], 1200)
        self.assertEqual(planned['planning']['allowance_source'], 'owner')
        self.fake.upload.assert_not_called()

    def test_absolute_start_does_not_require_a_finish_prediction(self):
        self.assertTrue(self.schedule(time.time() + 3600)['scheduled'])
        self.fake.upload.assert_not_called()

    def measured_start(self, *, first_layer=0, gap=10):
        started = time.time() - 650
        self.printer = state('ready', light='close')
        self.app.poll()
        row, path = self.app.store.file(self.fid)
        mappings = self.app.mappings(row, {'mappings': [{'tool': 0, 'slot': 1}]}, self.printer)
        options = {'leveling': True, 'flow_calibration': False}
        with patch('planning.time.time', return_value=started):
            lid = self.app.store.record_launch(self.fid, mappings, options=options)
            self.app.planning.capture(lid, row, path, options, mappings, self.printer)
        for at, layer in ((started + 1, first_layer), (started + 600 - gap, 0), (started + 600, 1)):
            current = state('printing', self.remote, at=at, layer=layer)
            self.app.store.observe(current)
            job = self.app.store.history()['jobs'][0]
            self.app.replay.sample({'connected': True, 'age_seconds': 0, 'state': current, 'server_time': at}, job)
        self.printer = state('ready')
        self.app.poll()
        return lid

    def test_owned_launch_and_first_layer_window_produce_an_observation(self):
        self.measured_start()
        plan = self.app.print_plan({'file_id': self.fid, 'mappings': [{'tool': 0, 'slot': 1}]})
        self.assertEqual(plan['observed_starts'], 1)
        self.assertEqual(plan['method'], 'observed-similar')
        self.assertGreaterEqual(plan['preparation_allowance_seconds'], 600)

    def test_changed_calibration_options_do_not_reuse_the_observation(self):
        self.measured_start()
        plan = self.app.print_plan({'file_id': self.fid, 'flow_calibration': True, 'mappings': [{'tool': 0, 'slot': 1}]})
        self.assertEqual(plan['observed_starts'], 0)

    def test_a_job_first_seen_mid_print_does_not_supply_startup_time(self):
        self.measured_start(first_layer=3)
        plan = self.app.print_plan({'file_id': self.fid, 'mappings': [{'tool': 0, 'slot': 1}]})
        self.assertEqual(plan['observed_starts'], 0)

    def test_a_gap_at_the_first_layer_does_not_claim_a_measured_duration(self):
        self.measured_start(gap=90)
        plan = self.app.print_plan({'file_id': self.fid, 'mappings': [{'tool': 0, 'slot': 1}]})
        self.assertEqual(plan['observed_starts'], 0)

    def test_stale_temperatures_do_not_produce_a_finish_prediction(self):
        self.measured_start()
        self.printer = state('ready', at=time.time() - 90)
        self.app.poll()
        plan = self.app.print_plan({'file_id': self.fid, 'mappings': [{'tool': 0, 'slot': 1}]})
        self.assertEqual(plan['observed_starts'], 0)
        self.assertIsNone(plan['total_max_seconds'])

    def test_preparation_does_not_display_a_false_finish_timestamp(self):
        current = state('printing', self.remote, layer=0, elapsed=0, remaining=3723)
        live = self.app.planning.live(current, {'started': time.time() - 600})
        self.assertEqual(live['phase'], 'preparation')
        self.assertIsNone(live['finish_at'])
        self.assertGreaterEqual(live['elapsed_total_seconds'], 600)

    def test_after_first_layers_the_fresh_remaining_time_can_revise_the_finish(self):
        now = time.time()
        live = self.app.planning.live(state('printing', self.remote, layer=2, elapsed=60, remaining=200), {'started': now - 700})
        self.assertEqual(live['phase'], 'printing')
        self.assertAlmostEqual(live['finish_at'], now + 200, delta=1)

    def test_no_capture_or_lamp_command_before_owner_plate_confirmation(self):
        self.printer = state('ready', light='close')
        challenge = self.app.challenge({'action': 'start', 'file_id': self.fid})
        with self.assertRaises(ValueError):
            self.app.action({'challenge': challenge['challenge'], 'mappings': [{'tool': 0, 'slot': 1}]})
        with self.app.store.db() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM launch_planning').fetchone()[0], 0)
        self.fake.control.assert_not_called()
        self.fake.upload.assert_not_called()

    def test_equal_profile_other_head_can_reuse_a_conservative_preparation_budget(self):
        self.measured_start()
        self.printer['slots'].append({**self.printer['slots'][0], 'slot': 2})
        self.app.poll()
        plan = self.app.print_plan({'file_id': self.fid, 'mappings': [{'tool': 0, 'slot': 2}]})
        self.assertEqual(plan['observed_starts'], 1)
        self.assertGreaterEqual(plan['preparation_allowance_seconds'], 600)

    def test_equivalent_selected_heater_profiles_ignore_an_unused_tool(self):
        import json
        import zipfile
        from pathlib import Path
        keys=[]
        for tool in (0,1):
            path=Path(self.tmp.name)/('profile-'+str(tool)+'.3mf')
            settings={'printer_settings_id':'Synthetic 0.4','curr_bed_type':'Fixture',
                      'filament_settings_id':['Unused']*tool+[f'Vitrous slot {tool+1} Synthetic PLA'],'nozzle_diameter':['0.4']*(tool+1)}
            with zipfile.ZipFile(path,'w') as archive:
                archive.writestr('Metadata/project_settings.config',json.dumps(settings))
                archive.writestr('Metadata/plate_1.gcode',f'T{tool}\nM140 S60\nM109 S210 T{tool}\n;LAYER_CHANGE\nG1 X1 Y1 E1')
            row={'sha256':str(tool)*64,'info':{'tools':[{'tool':tool,'material':'PLA'}]}}
            keys.append(self.app.planning.profile_key(row,path))
        self.assertEqual(keys[0],keys[1])
        self.assertFalse(keys[0].startswith('file:'))
