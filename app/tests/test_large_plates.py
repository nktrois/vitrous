"""Large sliced plates and models are read as a stream, not loaded whole."""
import io
from pathlib import Path
import tempfile
import tracemalloc
import unittest
import zipfile

from preparation_core import model_codec, validate_slice
from preparation_core.model_codec import inspect

NS = 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'
VERTICES = '<vertices><vertex x="0" y="0" z="0"/><vertex x="10" y="0" z="0"/><vertex x="0" y="10" z="0"/><vertex x="0" y="0" z="10"/></vertices>'
FACES = '<triangle v1="0" v2="2" v3="1"/><triangle v1="0" v2="1" v3="3"/><triangle v1="0" v2="3" v3="2"/><triangle v1="1" v2="2" v3="3"/>'


def package(model):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('3D/3dmodel.model', model)
    return buffer.getvalue()


def solid(faces=FACES, padding=''):
    return (f'<model xmlns="{NS}" unit="millimeter"><metadata name="x">{padding}</metadata><resources><object id="1" name="a"><mesh>{VERTICES}'
            f'<triangles>{faces}</triangles></mesh></object></resources><build><item objectid="1" transform="1 0 0 0 1 0 0 0 1 5 6 7"/></build></model>')


class LargePlateTests(unittest.TestCase):
    def peak(self, function):
        tracemalloc.start()
        try:
            function()
            return tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

    def test_gcode_is_streamed_with_bounded_memory(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'plate.3mf'
            with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
                archive.writestr('Metadata/plate_1.gcode', '; TYPE:Outer wall\nG1 X10.123 Y20.456 E0.01234\n' * 400000)
            count = 0

            def read():
                nonlocal count
                count = sum(1 for _ in validate_slice.gcode_lines(path, 'Metadata/plate_1.gcode'))
            self.assertLess(self.peak(read), 4 * 1024 * 1024)
            self.assertEqual(count, 800000)

    def test_hidden_line_separators_are_still_seen_and_endless_lines_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'plate.3mf'
            with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
                archive.writestr('a.gcode', '; note\u2028M112\r\nG28')
                archive.writestr('b.gcode', 'G' * (validate_slice.MAX_LINE + 5))
            self.assertEqual(list(validate_slice.gcode_lines(path, 'a.gcode')), ['; note', 'M112', 'G28'])
            with self.assertRaises(ValueError):
                list(validate_slice.gcode_lines(path, 'b.gcode'))

    def test_model_xml_is_streamed_and_placed(self):
        data = package(solid(padding='x' * (24 * 1024 * 1024)))
        result = inspect(data, 'solid.3mf')
        self.assertEqual(result['bounds_min_mm'], [5, 6, 7])
        self.assertEqual(result['dimensions_mm'], [10, 10, 10])
        self.assertEqual(result['parts'][0]['name'], 'a')
        self.assertNotIn('vertices', result['parts'][0])
        self.assertIn('vertices', inspect(data, 'solid.3mf', True)['parts'][0])

    def test_open_missing_and_disguised_content_is_refused(self):
        cases = (solid(FACES.rsplit('<triangle', 1)[0]), solid(FACES.replace('v3="3"', 'v3="9"')), solid(FACES.replace('v1="0"', 'v1="-1"')),
                 solid(FACES.replace('v1="0"', 'v1="x"')), solid(FACES + FACES), solid().replace('objectid="1"', 'objectid="7"'), solid()[:-9],
                 '<!DOCTYPE model [<!ENTITY a "b">]>' + solid(), ('<?xml version="1.0" encoding="utf-16"?>' + solid()).encode('utf-16'),
                 # The declaration straddles two reads.
                 '<!--' + 'x' * (65536 - 8) + '--><!DOCTYPE model>' + solid())
        for number, model in enumerate(cases):
            with self.subTest(case=number), self.assertRaises(ValueError):
                inspect(package(model), 'bad.3mf')

    def test_triangle_limits_apply_while_reading(self):
        saved = model_codec.MAX_FACETS
        model_codec.MAX_FACETS = 3
        try:
            with self.assertRaises(ValueError):
                inspect(package(solid()), 'solid.3mf')
        finally:
            model_codec.MAX_FACETS = saved


if __name__ == '__main__':
    unittest.main()
