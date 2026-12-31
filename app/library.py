"""Durable workshop records and bounded 3MF metadata; migrations preserve existing data."""
import io
import json
import math
import re
import struct
import time
import uuid
import xml.etree.ElementTree as ET
import zipfile

from storage import Store as OriginalStore

ACTIVE = ('printing','paused','pausing','heating','resuming','calibrating','busy','preparing','error')
DEFAULTS = {'theme':'system','timelapse':False,'capture_interval':15,'capture_limit_mb':256,
            'media_limit_mb':1024,'notify_finished':True,'notify_error':True,'notify_offline':True,
            'notify_filament':True,'electricity_price':None,'average_watts':None,
            'vision_model':'','vision_auto':False,'vision_interval':300,'vision_timeout':300,'vision_provider':'ollama',
            'light_on_print_start':True,'light_off_after_print':True,'light_off_delay':1}
ESTIMATE_VERSION = 2


def text(value, length=500, required=False):
    if not isinstance(value, str) or len(value) > length or any(ord(ch)<32 and ch not in '\n\t' for ch in value):
        raise ValueError('Texte incorrect ou trop long.')
    value=value.strip()
    if required and not value:
        raise ValueError('Renseigne un nom.')
    return value


def numeric(value, low=0, high=1000000, optional=False):
    if optional and value in (None,''):
        return None
    if isinstance(value,bool):
        raise ValueError('Valeur numérique incorrecte.')
    try:
        result=float(value)
    except (ValueError,TypeError):
        raise ValueError('Valeur numérique incorrecte.')
    if not math.isfinite(result) or not low <= result <= high:
        raise ValueError('Valeur hors limites.')
    return result


def identifier(value):
    if not isinstance(value,str) or not re.fullmatch('[a-f0-9]{32}',value):
        raise ValueError('Élément inconnu.')
    return value


def estimates(path):
    """Only slicer-declared estimates, never inferred from filenames or loaded slots."""
    result={'estimated_seconds':None,'filament_g':None,'filaments':[],'printer_profile':None}
    try:
        with zipfile.ZipFile(path) as archive:
            entries=archive.infolist()
            metadata=next((e for e in entries if re.fullmatch(r'Metadata/plate_1\.json',e.filename,re.I) and e.file_size<2*1024*1024),None)
            if metadata:
                data=json.loads(archive.read(metadata))
                if isinstance(data,dict):
                    with_value=data.get('prediction')
                    if with_value is not None:
                        try:result['estimated_seconds']=numeric(with_value,0,365*86400)
                        except ValueError:pass
                    rows=data.get('filament',[])
                    for row in rows[:4] if isinstance(rows,list) else []:
                        if not isinstance(row,dict):continue
                        try:
                            tool=int(row.get('id'))-1
                            grams=numeric(row.get('used_g'),0,100000)
                            if tool in range(4):result['filaments'].append({'tool':tool,'grams':grams})
                        except (ValueError,TypeError):pass
            metadata=next((e for e in entries if e.filename.lower()=='metadata/slice_info.config' and e.file_size<2*1024*1024),None)
            if metadata:
                raw=archive.read(metadata)
                if b'<!DOCTYPE' not in raw.upper() and b'<!ENTITY' not in raw.upper():
                    xml=ET.fromstring(raw)
                    plates=list(xml.iter('plate'))
                    selected=next((p for p in plates if any(m.get('key')=='index' and m.get('value')=='1' for m in p.findall('metadata'))),plates[0] if len(plates)==1 else None)
                    if selected is not None:
                        values={m.get('key'):m.get('value') for m in selected.findall('metadata')}
                        for key,source,maximum in (('estimated_seconds','prediction',365*86400),('filament_g','weight',100000)):
                            if result[key] is None and source in values:
                                try:result[key]=numeric(values[source],0,maximum)
                                except ValueError:pass
                        if not result['filaments']:
                            rows=list(selected.iter('filament')) or (list(xml.iter('filament')) if len(plates)==1 else [])
                            by_tool={}
                            duplicates=False
                            for row in rows[:4]:
                                try:
                                    tool=int(row.get('id'))-1
                                    grams=numeric(row.get('used_g'),0,100000)
                                    if tool in range(4):
                                        if tool in by_tool:duplicates=True
                                        by_tool[tool]=grams
                                except (ValueError,TypeError):pass
                            if not duplicates:result['filaments']=[{'tool':tool,'grams':grams} for tool,grams in sorted(by_tool.items())]
            metadata=next((e for e in entries if e.filename.lower()=='metadata/project_settings.config' and e.file_size<2*1024*1024),None)
            if metadata:
                settings=json.loads(archive.read(metadata))
                if isinstance(settings,dict) and isinstance(settings.get('printer_settings_id'),str):
                    try:result['printer_profile']=text(settings['printer_settings_id'],180)
                    except ValueError:pass
            code=next((e for e in entries if e.filename.lower().endswith('.gcode')),None)
            if code:
                with archive.open(code) as stream:
                    header=stream.read(1024*1024).decode('utf-8',errors='replace')
                duration=re.search(r';\s*estimated printing time \(normal mode\)\s*=\s*([^\r\n]+)',header,re.I)
                if duration:
                    values=re.findall(r'(\d+(?:\.\d+)?)\s*([dhms])',duration[1])
                    if values:result['estimated_seconds']=sum(float(n)*{'d':86400,'h':3600,'m':60,'s':1}[u] for n,u in values)
                grams=re.search(r';\s*(?:total )?filament used \[g\]\s*=\s*([\d.,; ]+)',header,re.I)
                if grams and not result['filaments']:
                    numbers=[float(v.strip()) for v in re.split('[,;]',grams[1]) if v.strip()]
                    # Tool indices are meaningful only when the slicer declares them.
                    if len(numbers)<=4 and all(0<=n<=100000 for n in numbers):
                        result['filament_g']=round(sum(numbers),3)
                profile=re.search(r';\s*(?:printer_model|printer_settings_id)\s*=\s*([^\r\n]{1,180})',header)
                if profile and not result['printer_profile']:result['printer_profile']=profile[1].strip()
            if result['filaments']:
                result['filament_g']=round(sum(row['grams'] for row in result['filaments']),3)
    except (OSError,ValueError,zipfile.BadZipFile,KeyError,RuntimeError,ET.ParseError):
        pass
    return result


def image_type(data):
    if len(data)>2*1024*1024:return None
    if data.startswith(b'\x89PNG\r\n\x1a\n') and len(data)>=24:
        w,h=struct.unpack('>II',data[16:24])
        return 'image/png' if 0<w<=4096 and 0<h<=4096 and w*h<=8_000_000 else None
    if data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9'):
        from media import jpeg_dimensions
        try:jpeg_dimensions(data);return 'image/jpeg'
        except ValueError:return None
    return None


class Store(OriginalStore):
    def __init__(self, root):
        super().__init__(root)
        with self.db() as db:db.execute('CREATE TABLE IF NOT EXISTS owner_print_requests(queue_id TEXT PRIMARY KEY,plan TEXT NOT NULL,created REAL NOT NULL)')
        with self.db() as c:
            c.executescript('''
            CREATE TABLE IF NOT EXISTS annotations(file_id TEXT PRIMARY KEY,title TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',tags TEXT NOT NULL DEFAULT '',favorite INTEGER NOT NULL DEFAULT 0,part_id TEXT,profile_name TEXT NOT NULL DEFAULT '',verified INTEGER NOT NULL DEFAULT 0,deleted REAL);
            CREATE TABLE IF NOT EXISTS parts(id TEXT PRIMARY KEY,name TEXT NOT NULL,notes TEXT NOT NULL DEFAULT '',created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS queue(id TEXT PRIMARY KEY,file_id TEXT NOT NULL,position INTEGER NOT NULL,note TEXT NOT NULL DEFAULT '',state TEXT NOT NULL DEFAULT 'waiting',created REAL NOT NULL,job_id TEXT);
            CREATE TABLE IF NOT EXISTS spools(id TEXT PRIMARY KEY,material TEXT NOT NULL,brand TEXT NOT NULL,color TEXT NOT NULL,initial_g REAL NOT NULL,remaining_g REAL NOT NULL,price_kg REAL,notes TEXT NOT NULL DEFAULT '',created REAL NOT NULL,archived INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS slots(slot INTEGER PRIMARY KEY,spool_id TEXT);
            CREATE TABLE IF NOT EXISTS job_meta(job_id TEXT PRIMARY KEY,file_id TEXT,feedback TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',estimated_g REAL,estimated_cost REAL,accounted INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS launches(id TEXT PRIMARY KEY,file_id TEXT NOT NULL,remote_name TEXT NOT NULL,mappings TEXT NOT NULL,queue_id TEXT,created REAL NOT NULL,job_id TEXT);
            CREATE TABLE IF NOT EXISTS launch_gate(singleton INTEGER PRIMARY KEY CHECK(singleton=1),launch_id TEXT NOT NULL,file_id TEXT NOT NULL,created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY,created REAL NOT NULL,kind TEXT NOT NULL,level TEXT NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL,key TEXT NOT NULL UNIQUE,job_id TEXT,read_at REAL,push_state TEXT NOT NULL DEFAULT 'pending');
            CREATE TABLE IF NOT EXISTS captures(job_id TEXT PRIMARY KEY,created REAL NOT NULL,updated REAL NOT NULL,frames INTEGER NOT NULL DEFAULT 0,bytes INTEGER NOT NULL DEFAULT 0,state TEXT NOT NULL DEFAULT 'recording');
            ''')
            if 'spools' not in {row[1] for row in c.execute('PRAGMA table_info(launches)')}:
                c.execute("ALTER TABLE launches ADD COLUMN spools TEXT NOT NULL DEFAULT '{}'")
            if 'options' not in {row[1] for row in c.execute('PRAGMA table_info(launches)')}:
                c.execute("ALTER TABLE launches ADD COLUMN options TEXT NOT NULL DEFAULT '{}'")
        # Enrich only records not yet inspected by this version, outside the DB transaction.
        for row in super().list_files():
            if row['info'].get('estimate_version')!=ESTIMATE_VERSION:
                info={**row['info'],'estimate_version':ESTIMATE_VERSION,**(estimates(self.files/row['id']) if row['name'].lower().endswith('.3mf') else {'estimated_seconds':None,'filament_g':None,'filaments':[],'printer_profile':None})}
                with self.db() as c:c.execute('UPDATE files SET info=? WHERE id=?',(json.dumps(info),row['id']))

    def settings(self):
        with self.db() as c:row=c.execute("SELECT value FROM settings WHERE key='atelier-v2'").fetchone()
        values=json.loads(row[0]) if row else {}
        return {**DEFAULTS,**{k:v for k,v in values.items() if k in DEFAULTS}}

    def update_settings(self, body):
        values=self.settings()
        for key,value in body.items():
            if key not in DEFAULTS:raise ValueError('Réglage inconnu.')
            if isinstance(DEFAULTS[key],bool):
                if type(value) is not bool:raise ValueError('Réglage incorrect.')
            elif key=='theme':
                if value not in ('system','light','dark'):raise ValueError('Thème inconnu.')
            elif key=='vision_provider':
                if value not in ('ollama','pc'):raise ValueError('Service de vision inconnu.')
            elif key=='vision_model':value=text(value,160)
            else:
                bounds={'capture_interval':(5,120),'capture_limit_mb':(16,2048),'media_limit_mb':(64,102400),'electricity_price':(0,10),'average_watts':(0,1000),'vision_interval':(120,3600),'vision_timeout':(30,900),'light_off_delay':(0,30)}
                value=numeric(value,*bounds[key],optional=key in ('electricity_price','average_watts'))
            values[key]=value
        with self.db() as c:c.execute("INSERT OR REPLACE INTO settings VALUES('atelier-v2',?)",(json.dumps(values),))
        return values

    def register(self, temporary, name):
        extra=estimates(temporary) if name.lower().endswith('.3mf') else {'estimated_seconds':None,'filament_g':None,'filaments':[],'printer_profile':None}
        extra['estimate_version']=ESTIMATE_VERSION
        fid=super().register(temporary,name)
        with self.db() as c:
            row=c.execute('SELECT info FROM files WHERE id=?',(fid,)).fetchone()
            c.execute('UPDATE files SET info=? WHERE id=?',(json.dumps({**json.loads(row[0]),**extra}),fid))
        return fid

    def list_files(self, trash=False):
        with self.db() as c:
            rows=c.execute('''SELECT f.*,a.title,a.notes,a.tags,a.favorite,a.part_id,a.profile_name,a.verified,a.deleted,p.name AS part_name
              FROM files f LEFT JOIN annotations a ON a.file_id=f.id LEFT JOIN parts p ON p.id=a.part_id
              WHERE '''+('a.deleted IS NOT NULL' if trash else 'a.deleted IS NULL')+' ORDER BY f.created DESC').fetchall()
        return [dict(row,info=json.loads(row['info']),favorite=bool(row['favorite']),verified=bool(row['verified'])) for row in rows]

    def usage(self):
        with self.db() as c:
            row=c.execute('SELECT COALESCE(SUM(f.size),0) AS bytes,COALESCE(SUM(a.deleted IS NULL),0) AS count FROM files f LEFT JOIN annotations a ON a.file_id=f.id').fetchone()
        return dict(row)

    def file(self, fid, include_trash=False):
        row,path=super().file(identifier(fid))
        with self.db() as c:meta=c.execute('SELECT * FROM annotations WHERE file_id=?',(fid,)).fetchone()
        if meta:
            if meta['deleted'] is not None and not include_trash:raise ValueError('Ce fichier est dans la corbeille.')
            row.update(dict(meta))
        return row,path

    def annotate(self, fid, body):
        self.file(fid)
        with self.db() as c:
            c.execute('INSERT OR IGNORE INTO annotations(file_id) VALUES(?)',(fid,))
            fields={}
            for key,value in body.items():
                if key in ('title','profile_name'):fields[key]=text(value,160)
                elif key=='notes':fields[key]=text(value,2000)
                elif key=='tags':fields[key]=text(value,200)
                elif key in ('favorite','verified'):
                    if type(value) is not bool:raise ValueError('Valeur incorrecte.')
                    fields[key]=int(value)
                elif key=='part_id':
                    if value is not None and not c.execute('SELECT 1 FROM parts WHERE id=?',(identifier(value),)).fetchone():raise ValueError('Pièce inconnue.')
                    fields[key]=value
                else:raise ValueError('Champ inconnu.')
            if fields:c.execute('UPDATE annotations SET '+','.join(k+'=?' for k in fields)+' WHERE file_id=?',(*fields.values(),fid))
        return {'ok':True}

    def trash(self, fid, restore=False):
        self.file(fid,True)
        with self.db() as c:
            c.execute('INSERT OR IGNORE INTO annotations(file_id) VALUES(?)',(fid,))
            c.execute('UPDATE annotations SET deleted=? WHERE file_id=?',(None if restore else time.time(),fid))
        return {'ok':True,'restored':restore}

    def thumbnail(self, fid):
        row,path=self.file(fid)
        if not row['name'].lower().endswith('.3mf'):raise ValueError('Aucun aperçu intégré.')
        with zipfile.ZipFile(path) as archive:
            candidates=[e for e in archive.infolist() if e.file_size<=2*1024*1024 and re.fullmatch(r'(?:Metadata/(?:plate_1|plate_1_small|thumbnail)|thumbnail)\.(?:png|jpg|jpeg)',e.filename,re.I)]
            for entry in candidates:
                data=archive.read(entry);mime=image_type(data)
                if mime:return data,mime
        raise ValueError('Aucun aperçu intégré.')

    def parts(self):
        with self.db() as c:return [dict(row) for row in c.execute('SELECT p.*,COUNT(a.file_id) AS files FROM parts p LEFT JOIN annotations a ON a.part_id=p.id AND a.deleted IS NULL GROUP BY p.id ORDER BY p.created DESC')]

    def save_part(self, body):
        pid=identifier(body['id']) if body.get('id') else uuid.uuid4().hex
        name=text(body.get('name',''),160,True);notes=text(body.get('notes',''),2000)
        with self.db() as c:c.execute('INSERT INTO parts VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,notes=excluded.notes',(pid,name,notes,time.time()))
        return {'id':pid}

    def request_print(self, body):
        # The MCP can prepare this record, but cannot approve it or issue a start.
        allowed={'file_id','queue_id','requested_by_user','mappings','manual_tools','leveling','flow_calibration','calibration_references'}
        if not isinstance(body,dict) or set(body)-allowed or body.get('requested_by_user') is not True:raise ValueError('Demande explicite nécessaire.')
        row,_=self.file(identifier(body.get('file_id')))
        if not row['info']['sliced'] or row['info']['plates']!=1:raise ValueError('Choisis une plaque 3MF déjà tranchée.')
        options={'leveling':body.get('leveling',True),'flow_calibration':body.get('flow_calibration',False)}
        if any(type(value) is not bool for value in options.values()):raise ValueError('Options de calibration incorrectes.')
        refs=body.get('calibration_references')
        if refs is not None:
            if not isinstance(refs,list) or not 1<=len(refs)<=5:raise ValueError('Références de calibration incorrectes.')
            options['calibration_references']=[identifier(ref) for ref in refs]
        manual=body.get('manual_tools',False)
        if type(manual) is not bool:raise ValueError('Déclaration des outils incorrecte.')
        mappings=body.get('mappings',[])
        if not isinstance(mappings,list) or len(mappings)>4:raise ValueError('Associations de filaments incorrectes.')
        seen=set()
        for item in mappings:
            if not isinstance(item,dict) or set(item)-{'tool','slot','color'} or type(item.get('tool')) is not int or item['tool'] not in range(4) or item['tool'] in seen or type(item.get('slot')) is not int or item['slot'] not in range(1,5):raise ValueError('Associations de filaments incorrectes.')
            if 'color' in item and (not isinstance(item['color'],str) or not re.fullmatch(r'#[A-Fa-f0-9]{6}',item['color'])):raise ValueError('Couleur incorrecte.')
            seen.add(item['tool'])
        plan={'file_id':row['id'],'sha256':row['sha256'],'options':options,'mappings':mappings,'manual_tools':manual}
        encoded=json.dumps(plan,sort_keys=True)
        qid=identifier(body['queue_id']) if body.get('queue_id') else None
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if qid:
                queued=c.execute('SELECT file_id,state FROM queue WHERE id=?',(qid,)).fetchone()
                if not queued or queued['file_id']!=row['id'] or queued['state']!='waiting':raise ValueError('La file a changé.')
            else:
                existing=c.execute("SELECT q.id FROM queue q JOIN owner_print_requests r ON r.queue_id=q.id WHERE q.state='waiting' AND r.plan=? ORDER BY q.created DESC LIMIT 1",(encoded,)).fetchone()
                if existing:qid=existing['id']
                else:
                    if c.execute("SELECT COUNT(*) FROM queue WHERE state='waiting'").fetchone()[0]>=100:raise ValueError('La file contient déjà 100 impressions.')
                    qid=uuid.uuid4().hex;position=c.execute('SELECT COALESCE(MAX(position),0)+1 FROM queue').fetchone()[0]
                    c.execute('INSERT INTO queue(id,file_id,position,note,created) VALUES(?,?,?,?,?)',(qid,row['id'],position,'',time.time()))
            c.execute('INSERT INTO owner_print_requests(queue_id,plan,created) VALUES(?,?,?) ON CONFLICT(queue_id) DO UPDATE SET plan=excluded.plan,created=excluded.created',(qid,encoded,time.time()))
        return {'request_id':qid,'queue_id':qid,'file_id':row['id'],'started':False,'awaiting_owner_confirmation':True,'printer_commands':0}

    def queue(self):
        with self.db() as c:
            rows=c.execute("SELECT q.*,f.name,f.info,a.title,a.deleted,r.plan AS owner_plan FROM queue q JOIN files f ON f.id=q.file_id LEFT JOIN annotations a ON a.file_id=f.id LEFT JOIN owner_print_requests r ON r.queue_id=q.id WHERE q.state IN ('waiting','sent','unconfirmed','printing') ORDER BY q.position,q.created").fetchall()
        result=[]
        for row in rows:
            item=dict(row,info=json.loads(row['info']));raw=item.pop('owner_plan');plan=json.loads(raw) if raw else None
            item.update(owner_approval_required=bool(plan and item['state']=='waiting'),print_options=plan['options'] if plan else None,requested_mappings=plan['mappings'] if plan else [])
            result.append(item)
        return result

    def add_queue(self, body):
        row,_=self.file(body.get('file_id'));qid=uuid.uuid4().hex
        if not row['info']['sliced']:raise ValueError('Ajoute une plaque 3MF tranchée, avec une seule plaque.')
        with self.db() as c:
            count=c.execute("SELECT COUNT(*) FROM queue WHERE state='waiting'").fetchone()[0]
            if count>=100:raise ValueError('La file contient déjà 100 impressions.')
            position=c.execute('SELECT COALESCE(MAX(position),0)+1 FROM queue').fetchone()[0]
            c.execute('INSERT INTO queue(id,file_id,position,note,created) VALUES(?,?,?,?,?)',(qid,row['id'],position,text(body.get('note',''),500),time.time()))
        return {'id':qid}

    def update_queue(self, body):
        if body.get('order') is not None:
            order=body['order']
            if not isinstance(order,list) or len(order)>100 or len(order)!=len(set(order)):raise ValueError('Ordre incorrect.')
            with self.db() as c:
                current={row[0] for row in c.execute("SELECT id FROM queue WHERE state='waiting'")}
                if set(order)!=current:raise ValueError('La file a changé. Actualise-la avant de réordonner.')
                for i,qid in enumerate(order):c.execute('UPDATE queue SET position=? WHERE id=?',(i,identifier(qid)))
            return {'ok':True}
        qid=identifier(body.get('id'))
        with self.db() as c:
            row=c.execute('SELECT * FROM queue WHERE id=?',(qid,)).fetchone()
            if not row:raise ValueError('Entrée inconnue.')
            if row['state']=='unconfirmed' and body.get('checked') is True:
                c.execute("UPDATE queue SET state=? WHERE id=?",('removed' if body.get('remove') else 'waiting',qid))
                return {'ok':True}
            if row['state']!='waiting':raise ValueError('Cette entrée ne peut plus être modifiée.')
            if body.get('remove') is True:
                c.execute("UPDATE queue SET state='removed' WHERE id=?",(qid,))
                if c.execute('SELECT 1 FROM owner_print_requests WHERE queue_id=?',(qid,)).fetchone():
                    c.execute('INSERT INTO events(created,action,result) VALUES(?,?,?)',(time.time(),'print-request','declined'))
            elif 'note' in body:c.execute('UPDATE queue SET note=? WHERE id=?',(text(body['note'],500),qid))
            else:raise ValueError('Modification inconnue.')
        return {'ok':True}

    def spools(self):
        with self.db() as c:
            return {'spools':[dict(row) for row in c.execute('SELECT * FROM spools WHERE archived=0 ORDER BY created DESC')],
                    'slots':{str(row['slot']):row['spool_id'] for row in c.execute('SELECT * FROM slots')}}

    def save_spool(self, body):
        sid=identifier(body['id']) if body.get('id') else uuid.uuid4().hex
        color=body.get('color','#FFFFFF')
        if not isinstance(color,str) or not re.fullmatch('#[a-fA-F0-9]{6}',color):raise ValueError('Couleur incorrecte.')
        values=(text(body.get('material',''),40,True),text(body.get('brand',''),80),color.upper(),
                numeric(body.get('initial_g',1000),0,100000),numeric(body.get('remaining_g',1000),0,100000),
                numeric(body.get('price_kg'),0,10000,True),text(body.get('notes',''),1000))
        with self.db() as c:c.execute('''INSERT INTO spools(id,material,brand,color,initial_g,remaining_g,price_kg,notes,created) VALUES(?,?,?,?,?,?,?,?,?)
          ON CONFLICT(id) DO UPDATE SET material=excluded.material,brand=excluded.brand,color=excluded.color,initial_g=excluded.initial_g,remaining_g=excluded.remaining_g,price_kg=excluded.price_kg,notes=excluded.notes''',(sid,*values,time.time()))
        return {'id':sid}

    def assign_slot(self, body):
        slot=body.get('slot');sid=body.get('spool_id')
        if type(slot) is not int or slot not in range(1,5):raise ValueError('Emplacement incorrect.')
        with self.db() as c:
            if sid and not c.execute('SELECT 1 FROM spools WHERE id=? AND archived=0',(identifier(sid),)).fetchone():raise ValueError('Bobine inconnue.')
            c.execute('INSERT OR REPLACE INTO slots VALUES(?,?)',(slot,sid or None))
        return {'ok':True}

    def alert(self, kind, key, title, body='', level='info', job_id=None):
        with self.db() as c:
            cursor=c.execute('INSERT OR IGNORE INTO alerts(created,kind,level,title,body,key,job_id) VALUES(?,?,?,?,?,?,?)',
                             (time.time(),kind,level,text(title,160),text(body,1000),key,job_id))
            return cursor.rowcount==1

    def alerts(self, after=0):
        with self.db() as c:
            return {'items':[dict(row) for row in c.execute('SELECT * FROM alerts WHERE id>? ORDER BY id DESC LIMIT 100',(after,))],
                    'unread':c.execute('SELECT COUNT(*) FROM alerts WHERE read_at IS NULL').fetchone()[0]}

    def read_alerts(self):
        with self.db() as c:c.execute('UPDATE alerts SET read_at=? WHERE read_at IS NULL',(time.time(),))
        return {'ok':True}

    def pending_launch(self):
        with self.db() as c:row=c.execute('SELECT launch_id AS id,file_id,created FROM launch_gate WHERE singleton=1').fetchone()
        return dict(row) if row else None

    def resolve_launch(self, launch_id):
        identifier(launch_id)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT * FROM launch_gate WHERE singleton=1').fetchone()
            if not row or row['launch_id']!=launch_id:raise ValueError('Le lancement à vérifier a changé. Actualise son état.')
            c.execute('DELETE FROM launch_gate WHERE singleton=1 AND launch_id=?',(launch_id,))
            c.execute("INSERT INTO events(created,action,result) VALUES(?, 'launch-resolution','owner-confirmed')",(time.time(),))
        return {'resolved':True,'launch_id':launch_id}

    def record_launch(self, file_id, mappings, queue_id=None, options=None, reserve=False):
        row,_=self.file(file_id)
        options={'leveling':True,'flow_calibration':False} if options is None else options
        if not isinstance(options,dict) or set(options)-{'leveling','flow_calibration','calibration_references'} or not {'leveling','flow_calibration'}<=set(options) or any(type(options[k]) is not bool for k in ('leveling','flow_calibration')):raise ValueError('Options de calibration incorrectes.')
        if 'calibration_references' in options:
            if not isinstance(options['calibration_references'],list) or not 1<=len(options['calibration_references'])<=5:raise ValueError('Références de calibration incorrectes.')
            for ref in options['calibration_references']:identifier(ref)
        with self.db() as c:
            if reserve:
                c.execute('BEGIN IMMEDIATE')
                if c.execute('SELECT 1 FROM launch_gate WHERE singleton=1').fetchone():raise ValueError('Un lancement reste à vérifier avant une nouvelle impression.')
            if queue_id:
                queue=c.execute('SELECT * FROM queue WHERE id=?',(identifier(queue_id),)).fetchone()
                if not queue or queue['state']!='waiting' or queue['file_id']!=file_id:raise ValueError('La file a changé.')
                c.execute("UPDATE queue SET state='sent' WHERE id=?",(queue_id,))
            lid=uuid.uuid4().hex
            snapshot={}
            for mapping in mappings:
                spool=c.execute('SELECT s.* FROM spools s JOIN slots l ON l.spool_id=s.id WHERE l.slot=?',(mapping['slotId'],)).fetchone()
                if spool and spool['material'].casefold()==mapping['materialName'].casefold() and spool['color']==mapping['slotMaterialColor']:
                    snapshot[str(mapping['slotId'])]={'id':spool['id'],'price_kg':spool['price_kg']}
            c.execute('INSERT INTO launches(id,file_id,remote_name,mappings,queue_id,created,spools,options) VALUES(?,?,?,?,?,?,?,?)',
                      (lid,file_id,row['remote_name'],json.dumps(mappings),queue_id,time.time(),json.dumps(snapshot),json.dumps(options)))
            if reserve:c.execute('INSERT INTO launch_gate VALUES(1,?,?,?)',(lid,file_id,time.time()))
        return lid

    def launch_sent(self, launch_id):
        # The job is matched by time; count from the end of the transfer, not from its start.
        with self.db() as c:c.execute('UPDATE launches SET created=? WHERE id=? AND job_id IS NULL',(time.time(),identifier(launch_id)))

    def observe(self, state):
        with self.db() as c:previous=c.execute('SELECT * FROM jobs ORDER BY last_seen DESC LIMIT 1').fetchone()
        super().observe(state)
        # An explicit terminal report can omit the filename; idle alone never proves success.
        if previous and previous['state'] in ACTIVE and state['state'] in ('completed','cancelled','canceled') and not state['file']:
            with self.db() as c:c.execute('UPDATE jobs SET state=?,last_seen=? WHERE id=?',(state['state'],state['observed_at'],previous['id']))
        with self.db() as c:
            current=c.execute('SELECT * FROM jobs ORDER BY last_seen DESC LIMIT 1').fetchone()
            if not current:return None
            jid=current['id']
            launch=c.execute('SELECT * FROM launches WHERE remote_name=? AND (job_id=? OR (job_id IS NULL AND created BETWEEN ? AND ?)) ORDER BY created DESC LIMIT 1',(current['file'],jid,current['started']-180,current['started']+10)).fetchone()
            match=c.execute('SELECT * FROM files WHERE remote_name=? OR name=? ORDER BY created DESC LIMIT 1',(current['file'],current['file'])).fetchone()
            if not c.execute('SELECT 1 FROM job_meta WHERE job_id=?',(jid,)).fetchone():
                grams=json.loads(match['info']).get('filament_g') if match else None
                c.execute('INSERT INTO job_meta(job_id,file_id,estimated_g) VALUES(?,?,?)',(jid,match['id'] if match else None,grams))
            if launch:
                c.execute('UPDATE launches SET job_id=? WHERE id=?',(jid,launch['id']))
                if state['state'] in ACTIVE and state['file']==launch['remote_name']:
                    c.execute('DELETE FROM launch_gate WHERE singleton=1 AND launch_id=?',(launch['id'],))
                if launch['queue_id']:c.execute('UPDATE queue SET job_id=?,state=? WHERE id=?',(jid,'printing' if current['state'] in ACTIVE else 'done',launch['queue_id']))
            if previous and previous['id']==jid and previous['state']==current['state']:return None
            return dict(current)

    def finish_cancelled(self):
        with self.db() as c:
            row=c.execute("SELECT id FROM jobs WHERE state IN ('interrupted',"+','.join('?'*len(ACTIVE))+") ORDER BY last_seen DESC LIMIT 1",ACTIVE).fetchone()
            if row:c.execute("UPDATE jobs SET state='cancelled' WHERE id=?",(row['id'],))

    def job_feedback(self, body):
        jid=identifier(body.get('id'));feedback=body.get('feedback','')
        if feedback not in ('','success','failed'):raise ValueError('Résultat inconnu.')
        with self.db() as c:
            if not c.execute('SELECT 1 FROM jobs WHERE id=?',(jid,)).fetchone():raise ValueError('Impression inconnue.')
            c.execute('INSERT OR IGNORE INTO job_meta(job_id) VALUES(?)',(jid,))
            c.execute('UPDATE job_meta SET feedback=?,notes=? WHERE job_id=?',(feedback,text(body.get('notes',''),2000),jid))
        return {'ok':True}

    def account_usage(self, body):
        jid=identifier(body.get('id'))
        with self.db() as c:
            job=c.execute('SELECT j.*,m.accounted FROM jobs j JOIN job_meta m ON m.job_id=j.id WHERE j.id=?',(jid,)).fetchone()
            launch=c.execute('SELECT * FROM launches WHERE job_id=? ORDER BY created DESC LIMIT 1',(jid,)).fetchone()
            if not job or job['accounted'] or job['state'] in ACTIVE or not launch:raise ValueError('Consommation déjà comptée, inconnue ou impression encore active.')
            file=c.execute('SELECT info FROM files WHERE id=?',(launch['file_id'],)).fetchone()
            info=json.loads(file[0]);materials=info.get('filaments',[])
            if not materials:raise ValueError('Le trancheur ne fournit pas de masse par filament. Ajuste le stock manuellement.')
            mappings={m['toolId']:m['slotId'] for m in json.loads(launch['mappings'])}
            snapshot=json.loads(launch['spools'])
            deductions={};cost=0;known_cost=True
            for material in materials:
                slot=mappings.get(material['tool'])
                linked=snapshot.get(str(slot))
                spool=c.execute('SELECT * FROM spools WHERE id=?',(linked['id'],)).fetchone() if linked else None
                if not spool:raise ValueError('La bobine utilisée n’a pas été identifiée au lancement. Ajuste le stock manuellement.')
                deductions[spool['id']]=deductions.get(spool['id'],0)+material['grams']
                if linked['price_kg'] is None:known_cost=False
                else:cost+=linked['price_kg']*material['grams']/1000
            for sid,grams in deductions.items():c.execute('UPDATE spools SET remaining_g=MAX(0,remaining_g-?) WHERE id=?',(grams,sid))
            c.execute('UPDATE job_meta SET accounted=1,estimated_cost=? WHERE job_id=?',(cost if known_cost else None,jid))
        return {'ok':True,'estimated':True}

    def history(self):
        with self.db() as c:
            jobs=[dict(row) for row in c.execute('''SELECT j.*,m.file_id,m.feedback,m.notes,m.estimated_g,m.estimated_cost,m.accounted,c.frames AS capture_frames,(SELECT options FROM launches WHERE job_id=j.id ORDER BY created DESC LIMIT 1) AS print_options
                FROM jobs j LEFT JOIN job_meta m ON m.job_id=j.id LEFT JOIN captures c ON c.job_id=j.id ORDER BY j.last_seen DESC LIMIT 300''')]
            for job in jobs:job['print_options']=json.loads(job['print_options']) if job['print_options'] else None
            events=[dict(row) for row in c.execute('SELECT created,action,result FROM events ORDER BY id DESC LIMIT 50')]
            stats=dict(c.execute("SELECT COUNT(*) AS prints,COALESCE(SUM(elapsed),0) AS seconds,SUM(state='completed') AS completed FROM jobs").fetchone())
        return {'jobs':jobs,'events':events,'stats':stats}
