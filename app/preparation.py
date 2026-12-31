"""Portable slicing companion. Operator configuration is never a tool argument."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import access
import runtime
from preparation_base import Preparation as Base, QUALITIES, check
from preparation_core.model_codec import inspect
from preparation_core.validate_slice import validate

ASSETS = Path(__file__).resolve().parent / 'preparation_core'
CATALOG = json.loads((ASSETS / 'catalog-template.json').read_text(encoding='utf-8'))
ID = {'type': 'string', 'pattern': '^[a-f0-9]{32}$'}
RUN = {'type': 'string', 'pattern': '^[a-z0-9][a-z0-9_-]{1,60}$'}
MODEL = {'type': 'string', 'maxLength': 160}
ASSIGNMENT = {'type': 'object', 'properties': {
    'part_id': {'type': 'string', 'pattern': '^part-[0-9]{3}$'},
    'slot': {'type': 'integer', 'minimum': 1, 'maximum': 4},
    'profile': {'type': 'string', 'enum': list(CATALOG['profiles'])},
    'color': {'type': 'string', 'pattern': '^#[A-Fa-f0-9]{6}$'}},
    'required': ['part_id', 'slot', 'profile', 'color'], 'additionalProperties': False}


def tool(name, description, properties, required=(), read_only=False):
    return {'name': name, 'description': description,
            'inputSchema': {'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False},
            'annotations': {'readOnlyHint': read_only, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False}}


TOOLS = [
    tool('atelier_slicer_catalog', 'Read installed slicing profiles and independent quality/support choices. Works without a slicer; configured=false means operator setup is required. Creator 5 Pro only. No printer command.', {}, read_only=True),
    tool('atelier_slicer_stage', 'Download an unsliced library STL/3MF to the companion incoming folder, using a real file_id. No arbitrary URL or path.', {'file_id': ID}, ['file_id']),
    tool('atelier_slicer_inspect', 'Inspect dimensions and part identifiers of a model already in incoming. Never execute CAD or project scripts.', {'model': MODEL}, ['model'], True),
    tool('atelier_slicer_prepare', 'Slice with independent quality (standard/fine/strong) and supports (none/normal/tree). Assign every part to a real material slot and grade. Verify the generated file and record the recipe. Never print. Unqualified polymer mixtures are refused.', {
        'request_id': RUN, 'model': MODEL,
        'quality': {'type': 'string', 'enum': list(QUALITIES)},
        'supports': {'type': 'string', 'enum': ['none', 'normal', 'tree']},
        'support_on_build_plate_only': {'type': 'boolean'},
        'materials_confirmed': {'type': 'boolean', 'const': True},
        'assignments': {'type': 'array', 'minItems': 1, 'maxItems': 64, 'items': ASSIGNMENT}},
        ['request_id', 'model', 'quality', 'supports', 'materials_confirmed', 'assignments']),
    tool('atelier_slicer_publish', 'Import a checked preparation and archive its source, recipe and validation in Vitrous. Returns the real library file_id. Does not queue, start or heat anything.', {'run_id': RUN}, ['run_id']),
]


def default_root():
    return Path(os.environ.get('VITROUS_PREPARATION_DATA', access.default_data() / 'preparation')).resolve()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Preparation transport refused a redirect.')


class Preparation(Base):
    def __init__(self, root=None):
        self.root = Path(root).resolve() if root is not None else default_root()
        self.catalog = json.loads(json.dumps(CATALOG))
        self.engine = {}
        self.manifest = {}
        if (self.root / 'engine.json').is_file():
            self.engine = self.read_json('engine.json')
            self.manifest = self.read_json('profiles-manifest.json')
            for key, value in self.catalog['profiles'].items():
                value['file_sha256'] = self.manifest[key + '.json']

    def read_json(self, name):
        path = self.root / name
        if path.is_symlink() or path.stat().st_size > 256 * 1024:
            raise ValueError('Preparation configuration is invalid.')
        return json.loads(path.read_text(encoding='utf-8'))

    def verify_engine(self):
        if not self.engine:
            raise ValueError('Slicing is not configured. Follow docs/PREPARATION.md; a start option cannot add supports to existing G-code.')
        executable = Path(self.engine['executable'])
        hashes = self.engine['engine_hashes']
        if executable.name not in hashes or not hashes:
            raise ValueError('The slicing engine is not pinned.')
        for name, expected in hashes.items():
            if Path(name).name != name or not re.fullmatch('[a-f0-9]{64}', expected):
                raise ValueError('Invalid engine pin.')
            with (executable.parent / name).open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
                    raise ValueError('The slicing engine changed. Operator review is required.')

    def describe(self):
        public = json.loads(json.dumps(self.catalog))
        for row in public['profiles'].values():
            row.pop('file_sha256', None)
        public.update(configured=bool(self.engine),
                      qualities={key: {'layer_mm': float(value['layer_height']),
                                       'walls': int(value['wall_loops']), 'infill': value['sparse_infill_density']}
                                 for key, value in QUALITIES.items()},
                      supports=['none', 'normal', 'tree'], quality_and_supports_independent=True,
                      preparation_only=True, validation='Engine and profile hashes checked at preparation time.')
        public.pop('processes', None)
        if not self.engine:
            public['next_step'] = ('No slicer is installed with this server. If another Vitrous MCP entry offers '
                                   'atelier_slicer_prepare (a preparation companion), slice there; otherwise follow docs/PREPARATION.md.')
        return public

    def connection(self):
        # Fixed by the operator. The model cannot select an endpoint or token file.
        url = self.engine.get('server_url', runtime.API_URL)
        url = runtime.http_root(url)
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != 'https' and parsed.hostname not in ('localhost', '127.0.0.1'):
            raise ValueError('Use HTTPS for the remote Vitrous server, or an existing loopback tunnel.')
        headers = {}
        token_file = self.engine.get('token_file')
        if token_file:
            value = Path(token_file).read_text(encoding='ascii').strip()
            if not 32 <= len(value) <= 200:
                raise ValueError('Invalid access token file.')
            headers['Authorization'] = 'Bearer ' + value
        elif url == runtime.API_URL:
            import agent
            headers.update(agent.Bridge().auth())
        return url, headers

    def request(self, path, maximum=4 * 1024 * 1024, payload=None):
        if not (path in ('/api/files', '/api/bootstrap', '/api/preparations/import') or
                re.fullmatch('/api/download/[a-f0-9]{32}', path)):
            raise ValueError('Preparation resource refused.')
        url, headers = self.connection()
        if payload is not None:
            headers.update({'X-Atelier-CSRF': json.loads(self.request('/api/bootstrap'))['csrf'],
                            'Content-Type': 'application/zip', 'Content-Length': str(payload.stat().st_size)})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        try:
            if payload is None:
                request = urllib.request.Request(url + path, headers=headers)
                for attempt in range(2):
                    try:
                        with opener.open(request, timeout=180) as response:
                            raw = response.read(maximum + 1)
                        break
                    except urllib.error.HTTPError:
                        raise
                    except OSError:
                        # Reading twice is harmless; an import is never repeated.
                        if attempt:
                            raise
            else:
                with payload.open('rb') as stream:
                    request = urllib.request.Request(url + path, data=stream, headers=headers)
                    with opener.open(request, timeout=900) as response:
                        raw = response.read(maximum + 1)
            if len(raw) > maximum:
                raise ValueError('Preparation response too large.')
            return raw
        except urllib.error.HTTPError as error:
            if error.code in (400, 409):
                try:
                    message = json.loads(error.read(65536)).get('error', '')
                except ValueError:
                    message = ''
                if message:
                    raise ValueError(str(message)[:300]) from None
            raise ValueError(f'Vitrous import unavailable or refused (HTTP {error.code}). Check the server and access token; no print was started.') from None

    def stage(self, file_id):
        rows = json.loads(self.request('/api/files'))['files']
        row = next((row for row in rows if row['id'] == file_id), None)
        if not row or row['size'] > 32 * 1024 * 1024 or row['info']['sliced']:
            raise ValueError('Choose an unsliced STL/3MF of at most 32 MiB.')
        suffix = Path(row['name']).suffix.lower()
        if suffix not in ('.stl', '.3mf'):
            raise ValueError('Use an STL or an assembled core 3MF.')
        raw = self.request('/api/download/' + file_id, 32 * 1024 * 1024)
        if hashlib.sha256(raw).hexdigest() != row['sha256']:
            raise ValueError('The library source changed during download.')
        name = 'library-' + file_id + suffix
        result = inspect(raw, name)
        folder = self.root / 'incoming'
        folder.mkdir(parents=True, exist_ok=True)
        if folder.is_symlink():
            raise ValueError('The incoming folder cannot be a link.')
        target = folder / name
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw)
        try:
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        return {**result, 'model': name, 'printer_commands': 0}

    def publish(self, run_id):
        folder = self.run_path(run_id)
        result = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
        recipe = json.loads((folder / 'recipe.json').read_text(encoding='utf-8'))
        artifact = folder / 'ready.3mf'
        if hashlib.sha256(artifact.read_bytes()).hexdigest() != result['sha256']:
            raise ValueError('Prepared file changed.')
        validate(artifact, recipe)
        sources = list(folder.glob('source.*'))
        if len(sources) != 1 or hashlib.sha256(sources[0].read_bytes()).hexdigest() != recipe['source_sha256']:
            raise ValueError('Prepared source changed.')
        with tempfile.TemporaryDirectory(dir=folder) as temporary:
            archive = Path(temporary) / 'preparation.zip'
            with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_STORED) as package:
                for path in (artifact, sources[0], folder / 'recipe.json'):
                    if path.is_symlink():
                        raise ValueError('Preparation links are refused.')
                    package.write(path, path.name)
            response = json.loads(self.request('/api/preparations/import', payload=archive))
        (folder / 'published.json').write_text(json.dumps(response, indent=2) + '\n', encoding='utf-8')
        return response

    def call(self, name, arguments):
        selected = next((item for item in TOOLS if item['name'] == name), None)
        if selected is None:
            raise ValueError('Unknown preparation tool.')
        check(arguments, selected['inputSchema'])
        try:
            if name == 'atelier_slicer_catalog':
                return self.describe()
            if name == 'atelier_slicer_stage':
                return self.stage(arguments['file_id'])
            if name == 'atelier_slicer_inspect':
                path = self.incoming(arguments['model'])
                return inspect(path.read_bytes(), path.name)
            if name == 'atelier_slicer_prepare':
                self.verify_engine()
                return self.prepare(arguments)
            if name == 'atelier_slicer_publish':
                return self.publish(arguments['run_id'])
        except (OSError, KeyError, TypeError, zipfile.BadZipFile, subprocess.TimeoutExpired):
            raise ValueError('Preparation unavailable or invalid. Inspect the private local files; no printer command was sent.') from None
