"""Inspect an actual sliced 3MF against a declared recipe. Does not launch a print."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile
ROOT = Path(__file__).resolve().parent
MAX_ARCHIVE = 768 * 1024 * 1024
MAX_GCODE = 512 * 1024 * 1024
MAX_LINE = 1024 * 1024
MARKER = re.compile(r'^\s*;\s*(?:TYPE|FEATURE):\s*(.*)')
FORBIDDEN = re.compile('^(?:M(?:112|502|997)|RUN_SHELL_COMMAND|SAVE_CONFIG)\\b')
TOOL = re.compile('^T(\\d+)\\s*$')
FIELD = re.compile('([XYZEST])\\s*([+-]?(?:\\d+(?:\\.\\d*)?|\\.\\d+))')


def gcode_lines(path, name):
    """Lines of the sliced plate, one at a time: a large plate is hundreds of megabytes of text."""
    with zipfile.ZipFile(path) as package, package.open(name) as stream:
        while raw := stream.readline(MAX_LINE + 1):
            if len(raw) > MAX_LINE:
                raise ValueError('Slice check failed: a G-code line is too long.')
            yield from raw.decode('utf-8').splitlines()


def validate(path, recipe):
    with zipfile.ZipFile(path) as package:
        items = package.infolist()
        if not (len(items) <= 1000 and sum((item.file_size for item in items)) <= MAX_ARCHIVE):
            raise ValueError('Slice check failed: the sliced archive is too large or holds too many entries.')
        if any(item.file_size > max(1, item.compress_size) * 300 for item in items):
            raise ValueError('Excessive 3MF compression ratio.')
        if not len({item.filename for item in items}) == len(items):
            raise ValueError('Slice check failed: the sliced archive repeats an entry name.')
        if not package.testzip() is None:
            raise ValueError('Slice check failed: the sliced archive is corrupted.')
        codes = [name for name in package.namelist() if name.lower().endswith('.gcode')]
        if not len(codes) == 1:
            raise ValueError('Exactly one sliced plate is required')
        if package.getinfo(codes[0]).file_size >= MAX_GCODE:
            raise ValueError('Slice check failed: the G-code is larger than 512 MB.')
        md5_name = codes[0] + '.md5'
        if md5_name in package.namelist():
            digest = hashlib.md5()
            with package.open(codes[0]) as stream:
                while chunk := stream.read(1024 * 1024):
                    digest.update(chunk)
            if not package.read(md5_name).decode().strip().lower() == digest.hexdigest():
                raise ValueError('Slice check failed: the G-code checksum does not match the archive.')
        settings = json.loads(package.read('Metadata/project_settings.config'))
        def xml(name):
            raw = package.read(name)
            if len(raw) > 16 * 1024 * 1024 or b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
                raise ValueError('Unsafe or oversized slice XML.')
            return ET.fromstring(raw)
        metadata = xml('Metadata/slice_info.config')
        objects = xml('Metadata/model_settings.config')
        geometry = json.loads(package.read('Metadata/plate_1.json'))
    if not settings['printer_settings_id'] == recipe['printer']:
        raise ValueError('Slice check failed: the printer profile differs from the recipe.')
    if not settings['printer_model'] == 'Flashforge Creator 5 Pro':
        raise ValueError('Slice check failed: the file is not sliced for a Flashforge Creator 5 Pro.')
    if not settings['nozzle_diameter'] == ['0.4'] * 4:
        raise ValueError('Slice check failed: the file is not sliced for four 0.4 mm nozzles.')
    if not float(settings['layer_height']) == recipe['layer_mm']:
        raise ValueError('Slice check failed: the layer height differs from the chosen quality.')
    if not settings['curr_bed_type'] == 'Textured PEI Plate':
        raise ValueError('Slice check failed: the plate type is not the textured PEI plate.')
    if not not settings.get('post_process'):
        raise ValueError('No post-processing scripts permitted')
    effective = recipe.get('process_settings', {})
    for key, expected_value in effective.items():
        actual = settings.get(key)
        # Orca serialises speed scalars as one-element vectors in project settings.
        if isinstance(actual, list) and len(actual) == 1 and not isinstance(expected_value, list):
            actual = actual[0]
        if isinstance(expected_value, list):
            matches = actual == expected_value
        elif key in ('enable_support', 'support_on_build_plate_only'):
            matches = str(actual).lower() in (('1', 'true') if expected_value == '1' else ('0', 'false'))
        else:
            try:
                matches = float(actual) == float(expected_value)
            except (TypeError, ValueError):
                matches = actual == expected_value
        if not matches:
            raise ValueError('Generated process setting differs from the recipe: ' + key)
    expected = {row['tool']: row for row in recipe['filaments']}
    materials = {int(row.get('id')) - 1: row.attrib for row in metadata.iter('filament')}
    if not set(materials) == set(expected):
        raise ValueError('Slice check failed: the filaments in the file differ from the assigned slots.')
    for index, row in materials.items():
        if not row['type'] == settings['filament_type'][index] == expected[index]['material']:
            raise ValueError('Slice check failed: a filament material differs from its assignment.')
        if not row['color'].upper() == expected[index]['color'].upper():
            raise ValueError('Slice check failed: a filament colour differs from its assignment.')
        if not float(row['used_g']) > 0:
            raise ValueError('Slice check failed: an assigned filament is never used.')
    parts = {}
    for part in objects.iter('part'):
        values = {row.get('key'): row.get('value') for row in part.findall('metadata')}
        parts[values['source_file']] = int(values['extruder'])
    if not parts == recipe['part_filaments']:
        raise ValueError('Colour/part assignment differs from the recipe')
    plate = next(metadata.iter('plate'))
    plate_info = {row.get('key'): row.get('value') for row in plate.findall('metadata')}
    if not plate_info['outside'] == 'false':
        raise ValueError('Slice check failed: part of the model lies outside the plate.')
    if not recipe.get('supports_enabled'):
        if not plate_info['support_used'] == 'false':
            raise ValueError('Slice check failed: supports were generated although none were requested.')
    for object_info in geometry['bbox_objects']:
        if not all((0 <= value <= 256 for value in object_info['bbox'])):
            raise ValueError('Slice check failed: an object lies outside the 256 mm build volume.')
    position = {'X': 0.0, 'Y': 0.0, 'Z': 0.0}
    relative_xyz = False
    relative_e = False
    extruder_position = 0.0
    tool = None
    segments = {index: 0 for index in expected}
    nozzle_targets = []
    nozzle_targets_by_tool = {index: set() for index in expected}
    bed_targets = []
    chamber_targets = []
    max_z = 0.0
    first_layer_z = None
    first_layer_tools = set()
    support_segments = 0
    feature = ''
    for line in gcode_lines(path, codes[0]):
        marker = MARKER.match(line)
        if marker:
            feature = marker[1].strip().casefold()
        command = line.split(';', 1)[0].strip()
        if not command:
            continue
        if FORBIDDEN.match(command):
            raise ValueError('Unexpected machine-management command')
        match = TOOL.match(command)
        if match:
            tool = int(match[1])
            if not tool in expected:
                raise ValueError('Slice check failed: the G-code selects a tool with no assigned filament.')
            continue
        fields = {key: float(value) for key, value in FIELD.findall(command)}
        op = command.split()[0]
        if op in ('M104', 'M109') and 'S' in fields:
            if not 0 <= fields['S'] <= 320:
                raise ValueError('Slice check failed: a nozzle target exceeds 320 °C.')
            nozzle_targets.append(fields['S'])
            target_tool = int(fields['T']) if 'T' in fields else tool
            if target_tool in nozzle_targets_by_tool:
                nozzle_targets_by_tool[target_tool].add(fields['S'])
        if op in ('M140', 'M190') and 'S' in fields:
            if not fields['S'] in (0, recipe['bed_celsius'], recipe['initial_bed_celsius']):
                raise ValueError('Slice check failed: a bed target differs from the material profile.')
            bed_targets.append(fields['S'])
        if op in ('M141', 'M191') and 'S' in fields:
            chamber_targets.append(fields['S'])
            if not (fields['S'] in (0, recipe.get('chamber_celsius', 0)) and fields['S'] <= 65):
                raise ValueError('Slice check failed: a chamber target differs from the material profile or exceeds 65 °C.')
        if op == 'G90':
            relative_xyz = False
        elif op == 'G91':
            relative_xyz = True
        elif op == 'M83':
            relative_e = True
        elif op == 'M82':
            relative_e = False
        elif op == 'G92' and 'E' in fields:
            extruder_position = fields['E']
        elif op in ('G0', 'G1', 'G2', 'G3'):
            for axis in ('X', 'Y', 'Z'):
                if axis in fields:
                    position[axis] = position[axis] + fields[axis] if relative_xyz else fields[axis]
            if 'E' in fields:
                amount = fields['E'] if relative_e else fields['E'] - extruder_position
                extruder_position = extruder_position + amount
                if amount > 1e-05 and any((axis in fields for axis in ('X', 'Y'))):
                    if not tool in expected:
                        raise ValueError('Slice check failed: the G-code extrudes with a tool that has no assigned filament.')
                    if not (-0.01 <= position['X'] <= 256.01 and -0.01 <= position['Y'] <= 256.01):
                        raise ValueError('Slice check failed: an extrusion move leaves the plate.')
                    if not 0 <= position['Z'] <= recipe['model_dimensions_mm'][2] + 0.3:
                        raise ValueError('Slice check failed: an extrusion move goes above the model height.')
                    segments[tool] += 1
                    if feature.startswith(('support', 'tree support')):
                        support_segments += 1
                    max_z = max(max_z, position['Z'])
                    if first_layer_z is None or position['Z'] < first_layer_z - 1e-06:
                        first_layer_z, first_layer_tools = position['Z'], set()
                    if abs(position['Z'] - first_layer_z) <= 1e-06:
                        first_layer_tools.add(tool)
    if support_segments and not recipe.get('supports_enabled'):
        raise ValueError('Slice check failed: support extrusion exists although none were requested.')
    if not all((count > 0 for count in segments.values())):
        raise ValueError('Slice check failed: an assigned filament never extrudes.')
    for index, row in expected.items():
        # A part that starts above the bed (an inlay, a logo on top) never prints the first layer,
        # so its tool only ever receives the regular temperature.
        if index in first_layer_tools and not float(row['initial_temperature'][0]) in nozzle_targets_by_tool[index]:
            raise ValueError('Slice check failed: a tool printing the first layer never gets its first-layer temperature.')
        if not float(row['temperature'][0]) in nozzle_targets_by_tool[index]:
            raise ValueError('Slice check failed: a tool never gets its printing temperature.')
    if not recipe['initial_bed_celsius'] in bed_targets:
        raise ValueError('Slice check failed: the bed never gets its first-layer temperature.')
    if not max_z >= recipe['model_dimensions_mm'][2] - 0.2:
        raise ValueError('Slice check failed: the G-code stops below the model height.')
    if recipe.get('chamber_celsius', 0)>0 and recipe['chamber_celsius'] not in chamber_targets:
        raise ValueError('Requested chamber heating is missing from the sliced file.')
    with path.open('rb') as stream:
        file_digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    return {'slice_checks_passed': True, 'quality': recipe.get('quality'), 'supports': recipe.get('supports'),
            'process_settings_verified': bool(effective), 'supports_generated': support_segments > 0,
            'support_extrusion_segments': support_segments, 'slicer_support_flag': plate_info.get('support_used') == 'true',
            'printer_profile': recipe['printer'], 'single_sliced_plate': True, 'filaments': [expected[index] for index in sorted(expected)], 'part_assignments_verified': True, 'extruding_xy_moves_checked': sum(segments.values()), 'per_tool_extrusion_segments': segments, 'all_extrusion_targets_inside_plate': True, 'max_extrusion_z_mm': max_z, 'bed_celsius': recipe['bed_celsius'], 'max_nozzle_celsius': max(nozzle_targets), 'initial_bed_celsius': recipe['initial_bed_celsius'], 'nozzle_targets_by_tool': {str(index): sorted(values) for index, values in nozzle_targets_by_tool.items()}, 'chamber_heating_disabled': recipe.get('chamber_celsius', 0) == 0, 'chamber_celsius': recipe.get('chamber_celsius', 0), 'chamber_command_targets': sorted(set(chamber_targets)), 'prediction_seconds': int(plate_info['prediction']), 'filament_mass_g': float(plate_info['weight']), 'file': path.name, 'sha256': file_digest, 'physical_print_tested': False, 'printer_commands': 0}
if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--file', type=Path, required=True)
    parser.add_argument('--recipe', type=Path, required=True)
    args = parser.parse_args()
    result = validate(args.file, json.loads(args.recipe.read_text(encoding='utf-8')))
    (args.file.parent / 'slice-validation.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result))
