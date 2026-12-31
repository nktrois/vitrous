"""Archive a checked preparation and register its file. Never command the printer."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import zipfile

from preparation_base import process_settings, QUALITIES
from preparation_core.model_codec import inspect
from preparation_core.validate_slice import validate
from storage import MAX_FILE, MAX_LIBRARY

MAX_IMPORT = MAX_FILE + 40 * 1024 * 1024
MAX_ARCHIVES = 10 * 1024 * 1024 * 1024


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def import_preparation(app, payload):
    root = app.data / 'print-preparations'
    if root.is_symlink():
        raise ValueError('Preparation archives cannot be a link.')
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Caller holds upload_lock; no two imports can create duplicate registrations.
    with tempfile.TemporaryDirectory(dir=root, prefix='.import-') as temporary:
        folder = Path(temporary)
        try:
            with zipfile.ZipFile(payload) as package:
                entries = package.infolist()
                names = {entry.filename for entry in entries}
                source_names = names & {'source.stl', 'source.3mf'}
                if len(entries) != 3 or len(source_names) != 1 or names != {'ready.3mf', 'recipe.json'} | source_names:
                    raise ValueError('Import requires ready.3mf, recipe.json and one source STL/3MF.')
                for entry in entries:
                    maximum = 65536 if entry.filename == 'recipe.json' else 32 * 1024 * 1024 if entry.filename.startswith('source.') else MAX_FILE
                    if (not 0 < entry.file_size <= maximum or entry.flag_bits & 1 or
                            entry.file_size > max(1, entry.compress_size) * 300 or
                            (entry.external_attr >> 16) & 0o170000 == 0o120000):
                        raise ValueError('Unsafe or oversized preparation member.')
                    with package.open(entry) as src, (folder / entry.filename).open('xb') as dst:
                        shutil.copyfileobj(src, dst, length=65536)
            recipe = json.loads((folder / 'recipe.json').read_text(encoding='utf-8'))
            quality, supports = recipe.get('quality'), recipe.get('supports')
            if quality not in QUALITIES or supports not in ('none', 'normal', 'tree'):
                raise ValueError('Unknown preparation quality or support choice.')
            declared = recipe.get('process_settings', {})
            expected = process_settings({'quality': quality, 'supports': supports,
                'support_on_build_plate_only': declared.get('support_on_build_plate_only') == '1'})
            if declared != expected or recipe.get('supports_enabled') is not (supports != 'none'):
                raise ValueError('Preparation process settings are inconsistent.')
            if recipe.get('hardware_launch_authorized') is not False or recipe.get('materials_confirmed') is not True:
                raise ValueError('Import cannot authorise a print.')
            source = folder / next(iter(source_names))
            model = inspect(source.read_bytes(), source.name)
            if model['sha256'] != recipe.get('source_sha256') or model['dimensions_mm'] != recipe.get('model_dimensions_mm'):
                raise ValueError('Preparation source does not match its recipe.')
            report = validate(folder / 'ready.3mf', recipe)
            (folder / 'validation.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
            hashes = {p.name: digest(p) for p in folder.iterdir()}
            identifier = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:32]
            archive = root / identifier
            if archive.exists():
                manifest = json.loads((archive / 'manifest.json').read_text(encoding='utf-8'))
                if archive.is_symlink() or manifest['hashes'] != hashes or any(digest(archive / name) != sha for name, sha in hashes.items()):
                    raise ValueError('Existing preparation archive changed.')
                if (archive / 'receipt.json').is_file():
                    receipt = json.loads((archive / 'receipt.json').read_text(encoding='utf-8'))
                    row, path = app.store.file(receipt['file_id'])
                    if digest(path) != hashes['ready.3mf']:
                        raise ValueError('Published library file changed.')
                    return {**receipt, 'already_imported': True}
            folders = [p for p in root.iterdir() if p.is_dir() and not p.name.startswith('.')]
            if len(folders) >= 1000 or sum(p.stat().st_size for p in root.rglob('*') if p.is_file()) + sum(p.stat().st_size for p in folder.iterdir()) > MAX_ARCHIVES:
                raise ValueError('Preparation archive storage limit reached.')
            if not archive.exists():
                (folder / 'manifest.json').write_text(json.dumps({'hashes': hashes}, indent=2) + '\n', encoding='utf-8')
                folder.rename(archive)
            with app.store.db() as db:
                row = db.execute('SELECT f.id FROM files f LEFT JOIN annotations a ON a.file_id=f.id WHERE f.sha256=? AND a.deleted IS NULL LIMIT 1', (hashes['ready.3mf'],)).fetchone()
            if row:
                file_id = row['id']
            else:
                if app.store.usage()['bytes'] + (archive / 'ready.3mf').stat().st_size > MAX_LIBRARY:
                    raise ValueError('Library storage limit reached; preparation archive retained.')
                pending = app.store.files / ('prepare-' + identifier + '.part')
                try:
                    shutil.copyfile(archive / 'ready.3mf', pending)
                    file_id = app.store.register(pending, 'prepared-' + identifier[:8] + '-' + quality + '-' + supports + '.3mf')
                finally:
                    pending.unlink(missing_ok=True)
            receipt = {'file_id': file_id, 'id': file_id, 'archive_id': identifier, 'sha256': hashes['ready.3mf'],
                       'quality': quality, 'supports': supports, 'supports_generated': report['supports_generated'],
                       'archived': True, 'printer_commands': 0, 'queued': False}
            (archive / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
            return receipt
        except (zipfile.BadZipFile, KeyError, TypeError) as error:
            raise ValueError('Invalid preparation archive.') from None
