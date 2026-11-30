"""Private per-print exports, streamed without a second permanent video or ZIP."""
import hashlib,json,os,re,zipfile
from pathlib import Path,PurePosixPath
from urllib.parse import urlencode
from library import identifier,ACTIVE
from media import avi_stream

EXTENSIONS={'.scad','.step','.stp','.fcstd','.stl','.3mf','.md','.json','.png','.svg','.py','.txt','.pdf'}
MAX_SOURCES=512*1024**2


def safe_file(root,path,maximum=256*1024**2):
    root=Path(root);path=Path(path)
    try:relative=path.relative_to(root)
    except ValueError:raise ValueError('Fichier hors de l’archive autorisée.') from None
    if any(p in ('.','..') or p.startswith('.') for p in relative.parts):raise ValueError('Chemin d’archive incorrect.')
    if root.is_symlink():raise ValueError('Une racine d’archive ne peut pas être un lien.')
    current=root
    for part in relative.parts:
        current=current/part
        if current.is_symlink():raise ValueError('Un lien symbolique ne peut pas être exporté.')
    if not path.resolve().is_relative_to(root.resolve()) or not path.is_file() or path.stat().st_size>maximum:raise ValueError('Fichier absent ou trop volumineux.')
    return path


def read_json(root,path):
    path=safe_file(root,path,512*1024)
    return json.loads(path.read_text(encoding='utf-8'))


def archive_member(root,folder,name):
    if not isinstance(name,str) or len(name)>200 or '\\' in name or ':' in name or PurePosixPath(name).is_absolute() or any(ord(c)<32 for c in name):raise ValueError('Nom de source incorrect.')
    if Path(name).suffix.lower() not in EXTENSIONS:raise ValueError('Type de source non pris en charge.')
    return safe_file(root,folder/Path(name),64*1024**2)


class Dossiers:
    def __init__(self,app):self.app=app;self.data=app.data

    def sources(self):
        root=self.data/'cad';receipts=root/'receipts'
        if not receipts.is_dir() or receipts.is_symlink() or root.is_symlink():return []
        paths=sorted(receipts.glob('*.json'))
        if len(paths)>1000:raise ValueError('Catalogue de sources trop important pour cet export.')
        values=[]
        for path in paths:
            record=read_json(root,path);project=record.get('project','');version=record.get('version','')
            if not isinstance(project,str) or not isinstance(version,str) or not re.fullmatch('[a-z0-9][a-z0-9_-]{0,79}',project) or not re.fullmatch('[A-Za-z0-9_-]{1,100}',version):continue
            values.append({'id':hashlib.sha256(path.name.encode()).hexdigest()[:32],'project':project,'version':version,'folder':root/project/version,'files':record.get('files',{})})
        return values

    def prepare(self,jid,source_id=None):
        identifier(jid)
        if source_id is not None:identifier(source_id)
        with self.app.store.db() as db:
            raw=db.execute('SELECT j.*,m.file_id,m.feedback,m.notes FROM jobs j LEFT JOIN job_meta m ON m.job_id=j.id WHERE j.id=?',(jid,)).fetchone()
            launch=db.execute('SELECT mappings,options,spools FROM launches WHERE job_id=? ORDER BY created DESC LIMIT 1',(jid,)).fetchone()
            capture=db.execute('SELECT * FROM captures WHERE job_id=?',(jid,)).fetchone()
        if not raw:raise ValueError('Impression inconnue.')
        job=dict(raw);capture=dict(capture) if capture else None;files=[];missing=[];proofs=[];prepared_source_hash=None
        file=None
        if job['file_id']:
            try:
                row,path=self.app.store.file(job['file_id'],include_trash=True)
                safe_file(self.data,path);file={k:row.get(k) for k in ('id','name','sha256','size','info','profile_name')}
                files.append({'entry':'fabrication/print'+Path(row['name']).suffix.lower(),'path':path,'sha256':row['sha256'],'size':path.stat().st_size})
            except ValueError:missing.append('fichier_tranche')
        else:missing.append('fichier_tranche')
        root=self.data/'print-preparations'
        if root.is_dir() and not root.is_symlink() and file:
            folders=sorted(p for p in root.iterdir() if p.is_dir() and not p.is_symlink())
            if len(folders)>1000:raise ValueError('Trop de préparations à examiner.')
            for folder in folders:
                if not (folder/'receipt.json').is_file():continue
                receipt=read_json(root,folder/'receipt.json')
                if receipt.get('sha256')!=file['sha256']:continue
                manifest=read_json(root,folder/'manifest.json');hashes=manifest.get('hashes',{})
                if hashes.get('ready.3mf')!=file['sha256']:continue
                recipe=read_json(root,folder/'recipe.json');prepared_source_hash=recipe.get('source_sha256')
                for name,sha in hashes.items():
                    if name=='ready.3mf':continue
                    path=archive_member(root,folder,name);files.append({'entry':'preparation/'+name,'path':path,'sha256':sha,'size':path.stat().st_size})
                proofs.append('preparation_liee_par_sha256');break
        if not prepared_source_hash:missing.append('recette_de_preparation')
        candidates=self.sources();selected=next((s for s in candidates if s['id']==source_id),None) if source_id else None
        if source_id and not selected:raise ValueError('Archive CAO inconnue.')
        basis='selected_for_export' if selected else None
        if not selected:
            matches=[s for s in candidates if isinstance(s['files'],dict) and prepared_source_hash and prepared_source_hash in s['files'].values()]
            if len(matches)==1:selected=matches[0];basis='exact_source_sha256'
        if selected:
            if not isinstance(selected['files'],dict) or len(selected['files'])>500:raise ValueError('Manifest des sources incorrect.')
            for name,sha in selected['files'].items():
                path=archive_member(self.data/'cad',selected['folder'],name)
                files.append({'entry':'sources/'+name,'path':path,'sha256':sha,'size':path.stat().st_size})
        else:missing.append('sources_CAO_modifiables')
        if sum(f['size'] for f in files)>MAX_SOURCES:raise ValueError('Plus de 512 Mio de sources dans cet export.')
        if len({f['entry'] for f in files})!=len(files):raise ValueError('Sources portant le même nom dans l’archive.')
        for f in files:
            if not isinstance(f['sha256'],str) or not re.fullmatch('[a-f0-9]{64}',f['sha256']):raise ValueError('Empreinte de source incorrecte.')
        telemetry=self.app.replay.summary(jid) if self.app.replay else {'samples':0,'partial':True}
        if not telemetry.get('samples'):missing.append('mesures_des_sondes')
        video=[]
        if capture and not 0<=capture['frames']<=10000:raise ValueError('Nombre d’images incorrect.')
        if capture and capture['frames'] and capture['state']!='removed':
            for index in range(capture['frames']):video.append(safe_file(self.data,self.app.media.frame(jid,index),2*1024**2))
        else:missing.append('timelapse')
        options=json.loads(launch['options']) if launch else None
        refs=options.get('calibration_references',[]) if options else []
        with self.app.store.db() as db:
            records=[dict(db.execute('SELECT * FROM calibrations WHERE id=?',(cid,)).fetchone()) for cid in refs if db.execute('SELECT 1 FROM calibrations WHERE id=?',(cid,)).fetchone()]
        for record in records:record['conditions']=json.loads(record['conditions'])
        metadata={'schema':1,'job':job,'file':file,'launch':{'options_requested':options,'mappings':json.loads(launch['mappings']) if launch else None,
                    'spools_at_launch':json.loads(launch['spools']) if launch else None},'calibration_records':records,'calibration_requests_are_not_completion_evidence':True,
                  'recording':telemetry,'capture':capture,'vision_observations':self.app.automations.pc.history(jid),'source_association':{'basis':basis,'project':selected['project'],'version':selected['version']} if selected else None,
                  'missing':missing,'proofs':proofs,'part_temperature_measured':False}
        ready=job['state'] not in ACTIVE and (not capture or capture['state']!='recording')
        query='?'+urlencode({'source_id':source_id}) if source_id else ''
        public={'schema':1,'job_id':jid,'ready':ready,'metadata':metadata,'files':[{k:v for k,v in f.items() if k!='path'} for f in files],
                'available_sources':[{k:s[k] for k in ('id','project','version')} for s in candidates],
                'timelapse_frames':len(video),'images_in_export':bool(video),'download_url':'/api/dossiers/job/'+jid+'/download'+query,
                'streamed_export':True,'permanent_duplicate_bytes':0}
        return public,files,video

    def describe(self,jid,source_id=None):return self.prepare(jid,source_id)[0]

    def export(self,jid,sink,source_id=None):
        public,files,video=self.prepare(jid,source_id)
        if not public['ready']:raise ValueError('Attends la fin du travail et de son enregistrement avant l’export complet.')
        # Verify the archived sources before writing any ZIP bytes. The caller sends headers only after preflight.
        for item in files:
            with item['path'].open('rb') as stream:
                if hashlib.file_digest(stream,'sha256').hexdigest()!=item['sha256']:raise ValueError('Une source ne correspond plus à son empreinte archivée.')
        def write_zip():
            with zipfile.ZipFile(sink,'w',compression=zipfile.ZIP_STORED,allowZip64=True) as archive:
                archive.writestr('dossier.json',json.dumps({**public['metadata'],'source_files':public['files']},ensure_ascii=False,indent=2).encode())
                archive.writestr('LISEZ-MOI.txt','Dossier privé d’impression. Sources, mesures et images disponibles au moment de cet export.\nLes températures sont celles des sondes machine ; aucune température de pièce mesurée.\nLes fichiers manquants sont signalés dans dossier.json.\nUne association de sources selected_for_export est déclarée, sans preuve d’identité géométrique.\nAucune calibration accomplie n’est déduite d’une simple demande.\n'.encode())
                for item in files:
                    digest=hashlib.sha256()
                    with item['path'].open('rb') as source,archive.open(item['entry'],'w',force_zip64=True) as destination:
                        while block:=source.read(65536):digest.update(block);destination.write(block)
                    if digest.hexdigest()!=item['sha256']:raise ValueError('Source modifiée pendant l’export ; archive incomplète.')
                if self.app.replay and public['metadata']['recording'].get('samples'):
                    with archive.open('mesures/sondes.csv','w',force_zip64=True) as destination:
                        for chunk in self.app.replay.csv(jid):destination.write(chunk)
                if video:
                    length,chunks=avi_stream(video)
                    with archive.open('timelapse.avi','w',force_zip64=True) as destination:
                        for chunk in chunks:destination.write(chunk)
                archive.writestr('export-status.json',json.dumps({'complete':True,'source_hashes_verified':True,'timelapse_frames':len(video)}).encode())
        return write_zip
