"""Support use is established from extrusion, independently of slicer metadata."""
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from preparation_core.validate_slice import validate
from test_preparation import fixture


def rewrite_gcode(folder, content):
    path = folder/'ready.3mf'
    with zipfile.ZipFile(path) as archive:
        entries = {item.filename: archive.read(item.filename) for item in archive.infolist()}
    entries['Metadata/plate_1.gcode'] = content.encode('utf-8')
    with zipfile.ZipFile(path,'w') as archive:
        for name, data in entries.items():
            archive.writestr(name,data)


class SupportObservationTests(unittest.TestCase):
    def test_enabled_support_flag_without_support_paths_is_not_generation(self):
        with tempfile.TemporaryDirectory() as data:
            root = Path(data)
            recipe = fixture(root, supports='tree')
            code = 'T0\nM104 S220 T0\nM104 S210 T0\nM140 S55\nG90\nM83\n;TYPE:Outer wall\nG1 X128 Y128 Z2 E1\n'
            rewrite_gcode(root,code)
            result = validate(root/'ready.3mf',recipe)
            self.assertFalse(result['supports_generated'])
            self.assertEqual(result['support_extrusion_segments'],0)
            self.assertTrue(result['slicer_support_flag'])

    def test_support_comment_and_retraction_do_not_prove_extruded_support(self):
        with tempfile.TemporaryDirectory() as data:
            root = Path(data)
            recipe = fixture(root, supports='tree')
            code = 'T0\nM104 S220 T0\nM104 S210 T0\nM140 S55\nG90\nM83\n;TYPE:Outer wall\nG1 X128 Y128 Z2 E1\n;TYPE:Support\nG1 E-1\nG1 X129 Y129 E0\n'
            rewrite_gcode(root,code)
            result = validate(root/'ready.3mf',recipe)
            self.assertFalse(result['supports_generated'])
            self.assertEqual(result['support_extrusion_segments'],0)

    def test_support_and_interface_extrusion_are_counted(self):
        with tempfile.TemporaryDirectory() as data:
            root = Path(data)
            recipe = fixture(root, supports='tree')
            code = 'T0\nM104 S220 T0\nM104 S210 T0\nM140 S55\nG90\nM83\n;TYPE:Support\nG1 X128 Y127 Z0.2 E0.5\n;FEATURE:Support interface\nG2 X129 Y128 I1 J0 E0.5\n;TYPE:Outer wall\nG1 X128 Y128 Z2 E1\n'
            rewrite_gcode(root,code)
            result = validate(root/'ready.3mf',recipe)
            self.assertTrue(result['supports_generated'])
            self.assertEqual(result['support_extrusion_segments'],2)

    def test_actual_support_is_rejected_if_none_were_requested(self):
        with tempfile.TemporaryDirectory() as data:
            root = Path(data)
            recipe = fixture(root, supports='none')
            code = 'T0\nM104 S220 T0\nM104 S210 T0\nM140 S55\nG90\nM83\n;TYPE:Support\nG1 X128 Y127 Z0.2 E0.5\n;TYPE:Outer wall\nG1 X128 Y128 Z2 E1\n'
            rewrite_gcode(root,code)
            with self.assertRaisesRegex(ValueError,'support extrusion'):
                validate(root/'ready.3mf',recipe)
