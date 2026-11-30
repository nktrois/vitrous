"""Bounded preparation implementation. No printer command is issued here."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
from preparation_core.model_codec import inspect, write_stl
from preparation_core.validate_slice import validate


QUALITIES = {
    'standard': {'layer_height': '0.20', 'wall_loops': '3', 'sparse_infill_density': '15%', 'outer_wall_speed': '40', 'top_surface_speed': '40'},
    'fine': {'layer_height': '0.12', 'wall_loops': '3', 'sparse_infill_density': '15%', 'outer_wall_speed': '30', 'top_surface_speed': '30'},
    'strong': {'layer_height': '0.20', 'wall_loops': '5', 'sparse_infill_density': '40%', 'outer_wall_speed': '40', 'top_surface_speed': '40'},
}


def process_settings(args):
    quality, supports = args['quality'], args['supports']
    settings = {'curr_bed_type': 'Textured PEI Plate', 'inner_wall_speed': '100',
                'sparse_infill_speed': '120', 'initial_layer_speed': '25', 'initial_layer_infill_speed': '35',
                'initial_layer_print_height': '0.20', 'wipe_tower_x': ['200'], 'wipe_tower_y': ['25'],
                'prime_tower_width': '40', 'prime_tower_brim_width': '10', 'enable_support': '0' if supports == 'none' else '1',
                'support_type': 'tree(auto)' if supports == 'tree' else 'normal(auto)',
                'support_on_build_plate_only': '1' if args.get('support_on_build_plate_only', False) else '0',
                'support_top_z_distance': QUALITIES[quality]['layer_height'],
                'support_bottom_z_distance': QUALITIES[quality]['layer_height']}
    return {**settings, **QUALITIES[quality]}


def check(value, schema):
    kind = schema['type']
    if not {'object': isinstance(value, dict), 'string': isinstance(value, str), 'array': isinstance(value, list), 'integer': isinstance(value, int) and (not isinstance(value, bool)), 'boolean': isinstance(value, bool)}.get(kind):
        raise ValueError('Type d’argument incorrect.')
    if 'const' in schema:
        if not value == schema['const']:
            raise ValueError('Confirmation des matières manquante.')
    if 'enum' in schema:
        if not value in schema['enum']:
            raise ValueError('Profil ou processus non autorisé.')
    if kind == 'object':
        if not (not set(value) - set(schema['properties']) and (not set(schema.get('required', [])) - set(value))):
            raise ValueError('Arguments manquants ou inconnus.')
        for key, child in value.items():
            check(child, schema['properties'][key])
    if kind == 'array':
        if not schema.get('minItems', 0) <= len(value) <= schema.get('maxItems', 64):
            raise ValueError('Preparation refused: wrong number of assignments (1 to 64).')
        for child in value:
            check(child, schema['items'])
    if kind == 'string':
        if not len(value) <= schema.get('maxLength', 1000):
            raise ValueError('Preparation refused: text too long.')
        if 'pattern' in schema:
            if not re.fullmatch(schema['pattern'], value):
                raise ValueError('Identifiant incorrect.')
    if kind == 'integer':
        if not schema.get('minimum', 0) <= value <= schema.get('maximum', 4):
            raise ValueError('Preparation refused: value out of range.')

def mixed_recipe(catalog, families, chambers):
    """The catalogue recipe that allows exactly these polymer families together, if any."""
    for recipe in catalog.get('qualified_mixed_recipes', []):
        if set(recipe['families']) == set(families) and (chambers == {recipe['chamber_celsius']} or recipe.get('chamber_override')):
            return recipe
    return None


def align_chamber(profile):
    """Make OrcaSlicer 2.5.2 apply the material's chamber target.

    The official Flashforge profiles carry two keys that disagree (inherited chamber_temperatures 0,
    material chamber_temperature 60 for ASA/ABS). OrcaSlicer reads the plural one, so the ASA files
    sliced before this fix asked for no chamber heat at all.
    """
    if 'chamber_temperature' in profile:
        profile['chamber_temperatures'] = list(profile['chamber_temperature'])
    return profile


class Preparation:
    def incoming(self, name):
        relative = PurePosixPath(name)
        if not (not relative.is_absolute() and len(relative.parts) <= 3 and all((re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,100}', part) for part in relative.parts))):
            raise ValueError('Preparation refused: model: give a file name from the incoming folder, without a path.')
        path = self.root / 'incoming' / name
        if not (path.resolve().is_relative_to((self.root / 'incoming').resolve()) and (not path.is_symlink())):
            raise ValueError('Preparation refused: model: the file must stay inside the incoming folder.')
        if not (path.is_file() and path.suffix.lower() in ('.stl', '.3mf')):
            recent = sorted((item for item in (self.root / 'incoming').glob('*') if item.is_file() and item.suffix.lower() in ('.stl', '.3mf')),
                            key=lambda item: item.stat().st_mtime, reverse=True)[:8]
            raise ValueError('Preparation refused: model: no such STL or 3MF in the incoming folder. After atelier_slicer_stage, '
                             'pass the "filename" it returned (library-<file_id>.3mf), not the library name. '
                             'Most recent incoming files: ' + (', '.join(item.name for item in recent) or 'none') + '.')
        return path
    
    def run_path(self, identifier):
        if not re.fullmatch('[a-z0-9][a-z0-9_-]{1,60}', identifier):
            raise ValueError('Preparation refused: run_id: lowercase letters, digits, "-" or "_", 2 to 61 characters.')
        path = self.root / 'runs' / ('run-' + identifier)
        if not (path.resolve().is_relative_to((self.root / 'runs').resolve()) and (not path.is_symlink())):
            raise ValueError('Preparation refused: run_id: unknown preparation.')
        return path
    
    def profile(self, identifier):
        if not (identifier in self.catalog['profiles'] and self.catalog['profiles'][identifier]['enabled_for_preparation']):
            raise ValueError('Preparation refused: profile: not an enabled preparation profile; read atelier_slicer_catalog.')
        path = self.root / 'profiles' / (identifier + '.json')
        expected = self.catalog['profiles'][identifier]['file_sha256']
        if not hashlib.sha256(path.read_bytes()).hexdigest() == expected:
            raise ValueError('Profil modifié : maintenance requise.')
        return json.loads(path.read_text(encoding='utf-8'))
    
    def prepare(self, args):
        path = self.incoming(args['model'])
        data = path.read_bytes()
        model = inspect(data, path.name, True)
        assignments = {row['part_id']: row for row in args['assignments']}
        if not (len(assignments) == len(args['assignments']) and set(assignments) == {part['part_id'] for part in model['parts']}):
            raise ValueError('Attribuer chaque partie exactement une fois.')
        by_slot = {}
        for row in assignments.values():
            if row['slot'] in by_slot:
                if not all((row[key] == by_slot[row['slot']][key] for key in ('profile', 'color'))):
                    raise ValueError('Un emplacement ne peut contenir deux grades/couleurs.')
            by_slot[row['slot']] = row
        selected = {slot: self.profile(row['profile']) for slot, row in by_slot.items()}
        families = {value['filament_type'][0] for value in selected.values()}
        beds = {float(value['textured_plate_temp'][0]) for value in selected.values()}
        initial_beds = {float(value['textured_plate_temp_initial_layer'][0]) for value in selected.values()}
        chambers = {float(value.get('chamber_temperature', ['0'])[0]) for value in selected.values()}
        mix = mixed_recipe(self.catalog, families, chambers) if len(families) > 1 else None
        if mix:
            # A qualified mixture prints every material on one shared plate target.
            for value in selected.values():
                value['textured_plate_temp'] = [str(int(mix['bed_celsius']))]
                value['textured_plate_temp_initial_layer'] = [str(int(mix['initial_bed_celsius']))]
                if mix.get('chamber_override'):
                    # The recipe sets the chamber for every material, e.g. no heat when PLA shares the print.
                    value['chamber_temperature'] = [str(int(mix['chamber_celsius']))]
                    if 'activate_chamber_temp_control' in value:
                        value['activate_chamber_temp_control'] = ['1' if mix['chamber_celsius'] > 0 else '0']
            beds, initial_beds = {mix['bed_celsius']}, {mix['initial_bed_celsius']}
            chambers = {mix['chamber_celsius']}
        if len(families) > 1 and not mix or len(beds) > 1 or len(initial_beds) > 1 or (len(chambers) > 1):
            return {'prepared': False, 'qualification_required': True, 'families': sorted(families), 'reason': 'Recette de mélange/plateau/chambre non qualifiée. Préparer une compatibilité documentée et des essais avant de l’ajouter au catalogue.', 'printer_commands': 0}
        if not max(chambers) <= 65:
            raise ValueError('Preparation refused: the material asks for more than 65 °C of chamber heat.')
        folder = self.run_path(args['request_id'])
        # A changed profile or engine must never silently reuse an older preparation.
        fingerprint = hashlib.sha256(json.dumps({'arguments': args, 'model_sha256': model['sha256'],
            'profiles': self.manifest, 'engine': self.engine['engine_hashes'], 'preparation_version': 1}, sort_keys=True).encode()).hexdigest()
        if (folder / 'result.json').exists():
            result = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
            if not (result['request_fingerprint'] == fingerprint and hashlib.sha256((folder / 'ready.3mf').read_bytes()).hexdigest() == result['sha256']):
                raise ValueError('Preparation refused: this preparation changed since it was checked; prepare it again.')
            return result
        if not not folder.exists():
            raise ValueError('Préparation interrompue : utiliser un nouvel identifiant après contrôle.')
        folder.mkdir(parents=True)
        (folder / ('source' + path.suffix.lower())).write_bytes(data)
        engine = json.loads((self.root / 'engine.json').read_text(encoding='utf-8'))
        exe = Path(engine['executable'])
        for name, expected in engine['engine_hashes'].items():
            with (exe.parent / name).open('rb') as stream:
                if not hashlib.file_digest(stream, 'sha256').hexdigest() == expected:
                    raise ValueError('Trancheur modifié : maintenance requise.')
        provenance = json.loads((self.root / 'profiles-manifest.json').read_text(encoding='utf-8'))
        for name in ('machine.json', 'process.json'):
            source = self.root / 'profiles' / name
            if not hashlib.sha256(source.read_bytes()).hexdigest() == provenance[name]:
                raise ValueError('Preparation refused: a slicer profile changed since setup; rerun tools/configure_slicer.py.')
            shutil.copy2(source, folder / name)
        process = json.loads((folder / 'process.json').read_text(encoding='utf-8'))
        process_id = args['quality'] + '-' + args['supports']
        effective = process_settings(args)
        process.update({'name': 'Vitrous ' + process_id, **effective})
        (folder / 'process.json').write_text(json.dumps(process, indent=2) + '\n', encoding='utf-8')
        first_slot = min(selected)
        filaments = []
        for slot in range(1, 5):
            value = dict(selected.get(slot, selected[first_slot]))
            colour = by_slot[slot]['color'] if slot in by_slot else '#808080'
            value.update({'name': 'Vitrous slot ' + str(slot) + ' ' + value['name'], 'from': 'user', 'filament_colour': [colour]})
            value['filament_settings_id'] = [value['name']]
            align_chamber(value)
            (folder / ('filament-' + str(slot) + '.json')).write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
            if slot in selected:
                filaments.append({'tool': slot - 1, 'slot': slot, 'label': self.catalog['profiles'][by_slot[slot]['profile']]['name'], 'material': value['filament_type'][0], 'color': colour, 'initial_temperature': value['nozzle_temperature_initial_layer'], 'temperature': value['nozzle_temperature']})
        low, high = (model['bounds_min_mm'], model['bounds_max_mm'])
        move = [128 - (low[0] + high[0]) / 2, 128 - (low[1] + high[1]) / 2, -low[2]]
        objects = []
        part_filaments = {}
        for part in model['parts']:
            name = part['part_id'] + '.stl'
            write_stl(folder / name, part['vertices'], part['faces'])
            assignment = assignments[part['part_id']]
            part_filaments[name] = assignment['slot']
            objects.append({'path': str(folder / name), 'count': 1, 'filaments': [assignment['slot']], 'assemble_index': [1], 'pos_x': [move[0]], 'pos_y': [move[1]], 'pos_z': [move[2]]})
        assembly = {'plates': [{'plate_name': args['request_id'], 'need_arrange': False, 'objects': objects}]}
        (folder / 'assembly.json').write_text(json.dumps(assembly, indent=2) + '\n', encoding='utf-8')
        recipe = {'printer': self.catalog['printer'], 'model_dimensions_mm': model['dimensions_mm'],
                  'filaments': filaments, 'part_filaments': part_filaments,
                  'layer_mm': float(effective['layer_height']), 'quality': args['quality'],
                  'supports': args['supports'], 'process_settings': effective,
                  'bed_celsius': next(iter(beds)), 'initial_bed_celsius': next(iter(initial_beds)),
                  'chamber_celsius': next(iter(chambers)), 'supports_enabled': args['supports'] != 'none',
                  'source_sha256': model['sha256'], 'materials_confirmed': True, 'hardware_launch_authorized': False}
        (folder / 'recipe.json').write_text(json.dumps(recipe, indent=2) + '\n', encoding='utf-8')
        data_dir = folder / 'slicer-data'
        data_dir.mkdir()
        environment = dict(os.environ)
        environment['APPDATA'] = str(data_dir)
        environment['LOCALAPPDATA'] = str(data_dir)
        environment['XDG_CONFIG_HOME'] = str(data_dir)
        environment['XDG_CACHE_HOME'] = str(data_dir / 'cache')
        environment['TBB_NUM_THREADS'] = '4'
        command = [str(exe), '--datadir', str(data_dir), '--debug', '3', '--logfile', str(folder / 'slicer.log'), '--load-settings', str(folder / 'machine.json') + ';' + str(folder / 'process.json'), '--load-filaments', ';'.join((str(folder / ('filament-' + str(slot) + '.json')) for slot in range(1, 5))), '--load-assemble-list', str(folder / 'assembly.json'), '--slice', '0', '--outputdir', str(folder), '--export-3mf', 'ready.3mf']
        startup = None
        if os.name == 'nt':
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = 0
        completed = subprocess.run(command, env=environment, capture_output=True, timeout=300, startupinfo=startup)
        if not (completed.returncode == 0 and (folder / 'ready.3mf').exists()):
            raise ValueError('Tranchage refusé ; voir le journal local, aucune impression lancée.')
        result = validate(folder / 'ready.3mf', recipe)
        result.update({'run_id': args['request_id'], 'request_fingerprint': fingerprint,
                       'source_sha256': model['sha256'], 'process_id': process_id,
                       'quality': args['quality'], 'supports': args['supports'],
                       'model_dimensions_mm': model['dimensions_mm'], 'printer_commands': 0,
                       'next_step': 'atelier_slicer_publish, then physical checks and atelier_print only on explicit request.'})
        if mix:
            result['mixed_recipe'] = {key: mix[key] for key in ('id', 'bed_celsius', 'chamber_celsius', 'physical_qualification', 'note')}
        result = json.loads(json.dumps(result))
        (folder / 'result.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        return result
