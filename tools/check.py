"""Run the offline application suite, MCP contract and JavaScript syntax checks."""
import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'app'), str(ROOT / 'app/tests')]
# Endpoint protection can set this to an inaccessible named pipe on Windows.
os.environ.pop('SSLKEYLOGFILE', None)
for name in list(os.environ):
    if name.startswith('ATELIER_') or name == 'VITROUS_PREPARATION_DATA':
        del os.environ[name]
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
original_connect = socket.socket.connect
original_connect_ex = socket.socket.connect_ex
original_sendto = socket.socket.sendto


def loopback(address):
    if not isinstance(address, tuple) or address[0] not in ('127.0.0.1', '::1'):
        raise RuntimeError('Offline suite refused a non-loopback connection.')


def connect(sock, address):
    loopback(address)
    return original_connect(sock, address)


def connect_ex(sock, address):
    loopback(address)
    return original_connect_ex(sock, address)


def sendto(sock, *args):
    loopback(args[-1])
    return original_sendto(sock, *args)


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--release',action='store_true',help='Refuser aussi les regressions connues marquees en echec attendu.')
    args=parser.parse_args()
    with patch.object(socket.socket, 'connect', connect), patch.object(socket.socket, 'connect_ex', connect_ex), patch.object(socket.socket, 'sendto', sendto):
        suite = unittest.defaultTestLoader.discover(str(ROOT / 'app/tests'))
        result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    for path in sorted((ROOT / 'app/static').glob('*')):
        if path.suffix in ('.js', '.mjs'):
            subprocess.run(['node', '--check', str(path)], check=True)
    subprocess.run(['node', str(ROOT / 'tools/check_ui.mjs')], check=True)
    subprocess.run([sys.executable, '-B', str(ROOT / 'app/agents/server.py'), '--describe', '--read-only'], check=True, stdout=subprocess.DEVNULL)
    known=len(result.expectedFailures)
    print(f'{result.testsRun-known} passed scenarios; {known} known expected failure(s); JavaScript syntax and MCP discovery checked.')
    if args.release and known:
        print('Release blocked: known regression tests still fail.')
        raise SystemExit(2)
