"""Flashforge machines that speak the LAN API on port 8898.

The PID comes from the discovery packet (offset 0x88) and from /detail. Only the
Creator 5 Pro has been checked on a real machine; the others follow the
community documentation (github.com/Parallel-7/flashforge-api-docs) and stay in
monitoring mode unless ATELIER_UNVERIFIED_CONTROL=1.
"""

PROFILES = {
    'creator-5-pro': {
        'name': 'Creator 5 Pro', 'pids': (0x29,), 'aliases': ('creator5pro',),
        'volume_mm': (256, 256, 256), 'nozzles': 4, 'slots': 4, 'chamber': True,
        'limits': {'nozzle': 320, 'bed': 110, 'chamber': 65}, 'verified': True,
    },
    'adventurer-5m': {
        'name': 'Adventurer 5M', 'pids': (0x23,), 'aliases': ('adventurer5m',),
        'volume_mm': (220, 220, 220), 'nozzles': 1, 'slots': 0, 'chamber': False,
        'limits': {'nozzle': 265, 'bed': 100, 'chamber': 0}, 'verified': False,
    },
    'adventurer-5m-pro': {
        'name': 'Adventurer 5M Pro', 'pids': (0x24,), 'aliases': ('adventurer5mpro',),
        'volume_mm': (220, 220, 220), 'nozzles': 1, 'slots': 0, 'chamber': False,
        'limits': {'nozzle': 265, 'bed': 100, 'chamber': 0}, 'verified': False,
    },
    'ad5x': {
        'name': 'AD5X', 'pids': (0x26,), 'aliases': ('ad5x', 'adventurer5x'),
        'volume_mm': (220, 220, 220), 'nozzles': 1, 'slots': 4, 'chamber': False,
        'limits': {'nozzle': 265, 'bed': 100, 'chamber': 0}, 'verified': False,
    },
}
SUPPORTED = ', '.join(p['name'] for p in PROFILES.values())


def by_pid(pid):
    return next((key for key, p in PROFILES.items() if pid in p['pids']), None)


def parse_pid(value):
    """/detail reports the PID as a hex string ("0024"); accept an int too."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and 1 <= len(value.strip()) <= 6:
        try:
            return int(value.strip(), 16)
        except ValueError:
            return None
    return None


def identify(detail):
    key = by_pid(parse_pid(detail.get('pid')))
    if key:
        return key
    model = str(detail.get('model', '')).lower().replace(' ', '').replace('_', '').replace('-', '')
    # Longest alias first, so "adventurer5mpro" is not taken for "adventurer5m".
    matches = sorted(((alias, key) for key, p in PROFILES.items() for alias in p['aliases'] if alias in model),
                     key=lambda item: -len(item[0]))
    return matches[0][1] if matches else None


def public(key):
    profile = PROFILES.get(key)
    if not profile:
        return None
    return {'key': key, 'name': profile['name'], 'volume_mm': list(profile['volume_mm']),
            'nozzles': profile['nozzles'], 'slots': profile['slots'], 'chamber': profile['chamber'],
            'limits': dict(profile['limits']), 'verified': profile['verified']}


def temperature_keys(key):
    profile = PROFILES[key]
    return ['t' + str(i) for i in range(1, profile['nozzles'] + 1)] + ['bed'] + (['chamber'] if profile['chamber'] else [])


def temperature_limit(key, name):
    limits = PROFILES[key]['limits']
    return limits['nozzle'] if name.startswith('t') else limits[name]


def temperature_command(key, targets):
    """temperatureCtl_cmd arguments: -200 leaves a heater unchanged, -100 switches it off."""
    value = lambda name: -200 if name not in targets else -100 if targets[name] == 0 else targets[name]
    if PROFILES[key]['nozzles'] == 1:
        return {'platform': value('bed'), 'rightNozzle': value('t1'), 'leftNozzle': -200, 'chamber': -200}
    return {'platform': value('bed'), 'chamber': value('chamber'), 'rightNozzle': -200, 'leftNozzle': -200,
            'nozzles': [targets.get('t' + str(i + 1), -200) for i in range(PROFILES[key]['nozzles'])]}
