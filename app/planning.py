"""Preparation allowances from observed starts; slicer time is a separate estimate.

No thermal simulation or promise of a finish deadline. Missing or colder-context
measurements stay unknown; the owner may supply a preparation allowance instead.
"""
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import time
import zipfile


def finite(value, low=0, high=1e9):
    return type(value) in (int, float) and math.isfinite(value) and low <= value <= high


def allowance(value):
    if value is None or value == '':
        return None
    if not finite(value, 0, 120):
        raise ValueError('Choisis une marge de préparation entre 0 et 120 minutes.')
    return math.ceil(value * 60)


def thermal_relation(current, previous):
    if not current or set(current) != set(previous):
        return None
    tolerances = {'bed': 10, 'chamber': 3}
    if not all(finite(v, 0, 400) for v in (*current.values(), *previous.values())):
        return None
    if all(abs(current[k] - previous[k]) <= tolerances.get(k, 30) for k in current):
        return 'similar'
    if all(current[k] >= previous[k] - tolerances.get(k, 30) for k in current):
        return 'warmer'
    return None


def estimate(slicer_seconds, current, records, preparation_minutes=None):
    chosen = allowance(preparation_minutes)
    similar, warmer = [], []
    for record in records:
        relation = thermal_relation(current, record['temperatures'])
        if relation == 'similar':
            similar.append(record)
        elif relation == 'warmer':
            warmer.append(record)
    selected = similar or warmer
    low = high = None
    method = 'unknown'
    if selected:
        method = 'observed-similar' if similar else 'observed-warmer'
        # A prudence margin, not a statistical confidence interval. A warmer start
        # can be faster, but one cold-ish run cannot identify the calibration time.
        low = max(0, math.floor(min(r['lower_seconds'] for r in selected) * .8 - 60)) if similar else 0
        high = math.ceil(max(r['upper_seconds'] for r in selected) * 1.25 + 90)
    seconds = float(slicer_seconds) if finite(slicer_seconds, 1, 7*86400) else None
    budget = chosen if chosen is not None else (math.ceil(high / 60) * 60 if high is not None else None)
    return {'slicer_seconds': seconds, 'preparation_min_seconds': low, 'preparation_max_seconds': high,
            'preparation_allowance_seconds': budget, 'allowance_source': 'owner' if chosen is not None else method,
            'method': method, 'observed_starts': len(selected),
            'total_min_seconds': seconds + low if seconds is not None and low is not None else None,
            'total_max_seconds': seconds + high if seconds is not None and high is not None else None,
            'budget_seconds': seconds + budget if seconds is not None and budget is not None else None,
            'finish_target_available': seconds is not None and budget is not None,
            'guaranteed_deadline': False}


class Planning:
    def __init__(self, app):
        self.app, self.store = app, app.store
        self.cache = {}
        self.error = None
        with self.store.db() as c:
            c.execute('CREATE TABLE IF NOT EXISTS launch_planning(launch_id TEXT PRIMARY KEY,context TEXT NOT NULL,temperatures TEXT NOT NULL,created REAL NOT NULL)')

    def profile_key(self, row, path):
        cache_key = row['sha256']
        if cache_key in self.cache:
            return self.cache[cache_key]
        # A bounded preamble read, never execution. Compare the selected grade,
        # nozzle and actual heater targets; T1 and an implicit T0 can be equivalent.
        try:
            tools=sorted(t['tool'] for t in row['info'].get('tools',[]))
            order={tool:i for i,tool in enumerate(tools)}
            with zipfile.ZipFile(path) as archive:
                names=[name for name in archive.namelist() if re.fullmatch(r'Metadata/plate_\d+\.gcode',name)]
                if len(names)!=1 or not tools:
                    return 'file:'+cache_key
                config=archive.getinfo('Metadata/project_settings.config')
                if config.file_size>2*1024*1024:
                    return 'file:'+cache_key
                settings=json.loads(archive.read(config))
                with archive.open(names[0]) as stream:
                    prefix=stream.read(256*1024).decode('utf-8','replace')
            targets={}
            selected=tools[0]
            for line in prefix.splitlines():
                if re.match(r';\s*(LAYER_CHANGE|layernum\s*=)',line,re.I):
                    break
                code=line.partition(';')[0].strip().upper()
                change=re.fullmatch(r'T(\d+)',code)
                if change:
                    selected=int(change[1]);continue
                command=re.match(r'(M104|M109|M140|M141|M190|M191)\b',code)
                if not command:
                    continue
                fields={key:float(value) for key,value in re.findall(r'([ST])([-+]?\d*\.?\d+)',code)}
                value=fields.get('S')
                if not finite(value,0,400):
                    continue
                name=command[1]
                if name in ('M104','M109'):
                    tool=int(fields.get('T',selected))
                    if tool in order:
                        targets['nozzle'+str(order[tool])]=value
                else:
                    targets['bed' if name in ('M140','M190') else 'chamber']=value
            def chosen(key):
                values=settings.get(key)
                if not isinstance(values,list) or any(tool>=len(values) for tool in tools):
                    return None
                return [values[tool] for tool in tools]
            grades=chosen('filament_settings_id')
            if grades:
                grades=[re.sub(r'^Vitrous slot [1-4] ', '', str(grade)) for grade in grades]
            nozzles=chosen('nozzle_diameter')
            if not targets or not grades or not nozzles:
                key='file:'+cache_key
            else:
                profile={'printer':settings.get('printer_settings_id'),'bed_type':settings.get('curr_bed_type'),
                         'grades':grades,'nozzles':nozzles,'targets':targets}
                key=hashlib.sha256(json.dumps(profile,sort_keys=True).encode()).hexdigest()
        except (OSError,ValueError,KeyError,IndexError,TypeError,zipfile.BadZipFile,RuntimeError):
            key='file:'+cache_key
        if len(self.cache) >= 64:
            self.cache.pop(next(iter(self.cache)))
        self.cache[cache_key] = key
        return key

    def context(self, row, path, options, mappings):
        connection = {k:v for k,v in (self.app.config or {}).items() if k in ('host','serial','machine')}
        with self.store.db() as c:
            declared=c.execute('SELECT revision FROM calibration_context WHERE id=1').fetchone()
        return {'configuration_revision':declared['revision'] if declared else None,
                'machine_id': hashlib.sha256(json.dumps(connection,sort_keys=True).encode()).hexdigest(),
                'profile': self.profile_key(row, path), 'printer_profile': row['info'].get('printer_profile'),
                'materials': [t.get('material') or '' for t in sorted(row['info'].get('tools', []),key=lambda t:t['tool'])],
                'heads': sorted((m['toolId'],m['slotId']) for m in mappings) if options.get('flow_calibration') else len(mappings),
                'leveling': options.get('leveling', True), 'flow_calibration': options.get('flow_calibration', False)}

    @staticmethod
    def temperatures(state, mappings):
        values = {k: state.get(k) for k in ('bed', 'chamber') if state.get(k) is not None}
        heads = [m['slotId']-1 for m in sorted(mappings,key=lambda m:m['toolId'])] or [0]
        nozzles = state.get('nozzles') or []
        for index,head in enumerate(heads):
            if head >= len(nozzles) or nozzles[head] is None:
                return {}
            values['nozzle' + str(index)] = nozzles[head]
        return values if all(finite(value, 0, 400) for value in values.values()) else {}

    def capture(self, launch_id, row, path, options, mappings, state):
        try:
            context = self.context(row, path, options, mappings)
            temps = self.temperatures(state, mappings)
            with self.store.db() as c:
                c.execute('INSERT OR IGNORE INTO launch_planning VALUES(?,?,?,?)',
                          (launch_id, json.dumps(context, sort_keys=True), json.dumps(temps), time.time()))
            self.error = None
        except (OSError, ValueError, sqlite3.Error):
            self.error = 'Préparation non mesurée pour ce départ.'

    def records(self, context, model):
        replay = getattr(self.app, 'replay', None)
        if replay is None:
            return []
        result = []
        try:
            with self.store.db() as c:
                launches = c.execute('SELECT l.*,p.context,p.temperatures,p.created AS captured_at FROM launches l LEFT JOIN launch_planning p ON p.launch_id=l.id WHERE l.job_id IS NOT NULL ORDER BY l.created DESC LIMIT 50').fetchall()
            with replay.db() as c:
                for launch in launches:
                    session = c.execute('SELECT metadata FROM sessions WHERE id=?', (launch['job_id'],)).fetchone()
                    if not session or json.loads(session['metadata']).get('model') != model:
                        continue
                    mappings = json.loads(launch['mappings'])
                    first = c.execute('SELECT * FROM samples WHERE job_id=? AND connected=1 ORDER BY at LIMIT 1', (launch['job_id'],)).fetchone()
                    if not first or first['layer'] != 0:
                        continue
                    if launch['context']:
                        if json.loads(launch['context']) != json.loads(json.dumps(context)):
                            continue
                        temps = json.loads(launch['temperatures'])
                        started = launch['captured_at']
                    else:
                        # Earlier versions did not capture a pre-send snapshot. Accept
                        # only an owned launch sampled immediately, before any layer.
                        if not 0 <= first['at'] - launch['created'] <= 15:
                            continue
                        config = self.app.data/'config/printer.json'
                        if config.exists() and config.stat().st_mtime > launch['created'] + 1:
                            continue
                        with self.store.db() as store_db:
                            declared=store_db.execute('SELECT updated FROM calibration_context WHERE id=1').fetchone()
                        if declared and declared['updated']>launch['created']+1:
                            continue
                        row, path = self.store.file(launch['file_id'])
                        previous = self.context(row, path, json.loads(launch['options']), mappings)
                        if json.dumps(previous, sort_keys=True) != json.dumps(context, sort_keys=True):
                            continue
                        temps = {k: first[k] for k in ('bed', 'chamber') if first[k] is not None}
                        for index,head in enumerate([m['slotId'] for m in sorted(mappings,key=lambda m:m['toolId'])] or [1]):
                            temps['nozzle'+str(index)] = first['t'+str(head)]
                        started = launch['created']
                    positive = c.execute('SELECT at FROM samples WHERE job_id=? AND connected=1 AND layer>0 ORDER BY at LIMIT 1', (launch['job_id'],)).fetchone()
                    if not positive:
                        continue
                    zero = c.execute('SELECT at FROM samples WHERE job_id=? AND connected=1 AND layer=0 AND at<? ORDER BY at DESC LIMIT 1', (launch['job_id'], positive['at'])).fetchone()
                    if not zero or positive['at'] - zero['at'] > 45 or not 0 <= zero['at'] - started <= positive['at'] - started <= 7200:
                        continue
                    result.append({'temperatures': temps, 'lower_seconds': zero['at'] - started,
                                   'upper_seconds': positive['at'] - started})
            self.error = None
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
            self.error = 'Historique de préparation indisponible.'
        return result

    def plan(self, row, path, options, state, mappings, preparation_minutes=None):
        context = self.context(row, path, options, mappings)
        status = self.app.status()
        fresh = status.get('connected') and finite(status.get('age_seconds'), 0, 35)
        temperatures = self.temperatures(state, mappings) if fresh else {}
        records = self.records(context, state.get('model')) if temperatures else []
        return estimate(row['info'].get('estimated_seconds'), temperatures, records, preparation_minutes)

    def live(self, state, job):
        if not state or not job:
            return None
        now = time.time()
        value = {'elapsed_total_seconds': max(0, now - job['started']), 'phase': 'unknown', 'finish_at': None}
        if state['state'] == 'paused':
            value['phase'] = 'paused'
        elif state['state'] in ('preparing', 'heating', 'calibrating') or (state['state'] == 'printing' and state.get('layer') == 0 and state.get('elapsed') == 0):
            value['phase'] = 'preparation'
        elif state['state'] == 'printing' and finite(state.get('remaining'), 0, 7*86400):
            value.update(phase='printing', finish_at=now + state['remaining'])
        return value
