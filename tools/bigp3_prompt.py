"""Reconstruct the original online prompts and feedback in bigP3BCI Study Q."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from engram.cartridge import atomic_write

DOC = Path(__file__).resolve().parents[1] / 'docs'
SOURCES = DOC / 'bigp3-prompt/sources.json'
PROTOCOL = DOC / 'BIGP3_PROMPT_PROTOCOL.md'
STATES = ('PhaseInSequence', 'CurrentTarget', 'SelectedTarget', 'SelectedRow',
          'SelectedColumn', 'FakeFeedback', 'DisplayResults')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, data):
    atomic_write(path, (json.dumps(data, indent=2, allow_nan=False) + '\n').encode())


def phases(values):
    """Run-length encode phases and reject an unrecognized phase."""
    import numpy as np
    if not np.isin(values, [0, 1, 2, 3]).all():
        raise ValueError('Unknown BCI2000 phase')
    cuts = np.r_[0, np.flatnonzero(np.diff(values)) + 1, len(values)]
    return [(int(values[a]), int(a), int(b)) for a, b in zip(cuts, cuts[1:])]


def get_grid(labels):
    coords = {}
    for name in labels:
        match = re.fullmatch(r'(.+)_(\d+)_(\d+)', name)
        if match:
            coord = int(match[2]), int(match[3])
            if coord in coords:
                raise ValueError('Duplicate grid coordinates')
            coords[coord] = match[1]
    nr, nc = max(r for r, _ in coords), max(c for _, c in coords)
    grid = [coords[r, c] for r in range(1, nr+1) for c in range(1, nc+1)]
    if len(set(grid)) != nr * nc:
        raise ValueError('Duplicate grid labels')
    return grid, nc


def positive(values):
    import numpy as np
    return sorted(int(x) for x in np.unique(values) if x > 0)


def one_symbol(ids, grid):
    return grid[ids[0]-1] if len(ids) == 1 and 1 <= ids[0] <= len(grid) else None


def trial_row(first, last, post, stop, s, grid, ncols):
    import numpy as np
    sl = slice(post, stop)
    target_ids = positive(s['CurrentTarget'][first:last])
    choice_ids = positive(s['SelectedTarget'][sl])
    rows = positive(s['SelectedRow'][sl])
    cols = positive(s['SelectedColumn'][sl])
    choice = one_symbol(choice_ids, grid)
    coordinate_conflict = False
    if rows and cols:
        coordinate_conflict = (len(rows) != 1 or len(cols) != 1 or cols[0] > ncols
                               or rows[0] > len(grid)//ncols
                               or choice_ids != [(rows[0]-1)*ncols + cols[0]])
    flag = s['DisplayResults'][sl]
    if not np.isin(flag, [0, 1]).all():
        raise ValueError('Non-binary display flag')
    active = flag == 1
    fake = s['FakeFeedback'][sl][active]
    selected = s['SelectedTarget'][sl][active]
    shown_ids = positive(np.where(fake > 0, fake, selected))
    shown = one_symbol(shown_ids, grid)
    overridden = bool((fake > 0).any())
    if coordinate_conflict:
        choice = None
        if not (len(fake) and (fake > 0).all()):
            shown = None
    return dict(stim=[first, last], feedback=[post, stop],
                target_ids=target_ids, target=one_symbol(target_ids, grid),
                selected_ids=choice_ids, selected=choice, rows=rows, cols=cols,
                coordinate_conflict=coordinate_conflict, display_samples=int(active.sum()),
                override_ids=positive(fake), override_used=overridden, shown_ids=shown_ids, shown=shown)


def read_run(path, pin):
    from pyedflib import EdfReader
    if path.stat().st_size != pin['bytes'] or digest(path.read_bytes()) != pin['sha256']:
        raise ValueError(f'Original EDF checksum mismatch: {path.name}')
    with EdfReader(str(path)) as f:
        labels = f.getSignalLabels()
        if len(labels) != len(set(labels)):
            raise ValueError('Duplicate EDF labels')
        grid, ncols = get_grid(labels)
        states = {}
        for k in STATES:
            ch = labels.index(k)
            if (f.getDigitalMinimum(ch) != f.getPhysicalMinimum(ch)
                    or f.getDigitalMaximum(ch) != f.getPhysicalMaximum(ch)):
                raise ValueError(f'Unexpected state scaling: {k}')
            states[k] = f.readSignal(ch, digital=True)
        if len({len(x) for x in states.values()}) != 1 or len({f.getSampleFrequency(labels.index(k)) for k in STATES}) != 1:
            raise ValueError('Unequal state clocks')
        annotations = list(map(str, f.readAnnotations()[2]))
    blocks = phases(states['PhaseInSequence'])
    results = []
    for j, (phase, first, last) in enumerate(blocks):
        if phase != 2:
            continue
        # In this release 1 is a pre-trial boundary, 2 the sequence of flashes,
        # and 3 post-trial. Keep even a trial that lacks its post-trial interval.
        stop = blocks[j+1][2] if j+1 < len(blocks) and blocks[j+1][0] == 3 else last
        results.append(trial_row(first, last, last, stop, states, grid, ncols))
    if not results or any(p == 3 and (j == 0 or blocks[j-1][0] != 2) for j,(p,_,_) in enumerate(blocks)):
        raise ValueError(f'Unpaired trial boundary in {path.name}')
    return dict(phase_sequence=[p for p,_,_ in blocks], annotations=annotations, trials=results)


def extract(cache, out):
    pins = json.loads(SOURCES.read_bytes())
    records = []
    for source, pin in pins.items():
        path = Path(source)
        run = read_run(cache / path.name, pin)
        records.append(dict(source=source, participant=path.parts[2], visit=path.parts[3],
                            condition=path.parent.name, **run))
    raw = ''.join(json.dumps(r, separators=(',', ':'))+'\n' for r in records).encode()
    atomic_write(out / 'runs.jsonl', raw)
    write_json(out / 'receipt.json', dict(ledger_sha256=digest(raw),
               sources_sha256=digest(SOURCES.read_bytes()), protocol_sha256=digest(PROTOCOL.read_bytes()),
               extractor_sha256=digest(Path(__file__).read_bytes()), files=len(records)))


def count_group(runs):
    counts = Counter(dict.fromkeys(['files','trials','classifier_correct','classifier_wrong',
                                    'classifier_unscorable','shown_correct','shown_wrong','shown_unscorable',
                                    'disabled_or_missing_display','override_used','coordinate_conflict'], 0))
    following = Counter(dict.fromkeys(['different_character','same_character','end_of_file','next_unknown'],0))
    for run in runs:
        counts['files'] += 1
        trials = run['trials']
        for i, row in enumerate(trials):
            counts['trials'] += 1
            counts['disabled_or_missing_display'] += row['display_samples'] == 0
            counts['override_used'] += row['override_used']
            counts['coordinate_conflict'] += row['coordinate_conflict']
            for kind, value in [('classifier', row['selected']), ('shown', row['shown'])]:
                known = value is not None and row['target'] is not None
                outcome = 'unscorable' if not known else 'correct' if value == row['target'] else 'wrong'
                counts[kind+'_'+outcome] += 1
            if row['shown'] is None or row['target'] is None or row['shown'] == row['target']:
                continue
            if i+1 == len(trials):
                following['end_of_file'] += 1
            else:
                after = trials[i+1]['target']
                if after is None:
                    following['next_unknown'] += 1
                else:
                    following['same_character' if after == row['target'] else 'different_character'] += 1
    if sum(following.values()) != counts['shown_wrong']:
        raise ValueError('Wrong-feedback roster differs')
    return dict(**counts, next_prompt_after_shown_error=dict(following))


def summarize(directory, result):
    raw = (directory / 'runs.jsonl').read_bytes()
    seal = json.loads((directory / 'receipt.json').read_bytes())
    pins = json.loads(SOURCES.read_bytes())
    if seal != dict(ledger_sha256=digest(raw), sources_sha256=digest(SOURCES.read_bytes()),
                    protocol_sha256=digest(PROTOCOL.read_bytes()), extractor_sha256=digest(Path(__file__).read_bytes()),
                    files=len(pins)):
        raise ValueError('Receipt or inputs differ')
    records = [json.loads(line) for line in raw.splitlines()]
    if [r['source'] for r in records] != list(pins):
        raise ValueError('Source roster differs')
    conditions = sorted({r['condition'] for r in records})
    write_json(result, dict(people=len({r['participant'] for r in records}),
               visit_ids=len({(r['participant'],r['visit']) for r in records}),
               total=count_group(records), by_condition={c:count_group([r for r in records if r['condition']==c])
                                                        for c in conditions},
               annotations=sorted({s for r in records for s in r['annotations']})))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='stage', required=True)
    ext = sub.add_parser('extract')
    ext.add_argument('cache', type=Path)
    ext.add_argument('out', type=Path)
    agg = sub.add_parser('summarize')
    agg.add_argument('directory', type=Path)
    agg.add_argument('result', type=Path)
    args = parser.parse_args()
    if args.stage == 'extract':
        extract(args.cache, args.out)
    else:
        summarize(args.directory, args.result)
