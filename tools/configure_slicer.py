"""Configure an external OrcaSlicer 2.5.2 installation; no printing or network discovery."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from preparation import ASSETS, default_root
import runtime

WINDOWS_HASHES = {
    'orca-slicer.exe': 'b78144536d0fee9f2832d08e8afacc16081bba24adf5cd1312d336f5e5253da4',
    'OrcaSlicer.dll': 'c9e6054f6ea27bb08ff8d9ad250c5d72c0920c31ced8d5b00614731d4900dfd4',
}


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def resolve_profiles(documents, targets):
    def resolve(name, seen=()):
        if name in seen or len(seen) > 16:
            raise ValueError('Cyclic profile inheritance.')
        child = documents[name]
        parent = child.get('inherits')
        result = {}
        if parent:
            candidates = [p for p in documents if Path(p).stem == parent]
            vendor = Path(name).parts[2]
            preferred = [p for p in candidates if Path(p).parts[2] == vendor]
            if not preferred:
                preferred = [p for p in candidates if Path(p).parts[2] == 'OrcaFilamentLibrary']
            if len(preferred) != 1:
                raise ValueError('Inherited profile is missing or ambiguous.')
            result.update(resolve(preferred[0], seen + (name,)))
        result.update(child)
        result.pop('inherits', None)
        return result
    return {target: resolve(source) for target, source in targets.items()}


def configure(args):
    destination = args.data.resolve()
    if destination.exists() and (destination / 'engine.json').exists():
        raise ValueError('Already configured. Keep the existing setup or choose a new preparation data folder.')
    executable = args.executable.resolve(strict=True)
    hashes = WINDOWS_HASHES if os.name == 'nt' else {executable.name: args.engine_sha256 or ''}
    if os.name == 'nt' and executable.name != 'orca-slicer.exe':
        raise ValueError('Use the official OrcaSlicer 2.5.2 portable Windows executable.')
    for name, expected in hashes.items():
        if len(expected) != 64 or digest(executable.parent / name) != expected:
            raise ValueError('Engine checksum does not match. Obtain the pinned release from its official source.')
    server = runtime.http_root(args.server_url)
    if not server.startswith('https:') and urllib.parse.urlsplit(server).hostname not in ('localhost', '127.0.0.1'):
        raise ValueError('Remote access requires HTTPS; otherwise use a loopback tunnel.')
    sources = json.loads((ASSETS / 'profile-sources.json').read_text(encoding='utf-8'))
    documents = {}
    for name, expected in sources['files'].items():
        if args.profile_root:
            raw = (args.profile_root / name.removeprefix('resources/profiles/')).read_bytes()
        else:
            url = 'https://raw.githubusercontent.com/OrcaSlicer/OrcaSlicer/' + sources['version'] + '/' + urllib.parse.quote(name, safe='/')
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), runtime.NoRedirect())
            with opener.open(url, timeout=30) as response:
                raw = response.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024 or hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError('Official profile checksum does not match.')
        documents[name] = json.loads(raw)
    flattened = resolve_profiles(documents, sources['targets'])
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    if destination.is_symlink():
        raise ValueError('Preparation data cannot be a link.')
    with tempfile.TemporaryDirectory(dir=destination, prefix='.setup-') as temporary:
        staging = Path(temporary)
        profiles = staging / 'profiles'
        profiles.mkdir()
        manifest = {}
        for name, data in flattened.items():
            path = profiles / name
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            manifest[name] = digest(path)
        config = {'version': 1, 'slicer': 'OrcaSlicer 2.5.2', 'executable': str(executable),
                  'engine_hashes': hashes, 'server_url': server}
        if args.token_file:
            config['token_file'] = str(args.token_file.resolve(strict=True))
        if (destination / 'profiles').exists():
            raise ValueError('Profiles already exist; choose a new data folder.')
        profiles.rename(destination / 'profiles')
        (destination / 'profiles-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        (destination / 'incoming').mkdir(exist_ok=True)
        (destination / 'runs').mkdir(exist_ok=True)
        # Commit marker last: an interrupted setup is never described as configured.
        (destination / 'engine.json').write_text(json.dumps(config, indent=2) + '\n', encoding='utf-8')
    return {'configured': True, 'profiles': len(flattened), 'quality_and_supports_independent': True, 'printer_commands': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--data', type=Path, default=default_root())
    profiles = parser.add_mutually_exclusive_group(required=True)
    profiles.add_argument('--profile-root', type=Path, help='Official resources/profiles directory.')
    profiles.add_argument('--download-profiles', action='store_true', help='Fetch only the fixed, checksum-verified upstream profiles.')
    parser.add_argument('--server-url', default=runtime.API_URL)
    parser.add_argument('--token-file', type=Path, help='Operator-owned token file; its value is never displayed.')
    parser.add_argument('--engine-sha256', help='Linux: checksum independently verified by the operator. Windows uses fixed release pins.')
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(configure(args)))
    except (OSError, ValueError, KeyError):
        print('Slicer setup refused or incomplete. Check the official release, profile folder and private configuration. No printer command was sent.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
