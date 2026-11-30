"""Recording health and numeric monitoring. No machine commands or camera images."""
import json,math,shutil,time,uuid

ACTIVE={'printing','paused','pausing','heating','resuming','preparing','calibrating','busy'}
STATES={'ready':0,'idle':0,'completed':1,'printing':2,'paused':3,'pausing':3,'heating':4,'resuming':4,'preparing':4,'calibrating':4,'busy':4,'error':5,'cancelled':6,'canceled':6}
LEVELS={'ok':0,'disabled':0,'unknown':1,'warning':1,'error':2}


class Diagnostics:
    def __init__(self,app):
        self.app=app;self.started=time.time();self.last_tick=0;self.error=None
        with app.store.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS recording_incidents(name TEXT PRIMARY KEY,level TEXT NOT NULL,since REAL NOT NULL,episode TEXT NOT NULL,notified INTEGER NOT NULL DEFAULT 0)')

    def snapshot(self):
        now=time.time();app=self.app;status=app.status();settings=app.store.settings();state=status.get('state') or {}
        fresh=bool(status.get('connected') and status.get('age_seconds') is not None and status['age_seconds']<35)
        active=bool(fresh and state.get('state') in ACTIVE and state.get('file'))
        media=app.media.status();camera=app.camera_hub.health();push=app.automations.public()['notifications']
        replay=app.replay.status() if app.replay else {'enabled':False,'bytes':0,'limit_bytes':0,'error':'Enregistreur indisponible','sessions':[]}
        with app.store.db() as db:
            row=db.execute('SELECT id,started FROM jobs ORDER BY last_seen DESC LIMIT 1').fetchone()
            failed=db.execute("SELECT COUNT(*) FROM alerts WHERE push_state='failed' AND created>?",(now-3600,)).fetchone()[0]
        job=dict(row) if row else None;checks=[]
        def add(key,level,message,**details):checks.append({'key':key,'level':level,'message':message,'details':details})
        def quota(key,used,limit,message):
            ratio=used/limit if limit else 0
            add(key,'error' if ratio>=.98 else 'warning' if ratio>=.85 else 'ok',message,used_bytes=used,limit_bytes=limit,percent=round(ratio*100,2))
        add('printer','ok' if fresh else 'warning' if status.get('configured') else 'disabled','Liaison récente' if fresh else 'Liaison en attente',age_seconds=status.get('age_seconds'),state=state.get('state'))
        quota('timelapse_storage',media['bytes'],media['limit'],'Stockage des timelapses')
        quota('library_storage',status['library_bytes'],status['library_limit'],'Bibliothèque, corbeille incluse')
        quota('telemetry_storage',replay['bytes'],replay['limit_bytes'],'Stockage des mesures de relecture')
        disk=shutil.disk_usage(app.data);free=disk.free
        add('disk','error' if free<10*1024**3 else 'warning' if free<20*1024**3 else 'ok','Espace libre du volume',free_bytes=free,total_bytes=disk.total)
        grace=active and now-max(self.started,job['started'] if job else self.started)<120
        capture=next((c for c in media['items'] if job and c['job_id']==job['id']),None)
        camera_age=camera.get('frame_age')
        camera_bad=camera_age is None or camera_age>max(90,settings['capture_interval']*6)
        add('camera','disabled' if not active or not settings['timelapse'] else 'unknown' if grace else 'error' if camera_bad else 'ok',
            'Caméra nécessaire à la capture' if active and settings['timelapse'] else 'Caméra sans capture attendue',age_seconds=camera_age)
        capture_bad=not capture or not capture['frames'] or now-capture['updated']>max(90,settings['capture_interval']*6)
        add('capture','disabled' if not active or not settings['timelapse'] else 'unknown' if grace else 'error' if capture_bad or capture['state']=='limit' else 'ok',
            'Enregistrement des images',frames=capture['frames'] if capture else 0,last_recorded_at=capture['updated'] if capture else None)
        session=next((s for s in replay['sessions'] if job and s['id']==job['id']),None)
        telemetry_bad=not session or now-session['last_at']>90
        add('telemetry','error' if replay.get('error') or not replay['enabled'] else 'disabled' if not active else 'unknown' if grace else 'error' if telemetry_bad else 'ok',
            'Enregistrement des mesures',last_recorded_at=session['last_at'] if session else None)
        add('notifications','disabled' if not push['configured'] else 'warning' if push.get('last_error') or failed else 'ok','Notifications ntfy',failed_last_hour=failed)
        vision=app.automations.vision;enabled=active and settings['vision_auto'] and bool(settings['vision_model'])
        pc=app.automations.pc.public()
        disconnected=settings['vision_provider']=='pc' and not pc['connected']
        # A connected worker whose chosen model was unloaded receives no task, so no analysis can fail: report it.
        model_missing=settings['vision_provider']=='pc' and pc['connected'] and settings['vision_model'] not in {row['name'] for row in pc['models']}
        level='disabled' if not enabled else 'warning' if disconnected or model_missing or vision.get('error') else 'unknown' if vision.get('running') or not vision.get('result') else 'ok'
        add('vision',level,'Surveillance visuelle',provider=settings['vision_provider'],last_result_at=vision.get('checked_at'))
        add('worker','error' if app.automations.last_tick_error or self.error else 'ok','Automatisations et diagnostic')
        return {'schema':1,'checked_at':now,'active':active,'checks':checks,'images_included':False,'automatic_printer_actions':False}

    def tick(self):
        now=time.time()
        if now-self.last_tick<30:return
        self.last_tick=now
        try:
            report=self.snapshot()
            # Connectivity is already handled by the print worker. Do not alert for an intentionally switched-off idle printer.
            silent={'printer','notifications'}
            for check in report['checks']:
                if check['key'] in silent or check['level'] in ('disabled','unknown'):continue
                bad=check['level'] in ('warning','error')
                with self.app.store.db() as db:
                    old=db.execute('SELECT * FROM recording_incidents WHERE name=?',(check['key'],)).fetchone()
                    if bad:
                        if not old or old['level']=='ok':
                            db.execute('INSERT OR REPLACE INTO recording_incidents VALUES(?,?,?,?,0)',(check['key'],check['level'],now,uuid.uuid4().hex));continue
                        if now-old['since']<60:continue
                        if not old['notified']:
                            self.app.store.alert('recording','recording-'+check['key']+'-'+old['episode'],'Vitrous : '+check['message'],
                                'Surveillance visuelle indisponible : vérifier le modèle de vision dans Diagnostic. L’impression continue indépendamment.' if check['key']=='vision' else
                                'Enregistrement ou stockage à vérifier dans Diagnostic. L’impression continue indépendamment.','warning')
                            db.execute('UPDATE recording_incidents SET notified=1,level=? WHERE name=?',(check['level'],check['key']))
                    elif old and old['level']!='ok':
                        if old['notified']:
                            self.app.store.alert('recording','recovery-'+check['key']+'-'+old['episode'],'Vitrous : retour à la normale',check['message'],'info')
                        db.execute("UPDATE recording_incidents SET level='ok',since=? WHERE name=?",(now,check['key']))
            self.error=None
        except Exception:self.error='Diagnostic temporairement indisponible.'

    def metrics(self):
        report=self.snapshot();status=self.app.status();state=status.get('state') or {};fresh=status.get('connected') and status.get('age_seconds') is not None and status['age_seconds']<35
        values={'heartbeat':time.time(),'connected':int(bool(fresh)),'active':int(report['active']),'state':STATES.get(state.get('state'),-1),
                'data_age_seconds':status.get('age_seconds'),'health':max((LEVELS[c['level']] for c in report['checks'] if c['key']!='printer'),default=0)}
        for c in report['checks']:
            values['check_'+c['key']]=LEVELS[c['level']]
            for k,v in c['details'].items():
                if k in ('used_bytes','limit_bytes','free_bytes','percent','failed_last_hour','frames') and isinstance(v,(int,float)):values[c['key']+'_'+k]=v
        if fresh:
            for key in ('progress','layer','layers','elapsed','remaining','bed','bed_target','chamber','chamber_target'):values[key]=state.get(key)
            for i,(actual,target) in enumerate(zip(state.get('nozzles') or [],state.get('nozzle_targets') or []),1):values['t'+str(i)]=actual;values['target'+str(i)]=target
        return {k:v for k,v in values.items() if isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)}
