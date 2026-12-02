"""Inspect one previously observed public posting without authorizing storage."""
import json
import re
from datetime import datetime

from . import jumpit_evidence, zighang_evidence
from .posting_evidence import Evidence, assess


_CAPTURE_FORMAT = 'public-posting-capture-v1'
MAX_CAPTURE_BYTES = 256 * 1024
_UTC_STAMP = re.compile(r'(20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,6}))?(?:Z|\+00:00)')
_ADAPTERS = {adapter.SOURCE: adapter for adapter in (jumpit_evidence, zighang_evidence)}
_ERROR = 'Invalid posting inspection input.'


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError(_ERROR)


def _unique_object(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _no_constant(_value):
    raise ValueError(_ERROR)


def _bounded_text(value: str, limit: int) -> None:
    _require(isinstance(value, str) and 0 < len(value) <= limit and bool(value.strip()))
    value.encode('utf-8', errors='strict')
    _require(all(ord(char) >= 32 or char in '\t\r\n' for char in value))


def _observed_time(value: str) -> datetime:
    _bounded_text(value, 40)
    match = _UTC_STAMP.fullmatch(value)
    _require(match is not None)
    # Pad only the parsing copy for Python 3.9; preserve the timestamp as observed.
    micros = (match[2] or '').ljust(6, '0')
    return datetime.fromisoformat(f'{match[1]}.{micros}+00:00')


def inspect_posting_capture(payload: bytes) -> dict[str, object]:
    """Replay bytes as of observation time and return only normalized findings."""
    try:
        _require(isinstance(payload, bytes) and len(payload) <= MAX_CAPTURE_BYTES)
        capture = json.loads(payload.decode('utf-8'), object_pairs_hook=_unique_object, parse_constant=_no_constant)
        _require(isinstance(capture, dict))
        rendered = capture.get('format') == 'public-posting-capture-v2'
        keys = {'format', 'source', 'url', 'observed_at', 'parts'}
        _require(capture.keys() == (keys | {'rendering'} if rendered else keys))
        _require(rendered or capture['format'] == _CAPTURE_FORMAT)
        source = capture['source']
        _require(isinstance(source, str) and source in _ADAPTERS)
        adapter = _ADAPTERS[source]
        if rendered:
            proof = capture['rendering']
            _require(adapter is jumpit_evidence and isinstance(proof, dict)
                     and proof.keys() == {'hidden_leaves', 'visible_action'})
            hidden = proof['hidden_leaves']
            _require(isinstance(hidden, list) and len(hidden) <= 4096
                     and all(type(i) is int and 0 <= i < 4096 for i in hidden) and len(set(hidden)) == len(hidden))
            action = proof['visible_action']
            _require(action is None or (type(action) is int and 0 <= action < 4096))
        url, stamp, parts = capture['url'], capture['observed_at'], capture['parts']
        _bounded_text(url, 200)
        identity = adapter.URL.fullmatch(url)
        _require(identity is not None)
        observed = _observed_time(stamp)
        _require(isinstance(parts, list) and 1 <= len(parts) <= 6)
        for part in parts:
            _require(isinstance(part, dict) and part.keys() == {'html', 'text'})
            _bounded_text(part['html'], 128 * 1024)
            _bounded_text(part['text'], 32_000)
    except (ValueError, OverflowError, RecursionError):
        raise ValueError(_ERROR) from None
    try:
        evidence = (jumpit_evidence.extract(url, stamp, parts, rendering=proof) if rendered
                    else adapter.extract(url, stamp, parts))
    except ValueError:
        # A valid envelope with unsupported markup is a review, not a match.
        evidence = Evidence(identity[1], url, stamp)
    result = assess(evidence, observed)
    fields = {}
    for field in ('capture', 'coverage', 'status', 'application_action', 'deadline', 'location',
                  'application_period', 'early_closure', 'employment', 'education', 'experience', 'role',
                  'qualifications', 'Java', 'Spring', 'Java_listed', 'Spring_listed', 'Java_preferred', 'Spring_preferred'):
        state, value = evidence.field(field)
        fields[field] = {'state': state, 'value': value}
    return {'status': 'inspected', 'assessment': result.status, 'url': url, 'observed_at': stamp,
            'fields': fields, 'reasons': list(result.reasons), 'write_enabled': False, 'collection_performed': False}
