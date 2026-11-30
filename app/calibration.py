"""Owner-confirmed calibration notes. Requests and completed prints are not evidence."""
import json,time,uuid
from library import text,numeric,identifier


class CalibrationBook:
    def __init__(self,store,nozzle_count=lambda:4):
        self.store=store
        self.nozzle_count=nozzle_count
        with store.db() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS calibration_context(id INTEGER PRIMARY KEY CHECK(id=1),revision INTEGER NOT NULL,value TEXT NOT NULL,updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS calibrations(id TEXT PRIMARY KEY,kind TEXT NOT NULL,performed REAL NOT NULL,confirmed REAL NOT NULL,revision INTEGER NOT NULL,conditions TEXT NOT NULL,notes TEXT NOT NULL,invalidated REAL,reason TEXT NOT NULL DEFAULT '');''')
            db.execute("INSERT OR IGNORE INTO calibration_context VALUES(1,0,?,?)",(json.dumps({'plate':'','nozzles':['']*4}),time.time()))

    def context(self):
        with self.store.db() as db:row=db.execute('SELECT * FROM calibration_context WHERE id=1').fetchone()
        value=json.loads(row['value']);count=self.nozzle_count()
        value['nozzles']=(value['nozzles']+['']*count)[:count]
        return {**value,'revision':row['revision'],'updated_at':row['updated'],'complete':bool(value['plate'] and all(value['nozzles']))}

    def status(self):
        context=self.context();now=time.time()
        with self.store.db() as db:rows=[dict(r) for r in db.execute('SELECT * FROM calibrations ORDER BY performed DESC,confirmed DESC LIMIT 100')]
        for row in rows:
            row['conditions']=json.loads(row['conditions']);row['age_seconds']=max(0,now-row['performed'])
            row['same_declared_context']=context['complete'] and row['revision']==context['revision'] and row['invalidated'] is None
            row['evidence']='owner_confirmation';row['automatically_verified']=False
        return {'context':context,'records':rows,'automatic_skip':False,'conditions_must_be_compared':True}

    def update(self,body):
        if not isinstance(body,dict) or set(body)-{'action','confirmed_by_user','expected_revision','context','record','id','reason'}:raise ValueError('Arguments de calibration inconnus.')
        if body.get('confirmed_by_user') is not True:raise ValueError('La confirmation du propriétaire est requise ; une demande de calibration ne prouve pas son exécution.')
        context=self.context()
        if type(body.get('expected_revision')) is not int or body['expected_revision']!=context['revision']:raise ValueError('Le contexte a changé. Relis les calibrations avant de confirmer.')
        action=body.get('action');now=time.time()
        if action=='context':
            raw=body.get('context')
            if not isinstance(raw,dict) or set(raw)!={'plate','nozzles'}:raise ValueError('Indique la plaque et les buses déclarées.')
            nozzles=raw['nozzles']
            if not isinstance(nozzles,list) or len(nozzles)!=self.nozzle_count():raise ValueError(f'{self.nozzle_count()} description(s) de buse attendue(s) pour cette imprimante.')
            value={'plate':text(raw['plate'],120),'nozzles':[text(n,80) for n in nozzles]}
            if value=={k:context[k] for k in value}:return self.status()
            with self.store.db() as db:
                changed=db.execute('UPDATE calibration_context SET revision=revision+1,value=?,updated=? WHERE id=1 AND revision=?',(json.dumps(value),now,context['revision'])).rowcount
                if not changed:raise ValueError('Contexte modifié en parallèle ; relis-le.')
        elif action=='confirm':
            raw=body.get('record')
            if not isinstance(raw,dict) or set(raw)-{'kind','performed_at','bed','chamber','head','material_grade','nozzle_temperature','profile','notes'}:raise ValueError('Données de calibration incorrectes.')
            kind=raw.get('kind')
            if kind not in ('leveling','flow'):raise ValueError('Choisis nivellement ou débit.')
            performed=numeric(raw.get('performed_at',now),now-366*86400,now+5)
            conditions={'bed':numeric(raw.get('bed'),0,110,optional=True),'chamber':numeric(raw.get('chamber'),0,65,optional=True)}
            conditions['machine_context']={k:context[k] for k in ('plate','nozzles','revision','complete')}
            if kind=='leveling' and conditions['bed'] is None:raise ValueError('Indique la température du plateau lors du nivellement.')
            if kind=='flow':
                if type(raw.get('head')) is not int or raw['head'] not in range(1,5):raise ValueError('Indique la tête physique, de 1 à 4.')
                conditions.update(head=raw['head'],material_grade=text(raw.get('material_grade',''),120),profile=text(raw.get('profile',''),160),
                                  nozzle_temperature=numeric(raw.get('nozzle_temperature'),0,320))
                if not conditions['material_grade']:raise ValueError('Indique le grade de filament réellement calibré.')
            with self.store.db() as db:
                current=db.execute('SELECT revision FROM calibration_context WHERE id=1').fetchone()[0]
                if current!=context['revision']:raise ValueError('Contexte modifié en parallèle ; relis-le.')
                db.execute('INSERT INTO calibrations(id,kind,performed,confirmed,revision,conditions,notes) VALUES(?,?,?,?,?,?,?)',
                           (uuid.uuid4().hex,kind,performed,now,context['revision'],json.dumps(conditions),text(raw.get('notes',''),1000)))
        elif action=='invalidate':
            cid=identifier(body.get('id'));reason=text(body.get('reason',''),300)
            if not reason:raise ValueError('Indique ce qui a changé ou le motif du retrait.')
            with self.store.db() as db:
                if not db.execute('SELECT 1 FROM calibrations WHERE id=?',(cid,)).fetchone():raise ValueError('Calibration inconnue.')
                db.execute('UPDATE calibrations SET invalidated=COALESCE(invalidated,?),reason=? WHERE id=?',(now,reason,cid))
        else:raise ValueError('Action de calibration inconnue.')
        return self.status()

    def references(self,values):
        if values is None:return []
        if not isinstance(values,list) or not 1<=len(values)<=5 or len(set(str(v) for v in values))!=len(values):raise ValueError('Références de calibration incorrectes.')
        records={r['id']:r for r in self.status()['records']};result=[]
        for cid in values:
            identifier(cid);row=records.get(cid)
            if not row or not row['same_declared_context']:raise ValueError('Cette calibration ne correspond plus au contexte déclaré.')
            result.append(cid)
        return result
