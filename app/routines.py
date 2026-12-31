"""Owner-approved printer routines: lighting at print start and end, and a print scheduled for later.

Both only act on what the owner set up in the interface. A scheduled print is confirmed by the owner
(plate, profile and materials) when it is scheduled; at the chosen time the server checks the printer
again and sends nothing if anything changed. An uncertain launch is never retried.
"""
import json
import math
import time
import uuid

from printer import ACTIVE, IDLE, PrinterError

# A schedule more than this late (server stopped, printer busy for long) is dropped, never caught up.
GRACE_SECONDS = 15 * 60
MAX_AHEAD_SECONDS = 7 * 86400
MIN_AHEAD_SECONDS = 60
LIGHT_START_READ_GRACE_SECONDS = 120
# Switching off is safe to repeat, unlike a print command: read the lamp back and try a few times.
LIGHT_OFF_ATTEMPTS = 3
LIGHT_OFF_CHECK_SECONDS = 10
# A lamp change this soon after a Vitrous command is attributed to that command.
LIGHT_COMMAND_SECONDS = 20


class Routines:
    def __init__(self, app):
        self.app = app
        self.store = app.store
        self.was_active = False
        self.light_seen = False
        self.light_job = None
        self.light_pending = None
        self.light_read_deadline = None
        self.light_launch = None
        self.light_due = None
        self.light_off = None  # automatic switch-off still to be read back
        self.light_last = None
        self.light_command = None
        self.light_refused = None  # file whose lamp was switched off during the print
        self.error = None
        with self.store.db() as c:
            c.execute('''CREATE TABLE IF NOT EXISTS schedules(id TEXT PRIMARY KEY,file_id TEXT NOT NULL,queue_id TEXT,
                         start_at REAL NOT NULL,finish_at REAL,mappings TEXT NOT NULL,manual_tools INTEGER NOT NULL DEFAULT 0,
                         options TEXT NOT NULL,created REAL NOT NULL,updated REAL NOT NULL,
                         state TEXT NOT NULL DEFAULT 'scheduled',message TEXT NOT NULL DEFAULT '')''')
            columns = {row['name'] for row in c.execute('PRAGMA table_info(schedules)')}
            if 'verified_context' not in columns:
                c.execute('ALTER TABLE schedules ADD COLUMN verified_context TEXT')
            if 'planning' not in columns:
                c.execute('ALTER TABLE schedules ADD COLUMN planning TEXT')
            # A launch cut short by a restart has an unknown outcome: report it, never resume it.
            stale = [row['id'] for row in c.execute("SELECT id FROM schedules WHERE state='running'")]
        for sid in stale:
            self.finish(sid, 'unconfirmed', 'Le serveur s’est arrêté pendant le lancement programmé. Vérifie la caméra ou l’écran ; Vitrous ne réessaiera pas.', 'warning')

    # ---------- scheduled prints ----------
    @staticmethod
    def check_time(start_at, finish_at=None, now=None):
        now = time.time() if now is None else now
        if type(start_at) not in (int, float) or not now + MIN_AHEAD_SECONDS <= start_at <= now + MAX_AHEAD_SECONDS:
            raise ValueError('Choisis une heure de départ entre une minute et sept jours à partir de maintenant.')
        if finish_at is not None and (type(finish_at) not in (int, float) or not math.isfinite(finish_at) or finish_at <= start_at):
            raise ValueError('L’heure de fin souhaitée doit suivre l’heure de départ.')
        return float(start_at), float(finish_at) if finish_at is not None else None

    def current(self):
        with self.store.db() as c:
            row = c.execute("SELECT * FROM schedules WHERE state='scheduled' ORDER BY start_at LIMIT 1").fetchone()
        return self.public(row) if row else None

    def recent(self, limit=5):
        with self.store.db() as c:
            rows = c.execute('SELECT * FROM schedules ORDER BY updated DESC LIMIT ?', (limit,)).fetchall()
        return [self.public(row) for row in rows]

    def public(self, row):
        item = dict(row)
        item['options'] = json.loads(item['options'])
        item['planning'] = json.loads(item['planning']) if item.get('planning') else None
        item.pop('mappings')
        item.pop('verified_context', None)
        item['manual_tools'] = bool(item['manual_tools'])
        with self.store.db() as c:
            name = c.execute('SELECT f.name,a.title FROM files f LEFT JOIN annotations a ON a.file_id=f.id WHERE f.id=?', (item['file_id'],)).fetchone()
        item['file'] = (name['title'] or name['name']) if name else ''
        return item

    def create(self, file_id, queue_id, start_at, finish_at, mappings, manual_tools, options, verified_context, planning=None):
        start_at, finish_at = self.check_time(start_at, finish_at)
        sid = uuid.uuid4().hex
        with self.store.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute("SELECT 1 FROM schedules WHERE state='scheduled'").fetchone():
                raise ValueError('Une impression est déjà programmée. Annule-la avant d’en programmer une autre.')
            c.execute('INSERT INTO schedules(id,file_id,queue_id,start_at,finish_at,mappings,manual_tools,options,created,updated,verified_context) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                      (sid, file_id, queue_id, start_at, finish_at, json.dumps(mappings), int(bool(manual_tools)), json.dumps(options), time.time(), time.time(), json.dumps(verified_context)))
            c.execute('UPDATE schedules SET planning=? WHERE id=?',(json.dumps(planning) if planning else None,sid))
            c.execute("INSERT INTO events(created,action,result) VALUES(?, 'schedule','owner-confirmed')", (time.time(),))
        return sid

    def cancel(self, body):
        from library import identifier
        sid = identifier(body.get('id'))
        if body.get('requested_by_user') is not True:
            raise ValueError('Seul le propriétaire peut annuler une impression programmée.')
        with self.store.db() as c:
            changed = c.execute("UPDATE schedules SET state='cancelled',message=?,updated=? WHERE id=? AND state='scheduled'",
                                ('Annulée par le propriétaire.', time.time(), sid)).rowcount
            if changed:
                c.execute("INSERT INTO events(created,action,result) VALUES(?, 'schedule','cancelled')", (time.time(),))
        if not changed:
            raise ValueError('Cette programmation n’est plus active.')
        return {'cancelled': True, 'id': sid}

    def finish(self, sid, state, message, level='info'):
        with self.store.db() as c:
            c.execute('UPDATE schedules SET state=?,message=?,updated=? WHERE id=?', (state, message, time.time(), sid))
        titles = {'launched': 'Impression programmée lancée',
                  'unconfirmed': 'Impression programmée : résultat inconnu, vérifie la machine (aucune nouvelle tentative)',
                  'failed': 'Impression programmée non lancée : rien n’a été envoyé',
                  'missed': 'Impression programmée manquée : rien n’a été envoyé'}
        self.store.alert('schedule', 'schedule-' + sid + '-' + state, titles[state], message, level)

    def due(self, now=None):
        now = time.time() if now is None else now
        with self.store.db() as c:
            row = c.execute("SELECT * FROM schedules WHERE state='scheduled' AND start_at<=? ORDER BY start_at LIMIT 1", (now,)).fetchone()
        if not row:
            return None
        if now - row['start_at'] > GRACE_SECONDS:
            self.finish(row['id'], 'missed', 'L’heure prévue est dépassée de plus de 15 minutes (serveur arrêté ou imprimante occupée). Rien n’a été envoyé.', 'warning')
            return None
        return dict(row)

    def run_due(self, now=None):
        row = self.due(now)
        if not row:
            return None
        # Mark it first: a crash during the transfer must never lead to a second attempt.
        with self.store.db() as c:
            if not c.execute("UPDATE schedules SET state='running',updated=? WHERE id=? AND state='scheduled'", (time.time(), row['id'])).rowcount:
                return None
        try:
            result = self.app.scheduled_start(row)
        except (ValueError, PrinterError) as error:
            self.finish(row['id'], 'unconfirmed' if getattr(error, 'sent', False) else 'failed', str(error), 'warning')
            return {'started': False, 'error': str(error)}
        except Exception:
            self.finish(row['id'], 'unconfirmed', 'Le lancement a été interrompu. Vérifie la caméra ou l’écran ; Vitrous ne réessaiera pas.', 'warning')
            return {'started': False}
        if result['confirmed']:
            self.finish(row['id'], 'launched', 'Lancée à l’heure prévue, confirmée par l’état de l’imprimante.')
        else:
            self.finish(row['id'], 'unconfirmed', 'Commande envoyée, démarrage non confirmé. Vérifie la caméra ou l’écran ; Vitrous ne réessaiera pas.', 'warning')
        return {'started': result['confirmed']}

    # ---------- lighting at print start and end ----------
    def light_observation(self, state):
        # Observations never send a command; they retain idle/start ordering between ticks.
        self.light_change(state)
        if not state:
            self.light_seen = False
        elif state['state'] not in ACTIVE:
            self.light_pending = None
            if state['state'] in IDLE | {'completed', 'cancelled', 'canceled', 'error'}:
                self.light_seen, self.light_job = True, None
            else:
                self.light_seen = False

    def light_change(self, state):
        """Note lamp changes Vitrous did not ask for (printer screen, another app, the firmware)."""
        light = state.get('light') if state else None
        if not state or state['state'] not in ACTIVE:
            self.light_refused = None
        if light not in ('open', 'close'):
            return
        previous, self.light_last = self.light_last, light
        if previous in (None, light):
            return
        if light == 'close' and state['state'] in ACTIVE:
            self.light_refused = state.get('file')
        elif light == 'open':
            self.light_refused = None
        ours = self.light_command and self.light_command[0] == light and time.time() - self.light_command[1] < LIGHT_COMMAND_SECONDS
        if not ours:
            self.store.event('light-on' if light == 'open' else 'light-off', 'external')

    def send_light(self, status):
        self.light_command = (status, time.time())
        self.app.client().control('lightControl_cmd', {'status': status})

    def switch_off(self, now):
        self.light_off['attempts'] += 1
        self.light_off['next'] = now + LIGHT_OFF_CHECK_SECONDS
        try:
            self.send_light('close')
        except PrinterError:
            self.store.event('light-off', 'unconfirmed')
            return
        self.store.event('light-off', 'automatic')

    def check_off(self, state, now):
        """Read back an automatic switch-off; repeat it a little, then say so rather than assume."""
        light = state.get('light')
        if light == 'close':
            self.light_off = None
            self.store.event('light-off', 'confirmed')
            return None
        if now < self.light_off['next']:
            return None
        if self.light_off['attempts'] < LIGHT_OFF_ATTEMPTS:
            self.switch_off(now)
            return True
        self.store.alert('light', 'light-off-' + uuid.uuid4().hex, 'Extinction non confirmée',
                         'La lumière ne s’est pas éteinte après l’impression, ou l’imprimante n’a pas répondu. Éteins-la dans Vitrous ou sur l’imprimante.',
                         'warning')
        self.light_off = None
        return None

    def light_job_id(self, state):
        with self.store.db() as c:
            row = c.execute('SELECT id FROM jobs WHERE file=? AND state IN (' +
                            ','.join('?' * len(ACTIVE)) + ') ORDER BY last_seen DESC LIMIT 1',
                            (state['file'], *ACTIVE)).fetchone()
        return row['id'] if row else None

    def manual_light(self, state, status=None):
        # The owner's choice replaces any automatic change still waiting.
        self.light_pending = None
        if status:
            self.light_due = self.light_off = None
            self.light_command = (status, time.time())
        if state['state'] in ACTIVE and state.get('file'):
            self.light_seen, self.light_job = True, self.light_job_id(state)

    def before_launch(self, launch_id, state):
        # Called only after owner approval, material checks and the launch reservation.
        if not self.store.settings()['light_on_print_start'] or state['state'] not in IDLE or state.get('light') != 'close':
            return None
        self.light_launch = launch_id
        self.store.event('light-on', 'attempting-before-start')
        try:
            self.send_light('open')
            confirmed = False
            for attempt in range(3):
                if attempt:
                    time.sleep(.2)
                current = self.app.poll()
                confirmed = current.get('light') == 'open'
                if confirmed:
                    break
        except Exception:
            confirmed = False
        self.store.event('light-on', 'confirmed-before-start' if confirmed else 'unconfirmed-before-start')
        if not confirmed:
            self.store.alert('light', 'light-on-' + launch_id,
                             'Éclairage non confirmé',
                             'La lumière n’a pas été confirmée avant l’envoi du fichier. Vérifie-la sur l’imprimante ; aucune nouvelle tentative automatique.',
                             'warning')
        return confirmed

    def light_start(self, state, settings):
        if state['state'] not in ACTIVE:
            self.light_observation(state)
            return None
        if not state.get('file'):
            return None
        job = self.light_job_id(state)
        observed, changed = self.light_seen, job != self.light_job
        self.light_seen, self.light_job = True, job
        if self.light_launch and job:
            with self.store.db() as c:
                dispatched = c.execute('SELECT 1 FROM launches WHERE id=? AND job_id=?', (self.light_launch, job)).fetchone()
            if dispatched:
                self.light_launch, self.light_pending = None, None
                return None
        # A first observation after restart is only a baseline. A known new job may
        # wait briefly for a readable lamp state; no command has been attempted yet.
        if changed:
            self.light_pending = None
            if observed and job and settings['light_on_print_start'] and state.get('light') != 'open' and self.light_refused != state['file']:
                self.light_pending = job
                self.light_read_deadline = time.time() + LIGHT_START_READ_GRACE_SECONDS
        if not settings['light_on_print_start']:
            self.light_pending = None
        if not job or self.light_pending != job:
            return None
        if time.time() > self.light_read_deadline or state.get('light') == 'open':
            self.light_pending = None
            return None
        if state.get('light') != 'close':
            return None
        # If this read fails, keep the pending observation. It is safe to retry a
        # read, whereas an uncertain control command below must never be repeated.
        current = self.app.poll()
        if current['state'] not in ACTIVE or self.light_job_id(current) != job:
            return None
        if current.get('light') == 'open':
            self.light_pending = None
            return None
        if current.get('light') != 'close':
            return None
        self.light_pending = None
        try:
            self.send_light('open')
        except Exception:
            self.store.event('light-on', 'unconfirmed')
            raise
        self.store.event('light-on', 'automatic')
        return True

    def lights(self, now=None):
        now = time.time() if now is None else now
        # Serialize with manual/scheduled starts, then re-read before sending a command.
        with self.app.lock:
            status = self.app.status()
            state = status['state']
            fresh = status['connected'] and status['age_seconds'] is not None and 0 <= status['age_seconds'] < 35
            if not fresh or not state:
                self.light_seen = False
                return None
            settings = self.store.settings()
            if not self.app.controls_enabled():
                self.light_seen, self.light_due, self.light_pending, self.light_off = False, None, None, None
                return None
            active = state['state'] in ACTIVE
            if active or status['pending_launch']:
                self.was_active = self.was_active or active
                self.light_due = self.light_off = None
                return self.light_start(state, settings)
            self.light_start(state, settings)
            if not settings['light_off_after_print']:
                self.was_active = False
                self.light_due = self.light_off = None
                return None
            if state['state'] not in IDLE | {'completed', 'cancelled', 'canceled', 'error'}:
                return None
            if self.was_active:
                self.was_active = False
                self.light_due = now + 60 * settings['light_off_delay']
            if self.light_off:
                return self.check_off(state, now)
            if self.light_due is None or now < self.light_due:
                return None
            # A new print can have started at the printer since the cached observation.
            state = self.app.poll()
            if state['state'] in ACTIVE or self.store.pending_launch():
                self.was_active = state['state'] in ACTIVE
                self.light_due = None
                return self.light_start(state, settings)
            if state['state'] not in IDLE | {'completed', 'cancelled', 'canceled', 'error'}:
                return None
            if state.get('light') is None and now < self.light_due + LIGHT_START_READ_GRACE_SECONDS:
                return None  # lamp state briefly unknown: read again before giving up
            self.light_due = None
            if state.get('light') != 'open':
                return None
            self.light_off = {'attempts': 0, 'next': now}
            self.switch_off(now)
        return True

    def tick(self):
        try:
            self.run_due()
            self.lights()
            self.error = None
        except Exception:
            self.error = 'Une routine (lumière ou impression programmée) n’a pas pu s’exécuter.'
