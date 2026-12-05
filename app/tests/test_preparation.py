"""Preparation contracts, emitted settings and import boundaries; synthetic files only."""
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import zipfile

import access
import preparation
from preparation_base import process_settings
from preparation_core.model_codec import inspect, write_stl
from preparation_core.validate_slice import validate
from preparation_import import import_preparation
import server


def source(path):
    vertices = [(0, 0, 0), (2, 0, 0), (2, 2, 0), (0, 2, 0),
                (0, 0, 2), (2, 0, 2), (2, 2, 2), (0, 2, 2)]
    faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
             (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    write_stl(path, vertices, faces)
    return inspect(path.read_bytes(), path.name)


def fixture(folder, quality='fine', supports='tree'):
    model = source(folder / 'source.stl')
    settings = process_settings({'quality': quality, 'supports': supports})
    recipe = {'printer': 'Flashforge Creator 5 Pro 0.4 nozzle', 'model_dimensions_mm': model['dimensions_mm'],
              'filaments': [{'tool': 0, 'slot': 1, 'material': 'PLA', 'color': '#123456',
                             'initial_temperature': ['220'], 'temperature': ['210']}],
              'part_filaments': {'part-001.stl': 1}, 'layer_mm': float(settings['layer_height']),
              'quality': quality, 'supports': supports, 'process_settings': settings,
              'supports_enabled': supports != 'none', 'bed_celsius': 55, 'initial_bed_celsius': 55,
              'chamber_celsius': 0, 'source_sha256': model['sha256'], 'materials_confirmed': True,
              'hardware_launch_authorized': False}
    sliced = {**settings, 'printer_settings_id': recipe['printer'], 'printer_model': 'Flashforge Creator 5 Pro',
              'nozzle_diameter': ['0.4'] * 4, 'filament_type': ['PLA'] * 4, 'post_process': []}
    plate = '<root><plate><metadata key="outside" value="false"/><metadata key="support_used" value="' + ('false' if supports == 'none' else 'true') + '"/><metadata key="prediction" value="60"/><metadata key="weight" value="1.2"/></plate><filament id="1" type="PLA" color="#123456" used_g="1.2"/></root>'
    with zipfile.ZipFile(folder / 'ready.3mf', 'w') as package:
        package.writestr('Metadata/project_settings.config', json.dumps(sliced))
        package.writestr('Metadata/slice_info.config', plate)
        package.writestr('Metadata/model_settings.config', '<root><part><metadata key="source_file" value="part-001.stl"/><metadata key="extruder" value="1"/></part></root>')
        package.writestr('Metadata/plate_1.json', '{"bbox_objects":[{"bbox":[127,127,129,129]}]}')
        code = 'T0\nM104 S220 T0\nM104 S210 T0\nM140 S55\nG90\nM83\n'
        if supports != 'none':
            code += ';TYPE:Support\nG1 X128 Y127 Z0.2 E0.5\n'
        code += ';TYPE:Outer wall\nG1 X128 Y128 Z2 E1\n'
        package.writestr('Metadata/plate_1.gcode', code)
    (folder / 'recipe.json').write_text(json.dumps(recipe), encoding='utf-8')
    return recipe


def bundle(folder):
    path = folder / 'payload.zip'
    with zipfile.ZipFile(path, 'w') as package:
        for name in ('ready.3mf', 'source.stl', 'recipe.json'):
            package.write(folder / name, name)
    return path


class QualityTests(unittest.TestCase):
    def test_all_quality_support_combinations_are_independent_and_checked(self):
        for quality in ('standard', 'fine', 'strong'):
            for supports in ('none', 'normal', 'tree'):
                with self.subTest(quality=quality, supports=supports), tempfile.TemporaryDirectory() as data:
                    root = Path(data)
                    recipe = fixture(root, quality, supports)
                    result = validate(root / 'ready.3mf', recipe)
                    self.assertTrue(result['process_settings_verified'])
                    self.assertEqual(result['quality'], quality)
                    self.assertEqual(result['supports_generated'], supports != 'none')
                    self.assertEqual(result['printer_commands'], 0)

    def test_chamber_summary_distinguishes_disabled_from_missing_requested_heat(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);recipe=fixture(root);path=root/'ready.3mf'
            report=validate(path,recipe);self.assertEqual(report['chamber_celsius'],0);self.assertTrue(report['chamber_heating_disabled'])
            recipe['chamber_celsius']=50
            with self.assertRaisesRegex(ValueError,'chamber heating'):validate(path,recipe)
            with zipfile.ZipFile(path) as archive:entries={name:archive.read(name) for name in archive.namelist()}
            entries['Metadata/plate_1.gcode']+=b'\nM141 S50\n'
            with zipfile.ZipFile(path,'w') as archive:
                for name,content in entries.items():archive.writestr(name,content)
            report=validate(path,recipe);self.assertEqual(report['chamber_celsius'],50);self.assertEqual(report['chamber_command_targets'],[50])

    def test_material_chamber_target_reaches_the_key_orca_reads(self):
        from preparation_base import align_chamber
        asa = align_chamber({'chamber_temperature': ['60'], 'chamber_temperatures': ['0']})
        self.assertEqual(asa['chamber_temperatures'], ['60'])
        pla = align_chamber({'nozzle_temperature': ['210']})
        self.assertNotIn('chamber_temperatures', pla)

    def test_part_starting_above_the_bed_needs_no_first_layer_temperature(self):
        from preparation_core.validate_slice import validate
        def two_tools(folder, second_starts_on_bed):
            recipe = fixture(folder, supports='none')
            recipe['filaments'].append({'tool': 1, 'slot': 2, 'material': 'PLA', 'color': '#2E54DD',
                                        'initial_temperature': ['220'], 'temperature': ['210']})
            recipe['part_filaments'] = {'part-001.stl': 1, 'part-002.stl': 2}
            (folder / 'recipe.json').write_text(json.dumps(recipe), encoding='utf-8')
            with zipfile.ZipFile(folder / 'ready.3mf') as package:
                files = {name: package.read(name).decode() for name in package.namelist()}
            files['Metadata/slice_info.config'] = files['Metadata/slice_info.config'].replace(
                '</root>', '<filament id="2" type="PLA" color="#2E54DD" used_g="0.3"/></root>')
            files['Metadata/model_settings.config'] = files['Metadata/model_settings.config'].replace(
                '</root>', '<part><metadata key="source_file" value="part-002.stl"/><metadata key="extruder" value="2"/></part></root>')
            second_z = '0.2' if second_starts_on_bed else '1.8'
            files['Metadata/plate_1.gcode'] = ('T0\nM104 S220 T0\nM140 S55\nG90\nM83\nG1 X128 Y128 Z0.2 E1\n'
                                               'M104 S210 T0\nG1 X128.5 Y128 Z1 E1\nT1\nM104 S210 T1\n'
                                               'G1 X128 Y128.5 Z' + second_z + ' E1\n')
            with zipfile.ZipFile(folder / 'ready.3mf', 'w') as package:
                for name, text in files.items():
                    package.writestr(name, text)
            return recipe
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            recipe = two_tools(folder, second_starts_on_bed=False)
            self.assertEqual(validate(folder / 'ready.3mf', recipe)['per_tool_extrusion_segments'], {0: 2, 1: 1})
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            recipe = two_tools(folder, second_starts_on_bed=True)
            with self.assertRaisesRegex(ValueError, 'first-layer temperature'):
                validate(folder / 'ready.3mf', recipe)

    def test_declared_quality_cannot_disagree_with_the_sliced_file(self):
        with tempfile.TemporaryDirectory() as data:
            root = Path(data)
            recipe = fixture(root)
            recipe['process_settings']['enable_support'] = '0'
            with self.assertRaisesRegex(ValueError, 'enable_support'):
                validate(root / 'ready.3mf', recipe)
            recipe = fixture(root)
            recipe['layer_mm'] = 0.20
            with self.assertRaises(ValueError):
                validate(root / 'ready.3mf', recipe)

    def test_unconfigured_catalog_does_not_invent_a_slicer(self):
        with tempfile.TemporaryDirectory() as data:
            service = preparation.Preparation(data)
            catalog = service.call('atelier_slicer_catalog', {})
            self.assertFalse(catalog['configured'])
            self.assertTrue(catalog['quality_and_supports_independent'])
            self.assertEqual(catalog['qualities']['fine']['layer_mm'], 0.12)
            with self.assertRaisesRegex(ValueError, 'not configured'):
                service.verify_engine()

    def test_arbitrary_paths_and_shell_settings_are_refused(self):
        with tempfile.TemporaryDirectory() as data:
            service = preparation.Preparation(data)
            for name in ('../../secret.stl', '/tmp/model.stl', 'C:\\model.stl'):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    service.call('atelier_slicer_inspect', {'model': name})
            with self.assertRaises(ValueError):
                service.call('atelier_slicer_prepare', {'shell': 'anything'})
            with self.assertRaises(ValueError):
                service.request('/api/action')

    def test_changed_engine_is_refused(self):
        with tempfile.TemporaryDirectory() as data:
            root = Path(data)
            exe = root / 'synthetic-engine'
            exe.write_bytes(b'test-only')
            service = preparation.Preparation(data)
            service.engine = {'executable': str(exe), 'engine_hashes': {exe.name: '0' * 64}}
            with self.assertRaisesRegex(ValueError, 'changed'):
                service.verify_engine()

    def test_read_only_and_companion_profiles_expose_no_print_action(self):
        import importlib.util
        path = Path(__file__).resolve().parents[1] / 'agents/server.py'
        spec = importlib.util.spec_from_file_location('preparation_mcp_test', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        core = module.load_core()
        for read_only in (True, False):
            adapter = module.Adapter(core, read_only, preparation_only=True)
            names = {tool['name'] for tool in adapter.tools}
            self.assertNotIn('atelier_print', names)
            self.assertNotIn('atelier_control', names)
            self.assertEqual('atelier_slicer_prepare' in names, not read_only)
            if read_only:
                with self.assertRaises(ValueError):
                    adapter.call('atelier_slicer_prepare', {})


    def test_missing_model_names_the_staged_filename_to_use(self):
        with tempfile.TemporaryDirectory() as data:
            (Path(data) / 'incoming').mkdir()
            (Path(data) / 'incoming' / 'library-0123.3mf').write_bytes(b'x')
            with self.assertRaisesRegex(ValueError, 'filename.*library-0123.3mf'):
                preparation.Preparation(data).incoming('token.3mf')

    def test_control_server_without_slicer_offers_only_the_catalogue(self):
        import importlib.util
        path = Path(__file__).resolve().parents[1] / 'agents/server.py'
        spec = importlib.util.spec_from_file_location('preparation_mcp_unconfigured_test', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        core = module.load_core()
        with patch.object(module, 'slicer_configured', return_value=False):
            names = {tool['name'] for tool in module.Adapter(core).tools}
        self.assertIn('atelier_slicer_catalog', names)
        self.assertFalse(names & {'atelier_slicer_stage', 'atelier_slicer_inspect', 'atelier_slicer_prepare', 'atelier_slicer_publish'})
        with patch.object(module, 'slicer_configured', return_value=True):
            self.assertIn('atelier_slicer_prepare', {tool['name'] for tool in module.Adapter(core).tools})
        with tempfile.TemporaryDirectory() as data:
            self.assertIn('another Vitrous MCP entry', preparation.Preparation(data).call('atelier_slicer_catalog', {})['next_step'])


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.payload = self.root / 'fixture'
        self.payload.mkdir()
        fixture(self.payload)
        self.archive = bundle(self.payload)
        self.app = server.App(self.root / 'data', False)
        self.app.client = Mock(side_effect=AssertionError('No printer access allowed.'))

    def tearDown(self):
        self.app.close()
        self.tmp.cleanup()

    def test_import_archives_source_and_recipe_and_deduplicates_without_printing(self):
        first = import_preparation(self.app, self.archive)
        second = import_preparation(self.app, self.archive)
        self.assertEqual(first['file_id'], second['file_id'])
        self.assertTrue(second['already_imported'])
        self.assertEqual(first['quality'], 'fine')
        self.assertEqual(first['supports'], 'tree')
        self.assertTrue(first['supports_generated'])
        folder = self.app.data / 'print-preparations' / first['archive_id']
        self.assertTrue((folder / 'source.stl').is_file())
        self.assertTrue((folder / 'recipe.json').is_file())
        self.assertTrue((folder / 'validation.json').is_file())
        self.assertEqual(len(self.app.store.list_files()), 1)
        self.assertEqual(self.app.store.queue(), [])
        self.app.client.assert_not_called()
        self.app.close()
        self.app = server.App(self.root / 'data', False)
        self.assertEqual(import_preparation(self.app, self.archive)['file_id'], first['file_id'])

    def test_traversal_duplicate_and_changed_source_are_refused(self):
        for member in ('../outside.stl', 'source.stl'):
            with self.subTest(member=member):
                invalid = self.root / 'invalid.zip'
                with zipfile.ZipFile(invalid, 'w') as package:
                    package.write(self.payload / 'ready.3mf', 'ready.3mf')
                    package.write(self.payload / 'recipe.json', 'recipe.json')
                    package.writestr(member, b'changed')
                with self.assertRaises(ValueError):
                    import_preparation(self.app, invalid)
        self.assertEqual(self.app.store.list_files(), [])

    def test_http_import_needs_token_and_csrf_and_companion_can_stage_and_publish(self):
        token = access.write_token(self.app.data)
        http = server.Server(('127.0.0.1', 0), self.app)
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        def send(headers):
            c = http_client()
            try:
                c.request('POST', '/api/preparations/import', body=self.archive.read_bytes(), headers={'Content-Type': 'application/zip', **headers})
                response = c.getresponse()
                return response.status, response.read()
            finally:
                c.close()
        def http_client():
            from http.client import HTTPConnection
            return HTTPConnection('127.0.0.1', http.server_port, timeout=10)
        try:
            self.assertEqual(send({})[0], 401)
            self.assertEqual(send({'Authorization': 'Bearer ' + token})[0], 403)
            service = preparation.Preparation(self.root / 'companion')
            service.root.mkdir()
            service.engine = {'server_url': 'http://127.0.0.1:' + str(http.server_port),
                              'token_file': str(access.token_path(self.app.data))}
            raw_source = self.payload / 'source.stl'
            copy = self.root / 'library.stl'
            copy.write_bytes(raw_source.read_bytes())
            fid = self.app.store.register(copy, 'synthetic.stl')
            staged = service.call('atelier_slicer_stage', {'file_id': fid})
            self.assertEqual(staged['sha256'], hashlib.sha256(raw_source.read_bytes()).hexdigest())
            folder = service.root / 'runs/run-synthetic'
            folder.mkdir(parents=True)
            for name in ('ready.3mf', 'source.stl', 'recipe.json'):
                (folder / name).write_bytes((self.payload / name).read_bytes())
            (folder / 'result.json').write_text(json.dumps({'sha256': hashlib.sha256((folder / 'ready.3mf').read_bytes()).hexdigest()}))
            receipt = service.call('atelier_slicer_publish', {'run_id': 'synthetic'})
            self.assertEqual(receipt['printer_commands'], 0)
            self.assertTrue(receipt['archived'])
            self.assertEqual(service.call('atelier_slicer_publish', {'run_id': 'synthetic'})['file_id'], receipt['file_id'])
            self.app.client.assert_not_called()
        finally:
            http.shutdown()
            http.server_close()
            thread.join()


class DegenerateTriangleTests(unittest.TestCase):
    def test_zero_area_triangles_are_dropped_not_refused(self):
        import struct
        from preparation_core.model_codec import inspect
        # A closed tetrahedron plus one triangle whose corners collapse once welded.
        v = [(0, 0, 0), (10, 0, 0), (0, 10, 0), (0, 0, 10)]
        faces = [(0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2), (1, 1, 2)]
        data = bytearray(b'solid looks-ascii-but-is-binary'.ljust(80, b'\0'))
        data += struct.pack('<I', len(faces))
        for face in faces:
            data += struct.pack('<3f', 0, 0, 0)
            for index in face:
                data += struct.pack('<3f', *v[index])
            data += b'\0\0'
        result = inspect(bytes(data), 'tetra.stl')
        self.assertEqual(result['parts'][0]['triangles'], 4)
        self.assertGreater(result['parts'][0]['volume_mm3'], 0)
