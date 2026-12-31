"""Refused tool arguments name the field and the expected form, without echoing the value."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class ArgumentErrorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('argument_errors_adapter_test', ROOT/'app/agents/server.py')
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)
        cls.prepare = next(t for t in cls.module.PREPARATION_TOOLS if t['name'] == 'atelier_slicer_prepare')['inputSchema']

    def refused(self, arguments):
        with self.assertRaises(ValueError) as caught:
            self.module.validate(arguments, self.prepare)
        return str(caught.exception)

    def base(self, **changes):
        arguments = {'request_id': 'piece-asa-01', 'model': 'x.stl', 'quality': 'fine', 'supports': 'tree',
                     'materials_confirmed': True,
                     'assignments': [{'part_id': 'part-001', 'slot': 2, 'profile': 'ff-asa-basic', 'color': '#2E54DD'}]}
        arguments.update(changes)
        return arguments

    def test_uppercase_identifier_explains_the_expected_form(self):
        message = self.refused(self.base(request_id='Piece-ASA'))
        self.assertIn('request_id', message)
        self.assertIn('lowercase', message)
        self.assertNotIn('Piece-ASA', message)

    def test_enum_lists_allowed_values(self):
        message = self.refused(self.base(supports='arborescent'))
        self.assertIn('supports', message)
        self.assertIn('tree', message)
        self.assertNotIn('arborescent', message)

    def test_nested_range_and_missing_fields_are_named(self):
        bad_slot = self.base(assignments=[{'part_id': 'part-001', 'slot': 5, 'profile': 'pla', 'color': '#112233'}])
        self.assertIn('assignments[0].slot', self.refused(bad_slot))
        arguments = self.base()
        del arguments['quality']
        self.assertIn('missing quality', self.refused(arguments))

    def test_command_line_prints_the_real_refusal(self):
        with tempfile.TemporaryDirectory() as folder:
            incoming = Path(folder)/'incoming'
            incoming.mkdir()
            corners = [(0, 0, 0), (252, 0, 0), (0, 10, 0), (0, 0, 10)]
            facets = ''.join('facet normal 0 0 0\nouter loop\n' + ''.join('vertex %g %g %g\n' % corners[i] for i in face) + 'endloop\nendfacet\n'
                             for face in ((0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)))
            (incoming/'long.stl').write_text('solid t\n' + facets + 'endsolid t\n', encoding='ascii')
            process = subprocess.run([sys.executable, '-B', str(ROOT/'app/agents/server.py'), '--call', 'atelier_slicer_inspect', '--preparation-only'],
                                     input=json.dumps({'model': 'long.stl'}), capture_output=True, text=True, encoding='utf-8', timeout=60,
                                     env={**os.environ, 'VITROUS_PREPARATION_DATA': folder})
        self.assertEqual(process.returncode, 1)
        message = json.loads(process.stdout)['error']
        self.assertIn('252 x 10 x 10 mm', message)
        self.assertIn('250 mm', message)

    def test_valid_arguments_pass(self):
        self.module.validate(self.base(), self.prepare)


if __name__ == '__main__':
    unittest.main()
