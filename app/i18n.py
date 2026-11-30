"""Server-side English for texts that leave the browser, such as ntfy notifications.

Reads the same dictionary as the interface (static/i18n-en.js), one "key": "value" per line.
"""
import json
from pathlib import Path
import re

import runtime

_LINE = re.compile(r'^\s*("(?:\\.|[^"\\])*")\s*:\s*("(?:\\.|[^"\\])*"),?\s*$')
_exact, _patterns = {}, []


def _load():
    path = Path(__file__).resolve().parent / 'static' / 'i18n-en.js'
    for line in path.read_text(encoding='utf-8').splitlines():
        match = _LINE.match(line)
        if not match:
            continue
        french, english = json.loads(match.group(1)), json.loads(match.group(2))
        if re.search(r'\{\d+\}', french):
            parts = re.split(r'\{(\d+)\}', french)
            order = [int(p) for p in parts[1::2]]
            source = ''.join(re.escape(p) if i % 2 == 0 else '(.*?)' for i, p in enumerate(parts))
            _patterns.append((re.compile('^' + source + '$', re.S), order, english, len(re.sub(r'\{\d+\}', '', french))))
        else:
            _exact[french] = english
    _patterns.sort(key=lambda item: -item[3])


def translate(text, language=None):
    """English for a French interface string when the server language is English."""
    if (language or runtime.LANGUAGE) != 'en' or not isinstance(text, str):
        return text
    if not _exact:
        _load()
    core = text.strip()
    if core in _exact:
        return text.replace(core, _exact[core])
    for pattern, order, english, _ in _patterns:
        found = pattern.match(core)
        if found:
            return re.sub(r'\{(\d+)\}', lambda m: _exact.get(found.group(order.index(int(m.group(1))) + 1).strip(),
                                                              found.group(order.index(int(m.group(1))) + 1)), english)
    return text
