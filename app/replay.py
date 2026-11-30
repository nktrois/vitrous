"""Measured printer telemetry only. Separate bounded SQLite; no printer commands."""
from contextlib import contextmanager
import csv
from datetime import datetime, timezone
import io
import json
import math
from pathlib import Path
import re
import sqlite3
import threading
import time
import zipfile

INTERVAL=10
QUOTA=1024*1024*1024
MAX_GCODE=128*1024*1024
ACTIVE={'printing','paused','pause','pausing','heating','resuming','calibrating','calibrate_doing','busy','preparing','error'}
COLUMNS=('at','connected','machine_state','layer','layers','progress','elapsed','remaining',
         't1','t2','t3','t4','target1','target2','target3','target4','bed','bed_target','chamber','chamber_target')
TEMPERATURES=('t1','t2','t3','t4','bed','chamber')

def identifier(value):
    if not isinstance(value,str) or not re.fullmatch('[a-f0-9]{32}',value):raise ValueError('Impression inconnue.')
    return value

def number(value,low=0,high=1e12):
    if isinstance(value,bool):return None
    try:
        value=float(value)
        return value if math.isfinite(value) and low<=value<=high else None
    except (ValueError,TypeError):return None

def text(value,limit):return str(value or '')[:limit].replace('\x00','')

class Replay:
    def __init__(self,data,interval=INTERVAL,quota=QUOTA):
        self.root=Path(data)/'replay';self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.path=self.root/'telemetry.sqlite';self.interval=interval;self.quota=quota;self.error=None
        self.lock=threading.Lock()
        with self.db() as connection:
            connection.execute('PRAGMA journal_mode=WAL')
            connection.executescript('''
              CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY,metadata TEXT NOT NULL,state TEXT NOT NULL,first_at REAL NOT NULL,last_at REAL NOT NULL,finished INTEGER NOT NULL DEFAULT 0);
              CREATE TABLE IF NOT EXISTS samples(job_id TEXT NOT NULL,at REAL NOT NULL,connected INTEGER NOT NULL,machine_state TEXT NOT NULL,layer REAL,layers REAL,progress REAL,elapsed REAL,remaining REAL,
                t1 REAL,t2 REAL,t3 REAL,t4 REAL,target1 REAL,target2 REAL,target3 REAL,target4 REAL,bed REAL,bed_target REAL,chamber REAL,chamber_target REAL,
                PRIMARY KEY(job_id,at)) WITHOUT ROWID;
            ''')

    @contextmanager
    def db(self):
        connection=sqlite3.connect(self.path,timeout=2)
        connection.row_factory=sqlite3.Row
        connection.execute('PRAGMA wal_autocheckpoint=100')
        try:
            with connection:yield connection
        finally:connection.close()

    def usage(self):
        total=0
        for path in (self.path,Path(str(self.path)+'-wal'),Path(str(self.path)+'-shm')):
            try:total+=path.stat().st_size
            except FileNotFoundError:pass
        return total

    def sample(self,status,job):
        """Consumes the application's already-cached state. Captures no raw payload."""
        if not job or not self.lock.acquire(blocking=False):return False
        try:
            jid=identifier(job.get('id'));state=status.get('state') or {}
            fresh=status.get('connected') is True and number(status.get('age_seconds'),0,35) is not None
            at=number(state.get('observed_at')) if fresh else number(status.get('server_time'))
            if at is None:return False
            if state.get('file') and state['file']!=job.get('file'):return False
            active=job.get('state') in ACTIVE
            with self.db() as c:session=c.execute('SELECT * FROM sessions WHERE id=?',(jid,)).fetchone()
            if not active and (not session or session['finished']):return False
            if session and at-session['last_at']<self.interval-.5:return False
            if self.usage()+1024*1024>=self.quota:
                self.error='Limite de télémétrie atteinte. Les mesures conservées restent disponibles.';return False
            values={key:None for key in COLUMNS}
            values.update(at=at,connected=int(fresh),machine_state=text(state.get('state') if fresh else 'offline',40))
            if fresh:
                for key,high in (('layer',1000000),('layers',1000000),('progress',1),('elapsed',1e9),('remaining',1e9),('bed',160),('bed_target',160),('chamber',100),('chamber_target',100)):
                    values[key]=number(state.get(key),0,high)
                for source,prefix in (('nozzles','t'),('nozzle_targets','target')):
                    temperatures=state.get(source)
                    if not isinstance(temperatures,list):temperatures=[]
                    for index in range(4):values[prefix+str(index+1)]=number(temperatures[index],0,400) if index<len(temperatures) else None
            metadata={'id':jid,'file':text(job.get('file'),180),'started':number(job.get('started')),
                      'file_id':job.get('file_id') if re.fullmatch('[a-f0-9]{32}',str(job.get('file_id',''))) else None,
                      'model':text(state.get('model'),80),'firmware':text(state.get('firmware'),40)}
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE')
                current=c.execute('SELECT last_at,finished FROM sessions WHERE id=?',(jid,)).fetchone()
                if current and (at-current['last_at']<self.interval-.5 or current['finished']):return False
                c.execute('INSERT INTO sessions VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET metadata=excluded.metadata,state=excluded.state,last_at=excluded.last_at,finished=excluded.finished',
                          (jid,json.dumps(metadata,ensure_ascii=False),text(job.get('state'),40),at,at,int(not active and fresh)))
                c.execute('INSERT OR IGNORE INTO samples(job_id,'+','.join(COLUMNS)+') VALUES('+','.join('?' for _ in range(len(COLUMNS)+1))+')',(jid,*(values[key] for key in COLUMNS)))
            self.error=None;return True
        except (OSError,sqlite3.Error,ValueError):
            self.error='Enregistrement des mesures temporairement indisponible.';return False
        finally:self.lock.release()

    def status(self):
        with self.db() as c:
            rows=[dict(row) for row in c.execute('SELECT id,state,first_at,last_at,finished FROM sessions ORDER BY last_at DESC LIMIT 300')]
        return {'enabled':True,'interval_seconds':self.interval,'bytes':self.usage(),'limit_bytes':self.quota,
                'error':self.error,'sessions':rows,'measures_part_temperature':False}

    def rows(self,jid):
        with self.db() as c:
            for row in c.execute('SELECT '+','.join(COLUMNS)+' FROM samples WHERE job_id=? ORDER BY at',(identifier(jid),)):yield dict(row)

    def summary(self,jid):
        with self.db() as c:
            row=c.execute('SELECT * FROM sessions WHERE id=?',(identifier(jid),)).fetchone()
            count=c.execute('SELECT COUNT(*) FROM samples WHERE job_id=?',(jid,)).fetchone()[0]
        if not row:return {'samples':0,'first_at':None,'last_at':None,'partial':True}
        metadata=json.loads(row['metadata']);start=metadata.get('started')
        return {'samples':count,'first_at':row['first_at'],'last_at':row['last_at'],
                'partial':start is None or row['first_at']-start>self.interval*2,'metadata':metadata}

    def chart(self,jid,maximum=2400):
        """Keep each bucket's temperature extrema and endpoints, with bounded output."""
        count=self.summary(jid)['samples']
        if count<=maximum:return list(self.rows(jid))
        width=math.ceil(count/max(1,maximum//(2+2*len(TEMPERATURES))))
        output=[];bucket=[];previous_at=None;gap=False
        def flush():
            nonlocal previous_at,gap
            keep={0,len(bucket)-1}
            for key in TEMPERATURES:
                valid=[i for i,row in enumerate(bucket) if row[key] is not None]
                if valid:keep.update((min(valid,key=lambda i:bucket[i][key]),max(valid,key=lambda i:bucket[i][key])))
            for i,row in enumerate(bucket):
                if not row['connected'] or previous_at is not None and row['at']-previous_at>30:gap=True
                previous_at=row['at']
                if i in keep:
                    output.append({**row,'gap_before':gap,'compacted':True});gap=not row['connected']
        for row in self.rows(jid):
            bucket.append(row)
            if len(bucket)>=width:flush();bucket=[]
        if bucket:flush()
        return output

    def csv(self,jid):
        output=io.StringIO();writer=csv.writer(output)
        writer.writerow(('utc_iso8601',)+COLUMNS);yield ('\ufeff'+output.getvalue()).encode('utf-8')
        for row in self.rows(jid):
            output.seek(0);output.truncate(0)
            safe=lambda value: "'"+value if isinstance(value,str) and value.lstrip(' \t\r\n').startswith(('=','+','-','@')) else value
            writer.writerow((datetime.fromtimestamp(row['at'],timezone.utc).isoformat(),*(safe(row[key]) for key in COLUMNS)))
            yield output.getvalue().encode('utf-8')

def frames(data,jid):
    directory=Path(data)/'timelapses'/identifier(jid)
    if not directory.is_dir() or directory.is_symlink():return []
    result=[]
    for path in directory.iterdir():
        if re.fullmatch(r'\d{6}\.jpg',path.name) and not path.is_symlink() and path.is_file():
            result.append({'index':int(path.stem),'at':path.stat().st_mtime})
            if len(result)>10000:raise ValueError('Trop d’images dans cet enregistrement.')
    return sorted(result,key=lambda item:item['index'])

@contextmanager
def gcode(path):
    """No extraction to disk, encrypted/multi-plate/bomb archives refused."""
    with zipfile.ZipFile(path) as archive:
        entries=archive.infolist()
        if len(entries)>5000:raise ValueError('Archive trop complexe pour la relecture.')
        candidates=[entry for entry in entries if entry.filename.lower().endswith('.gcode')]
        if len(candidates)!=1:raise ValueError('La relecture attend une seule plaque déjà tranchée.')
        entry=candidates[0]
        if entry.flag_bits&1 or entry.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED) or not 0<entry.file_size<=MAX_GCODE or entry.file_size>max(1,entry.compress_size)*2000:
            raise ValueError('Trajet trop volumineux ou format de compression non pris en charge.')
        with archive.open(entry) as stream:yield entry.file_size,stream

def job_data(app,jid):
    jid=identifier(jid)
    with app.store.db() as c:
        job=c.execute('SELECT j.*,m.file_id FROM jobs j LEFT JOIN job_meta m ON m.job_id=j.id WHERE j.id=?',(jid,)).fetchone()
        alerts=[dict(row) for row in c.execute('SELECT created,kind,level,title FROM alerts WHERE job_id=? ORDER BY created LIMIT 300',(jid,))]
    if not job:raise ValueError('Impression inconnue.')
    job=dict(job);file=None
    if job['file_id']:
        try:
            row,_=app.store.file(job['file_id'],include_trash=True)
            file={key:row.get(key) for key in ('id','name','title','size','info','deleted')}
        except ValueError:pass
    return {'schema':1,'job':job,'file':file,'recording':app.replay.summary(jid),
            'samples':app.replay.chart(jid),'frames':frames(app.data,jid),'events':alerts,
            'interval_seconds':app.replay.interval,'recorder_error':app.replay.error,'temperature_source':'printer_sensors',
            'part_temperature_measured':False,'frame_times':'server file recording times; camera exposure time is not known'}
