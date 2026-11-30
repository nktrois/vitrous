"""Sliced 3MF files get a 3D preview without going through the slicing checks."""
import io
import struct
import unittest
import zipfile

from preparation_core.model_codec import preview_mesh, stl_bytes

NS = 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'
TRI = '<vertices><vertex x="0" y="0" z="0"/><vertex x="10" y="0" z="0"/><vertex x="0" y="10" z="0"/></vertices><triangles><triangle v1="0" v2="1" v3="2"/></triangles>'


def package(model, extra=None):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('3D/3dmodel.model', model)
        for name, content in (extra or {}).items():
            archive.writestr(name, content)
    return buffer.getvalue()


class PreviewTests(unittest.TestCase):
    def test_sliced_file_with_two_objects_and_components_is_previewed(self):
        model = (f'<model xmlns="{NS}" unit="millimeter"><resources>'
                 f'<object id="1"><mesh>{TRI}</mesh></object>'
                 '<object id="2"><components><component objectid="1" transform="1 0 0 0 1 0 0 0 1 20 0 0"/></components></object>'
                 '</resources><build><item objectid="1"/><item objectid="2" transform="1 0 0 0 1 0 0 0 1 0 0 5"/></build></model>')
        vertices, faces = preview_mesh(package(model, {'Metadata/plate_1.gcode': 'G1 X0'}))
        self.assertEqual(len(faces), 2)
        self.assertIn((20.0, 0.0, 5.0), [tuple(round(value, 4) for value in point) for point in vertices])
        stl = stl_bytes(vertices, faces)
        self.assertEqual(struct.unpack('<I', stl[80:84])[0], 2)
        self.assertEqual(len(stl), 84 + 2 * 50)

    def test_unsafe_paths_and_entities_are_refused(self):
        model = (f'<model xmlns="{NS}"><resources><object id="1"><components>'
                 '<component xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" p:path="/../evil.model" objectid="1"/>'
                 '</components></object></resources><build><item objectid="1"/></build></model>')
        with self.assertRaises(ValueError):
            preview_mesh(package(model))
        with self.assertRaises(ValueError):
            preview_mesh(package('<!DOCTYPE x [<!ENTITY a "b">]><model/>'))


if __name__ == '__main__':
    unittest.main()
