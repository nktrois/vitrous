"""Optional access token for the HTTP API.

Without config/access-token in the data folder, nothing changes. With it, every
API and camera request needs the token (Authorization: Bearer) or the session
cookie the browser receives after signing in once.

    python3 -B access.py --create     create a token and print it once
    python3 -B access.py --show       print the current token
    python3 -B access.py --remove     go back to open loopback access

When Vitrous is configured for access from another device (ATELIER_PUBLIC_URL
or ATELIER_ALLOWED_HOSTS naming something other than localhost), a token is
created at startup if none exists. Removing it then only lasts until restart.
"""
import argparse
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import sys

COOKIE = 'vitrous_session'
SESSION_DAYS = 30


def token_path(data):
    return Path(data)/'config'/'access-token'


def read_token(data):
    try:
        value = token_path(data).read_text(encoding='ascii').strip()
    except (OSError, UnicodeError):
        return None
    return value if 32 <= len(value) <= 200 else None


def session_value(token):
    return hmac.new(token.encode(), b'vitrous browser session', hashlib.sha256).hexdigest()


def cookie_from(header):
    for part in (header or '').split(';'):
        name, _, value = part.strip().partition('=')
        if name == COOKIE:
            return value
    return ''


def authorised(token, headers):
    """True when the request carries the token or a session derived from it."""
    if token is None:
        return True
    bearer = headers.get('Authorization', '')
    if bearer.startswith('Bearer ') and hmac.compare_digest(bearer[7:].strip(), token):
        return True
    return hmac.compare_digest(cookie_from(headers.get('Cookie')), session_value(token))


def set_cookie(token, secure, embedded=False):
    # A dashboard on another origin can only send the cookie with SameSite=None, which browsers
    # accept over HTTPS only. CSRF tokens, Origin checks and frame-ancestors still apply.
    same_site = 'None' if embedded and secure else 'Strict'
    return (f'{COOKIE}={session_value(token)}; Path=/; HttpOnly; SameSite={same_site}; Max-Age={SESSION_DAYS*86400}'
            + ('; Secure' if secure else ''))


def write_token(data):
    path = token_path(data)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    temporary = path.with_suffix('.new')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='ascii') as stream:
        stream.write(token + '\n')
    os.replace(temporary, path)
    return token


def remote_access(allowed_hosts):
    return any(host not in ('localhost', '127.0.0.1') for host in allowed_hosts)


def ensure_for_remote(data, allowed_hosts, stream=sys.stderr):
    """Create a token when the app is meant to be reached from another device."""
    if not remote_access(allowed_hosts) or read_token(data):
        return False
    write_token(data)
    print('Remote access is configured, so an access token was created in ' + str(token_path(data)) + '.',
          file=stream, flush=True)
    print('Show it with: python3 -B access.py --show (Docker: docker compose exec app python3 -B access.py --show)',
          file=stream, flush=True)
    return True


def default_data():
    if os.environ.get('ATELIER_DATA'):
        return Path(os.environ['ATELIER_DATA'])
    if os.name == 'nt':
        return Path(os.environ.get('LOCALAPPDATA', Path.home()/'AppData/Local'))/'Vitrous/data'
    return Path(os.environ.get('XDG_DATA_HOME', Path.home()/'.local/share'))/'vitrous'


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--create', action='store_true', help='Create or replace the token; signs out every browser.')
    action.add_argument('--remove', action='store_true', help='Delete the token.')
    action.add_argument('--show', action='store_true', help='Print the current token.')
    action.add_argument('--status', action='store_true')
    parser.add_argument('--data', type=Path, default=None, help='Data folder (default: ATELIER_DATA or the launcher folder).')
    args = parser.parse_args()
    data = (args.data or default_data()).resolve()
    if args.create:
        print(write_token(data))
        print('Token saved in ' + str(token_path(data)) + '. Enter it once in each browser.', file=sys.stderr)
    elif args.show:
        token = read_token(data)
        if not token:
            print('No token in ' + str(token_path(data)) + '.', file=sys.stderr)
            return 1
        print(token)
    elif args.remove:
        token_path(data).unlink(missing_ok=True)
        print('Token removed. The API is open again to anything that reaches it.', file=sys.stderr)
    else:
        print('enabled' if read_token(data) else 'disabled')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
