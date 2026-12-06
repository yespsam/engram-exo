"""EXAF v1 film-level affect timeline in one 2 MiB simulated NOR bank."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

from .cartridge import CAPACITY, PAGE, NorBank

HEADER = struct.Struct('<4sBI32s')
DIMENSIONS = ('valence', 'arousal')


def validate(session):
    if not isinstance(session, dict) or any(
        not isinstance(session.get(k), str) or not session[k]
        for k in ('dataset', 'person', 'rating_source', 'estimate_source')
    ):
        raise ValueError('Missing session or measurement provenance')
    if (session.get('dimensions') != list(DIMENSIONS) or session.get('scale') != [1, 9]
            or type(session.get('sample_rate_hz')) is not int or session['sample_rate_hz'] <= 0
            or session.get('rating_scope') != 'whole-film'
            or session.get('estimate_window_seconds') != [2, 6]
            or session.get('individual_uncertainty') != 'uncalibrated'
            or not isinstance(session.get('events'), list) or not session['events']):
        raise ValueError('Invalid timeline, scale or temporal resolution')
    previous = (-1, -1)
    for event in session['events']:
        if not isinstance(event, dict):
            raise ValueError('Invalid event')
        index, start = event.get('index'), event.get('onset_sample')
        if (type(index) is not int or type(start) is not int or index <= previous[0]
                or start <= previous[1] or not isinstance(event.get('film'), str) or not event['film']):
            raise ValueError('Missing or unordered event')
        previous = (index, start)
        for field in ('self_report', 'eeg_estimate'):
            values = event.get(field)
            if not isinstance(values, list) or len(values) != 2 or any(
                x is not None and (type(x) not in (int, float) or not 1 <= x <= 9) for x in values
            ):
                raise ValueError('Expected two scale values or explicit nulls')
        sha = event.get('window_sha256')
        if any(x is not None for x in event['eeg_estimate']):
            if not isinstance(sha, str) or len(sha) != 64 or any(c not in '0123456789abcdef' for c in sha):
                raise ValueError('Missing or invalid EEG window fingerprint')


def image(session):
    validate(session)
    body = json.dumps(session, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(',', ':')).encode('utf-8')
    payload = HEADER.pack(b'EXAF', 1, len(body), hashlib.sha256(body).digest()) + body
    if len(payload) > CAPACITY:
        raise ValueError('Timeline exceeds bank capacity')
    bank = NorBank()
    for offset in range(0, len(payload), PAGE):
        bank.program(offset, payload[offset:offset+PAGE])
    return bytes(bank.data)


def replay(bank):
    if len(bank) != CAPACITY:
        raise ValueError('Incomplete NOR bank')
    magic, version, size, checksum = HEADER.unpack_from(bank)
    end = HEADER.size + size
    if magic != b'EXAF' or version != 1 or size == 0 or end > CAPACITY:
        raise ValueError('Invalid affect image header')
    if bank[end:] != b'\xff' * (CAPACITY-end):
        raise ValueError('Unexpected data beyond timeline')
    body = bank[HEADER.size:end]
    if hashlib.sha256(body).digest() != checksum:
        raise ValueError('Timeline checksum mismatch')
    session = json.loads(body)
    validate(session)
    return session


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bank', type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.bank.read_bytes()), ensure_ascii=False, indent=2))
