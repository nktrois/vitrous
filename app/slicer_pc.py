"""Slicing on another computer: this server queues one step at a time, a worker beside OrcaSlicer runs it.

The worker calls in; the server never connects to it. Only the three steps below exist, and none reaches the printer.
"""
import json
import re
import threading
import time
import uuid

STEPS = ('atelier_slicer_stage', 'atelier_slicer_prepare', 'atelier_slicer_publish')
SEEN = 30
TIMEOUT = 900


class PcSlicer:
    def __init__(self):
        self.ready = threading.Condition()
        self.seen = 0
        self.task = None
        self.catalog = {'profiles': {}}

    def connected(self):
        return time.time() - self.seen < SEEN

    def call(self, name, arguments):
        """Same interface as preparation.Preparation; waits for the worker's answer."""
        if name not in STEPS:
            raise ValueError('Slicing step refused.')
        with self.ready:
            if not self.connected():
                raise ValueError('The slicing computer is offline.')
            if self.task:
                raise ValueError('Another slicing is running.')
            task = self.task = {'id': uuid.uuid4().hex, 'tool': name, 'arguments': arguments, 'leased': False, 'answer': None}
            deadline = time.time() + TIMEOUT
            try:
                while task['answer'] is None:
                    # Before the lease a silent worker means nobody took the step; after it, slicing may be long.
                    if time.time() > deadline or not task['leased'] and not self.connected():
                        raise ValueError('The slicing computer did not answer.')
                    self.ready.wait(1)
            finally:
                self.task = None
        if 'error' in task['answer']:
            raise ValueError(task['answer']['error'])
        return task['answer']['result']

    def worker(self, body):
        if not isinstance(body, dict):
            raise ValueError('Slicing worker request refused.')
        with self.ready:
            if body.get('action') == 'poll' and set(body) == {'action', 'profiles'}:
                self.catalog = {'profiles': self.profiles(body['profiles'])}
                self.seen = time.time()
                task = self.task
                if not task or task['leased']:
                    return {'task': None}
                task['leased'] = True
                return {'task': {key: task[key] for key in ('id', 'tool', 'arguments')}}
            if body.get('action') == 'complete' and set(body) in ({'action', 'id', 'result'}, {'action', 'id', 'error'}):
                self.seen = time.time()
                if not self.task or not self.task['leased'] or body['id'] != self.task['id']:
                    raise ValueError('Unknown or expired slicing step.')
                if 'error' in body:
                    if not isinstance(body['error'], str):
                        raise ValueError('Slicing worker request refused.')
                    self.task['answer'] = {'error': body['error'][:500] or 'Slicing failed.'}
                else:
                    if not isinstance(body['result'], dict) or len(json.dumps(body['result'])) > 256 * 1024:
                        raise ValueError('Slicing worker request refused.')
                    self.task['answer'] = {'result': body['result']}
                self.ready.notify_all()
                return {'accepted': True}
        raise ValueError('Slicing worker request refused.')

    @staticmethod
    def profiles(rows):
        if not isinstance(rows, dict) or len(rows) > 64:
            raise ValueError('Slicing profiles refused.')
        result = {}
        for key, row in rows.items():
            if (not re.fullmatch('[a-z0-9][a-z0-9-]{0,60}', key) or not isinstance(row, dict) or set(row) != {'family', 'name'}
                    or not all(isinstance(v, str) and 0 < len(v) <= 120 and v.isprintable() for v in row.values())):
                raise ValueError('Slicing profiles refused.')
            result[key] = {**row, 'enabled_for_preparation': True}
        return result
