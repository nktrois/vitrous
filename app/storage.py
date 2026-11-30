import hashlib
import contextlib
import json
import re
import sqlite3
import time
import unicodedata
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

MAX_FILE = 256 * 1024 * 1024
MAX_LIBRARY = 10 * 1024 * 1024 * 1024
ALLOWED = {'.stl', '.step', '.stp', '.3mf', '.gcode'}

def filename(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 160 or any(ord(c) < 32 for c in value) or any(c in value for c in '/\\:'):
        raise ValueError('Nom de fichier incorrect.')
    if Path(value).suffix.lower() not in ALLOWED or value.startswith('.'):
        raise ValueError('Formats acceptés : STL, STEP, 3MF et G-code.')
    return value

def inspect_file(path, name):
    info = {'sliced': False, 'tools': [], 'plates': 0}
    if Path(name).suffix.lower() != '.3mf':
        return info
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > 5000 or sum(e.file_size for e in entries) > 768 * 1024 * 1024:
                raise ValueError('Archive 3MF trop volumineuse une fois décompressée.')
            if any(e.file_size > max(1, e.compress_size) * 3000 for e in entries):
                raise ValueError('Compression 3MF anormale.')
            codes = [e for e in entries if e.filename.lower().endswith('.gcode')]
            info.update(plates=len(codes), sliced=len(codes) == 1)
            for entry in entries:
                if not entry.filename.lower().endswith('slice_info.config') or entry.file_size > 2 * 1024 * 1024:
                    continue
                data = archive.read(entry)
                if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():
                    continue
                document = ET.fromstring(data)
                tools = {}
                for node in document.iter('filament'):
                    identifier = node.get('id', '')
                    if not identifier.isdigit() or int(identifier) not in (1, 2, 3, 4):
                        continue
                    color = node.get('color', '')
                    tools[int(identifier)-1] = {'tool': int(identifier)-1, 'material': node.get('type', '')[:40],
                                                'color': color.upper() if re.fullmatch('#[A-Fa-f0-9]{6}', color) else None}
                info['tools'] = sorted(tools.values(), key=lambda t: t['tool'])
    except (zipfile.BadZipFile, ET.ParseError, RuntimeError, OSError):
        raise ValueError('Le fichier 3MF n’est pas une archive lisible.')
    return info

class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.files = self.root/'files'
        self.files.mkdir(parents=True, exist_ok=True)
        with self.db() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY,name TEXT,remote_name TEXT,size INTEGER,sha256 TEXT,created REAL,info TEXT);
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,file TEXT,started REAL,last_seen REAL,state TEXT,progress REAL,elapsed REAL);
            CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,created REAL,action TEXT,result TEXT);
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);''')

    @contextlib.contextmanager
    def db(self):
        c = sqlite3.connect(self.root/'atelier.sqlite', timeout=10)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def list_files(self):
        with self.db() as c:
            rows = c.execute('SELECT * FROM files ORDER BY created DESC').fetchall()
        return [dict(row, info=json.loads(row['info'])) for row in rows]

    def file(self, identifier):
        if not re.fullmatch('[a-f0-9]{32}', identifier):
            raise ValueError('Fichier inconnu.')
        with self.db() as c:
            row = c.execute('SELECT * FROM files WHERE id=?', (identifier,)).fetchone()
        if not row:
            raise ValueError('Fichier inconnu.')
        return dict(row, info=json.loads(row['info'])), self.files/identifier

    def register(self, temporary, name):
        info = inspect_file(temporary, name)
        identifier = uuid.uuid4().hex
        stem = unicodedata.normalize('NFKD', Path(name).stem).encode('ascii','ignore').decode()
        stem = re.sub('[^A-Za-z0-9_-]', '-', stem)[:55].strip('-') or 'piece'
        remote = f'{identifier[:8]}-{stem}{Path(name).suffix.lower()}'
        with temporary.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        size = temporary.stat().st_size
        temporary.replace(self.files/identifier)
        with self.db() as c:
            c.execute('INSERT INTO files VALUES(?,?,?,?,?,?,?)', (identifier, name, remote, size, digest, time.time(), json.dumps(info)))
        return identifier

    def observe(self, state):
        now = state['observed_at']
        with self.db() as c:
            row = c.execute("SELECT * FROM jobs WHERE state IN ('printing','paused','pausing','heating','resuming','calibrating','busy','preparing','error') ORDER BY last_seen DESC LIMIT 1").fetchone()
            active = state['state'] in ('printing','paused','pausing','heating','resuming','calibrating','busy','preparing','error') and bool(state['file'])
            if row and row['file'] == state['file'] and not (state['elapsed'] is not None and row['elapsed'] is not None and state['elapsed'] + 15 < row['elapsed']):
                c.execute('UPDATE jobs SET last_seen=?,state=?,progress=?,elapsed=? WHERE id=?', (now, state['state'] if active or state['state']=='completed' else 'interrupted', state['progress'], state['elapsed'], row['id']))
            elif active:
                if row:
                    c.execute("UPDATE jobs SET state='interrupted' WHERE id=?", (row['id'],))
                c.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?)', (uuid.uuid4().hex, state['file'], now, now, state['state'], state['progress'], state['elapsed']))
            elif row:
                c.execute("UPDATE jobs SET state='interrupted',last_seen=? WHERE id=?", (now,row['id']))

    def event(self, action, result):
        with self.db() as c:
            c.execute('INSERT INTO events(created,action,result) VALUES(?,?,?)', (time.time(), action, result))

    def history(self):
        with self.db() as c:
            return {'jobs': [dict(r) for r in c.execute('SELECT * FROM jobs ORDER BY last_seen DESC LIMIT 100')],
                    'events': [dict(r) for r in c.execute('SELECT created,action,result FROM events ORDER BY id DESC LIMIT 30')]}
