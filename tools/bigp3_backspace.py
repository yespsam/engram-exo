"""Replay original nonpredictive Study P selections against the published copy text."""
import argparse
from collections import Counter
import json
from pathlib import Path

from engram.cartridge import atomic_write
from tools import bigp3_prompt as common

DOC = common.DOC
SOURCES = DOC / 'bigp3-backspace/sources.json'
PROTOCOL = DOC / 'BIGP3_BACKSPACE_PROTOCOL.md'
GOAL = 'please wash your hands with soap and water before dinner.'
FIELDS = ('id', 'coordinates')
OUTCOMES = ('corrected', 'not_corrected', 'no_return', 'no_observed_next')


def receipt(raw):
    return dict(ledger_sha256=common.digest(raw), sources_sha256=common.digest(SOURCES.read_bytes()),
                protocol_sha256=common.digest(PROTOCOL.read_bytes()),
                method_sha256=common.digest(Path(__file__).read_bytes()),
                shared_method_sha256=common.digest(Path(common.__file__).read_bytes()))


def read_states(path, expected_sha):
    import numpy as np
    raw = path.read_bytes()
    if common.digest(raw) != expected_sha:
        raise ValueError(f'Source checksum mismatch: {path}')
    count = int(raw[252:256])
    header = int(raw[184:192])
    duration = float(raw[244:252])
    if (raw[:8].strip() != b'0' or not raw[192:236].startswith(b'EDF+C')
            or header != 256*(count+1) or int(raw[236:244]) != 1 or duration <= 0):
        raise ValueError('Expected the published single-record continuous EDF layout')

    def fields(offset, width):
        base = 256 + count*offset
        return [raw[base+i*width:base+(i+1)*width].decode('ascii').strip() for i in range(count)]

    names = fields(0, 16)
    grid, width = common.get_grid(names)
    sizes = [int(s) for s in fields(216, 8)]
    if len(names) != len(set(names)) or min(sizes) <= 0 or header + 2*sum(sizes) != len(raw):
        raise ValueError('Invalid signal labels, record length or sample count')
    phys_min, phys_max, dig_min, dig_max = [fields(k, 8) for k in (104, 112, 120, 128)]
    states = {}
    for key in common.STATES:
        ch = names.index(key)
        if (float(phys_min[ch]), float(phys_max[ch])) != (int(dig_min[ch]), int(dig_max[ch])):
            raise ValueError(f'Unexpected scaling of {key}')
        states[key] = np.frombuffer(raw, dtype='<i2', count=sizes[ch], offset=header+2*sum(sizes[:ch]))
    if len({len(v) for v in states.values()}) != 1:
        raise ValueError('Different state clocks')
    hz = len(states['PhaseInSequence'])/duration
    blocks = common.phases(states['PhaseInSequence'])
    events = []
    for i, (phase, start, end) in enumerate(blocks):
        if phase == 3 and (i == 0 or blocks[i-1][0] != 2):
            raise ValueError('Feedback without a stimulus sequence')
        if phase != 2:
            continue
        stop = blocks[i+1][2] if i+1 < len(blocks) and blocks[i+1][0] == 3 else end
        def values(key):
            return common.positive(states[key][end:stop])
        ids, rows, cols = (values(k) for k in ('SelectedTarget', 'SelectedRow', 'SelectedColumn'))
        coords = None
        if len(rows) == len(cols) == 1 and rows[0] <= len(grid)//width and cols[0] <= width:
            coords = grid[(rows[0]-1)*width + cols[0]-1]
        display = states['DisplayResults'][end:stop]
        if not np.isin(display, [0, 1]).all():
            raise ValueError('Nonbinary display state')
        events.append(dict(samples=[start, end, stop], ids=ids, rows=rows, cols=cols,
                           id=common.one_symbol(ids, grid), coordinates=coords,
                           display_samples=int(display.sum()), override=values('FakeFeedback')))
    return dict(grid=grid, width=width, hz=hz, events=events)


def extract(cache, out):
    records = []
    for source, expected in json.loads(SOURCES.read_bytes()).items():
        path = Path(source)
        records.append(dict(source=source, participant=path.parts[2],
                            **read_states(cache / path.name, expected)))
    raw = ''.join(json.dumps(r, separators=(',', ':'))+'\n' for r in records).encode()
    atomic_write(out / 'runs.jsonl', raw)
    common.write_json(out / 'receipt.json', receipt(raw))


def character(key):
    if len(key) == 1 and key.isascii() and key.isprintable():
        return key.lower()
    return {'Prd': '.', 'Sp': ' '}.get(key)


def replay(events, field):
    buffer = ''
    # An episode can only be pending at one position: no additional wrong
    # position can start before the buffer again equals a correct prefix.
    episodes = {}
    pending = None
    reason = 'end_of_file'
    for seq, row in enumerate(events, 1):
        key = row[field] if field else row['id'] if row['id'] == row['coordinates'] else None
        if row['override'] or key is None:
            reason = 'feedback_override' if row['override'] else 'unresolved_address'
            break
        char = character(key)
        if char is None and key not in ('Bs', 'Sleep', 'End', 'RtAw', 'F6'):
            reason = 'unmodelled_key_' + key
            break
        if pending is not None and 'backspace_trial' in pending:
            pending.update(next_trial=seq, next_key=key, outcome=(
                'corrected' if char == pending['target'] else 'not_corrected'))
            pending = None
        if key == 'Sleep':
            reason = 'terminal_sleep' if seq == len(events) else 'nonterminal_sleep'
            break
        if key == 'Bs':
            buffer = buffer[:-1]
            if pending is not None and buffer == GOAL[:pending['position']-1]:
                pending.update(backspace_trial=seq, outcome='no_observed_next')
        elif char is not None:
            pos = len(buffer) + 1
            if (pos <= len(GOAL) and GOAL.startswith(buffer) and char != GOAL[pos-1]
                    and pos not in episodes):
                pending = dict(position=pos, target=GOAL[pos-1], wrong_trial=seq,
                               first_key=key, outcome='no_return')
                episodes[pos] = pending
            buffer += char
    return dict(stop=reason, complete=buffer == GOAL and reason == 'terminal_sleep',
                final_text=buffer, episodes=list(episodes.values()))


def tally(rows):
    episodes = [e for row in rows for e in row['episodes']]
    counts = Counter(e['outcome'] for e in episodes)
    observed = counts['corrected'] + counts['not_corrected']
    return dict(files=len(rows), files_with_first_error=sum(bool(r['episodes']) for r in rows),
                files_with_observed_retry=sum(any('next_trial' in e for e in r['episodes']) for r in rows),
                first_error_positions=len(episodes), observed_first_retries=observed,
                **{k: counts[k] for k in OUTCOMES},
                corrected_fraction=counts['corrected']/observed if observed else None)


def score(directory, out):
    raw = (directory / 'runs.jsonl').read_bytes()
    if receipt(raw) != json.loads((directory / 'receipt.json').read_bytes()):
        raise ValueError('Sealed inputs or method differ')
    runs = [json.loads(line) for line in raw.splitlines()]
    if [r['source'] for r in runs] != list(json.loads(SOURCES.read_bytes())):
        raise ValueError('Source roster differs')
    matches = {f: {r['participant'] for r in runs if replay(r['events'], f)['complete']}
               for f in FIELDS}
    rows = []
    for run in runs:
        person, events = run['participant'], run['events']
        field = next((f for f, other in (FIELDS, FIELDS[::-1])
                      if len(matches[f]-{person}) >= 2 and not matches[other]), None)
        row = replay(events, field)
        rows.append(dict(participant=person, field=field or 'agreement_only', trials=len(events),
                         display_enabled=sum(e['display_samples'] > 0 for e in events),
                         different_address=sum(e['id'] != e['coordinates'] for e in events), **row))
    totals = dict(trials=sum(r['trials'] for r in rows),
                  different_address=sum(r['different_address'] for r in rows),
                  display_enabled=sum(r['display_enabled'] for r in rows))
    common.write_json(out, dict(whole_sentence_matches={f: sorted(s) for f,s in matches.items()},
                                totals=totals, all_files=tally(rows),
                                complete_files=tally([r for r in rows if r['complete']]), runs=rows))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('extract', 'score'))
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    (extract if args.stage == 'extract' else score)(args.input, args.output)
