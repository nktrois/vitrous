"""Mixing polymer families needs a catalogue recipe with one shared plate target."""
import unittest

from preparation import CATALOG
from preparation_base import mixed_recipe


class MixedRecipeTests(unittest.TestCase):
    def test_pla_and_petg_share_one_plate_target_without_chamber_heat(self):
        recipe = mixed_recipe(CATALOG, {'PLA', 'PETG'}, {0.0})
        self.assertEqual(recipe['id'], 'pla-petg')
        self.assertEqual((recipe['bed_celsius'], recipe['initial_bed_celsius']), (65.0, 65.0))
        self.assertIn('mechanically', recipe['note'])

    def test_other_mixtures_stay_refused(self):
        self.assertIsNone(mixed_recipe(CATALOG, {'PLA', 'ASA'}, {0.0, 60.0}))
        self.assertIsNone(mixed_recipe(CATALOG, {'PLA', 'TPU-95A'}, {0.0}))
        self.assertIsNone(mixed_recipe(CATALOG, {'PLA', 'PETG', 'TPU-90A'}, {0.0}))

    def test_pla_petg_and_tpu_95a_trial_recipe(self):
        recipe = mixed_recipe(CATALOG, {'PLA', 'PETG', 'TPU-95A'}, {0.0})
        self.assertEqual((recipe['id'], recipe['bed_celsius'], recipe['physical_qualification']), ('pla-petg-tpu', 65.0, 'trial'))

    def test_asa_inlays_print_without_chamber_heat_beside_pla(self):
        recipe = mixed_recipe(CATALOG, {'PLA', 'PETG', 'ASA', 'TPU-95A'}, {0.0, 60.0})
        self.assertEqual((recipe['id'], recipe['chamber_celsius'], recipe['chamber_override']), ('pla-petg-asa-tpu', 0.0, True))
        self.assertIn('styrene', recipe['note'])
        self.assertIsNone(mixed_recipe(CATALOG, {'PLA', 'ASA'}, {0.0, 60.0}))

    def test_a_chamber_request_is_not_covered_by_the_recipe(self):
        self.assertIsNone(mixed_recipe(CATALOG, {'PLA', 'PETG'}, {0.0, 60.0}))


if __name__ == '__main__':
    unittest.main()
