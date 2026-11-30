"""Flashforge LAN adapter (port 8898). No cloud, raw G-code console or arbitrary URL proxy."""
import base64
import http.client
import ipaddress
import json
import math
import re
import secrets
import socket
import time
import urllib.error
import urllib.request

import machines

ACTIVE = {'printing', 'paused', 'pausing', 'heating', 'resuming', 'calibrating', 'busy', 'preparing'}
IDLE = {'ready', 'idle'}
# The 5M series and the AD5X use shorter names for some states.
STATUS_ALIASES = {'pause': 'paused', 'calibrate_doing': 'calibrating', 'canceling': 'cancelling', 'cancel': 'cancelled'}

class PrinterError(Exception):
    pass

def discover(host):
    host=private_ip(host)
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            sock.settimeout(3)
            sock.sendto(b'x',(host,48899))
            packet,address=sock.recvfrom(2048)
        machine=machines.by_pid(int.from_bytes(packet[0x88:0x8a],'big')) if len(packet)>=274 else None
        if address[0]!=host or not machine:
            raise PrinterError('Ce périphérique n’est pas une imprimante prise en charge ('+machines.SUPPORTED+').')
        serial=packet[0x92:0x112].split(b'\0')[0].decode('ascii')
        if not serial or len(serial)>100:raise ValueError()
        return {'host':host,'serial':serial,'mode':packet[0x90],'machine':machine}
    except (OSError,ValueError):
        raise PrinterError('Découverte locale impossible. Vérifie l’adresse IP et le réseau de l’imprimante.')

def private_ip(value):
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        raise ValueError('Indique une adresse IPv4 locale, sans port ni chemin.')
    if address.version != 4 or not any(address in ipaddress.ip_network(net) for net in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        raise ValueError('L’imprimante doit avoir une adresse IPv4 du réseau local.')
    return str(address)

def number(value, minimum=None, maximum=None):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
        if not math.isfinite(result) or (minimum is not None and result < minimum) or (maximum is not None and result > maximum):
            return None
        return result
    except (TypeError, ValueError):
        return None

def normalise(detail):
    error=str(detail.get('errorCode') or '')[:50]
    if error.lower() in ('0','0000','e0000','none','null'):error=''
    machine = machines.identify(detail)
    profile = machines.PROFILES.get(machine, {})
    def temps(key, single):
        values = detail.get(key)
        if not isinstance(values, list):
            # Single-nozzle machines report rightTemp / rightTargetTemp instead of an array.
            values = [detail.get(single)]
        return [number(values[i], 0, 400) if i < len(values) else None for i in range(4)]
    progress = number(detail.get('printProgress'), 0, 1)
    slots = []
    station = detail.get('matlStationInfo') or {}
    if isinstance(station, dict) and isinstance(station.get('slotInfos'), list):
        rows = [row for row in station['slotInfos'] if isinstance(row, dict)]
        # The AD5X is documented with slotId counted from 0, materialMappings from 1.
        shift = 1 if any(row.get('slotId') == 0 for row in rows) else 0
        for row in rows[:4]:
            slot = row['slotId'] + shift if type(row.get('slotId')) is int else None
            if slot not in (1, 2, 3, 4):
                continue
            color = str(row.get('materialColor', ''))
            slots.append({'slot': slot, 'material': str(row.get('materialName', ''))[:40],
                          'color': color if re.fullmatch('#[0-9A-Fa-f]{6}', color) else None,
                          'loaded': row.get('hasFilament') in (True, 1)})
    state = str(detail.get('status', 'unknown')).lower()[:40]
    chamber = profile.get('chamber', True)
    return {'state': STATUS_ALIASES.get(state, state), 'machine': machine,
            'filament': '' if slots else str(detail.get('rightFilamentType') or '')[:40],
            'model': str(detail.get('model') or profile.get('name', ''))[:80], 'firmware': str(detail.get('firmwareVersion', ''))[:40],
            'file': str(detail.get('printFileName', ''))[:180], 'progress': progress,
            'layer': number(detail.get('printLayer'), 0), 'layers': number(detail.get('targetPrintLayer'), 0),
            'elapsed': number(detail.get('printDuration'), 0), 'remaining': number(detail.get('estimatedTime'), 0),
            'bed': number(detail.get('platTemp'), 0, 160), 'bed_target': number(detail.get('platTargetTemp'), 0, 160),
            'chamber': number(detail.get('chamberTemp'), 0, 100) if chamber else None,
            'chamber_target': number(detail.get('chamberTargetTemp'), 0, 100) if chamber else None,
            'nozzles': temps('nozzleTemps', 'rightTemp'), 'nozzle_targets': temps('nozzleTargetTemps', 'rightTargetTemp'),
            'door': detail.get('doorStatus') if detail.get('doorStatus') in ('open', 'close') else None,
            'light': detail.get('lightStatus') if detail.get('lightStatus') in ('open', 'close') else None,
            'error': error, 'slots': slots,
            'observed_at': time.time()}

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class Camera:
    def __init__(self, config):
        self.host = private_ip(config['host'])
        self.opener = urllib.request.OpenerDirector()
        for handler in (urllib.request.ProxyHandler({}), urllib.request.HTTPHandler(), NoRedirect(),
                        urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor()):
            self.opener.add_handler(handler)

    def camera(self):
        try:
            response = self.opener.open(f'http://{self.host}:8080/?action=stream', timeout=10)
            content_type = response.headers.get('Content-Type', '')
            if not content_type.lower().startswith('multipart/x-mixed-replace'):
                response.close()
                raise PrinterError('Le flux caméra n’est pas disponible.')
            return response, content_type
        except (OSError, urllib.error.URLError):
            raise PrinterError('Caméra injoignable. Vérifie son activation sur l’écran de l’imprimante.')


class Printer(Camera):
    def __init__(self, config):
        super().__init__(config)
        self.serial = config['serial']
        self.code = config['code']
        if not all(isinstance(v, str) and 1 <= len(v) <= 100 and not re.search(r'[\r\n\x00]', v) for v in (self.serial, self.code)):
            raise ValueError('Numéro de série ou code d’accès incorrect.')

    def decode(self, data):
        try:
            payload = json.loads(data)
        except (ValueError, UnicodeError):
            raise PrinterError('Réponse de l’imprimante illisible.')
        if not isinstance(payload, dict) or payload.get('code') != 0:
            code = payload.get('code') if isinstance(payload, dict) else None
            raise PrinterError('Mode LAN désactivé sur l’imprimante.' if code == -2 else 'Accès refusé ou commande refusée par l’imprimante. Vérifie le mode LAN et les identifiants.')
        return payload

    def post(self, path, extra=None):
        if path not in ('/detail', '/control', '/gcodeList'):
            raise ValueError('Ressource imprimante refusée.')
        body = {'serialNumber': self.serial, 'checkCode': self.code}
        body.update(extra or {})
        req = urllib.request.Request(f'http://{self.host}:8898{path}', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
        try:
            with self.opener.open(req, timeout=5) as response:
                data = response.read(2 * 1024 * 1024 + 1)
            if len(data) > 2 * 1024 * 1024:
                raise PrinterError('Réponse trop volumineuse.')
            return self.decode(data)
        except (OSError, urllib.error.URLError, http.client.HTTPException):
            raise PrinterError('Imprimante injoignable sur le réseau local.')

    def detail(self):
        payload = self.post('/detail')
        detail = payload.get('detail')
        if not isinstance(detail, dict):
            raise PrinterError('État de l’imprimante absent de la réponse.')
        state = normalise(detail)
        if not state['machine']:
            raise PrinterError('Ce périphérique n’est pas une imprimante prise en charge ('+machines.SUPPORTED+').')
        return state

    def control(self, cmd, args):
        if cmd not in ('jobCtl_cmd', 'lightControl_cmd','temperatureCtl_cmd','stateCtrl_cmd'):
            raise ValueError('Commande imprimante refusée.')
        return self.post('/control', {'payload': {'cmd': cmd, 'args': args}})

    def files(self):
        rows = self.post('/gcodeList').get('gcodeList', [])
        return [str(row) for row in rows] if isinstance(rows, list) else []

    def upload(self, path, remote_name, start=False, mappings=None, leveling=True, flow_calibration=False, machine='creator-5-pro'):
        """Stream from disk; never retry an upload which may already have started a job."""
        if type(leveling) is not bool or type(flow_calibration) is not bool:raise ValueError('Option de calibration incorrecte.')
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', remote_name):
            raise ValueError('Nom de fichier distant refusé.')
        slots = machines.PROFILES[machine]['slots']
        if start and slots and not mappings:
            raise ValueError('Choisis les filaments avant de lancer l’impression.')
        if start and not slots and mappings:
            raise ValueError('Cette imprimante n’a pas de station multi-matières.')
        boundary = 'print-' + secrets.token_hex(20)
        prefix = (f'--{boundary}\r\nContent-Disposition: form-data; name="gcodeFile"; filename="{remote_name}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()
        suffix = f'\r\n--{boundary}--\r\n'.encode()
        headers = {'serialNumber': self.serial, 'checkCode': self.code, 'fileSize': str(path.stat().st_size),
                   'printNow': 'true' if start else 'false', 'levelingBeforePrint': 'true' if leveling else 'false',
                   'Content-Type': f'multipart/form-data; boundary={boundary}',
                   'Content-Length': str(len(prefix) + path.stat().st_size + len(suffix))}
        if start and slots:
            headers['flowCalibration']='true' if flow_calibration else 'false'
            headers['materialMappings'] = base64.b64encode(json.dumps(mappings, separators=(',', ':')).encode()).decode()
            if machine == 'ad5x':
                headers['useMatlStation'] = 'true'
                headers['gcodeToolCnt'] = str(len(mappings))
        connection = http.client.HTTPConnection(self.host, 8898, timeout=60)
        try:
            connection.putrequest('POST', '/uploadGcode')
            for key, value in headers.items():
                connection.putheader(key, value)
            connection.endheaders()
            connection.send(prefix)
            with path.open('rb') as stream:
                while block := stream.read(256 * 1024):
                    connection.send(block)
            connection.send(suffix)
            response = connection.getresponse()
            if response.status != 200:
                raise PrinterError('Transfert refusé par l’imprimante. Vérifie son écran avant de réessayer.')
            return self.decode(response.read(1024 * 1024))
        except (OSError, http.client.HTTPException):
            raise PrinterError('Transfert interrompu. Vérifie l’écran de l’imprimante avant tout nouvel envoi.')
        finally:
            connection.close()

