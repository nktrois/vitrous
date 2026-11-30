"""PC vision tasks and durable text observations. No printer actions or stored frames."""
import base64,json,math,threading,time,uuid
from library import text

class PcVision:
    # A burst of frames a few seconds apart: the toolhead often hides the part on a single frame.
    burst=4;burst_gap=2.5
    def __init__(self,owner):
        self.owner=owner;self.store=owner.store;self.lock=threading.RLock()
        self.seen=0;self.available=[];self.task=None
        with self.store.db() as db:db.execute('CREATE TABLE IF NOT EXISTS vision_observations(id TEXT PRIMARY KEY,created REAL NOT NULL,job_id TEXT,provider TEXT NOT NULL,model TEXT NOT NULL,outcome TEXT NOT NULL,payload TEXT NOT NULL)')

    def public(self):return {'connected':time.time()-self.seen<45,'models':list(self.available),'pending':bool(self.task)}
    def models(self):return list(self.available) if time.time()-self.seen<45 else []
    def job(self):
        with self.store.db() as db:row=db.execute('SELECT id FROM jobs ORDER BY last_seen DESC LIMIT 1').fetchone()
        return row['id'] if row else None

    def record(self,provider,model,outcome,payload,identifier=None,job_id=None):
        with self.store.db() as db:db.execute('INSERT OR IGNORE INTO vision_observations VALUES(?,?,?,?,?,?,?)',(identifier or uuid.uuid4().hex,time.time(),job_id or self.job(),provider,model,outcome,json.dumps(payload,ensure_ascii=False)))
    def history(self,job_id=None):
        with self.store.db() as db:
            rows=db.execute('SELECT * FROM vision_observations WHERE job_id=? ORDER BY created LIMIT 10000',(job_id,)).fetchall() if job_id else db.execute('SELECT * FROM vision_observations ORDER BY created DESC LIMIT 100').fetchall()
        return [dict(row,payload=json.loads(row['payload'])) for row in rows]

    def request(self,model):
        with self.lock:
            if model not in {row['name'] for row in self.models()}:raise ValueError('Le PC de vision doit être connecté avec le modèle choisi déjà chargé.')
            if not self.owner.vision_lock.acquire(blocking=False):raise ValueError('Une analyse est déjà en cours.')
            now=time.time();self.task={'id':uuid.uuid4().hex,'model':model,'created':now,'deadline':now+self.store.settings()['vision_timeout']+30,'leased':False,'job_id':self.job()}
            self.owner.vision.update(running=True,error=None,error_code=None);self.owner.last_vision=now
            return {'accepted':True,'provider':'pc','task_id':self.task['id']}

    def finish(self,result=None,error=None,metrics=None):
        task=self.task
        if not task:return
        if error:
            message='Analyse sur le PC indisponible. Vérifie le worker et le modèle chargé.'
            self.owner.vision.update(running=False,result=None,error=message,error_code=error,checked_at=time.time())
            payload={'error_code':error,'message':message}
            self.record('pc',task['model'],'error',payload,task['id'],task['job_id'])
        else:
            payload={**result,'provider':'pc','model':task['model'],'image_at':task.get('image_at'),'frames':task.get('frames',1),'metrics':metrics or {}}
            self.owner.vision.update(running=False,result=payload,error=None,error_code=None,checked_at=time.time())
            self.record('pc',task['model'],result['status'],payload,task['id'],task['job_id'])
            if result['status']=='check':self.store.alert('vision','vision-'+task['id'],'Une image mérite ton attention',result['reason'],'warning',task['job_id'])
        self.task=None;self.owner.last_vision=time.time();self.owner.vision_lock.release()

    def expire(self):
        with self.lock:
            if self.task and time.time()>self.task['deadline']:self.finish(error='worker_timeout')

    def call(self,body):
        if not isinstance(body,dict):raise ValueError('Requête de vision incorrecte.')
        with self.lock:
            self.expire()
            if body.get('action')=='poll':
                if set(body)-{'action','models'} or not isinstance(body.get('models'),list) or len(body['models'])>32:raise ValueError('Catalogue de vision incorrect.')
                models=[]
                for row in body['models']:
                    if not isinstance(row,dict) or set(row)-{'name','bytes'}:raise ValueError('Modèle de vision incorrect.')
                    name=text(row.get('name'),160,True);size=row.get('bytes')
                    if size is not None and (type(size) not in (int,float) or not math.isfinite(size) or size<0):raise ValueError('Taille de modèle incorrecte.')
                    models.append({'name':name,'bytes':size,'family':'pc-vision'})
                self.available=models;self.seen=time.time()
                task=self.task
                if not task or task['leased']:return {'task':None,'printer_commands':0}
                if task['model'] not in {row['name'] for row in models}:
                    self.finish(error='model_not_loaded');return {'task':None,'printer_commands':0}
                frames=[]
                try:
                    for index in range(self.burst):
                        if index:time.sleep(self.burst_gap)
                        frame,_,frame_at=self.owner.app.camera_hub.frame_after(timeout=12)
                        if len(frame)>2*1024*1024:
                            self.finish(error='frame_too_large');return {'task':None,'printer_commands':0}
                        frames.append((frame,frame_at))
                except Exception:
                    if not frames:
                        self.finish(error='camera_unavailable');return {'task':None,'printer_commands':0}
                frame_at=frames[-1][1]
                images=[base64.b64encode(frame).decode() for frame,_ in frames]
                task.update(leased=True,image_at=frame_at if type(frame_at) in (float,int) and frame_at>0 else time.time(),frames=len(images),deadline=time.time()+self.store.settings()['vision_timeout']+30)
                # "image" stays for workers that predate bursts.
                return {'task':{'id':task['id'],'model':task['model'],'image':images[0],'images':images,'timeout':self.store.settings()['vision_timeout']},'printer_commands':0}
            if body.get('action')=='complete':
                if set(body)-{'action','id','result','error','metrics'}:raise ValueError('Résultat de vision incorrect.')
                if not self.task or not self.task['leased'] or body.get('id')!=self.task['id']:raise ValueError('Analyse expirée ou inconnue.')
                error=body.get('error')
                if error:
                    if error not in ('timeout','unavailable','invalid_response','model_not_loaded'):raise ValueError('Erreur de vision incorrecte.')
                    self.finish(error=error)
                else:
                    result=body.get('result')
                    if not isinstance(result,dict) or set(result)!={'status','reason'} or result['status'] not in ('ok','check','uncertain'):raise ValueError('Observation de vision incorrecte.')
                    result={'status':result['status'],'reason':text(result['reason'],500,True)}
                    metrics=body.get('metrics',{})
                    if not isinstance(metrics,dict) or set(metrics)-{'wall_seconds','prompt_tokens','completion_tokens','total_tokens'} or any(type(value) not in (float,int) or not math.isfinite(value) or value<0 for value in metrics.values()):raise ValueError('Mesures de vision incorrectes.')
                    self.finish(result=result,metrics=metrics)
                return {'accepted':True,'printer_commands':0}
            raise ValueError('Action de vision inconnue.')
