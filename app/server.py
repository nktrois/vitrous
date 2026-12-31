"""Vitrous HTTP server. Python standard library only."""
import contextlib
import csv
import io
import json
import math
import mimetypes
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from printer import ACTIVE, IDLE, Camera, Printer, PrinterError, discover
from storage import MAX_FILE, MAX_LIBRARY, filename
from library import Store, identifier
from media import CameraHub, Timelapses
from automation import Automations
from routines import Routines
from planning import Planning, allowance
from replay import Replay, job_data as replay_job, gcode as replay_gcode

ROOT = Path(__file__).resolve().parent
import runtime
import access
import machines
from preparation_import import import_preparation, MAX_IMPORT
ACTIONS = {'pause', 'resume', 'cancel', 'light-on', 'light-off', 'transfer', 'start','set-temperatures','clear-platform'}
CONFIRM_ATTEMPTS = 5

from calibration import CalibrationBook
from diagnostics import Diagnostics
from dossiers import Dossiers
from chat import Chat

class App:
    def __init__(self, data, start_poller=True):
        self.data = Path(data)
        self.store = Store(self.data)
        self.calibrations=CalibrationBook(self.store,lambda:machines.PROFILES[self.machine()]['nozzles'])
        self.bundle_transfer=threading.BoundedSemaphore(1)
        self.csrf = secrets.token_urlsafe(32)
        self.lock = threading.RLock()
        self.upload_lock = threading.Lock()
        self.camera_slot = threading.BoundedSemaphore(1)
        self.camera_streams = threading.BoundedSemaphore(4)
        self.config = None
        self.camera_config = None
        self.state = None
        self.connected = False
        self.error = None
        self.checked_at = None
        self.challenges = {}
        self.stopping = threading.Event()
        config = self.data/'config/printer.json'
        if config.exists():
            self.config = json.loads(config.read_text())
            Printer(self.config)
        camera_config = self.data/'config/camera.json'
        if camera_config.exists():
            self.camera_config = json.loads(camera_config.read_text())
            Camera(self.camera_config)
        self.camera_hub=CameraHub(self.camera_client)
        self.media=Timelapses(self.store,self.camera_hub)
        self.automations=Automations(self)
        self.routines=Routines(self)
        self.replay_transfer=threading.BoundedSemaphore(1)
        try:self.replay=Replay(self.data)
        except (OSError,ValueError,sqlite3.Error):self.replay=None
        self.planning=Planning(self)
        self.dossiers=Dossiers(self)
        self.diagnostics=Diagnostics(self)
        self.chat=Chat(self)
        self.poller_started=False
        if start_poller:self.start()

    def start(self):
        with self.lock:
            if self.poller_started:return
            self.poller_started=True
            threading.Thread(target=self.background, daemon=True).start()
            threading.Thread(target=self.background_automations,name='atelier-automations',daemon=True).start()

    def close(self):
        self.stopping.set()
        self.chat.stop()
        self.camera_hub.close()

    def background_automations(self):
        while not self.stopping.is_set():
            self.automations.tick()
            self.routines.tick()
            if self.replay:
                try:
                    with self.store.db() as c:
                        job=c.execute('SELECT j.*,m.file_id FROM jobs j LEFT JOIN job_meta m ON m.job_id=j.id ORDER BY j.last_seen DESC LIMIT 1').fetchone()
                    self.replay.sample(self.status(),dict(job) if job else None)
                except Exception:self.replay.error='Enregistrement des mesures temporairement indisponible.'
            self.diagnostics.tick()
            self.stopping.wait(5)

    def client(self):
        if not self.config:
            raise ValueError('Le pilotage local n’est pas connecté. La caméra seule conserve l’application Flashforge.')
        return Printer(self.config)

    def camera_client(self):
        if self.config:
            return self.client()
        if self.camera_config:
            return Camera(self.camera_config)
        raise ValueError('Configure la caméra ou le pilotage local.')

    def poll(self):
        try:
            state = self.client().detail()
            self.state, self.connected, self.error = state, True, None
            self.store.observe(state)
            self.routines.light_observation(state)
            return state
        except (PrinterError, ValueError) as error:
            self.connected, self.error = False, str(error)
            self.routines.light_observation(None)
            raise
        finally:
            self.checked_at = time.time()

    def background(self):
        while not self.stopping.is_set():
            if self.config:
                with self.lock:
                    with contextlib.suppress(PrinterError, ValueError):
                        self.poll()
            delay = 5 if self.connected and self.state and self.state['state'] in ACTIVE else 10 if self.connected else 30
            self.stopping.wait(delay)

    def machine(self):
        # Configurations saved before multi-model support belong to a Creator 5 Pro.
        return (self.state or {}).get('machine') or (self.config or {}).get('machine') or 'creator-5-pro'

    def controls_enabled(self):
        return machines.PROFILES[self.machine()]['verified'] or runtime.UNVERIFIED_CONTROL

    def status(self):
        usage=self.store.usage();settings=self.store.settings()
        machine=machines.public(self.machine()) if self.config else None
        if machine:machine['controls_enabled']=self.controls_enabled()
        return {'configured': bool(self.config), 'connected': self.connected,'pending_launch':self.store.pending_launch(),
                'scheduled_print':self.routines.current(),
                'machine': machine,
                'camera_configured': bool(self.config or self.camera_config),
                'theme':settings['theme'],'timelapse_enabled':settings['timelapse'],
                'camera_health':self.camera_hub.health(),
                'connection_mode': 'full' if self.config else 'camera' if self.camera_config else 'unconfigured',
                'state': self.state, 'error': self.error, 'checked_at': self.checked_at,
                'age_seconds': time.time()-self.state['observed_at'] if self.state else None,
                'server_time': time.time(), 'poll_seconds': 5 if self.state and self.state['state'] in ACTIVE else 10,
                'library_bytes': usage['bytes'],'file_count':usage['count'],
                'library_limit': MAX_LIBRARY, 'file_limit': MAX_FILE}

    def print_plan(self, body):
        row,path=self.store.file(body.get('file_id'))
        if not row['info'].get('sliced'):
            raise ValueError('Choisis une plaque déjà tranchée pour estimer sa durée.')
        options={key:body.get(key,default) for key,default in (('leveling',True),('flow_calibration',False))}
        if any(type(value) is not bool for value in options.values()):
            raise ValueError('Option de calibration incorrecte.')
        state=self.state or {}
        selected=body.get('mappings')
        if selected is not None and self.connected:
            mappings=self.mappings(row,{'mappings':selected,'manual_tools':body.get('manual_tools') is True},state)
        else:
            mappings=[]
        return self.planning.plan(row,path,options,state,mappings,body.get('preparation_minutes'))

    def overview(self):
        return {'status':self.status(),'settings':self.store.settings(),'camera':self.camera_hub.health(),
                'alerts':self.store.alerts(),'queue':self.store.queue(),
                'automations':self.automations.public(),'history':self.store.history(),'schedules':self.routines.recent(),
                'timing':self.planning.live(self.state,next(iter(self.store.history()['jobs']),None))}

    def configure_camera(self, body):
        candidate = {'host': body.get('host', '')}
        client = Camera(candidate)
        with self.lock:
            if self.config:
                raise ValueError('Le pilotage local est déjà configuré ; sa caméra utilise la même adresse.')
            upstream, _ = client.camera()
            upstream.close()
            directory = self.data/'config'
            directory.mkdir(mode=0o700, exist_ok=True)
            temporary = directory/'camera.new'
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            os.chmod(temporary, 0o600)
            with os.fdopen(fd, 'w') as stream:
                json.dump(candidate, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, directory/'camera.json')
            self.camera_config = candidate
            self.camera_hub.invalidate()
            self.challenges.clear()
            self.store.event('camera-connection', 'confirmed')
        return {'ok': True, 'mode': 'camera', 'controls_available': False}

    def configure(self, body):
        candidate = {key: body.get(key, '') for key in ('host', 'serial', 'code')}
        if not candidate['serial']:
            candidate['serial']=discover(candidate['host'])['serial']
        client = Printer(candidate)
        with self.lock:
            state = client.detail()
            candidate['machine'] = state['machine']
            directory = self.data/'config'
            directory.mkdir(mode=0o700, exist_ok=True)
            temporary = directory/'printer.new'
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            os.chmod(temporary, 0o600)
            with os.fdopen(fd, 'w') as stream:
                json.dump(candidate, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, directory/'printer.json')
            self.config = candidate
            self.camera_hub.invalidate()
            self.state, self.connected, self.error, self.checked_at = state, True, None, time.time()
            self.challenges.clear()
            self.store.event('connection', 'confirmed')
        return {'ok': True, 'model': state['model'], 'firmware': state['firmware']}

    def allowed(self, action, state):
        status = state['state']
        if action == 'pause':
            return status == 'printing'
        if action == 'resume':
            return status == 'paused'
        if action == 'cancel':
            return status in ACTIVE or (status == 'error' and bool(state['file']))
        if action in ('start', 'transfer'):
            return status in IDLE and self.store.pending_launch() is None
        if action=='set-temperatures':return status in IDLE|{'printing','paused','heating','resuming'}
        if action=='clear-platform':return status in IDLE|{'completed','cancelled','canceled'}
        return action in ('light-on', 'light-off')

    def challenge(self, body):
        action = body.get('action')
        if action not in ACTIONS:
            raise ValueError('Commande inconnue.')
        with self.lock:
            state = self.poll()
            if action in ('start','transfer') and self.store.pending_launch():
                raise ValueError('Un lancement reste à vérifier. Consulte son état puis utilise la résolution après vérification physique du plateau.')
            if action in ('start','transfer') and self.routines.current():
                raise ValueError('Une impression est programmée. Annule-la avant d’en lancer ou d’en envoyer une autre.')
            start_at=finish_at=None
            if 'start_at' in body or 'finish_at' in body:
                if action!='start':raise ValueError('Seule une impression peut être programmée.')
                if body.get('finish_at') is not None:
                    finish_at=body['finish_at']
                elif body.get('start_at') is not None:
                    start_at,finish_at=Routines.check_time(body['start_at'])
            machine=self.machine();profile=machines.PROFILES[machine]
            if not self.controls_enabled() and action not in ('light-on','light-off'):
                raise ValueError(profile['name']+' : modèle pas encore vérifié sur une vraie machine, Vitrous reste en surveillance. Voir ATELIER_UNVERIFIED_CONTROL dans la configuration.')
            if not self.allowed(action, state):
                raise ValueError('Cette action n’est pas disponible dans l’état actuel de l’imprimante.')
            targets=None
            if action=='set-temperatures':
                allowed_keys=machines.temperature_keys(machine)
                values=body.get('targets')
                if not isinstance(values,dict) or not values or set(values)-set(allowed_keys):raise ValueError('Choisis au moins une consigne connue pour cette imprimante.')
                targets={}
                for key,value in values.items():
                    if type(value) not in (int,float) or not 0<=value<=machines.temperature_limit(machine,key):
                        limits=profile['limits']
                        raise ValueError(f'Consigne hors des limites de l’application : buse {limits["nozzle"]} °C, plateau {limits["bed"]} °C'+(f', chambre {limits["chamber"]} °C.' if profile['chamber'] else '.'))
                    targets[key]=value
            file_id = body.get('file_id') if action in ('transfer', 'start') else None
            if file_id:
                row, _ = self.store.file(file_id)
                if not row['info']['sliced']:
                    raise ValueError('Envoie un 3MF avec une seule plaque déjà tranchée pour la '+profile['name']+'.')
            elif action in ('transfer', 'start'):
                raise ValueError('Choisis un fichier.')
            plan=None
            if action=='start':
                plan=self.print_plan({**body,'file_id':file_id})
            if finish_at is not None:
                if type(finish_at) not in (int,float) or not math.isfinite(finish_at):
                    raise ValueError('Choisis une heure de fin souhaitée valide.')
                if plan['slicer_seconds'] is None:
                    raise ValueError('Le fichier ne contient pas de durée estimée utilisable pour une heure de fin.')
                if plan['preparation_allowance_seconds'] is None:
                    raise ValueError('Renseigne une marge pour le chauffage et les calibrations ; leur durée n’est pas encore estimée.')
                start_at,finish_at=Routines.check_time(finish_at-plan['budget_seconds'],finish_at)
            for key in ('leveling','flow_calibration'):
                if key in body and (action!='start' or type(body[key]) is not bool):raise ValueError('Option de calibration incorrecte.')
            references=self.calibrations.references(body.get('calibration_references')) if action=='start' else []
            queue_id=body.get('queue_id') if action=='start' else None
            if queue_id:
                identifier(queue_id)
                with self.store.db() as c:
                    queued=c.execute('SELECT * FROM queue WHERE id=?',(queue_id,)).fetchone()
                if not queued or queued['state']!='waiting' or queued['file_id']!=file_id:
                    raise ValueError('La file a changé. Actualise-la avant de lancer.')
            self.challenges = {key: value for key, value in self.challenges.items() if value['until'] > time.time()}
            if len(self.challenges) > 64:
                self.challenges.clear()
            token = secrets.token_urlsafe(24)
            self.challenges[token] = {'action': action, 'file_id': file_id, 'file': state['file'],
                                      'queue_id':queue_id,'calibration_references':references,
                                      'leveling':body.get('leveling',True),'flow_calibration':body.get('flow_calibration',False),
                                      'targets':targets,'start_at':start_at,'finish_at':finish_at,'planning':plan,
                                      'elapsed': state['elapsed'], 'until': time.time()+90}
            return {'challenge': token, 'expires_in': 90, 'file': state['file'], 'state': state['state'], 'slots': state['slots'],'planning':plan}

    def mappings(self, row, body, state):
        chosen = body.get('mappings')
        if not machines.PROFILES[self.machine()]['slots']:
            return self.single_material(row, chosen, state)
        if not isinstance(chosen, list) or not 1 <= len(chosen) <= 4:
            raise ValueError('Associe chaque filament du fichier à un emplacement chargé.')
        tools = {item['tool']: item for item in row['info']['tools']}
        if not tools and body.get('manual_tools') is not True:
            raise ValueError('Déclare les filaments utilisés dans le trancheur.')
        slots = {item['slot']: item for item in state['slots'] if item['loaded']}
        result = []
        seen = set()
        for item in chosen:
            if not isinstance(item,dict):raise ValueError('Association filament/emplacement incorrecte.')
            tool, slot = item.get('tool'), item.get('slot')
            if type(tool) is not int or tool not in range(4) or tool in seen or type(slot) is not int or slot not in slots:
                raise ValueError('Association filament/emplacement incorrecte.')
            seen.add(tool)
            source = tools.get(tool)
            loaded = slots[slot]
            color = source.get('color') if source else item.get('color')
            if not re.fullmatch('#[0-9A-Fa-f]{6}', color or '') or not loaded['color'] or not loaded['material']:
                raise ValueError('Couleur ou matière inconnue. Vérifie les filaments sur l’imprimante.')
            if source and source['material'] and source['material'].casefold() != loaded['material'].casefold():
                raise ValueError('La matière chargée ne correspond pas à celle du fichier tranché.')
            result.append({'toolId': tool, 'slotId': slot, 'materialName': loaded['material'],
                           'toolMaterialColor': color.upper(), 'slotMaterialColor': loaded['color'].upper()})
        if tools and seen != set(tools):
            raise ValueError('Associe tous les filaments décrits dans le 3MF, sans en ajouter.')
        return result

    def single_material(self, row, chosen, state):
        """Machines without a material station: one filament, nothing to map."""
        if chosen not in (None, []):
            raise ValueError('Cette imprimante n’a pas de station multi-matières : aucune association à fournir.')
        tools = row['info']['tools']
        if len(tools) > 1:
            raise ValueError('Ce fichier utilise plusieurs filaments ; cette imprimante n’en charge qu’un.')
        expected = tools[0]['material'] if tools else ''
        loaded = state.get('filament') or ''
        if expected and loaded and expected.casefold() != loaded.casefold():
            raise ValueError(f'Le fichier attend du {expected}, l’imprimante annonce du {loaded}.')
        return []

    def schedule_context(self, mappings, state):
        return {'machine': self.machine(), 'mappings': mappings, 'filament': state.get('filament') or ''}

    def reserve_start(self, row, mappings, queue_id, options, state, manual_tools=False):
        expected = self.schedule_context(mappings, state)
        attempted = self.routines.before_launch(secrets.token_hex(16), state)
        if attempted is not None:
            state = self.poll()
            if state['state'] not in IDLE:
                self.routines.manual_light(state)
                raise ValueError('L’imprimante a changé d’état avant l’envoi. Aucun fichier envoyé.')
            selected = [{'tool':m['toolId'],'slot':m['slotId'],'color':m['slotMaterialColor']} for m in mappings]
            current = self.mappings(row, {'mappings':selected,'manual_tools':manual_tools}, state)
            if self.schedule_context(current, state) != expected:
                raise ValueError('Les matières ont changé avant l’envoi. Aucun fichier envoyé.')
        launch_id = self.store.record_launch(row['id'],mappings,queue_id,options=options,reserve=True)
        if attempted is not None:
            self.routines.light_launch = launch_id
        self.planning.capture(launch_id,row,self.store.file(row['id'])[1],options,mappings,state)
        return launch_id

    def action(self, body):
        with self.lock:
            kind = self.challenges.get(body.get('challenge', ''), {}).get('action')
            try:
                return self.run_action(body)
            except (ValueError, PrinterError) as error:
                # A start stopped before anything was sent must leave a trace: the owner may miss the message.
                if kind == 'start' and self.store.pending_launch() is None:
                    self.store.event('start', 'refused: ' + str(error)[:200])
                raise

    def run_action(self, body):
        with self.lock:
            challenge = self.challenges.pop(body.get('challenge', ''), None)
            if not challenge or challenge['until'] < time.time():
                raise ValueError('La confirmation a expiré. Vérifie l’impression puis recommence.')
            action = challenge['action']
            state = self.poll()
            if state['file'] != challenge['file'] or (state['elapsed'] is not None and challenge['elapsed'] is not None and state['elapsed']+2 < challenge['elapsed']):
                raise ValueError('L’impression a changé depuis la confirmation. Vérifie son état.')
            if not self.allowed(action, state):
                raise ValueError('L’état de l’imprimante a changé.')
            client = self.client()
            remote_name = None
            if action in ('transfer', 'start'):
                row, path = self.store.file(challenge['file_id'])
                if action == 'start' and body.get('plate_checked') is not True:
                    raise ValueError('Confirme que le plateau est libre et le profil compatible.')
                mappings = self.mappings(row, body, state) if action == 'start' else None
                remote_name = row['remote_name']
                queue_id=challenge.get('queue_id')
                if action=='start' and challenge.get('start_at'):
                    options={'leveling':challenge.get('leveling',True),'flow_calibration':challenge.get('flow_calibration',False)}
                    if challenge.get('calibration_references'):options['calibration_references']=self.calibrations.references(challenge['calibration_references'])
                    sid=self.routines.create(row['id'],queue_id,challenge['start_at'],challenge.get('finish_at'),body.get('mappings') or [],body.get('manual_tools') is True,options,self.schedule_context(mappings,state),challenge.get('planning'))
                    return {'confirmed':True,'scheduled':True,'schedule_id':sid,'start_at':challenge['start_at'],
                            'message':'Impression programmée. Le plateau doit rester libre jusqu’au départ ; Vitrous revérifiera l’imprimante avant d’envoyer.'}
                if action=='start':
                    options={'leveling':challenge.get('leveling',True),'flow_calibration':challenge.get('flow_calibration',False)}
                    if challenge.get('calibration_references'):options['calibration_references']=self.calibrations.references(challenge['calibration_references'])
                    launch_id=self.reserve_start(row,mappings,queue_id,options,state,body.get('manual_tools') is True)
                try:
                    client.upload(path, remote_name, start=action=='start', mappings=mappings,
                                  leveling=challenge.get('leveling',True),flow_calibration=challenge.get('flow_calibration',False),
                                  machine=self.machine())
                except Exception:
                    if action=='start':self.store.launch_sent(launch_id)
                    self.store.event(action,'unconfirmed')
                    if queue_id:
                        with self.store.db() as c:c.execute("UPDATE queue SET state='unconfirmed' WHERE id=? AND job_id IS NULL",(queue_id,))
                    raise
                if action=='start':self.store.launch_sent(launch_id)
            elif action.startswith('light-'):
                self.routines.manual_light(state, 'open' if action=='light-on' else 'close')
                self.store.event(action,'attempting')
                try:
                    client.control('lightControl_cmd', {'status': 'open' if action=='light-on' else 'close'})
                except Exception:
                    self.store.event(action,'unconfirmed')
                    raise
            elif action=='set-temperatures':
                client.control('temperatureCtl_cmd',machines.temperature_command(self.machine(),challenge['targets']))
            elif action=='clear-platform':
                if body.get('plate_checked') is not True:raise ValueError('Confirme que la pièce a été retirée et le plateau préparé.')
                client.control('stateCtrl_cmd',{'action':'setClearPlatform'})
            else:
                client.control('jobCtl_cmd', {'action': {'resume':'continue','cancel':'cancel','pause':'pause'}[action], 'jobID': ''})
            self.store.event(action, 'dispatched')
            confirmed = False
            for attempt in range(5):
                if attempt:
                    time.sleep(1)
                try:
                    current = self.poll()
                    if action == 'pause': confirmed = current['state'] == 'paused'
                    elif action == 'resume': confirmed = current['state'] in ('printing','resuming','heating')
                    elif action == 'cancel': confirmed = current['state'] in IDLE | {'cancelled','canceled'}
                    elif action.startswith('light-'): confirmed = current['light'] == ('open' if action=='light-on' else 'close')
                    elif action=='set-temperatures':
                        values={**{'t'+str(i+1):current['nozzle_targets'][i] for i in range(4)},'bed':current['bed_target'],'chamber':current['chamber_target']}
                        confirmed=all(values.get(key) is not None and abs(values[key]-value)<.5 for key,value in challenge['targets'].items())
                    elif action=='clear-platform':confirmed=current['state'] in IDLE
                    elif action == 'start': confirmed = current['state'] in ACTIVE and current['file'] == remote_name
                    elif action == 'transfer': confirmed = remote_name in client.files()
                    if confirmed:
                        break
                except PrinterError:
                    break
            self.store.event(action, 'confirmed' if confirmed else 'unconfirmed')
            if action=='cancel' and confirmed:self.store.finish_cancelled()
            if action=='start' and challenge.get('queue_id') and not confirmed:
                with self.store.db() as c:c.execute("UPDATE queue SET state='unconfirmed' WHERE id=? AND job_id IS NULL",(challenge['queue_id'],))
            return {'confirmed': confirmed, 'message': 'Action confirmée par l’état de l’imprimante.' if confirmed else 'Commande envoyée, résultat non confirmé. Vérifie la caméra ou l’écran avant de réessayer.'}

    def scheduled_start(self, schedule):
        """Launch a print the owner scheduled, after the same checks as a manual launch. Never retried."""
        with self.lock:
            state=self.poll()
            if not self.controls_enabled():raise ValueError('Ce modèle d’imprimante n’est pas encore vérifié : Vitrous reste en surveillance.')
            if state['state'] not in IDLE:raise ValueError('L’imprimante n’était pas au repos à l’heure prévue.')
            if self.store.pending_launch():raise ValueError('Un lancement précédent reste à vérifier.')
            row,path=self.store.file(schedule['file_id'])
            if not row['info']['sliced']:raise ValueError('Le fichier n’est plus une plaque tranchée.')
            queue_id=schedule['queue_id']
            if queue_id:
                with self.store.db() as c:queued=c.execute('SELECT * FROM queue WHERE id=?',(queue_id,)).fetchone()
                if not queued or queued['state']!='waiting' or queued['file_id']!=row['id']:raise ValueError('L’entrée de la file a changé depuis la programmation.')
            # Materials are checked again against what is loaded now.
            mappings=self.mappings(row,{'mappings':json.loads(schedule['mappings']),'manual_tools':bool(schedule['manual_tools'])},state)
            verified_context = schedule.get('verified_context')
            if not verified_context or json.loads(verified_context) != self.schedule_context(mappings, state):
                raise ValueError('Les matières ou l’imprimante ont changé depuis la programmation. Vérifie puis programme à nouveau.')
            options=json.loads(schedule['options'])
            if options.get('calibration_references'):options['calibration_references']=self.calibrations.references(options['calibration_references'])
            client=self.client()
            launch_id=self.reserve_start(row,mappings,queue_id,options,state,bool(schedule['manual_tools']))
            try:
                client.upload(path,row['remote_name'],start=True,mappings=mappings,leveling=options['leveling'],
                              flow_calibration=options['flow_calibration'],machine=self.machine())
            except Exception as error:
                self.store.launch_sent(launch_id);self.store.event('start','unconfirmed')
                if queue_id:
                    with self.store.db() as c:c.execute("UPDATE queue SET state='unconfirmed' WHERE id=? AND job_id IS NULL",(queue_id,))
                uncertain=PrinterError('Transfert vers l’imprimante interrompu, résultat inconnu.');uncertain.sent=True
                raise uncertain from error
            self.store.launch_sent(launch_id);self.store.event('start','dispatched')
            confirmed=False
            for attempt in range(CONFIRM_ATTEMPTS):
                if attempt:time.sleep(1)
                try:
                    current=self.poll()
                    confirmed=current['state'] in ACTIVE and current['file']==row['remote_name']
                    if confirmed:break
                except PrinterError:break
            self.store.event('start','confirmed' if confirmed else 'unconfirmed')
            if queue_id and not confirmed:
                with self.store.db() as c:c.execute("UPDATE queue SET state='unconfirmed' WHERE id=? AND job_id IS NULL",(queue_id,))
            return {'confirmed':confirmed}

    def resolve_launch(self, body):
        if body.get('requested_by_user') is not True or body.get('plate_clear') is not True:
            raise ValueError('La résolution exige la demande du propriétaire et sa vérification physique du plateau.')
        launch_id=identifier(body.get('launch_id'))
        with self.lock:
            state=self.poll()
            if state['state'] not in IDLE:raise ValueError('La machine doit être au repos pour lever ce verrou.')
            return self.store.resolve_launch(launch_id)

class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 16
    def __init__(self, address, app):
        self.app = app
        self.slots = threading.BoundedSemaphore(24)
        super().__init__(address, Handler)
    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            request.close()
            return
        try:
            super().process_request(request, address)
        except Exception:
            self.slots.release()
            raise
    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

class Handler(BaseHTTPRequestHandler):
    server_version = 'Vitrous'
    def setup(self):
        super().setup()
        self.connection.settimeout(30)
    def log_message(self, format, *args):
        pass
    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', f"default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors {runtime.FRAME_ANCESTORS}; base-uri 'none'; form-action 'self'; object-src 'none'")
        super().end_headers()
    def valid_host(self):
        return runtime.valid_host(self.headers.get('Host', ''))
    def json(self, payload, status=200):
        data = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def binary(self,data,content_type,download=None):
        self.send_response(200)
        self.send_header('Content-Type',content_type)
        self.send_header('Content-Length',str(len(data)))
        if download:self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+urllib.parse.quote(download))
        self.end_headers();self.wfile.write(data)
    def body(self):
        length = self.length(65536)
        if self.headers.get_content_type() != 'application/json':
            raise ValueError('Contenu JSON attendu.')
        try:
            body = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeError):
            raise ValueError('Requête incorrecte.')
        if not isinstance(body, dict):
            raise ValueError('Requête incorrecte.')
        return body
    def length(self, maximum):
        raw = self.headers.get('Content-Length', '')
        if not raw.isdigit() or not 0 < int(raw) <= maximum or self.headers.get('Transfer-Encoding'):
            raise ValueError('Taille de transfert absente ou excessive.')
        return int(raw)
    def access_ok(self, path):
        if not path.startswith(('/api/','/camera/')) or path in ('/api/health','/api/ui-config','/api/login'):
            return True
        return access.authorised(access.read_token(self.server.app.data), self.headers)
    def login(self):
        supplied = self.body().get('token')
        origin = self.headers.get('Origin')
        if origin and urllib.parse.urlparse(origin).netloc != self.headers.get('Host'):
            return self.json({'error':'Requête refusée.'},403)
        token = access.read_token(self.server.app.data)
        if token is None:
            return self.json({'error':'Aucun jeton d’accès n’est configuré.'},409)
        if not isinstance(supplied, str) or not secrets.compare_digest(supplied.strip(), token):
            time.sleep(0.5)
            return self.json({'error':'Jeton incorrect.'},401)
        data = json.dumps({'ok':True}).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Set-Cookie',access.set_cookie(token, runtime.PUBLIC_URL.startswith('https:'), bool(runtime.EMBED_ORIGIN)))
        self.end_headers();self.wfile.write(data)
    def csrf_ok(self):
        if not secrets.compare_digest(self.headers.get('X-Atelier-CSRF', ''), self.server.app.csrf):
            return False
        origin = self.headers.get('Origin')
        return not origin or urllib.parse.urlparse(origin).netloc == self.headers.get('Host')
    def do_GET(self):
        try:
            if not self.valid_host():
                return self.json({'error':'Hôte refusé.'},403)
            app = self.server.app
            path = urllib.parse.urlparse(self.path).path
            if not self.access_ok(path):
                return self.json({'error':'Accès réservé. Saisis le jeton d’accès.','login':'/login.html'},401)
            if path == '/api/health': return self.json({'status':'ok','configured':bool(app.config)})
            if path == '/api/ui-config': return self.json({'embed_origin':runtime.EMBED_ORIGIN})
            if path == '/api/bootstrap': return self.json({'csrf':app.csrf, 'status':app.status(),'settings':app.store.settings(),'version':runtime.VERSION})
            if path == '/api/status': return self.json(app.status())
            if path == '/api/chat':return self.json(app.chat.public())
            if path == '/api/chat/models':return self.json(app.chat.models())
            if path == '/api/chat/server':return self.json(app.chat.server())
            if path == '/api/overview':return self.json(app.overview())
            if path == '/api/calibrations':return self.json(app.calibrations.status())
            if path == '/api/diagnostics':return self.json(app.diagnostics.snapshot())
            if path == '/api/diagnostics/metrics':return self.json(app.diagnostics.metrics())
            match=re.fullmatch(r'/api/dossiers/job/([a-f0-9]{32})(/download)?',path)
            if match:
                source_id=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('source_id',[None])[0]
                if not match[2]:return self.json(app.dossiers.describe(match[1],source_id))
                if not app.bundle_transfer.acquire(blocking=False):raise ValueError('Un dossier est déjà en cours d’export.')
                try:
                    writer=app.dossiers.export(match[1],self.wfile,source_id)
                    self.send_response(200);self.send_header('Content-Type','application/zip');self.send_header('Content-Disposition','attachment; filename=impression-'+match[1][:8]+'.zip');self.send_header('Connection','close');self.end_headers();self.close_connection=True
                    try:writer()
                    except (OSError,ValueError):self.close_connection=True
                finally:app.bundle_transfer.release()
                return
            if path == '/api/settings':return self.json(app.store.settings())
            if path == '/api/connection':
                return self.json({'host':(app.config or app.camera_config or {}).get('host',''),'configured':bool(app.config),'serial_stored':bool(app.config),'code_stored':bool(app.config)})
            if path == '/api/files':
                query=urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                return self.json({'files':app.store.list_files(query.get('trash')==['1'])})
            if path == '/api/parts':return self.json({'parts':app.store.parts()})
            if path == '/api/queue':return self.json({'items':app.store.queue()})
            if path == '/api/print-requests':return self.json({'items':[row for row in app.store.queue() if row['owner_approval_required']]})
            if path == '/api/spools':return self.json(app.store.spools())
            if path == '/api/alerts':return self.json(app.store.alerts())
            if path == '/api/automations':return self.json(app.automations.public())
            if path == '/api/vision/models':return self.json(app.automations.models())
            if path == '/api/vision/history':return self.json({'items':app.automations.pc.history()})
            if path == '/api/history': return self.json(app.store.history())
            if path == '/api/replay/status':return self.json(app.replay.status() if app.replay else {'enabled':False,'error':'Enregistreur de mesures indisponible.'})
            match=re.fullmatch(r'/api/replay/job/([a-f0-9]{32})(?:/(export\.csv|export\.json))?',path)
            if match:
                if not app.replay:raise ValueError('Enregistreur de mesures indisponible.')
                data=replay_job(app,match[1])
                if not match[2]:return self.json(data)
                self.send_response(200);self.send_header('Content-Type','text/csv; charset=utf-8' if match[2]=='export.csv' else 'application/json; charset=utf-8')
                self.send_header('Content-Disposition',f'attachment; filename="relecture-{match[1][:8]}.{match[2].split(".")[-1]}"');self.send_header('Connection','close');self.end_headers();self.close_connection=True
                if match[2]=='export.csv':
                    for chunk in app.replay.csv(match[1]):self.wfile.write(chunk)
                else:
                    data.pop('samples');self.wfile.write((json.dumps(data,ensure_ascii=False)[:-1]+',"samples":[').encode());first=True
                    for row in app.replay.rows(match[1]):
                        self.wfile.write(('' if first else ',').encode()+json.dumps(row).encode());first=False
                    self.wfile.write(b']}')
                return
            match=re.fullmatch(r'/api/replay/file/([a-f0-9]{32})/gcode',path)
            if match:
                row,file=app.store.file(match[1],include_trash=True)
                if not row['name'].lower().endswith('.3mf') or not row['info'].get('sliced'):raise ValueError('Choisis une plaque 3MF déjà tranchée.')
                if not app.replay_transfer.acquire(blocking=False):raise ValueError('Un trajet est déjà en cours de transfert. Réessaie dans un instant.')
                try:
                    with replay_gcode(file) as (length,stream):
                        self.send_response(200);self.send_header('Content-Type','text/plain; charset=utf-8');self.send_header('Content-Length',str(length));self.end_headers()
                        while chunk:=stream.read(65536):self.wfile.write(chunk)
                finally:app.replay_transfer.release()
                return
            if path == '/api/history/export.csv':
                output=io.StringIO();writer=csv.writer(output);writer.writerow(['Fichier','Début UTC','Dernière observation UTC','État machine','Durée observée (s)','Résultat utilisateur','Masse estimée (g)','Coût matière estimé','Notes'])
                for row in app.store.history()['jobs']:
                    safe=lambda value: "'"+value if isinstance(value,str) and value[:1] in '=+-@' and value else value
                    writer.writerow([safe(row.get(key,'')) for key in ('file','started','last_seen','state','elapsed','feedback','estimated_g','estimated_cost','notes')])
                return self.binary(('\ufeff'+output.getvalue()).encode(),'text/csv; charset=utf-8','atelier-historique.csv')
            if path.startswith('/api/thumbnail/'):
                data,mime=app.store.thumbnail(path.rsplit('/',1)[-1]);return self.binary(data,mime)
            match=re.fullmatch(r'/api/timelapse/([a-f0-9]{32})/(?:frame/(\d+)|(export))',path)
            if match:
                if match[2]:return self.send_file(app.media.frame(match[1],int(match[2])),'image/jpeg')
                length,chunks=app.media.export(match[1])
                self.send_response(200);self.send_header('Content-Type','video/x-msvideo');self.send_header('Content-Length',str(length));self.send_header('Content-Disposition',f'attachment; filename="timelapse-{match[1][:8]}.avi"');self.end_headers()
                for chunk in chunks:self.wfile.write(chunk)
                return
            if path.startswith('/api/download/'):
                row, file = app.store.file(path.rsplit('/',1)[-1])
                return self.send_file(file, 'application/octet-stream', row['name'])
            if path.startswith('/api/preview/'):
                # 3D preview of a 3MF: its geometry as an STL, so the same viewer can turn it.
                row, file = app.store.file(path.rsplit('/',1)[-1])
                if not row['name'].lower().endswith('.3mf'):raise ValueError('Preview available for 3MF files; STL files open directly.')
                from preparation_core.model_codec import preview_mesh, stl_bytes
                return self.binary(stl_bytes(*preview_mesh(file)),'model/stl')
            if path == '/camera/stream': return self.camera()
            if path == '/camera/snapshot':
                if not (app.config or app.camera_config):raise ValueError('Caméra en attente de connexion.')
                data,_,_=app.camera_hub.frame_after();return self.binary(data,'image/jpeg')
            name = 'index.html' if path in ('/', '/index.html') else path.lstrip('/')
            if name not in ('index.html','app.js','style.css','theme.css','application.mjs','view-model.mjs','viewer.mjs','viewer.js','replay.mjs','replay-core.mjs','replay-viewer.mjs','replay-worker.mjs','replay.css','widget.html','widget.js','widget.css','widget-v2.css','manifest.webmanifest','icon.svg','workshop-ui.mjs','chat.mjs','login.html','login.js','login.css','i18n.js','i18n-en.js'):
                return self.json({'error':'Page inconnue.'},404)
            file = ROOT/'static'/name
            mime='text/javascript' if name.endswith(('.js','.mjs')) else 'text/css' if name.endswith('.css') else mimetypes.guess_type(name)[0] or 'application/octet-stream'
            return self.send_file(file,mime)
        except ValueError as error:
            self.json({'error':str(error)},400)
        except PrinterError as error:
            self.json({'error':str(error)},503)
        except (ConnectionError, TimeoutError):
            pass
        except Exception:
            self.json({'error':'Service momentanément indisponible.'},500)
    def send_file(self, path, content_type, download=None):
        self.send_response(200)
        self.send_header('Content-Type', content_type + ('; charset=utf-8' if content_type.startswith('text/') else ''))
        self.send_header('Content-Length', str(path.stat().st_size))
        if download:
            self.send_header('Content-Disposition', "attachment; filename*=UTF-8''"+urllib.parse.quote(download))
        self.end_headers()
        with path.open('rb') as stream:
            while chunk := stream.read(256*1024): self.wfile.write(chunk)
    def camera(self):
        app = self.server.app
        if not (app.config or app.camera_config): raise ValueError('Caméra en attente de connexion.')
        if not app.camera_streams.acquire(blocking=False):
            return self.json({'error':'Trop de vues caméra ouvertes. Ferme un onglet ou utilise les images fixes.'},503)
        try:self.stream_camera(app)
        finally:app.camera_streams.release()
    def stream_camera(self, app):
        with app.camera_hub.viewer():
            frame,version,_=app.camera_hub.frame_after()
            self.send_response(200)
            self.send_header('Content-Type','multipart/x-mixed-replace; boundary=atelier-frame')
            self.send_header('X-Accel-Buffering','no');self.end_headers()
            deadline=time.monotonic()+180
            try:
                while time.monotonic()<deadline:
                    self.wfile.write(b'--atelier-frame\r\nContent-Type: image/jpeg\r\nContent-Length: '+str(len(frame)).encode()+b'\r\n\r\n'+frame+b'\r\n');self.wfile.flush()
                    time.sleep(.1)
                    frame,version,_=app.camera_hub.frame_after(version)
            except PrinterError:
                return
    def do_POST(self):
        try:
            path = urllib.parse.urlparse(self.path).path
            if self.valid_host() and path == '/api/login':
                return self.login()
            if not self.valid_host() or not self.access_ok(path):
                length = self.headers.get('Content-Length','')
                if length.isdigit() and int(length) <= 65536:
                    self.rfile.read(int(length))
                return self.json({'error':'Accès réservé. Saisis le jeton d’accès.','login':'/login.html'},401 if self.valid_host() else 403)
            if not self.csrf_ok():
                length = self.headers.get('Content-Length','')
                if length.isdigit() and int(length) <= 65536:
                    self.rfile.read(int(length))
                return self.json({'error':'Requête refusée. Recharge la page.'},403)
            app = self.server.app
            if path == '/api/upload': return self.upload()
            if path == '/api/preparations/import': return self.import_preparation()
            body = self.body()
            if path == '/api/config': return self.json(app.configure(body))
            if path == '/api/launch-resolution':return self.json(app.resolve_launch(body))
            if path == '/api/schedule/cancel':return self.json(app.routines.cancel(body))
            if path == '/api/camera-config': return self.json(app.configure_camera(body))
            if path == '/api/discover':
                found=discover(body.get('host',''))
                return self.json({'found':True,'model':machines.PROFILES[found['machine']]['name'],'verified':machines.PROFILES[found['machine']]['verified'],'lan_only':found['mode']==0})
            if path == '/api/settings':
                if 'vision_provider' in body and body['vision_provider']!=app.store.settings()['vision_provider'] and app.automations.vision['running']:raise ValueError('Attends la fin de l’analyse en cours avant de changer de service.')
                if body.get('vision_model'):app.automations.validate_model(body['vision_model'],body.get('vision_provider'))
                previous=app.store.settings()
                if body.get('vision_auto',previous['vision_auto']) and not body.get('vision_model',previous['vision_model']):raise ValueError('Choisis un modèle local avant la surveillance automatique.')
                return self.json(app.store.update_settings(body))
            if path == '/api/plan':return self.json(app.print_plan(body))
            if path == '/api/print-requests':
                result=app.store.request_print(body);result['approval_url']=runtime.PUBLIC_URL+'#queue'
                return self.json(result)
            if path == '/api/calibrations':return self.json(app.calibrations.update(body))
            if path == '/api/parts':return self.json(app.store.save_part(body))
            if path == '/api/files/meta':return self.json(app.store.annotate(body.get('id'),{k:v for k,v in body.items() if k!='id'}))
            if path == '/api/files/trash':return self.json(app.store.trash(body.get('id'),body.get('restore') is True))
            if path == '/api/queue/add':return self.json(app.store.add_queue(body))
            if path == '/api/queue/update':return self.json(app.store.update_queue(body))
            if path == '/api/spools/save':return self.json(app.store.save_spool(body))
            if path == '/api/spools/slot':return self.json(app.store.assign_slot(body))
            if path == '/api/jobs/feedback':return self.json(app.store.job_feedback(body))
            if path == '/api/jobs/account':return self.json(app.store.account_usage(body))
            if path == '/api/timelapse/delete':return self.json(app.media.delete(body.get('id'),body.get('confirmed')))
            if path == '/api/alerts/read':return self.json(app.store.read_alerts())
            if path == '/api/notifications/config':return self.json(app.automations.configure_push(body))
            if path == '/api/notifications/test':return self.json(app.automations.send_push('Vitrous','Les notifications privées de Vitrous fonctionnent.'))
            if path == '/api/vision/analyze':return self.json(app.automations.request_vision(),202)
            if path == '/api/slicer/worker':return self.json(app.chat.pc_slicer.worker(body))
            if path == '/api/vision/worker':return self.json(app.automations.pc.call(body))
            if path in ('/api/chat/send','/api/chat/decide','/api/chat/stop','/api/chat/clear','/api/chat/server'):
                # Same rule as a start: the answer to a card comes from a page, not from an agent holding the token.
                if not self.headers.get('Origin'):return self.json({'error':'Utilise l’assistant depuis l’interface de Vitrous.'},403)
                if path == '/api/chat/send':return self.json(app.chat.send(body),202)
                if path == '/api/chat/server':return self.json(app.chat.configure(body))
                if path == '/api/chat/decide':return self.json(app.chat.decide(body))
                return self.json(app.chat.stop() if path == '/api/chat/stop' else app.chat.clear())
            if path == '/api/challenge':
                if body.get('action')=='start' and not self.headers.get('Origin'):
                    return self.json({'error':'Confirme le plateau et le profil avant le lancement.'},403)
                return self.json(app.challenge(body))
            if path == '/api/action':
                with app.lock:
                    pending=app.challenges.get(body.get('challenge'),{})
                    if pending.get('action')=='start' and not self.headers.get('Origin'):
                        return self.json({'error':'Confirme le plateau et le profil avant le lancement.'},403)
                    result = app.action(body)
                return self.json(result,200 if result['confirmed'] else 202)
            if path == '/api/refresh':
                # A launch holds the lock for the whole transfer: answer with the last state and its age.
                if not app.lock.acquire(timeout=2):
                    return self.json({**app.status(),'refresh':'busy'})
                try:app.poll()
                finally:app.lock.release()
                return self.json(app.status())
            return self.json({'error':'Commande inconnue.'},404)
        except ValueError as error:
            self.json({'error':str(error)},409)
        except PrinterError as error:
            self.json({'error':str(error)},503)
        except (ConnectionError, TimeoutError):
            pass
        except Exception:
            self.json({'error':'Opération interrompue. Vérifie l’état avant de réessayer.'},500)
    def import_preparation(self):
        if self.headers.get_content_type() != 'application/zip':
            raise ValueError('Preparation import requires application/zip.')
        length = self.length(MAX_IMPORT)
        app = self.server.app
        with app.upload_lock:
            temporary = app.store.files / ('preparation-' + secrets.token_hex(12) + '.part')
            try:
                with temporary.open('xb') as stream:
                    remaining = length
                    while remaining:
                        chunk = self.rfile.read(min(256 * 1024, remaining))
                        if not chunk: raise ValueError('Incomplete preparation transfer.')
                        stream.write(chunk)
                        remaining -= len(chunk)
                receipt = import_preparation(app, temporary)
            finally:
                temporary.unlink(missing_ok=True)
        return self.json(receipt, 201)

    def upload(self):
        app = self.server.app
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        name = filename(query.get('name',[''])[0])
        length = self.length(MAX_FILE)
        with app.upload_lock:
            if app.store.usage()['bytes'] + length > MAX_LIBRARY:
                raise ValueError('La bibliothèque a atteint sa limite de stockage.')
            temporary = app.store.files/('upload-'+secrets.token_hex(12)+'.part')
            try:
                with temporary.open('xb') as stream:
                    remaining = length
                    while remaining:
                        chunk = self.rfile.read(min(256*1024,remaining))
                        if not chunk: raise ValueError('Transfert incomplet.')
                        stream.write(chunk)
                        remaining -= len(chunk)
                identifier = app.store.register(temporary,name)
            finally:
                temporary.unlink(missing_ok=True)
        self.json({'id':identifier,'stored':True},201)

if __name__ == '__main__':
    os.umask(0o077)
    access.ensure_for_remote(runtime.DATA, runtime.ALLOWED_HOSTS)
    app = App(runtime.DATA)
    server = Server(('127.0.0.1',runtime.PORT), app)
    try: server.serve_forever()
    finally:
        app.close()
        server.server_close()
