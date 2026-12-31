"""Installation settings. Machine credentials belong in the private data volume."""
import ipaddress
import os
from pathlib import Path
import re
import urllib.parse
import urllib.request

VERSION = '0.3.0'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def local_opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def http_root(value, *, loopback=False):
    if not isinstance(value, str) or any(ord(c) <= 32 for c in value):
        raise ValueError('Invalid service URL.')
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme not in ('http', 'https') or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or parsed.path not in ('', '/')):
        raise ValueError('Use an HTTP(S) origin without credentials or a path.')
    if not re.fullmatch(r'[a-zA-Z0-9.-]+', parsed.hostname) or parsed.port == 0:
        raise ValueError('Invalid service host or port.')
    if loopback and parsed.hostname not in ('127.0.0.1', 'localhost'):
        raise ValueError('The control API and optional services must use loopback.')
    return value.rstrip('/')


def private_root(value):
    """Address of a model server on this machine, the local network or a Tailscale network.

    Some servers publish their API under a prefix, for example /inference. A trailing /v1 is
    accepted because most model servers show their address with it.
    """
    parsed = urllib.parse.urlsplit(value)
    path = re.sub(r'/v1$', '', parsed.path.rstrip('/'))
    if path and not re.fullmatch(r'(/[A-Za-z0-9][A-Za-z0-9._-]*){1,4}', path):
        raise ValueError('Invalid model server path.')
    origin = http_root(urllib.parse.urlunsplit(parsed._replace(path='')))
    host = urllib.parse.urlsplit(origin).hostname.lower()
    try:
        address = ipaddress.ip_address(host)
        private = address.is_private and not address.is_link_local or address in ipaddress.ip_network('100.64.0.0/10')
    except ValueError:
        private = '.' not in host or host.endswith(('.local', '.lan', '.home.arpa', '.internal', '.ts.net'))
    if not private:
        raise ValueError('The chat model must be on a private network.')
    return origin + path


def settings_from(environ):
    port = int(environ.get('ATELIER_PORT', '8771'))
    if not 1024 <= port <= 65535:
        raise ValueError('ATELIER_PORT must be between 1024 and 65535.')
    public = http_root(environ.get('ATELIER_PUBLIC_URL', f'http://localhost:{port}')) + '/'
    api = http_root(environ.get('ATELIER_API_URL', f'http://127.0.0.1:{port}'), loopback=True)
    embed = environ.get('ATELIER_EMBED_ORIGIN', '').strip()
    if embed:
        embed = http_root(embed)
    excluded = tuple(filter(None, (v.strip() for v in environ.get('ATELIER_OLLAMA_EXCLUDE', '').split(','))))
    if len(excluded) > 32 or any(len(v) > 160 or any(ord(c) <= 32 for c in v) for v in excluded):
        raise ValueError('Invalid local model exclusion list.')
    chat = environ.get('ATELIER_CHAT_URL', '').strip()
    chat_key = environ.get('ATELIER_CHAT_KEY', '').strip()
    if any(not 32 < ord(c) < 127 for c in chat_key):
        raise ValueError('Invalid ATELIER_CHAT_KEY.')
    hosts = {'localhost', '127.0.0.1', urllib.parse.urlsplit(public).hostname.lower()}
    for host in environ.get('ATELIER_ALLOWED_HOSTS', '').split(','):
        host = host.strip().lower()
        if host:
            if not re.fullmatch(r'[a-z0-9.-]+', host):
                raise ValueError('Allowed hosts are hostnames without ports.')
            hosts.add(host)
    return {
        'PORT': port, 'PUBLIC_URL': public, 'API_URL': api,
        'DATA': Path(environ.get('ATELIER_DATA', 'data')).expanduser().resolve(),
        'EMBED_ORIGIN': embed or None,
        'FRAME_ANCESTORS': "'self'" + (' ' + embed if embed else ''),
        'ALLOWED_HOSTS': frozenset(hosts),
        'EXCLUDED_MODELS': frozenset(excluded),
        'CHAT_URL': private_root(chat) if chat else None,
        'CHAT_MODEL': environ.get('ATELIER_CHAT_MODEL', '').strip() or None,
        'CHAT_KEY': chat_key or None,
        'UNVERIFIED_CONTROL': environ.get('ATELIER_UNVERIFIED_CONTROL', '') == '1',
        'LANGUAGE': 'en' if environ.get('ATELIER_LANGUAGE', '').lower().startswith('en') else 'fr',
        'LOCAL_SERVICES': {
            2586: http_root(environ.get('ATELIER_NTFY_URL', 'http://127.0.0.1:2586'), loopback=True),
            11434: http_root(environ.get('ATELIER_OLLAMA_URL', 'http://127.0.0.1:11434'), loopback=True),
        },
    }


globals().update(settings_from(os.environ))


def valid_host(raw):
    if not raw or any(ord(c) <= 32 for c in raw) or any(c in raw for c in '/\\?#@'):
        return False
    try:
        parsed = urllib.parse.urlsplit('//' + raw)
        return (parsed.hostname is not None and parsed.hostname.lower() in ALLOWED_HOSTS
                and parsed.port != 0 and parsed.path == '')
    except ValueError:
        return False
