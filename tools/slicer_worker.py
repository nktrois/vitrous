"""Slice for a Vitrous server that has no slicer, from the computer where OrcaSlicer is configured.

Uses an existing preparation folder (docs/PREPARATION.md): its server_url and token_file choose the server.
It calls the server, opens no port, and can only stage, prepare and publish. No printer command.
Run: python3 -B tools/slicer_worker.py --data PREPARATION_FOLDER
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from preparation import NoRedirect, Preparation  # noqa: E402
from slicer_pc import STEPS  # noqa: E402


def exchange(slicer, body):
    url, headers = slicer.connection()
    headers.update({'X-Atelier-CSRF': json.loads(slicer.request('/api/bootstrap'))['csrf'], 'Content-Type': 'application/json'})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    request = urllib.request.Request(url + '/api/slicer/worker', data=json.dumps(body).encode(), headers=headers)
    with opener.open(request, timeout=30) as response:
        return json.loads(response.read(1024 * 1024))


def cycle(slicer, send=exchange):
    profiles = {key: {'family': row['family'], 'name': row['name']} for key, row in slicer.catalog['profiles'].items()
                if row.get('enabled_for_preparation')}
    task = send(slicer, {'action': 'poll', 'profiles': profiles})['task']
    if not task:
        return False
    answer = {'action': 'complete', 'id': task['id']}
    try:
        if task['tool'] not in STEPS:
            raise ValueError('Slicing step refused.')
        answer['result'] = slicer.call(task['tool'], task['arguments'])
    except Exception as error:
        answer['error'] = str(error)[:500] if isinstance(error, ValueError) else 'Slicing failed: ' + type(error).__name__
    print(time.strftime('%H:%M:%S'), task['tool'], answer.get('error', 'ok'), flush=True)
    for attempt in range(5):
        try:
            send(slicer, answer)
            break
        except urllib.error.HTTPError:
            break
        except (OSError, ValueError):
            time.sleep(2)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--data', required=True, type=Path)
    slicer = Preparation(parser.parse_args().data)
    slicer.verify_engine()
    print('Slicing worker ready.', flush=True)
    offline = False
    while True:
        try:
            busy = cycle(slicer)
            if offline:
                print(time.strftime('%H:%M:%S'), 'Server reached again.', flush=True)
            offline = False
        except (OSError, ValueError) as error:
            if not offline:
                print(time.strftime('%H:%M:%S'), 'Server unavailable:', type(error).__name__, flush=True)
            offline, busy = True, False
        time.sleep(0.2 if busy else 10 if offline else 2)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
