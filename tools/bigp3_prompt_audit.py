"""Descriptive, post-opening audit of Study Q's two addresses and stimulus-confirmed cues."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from tools.bigp3_prompt import SOURCES, digest, write_json


def describe(runs):
    counts = Counter()
    next_cues = Counter()
    conditional = Counter()
    address_offsets = Counter()
    sequences = Counter()
    for run in runs:
        trials = run['trials']
        sequences[tuple(row['target'] for row in trials)] += 1
        for i, row in enumerate(trials):
            target, = row['target_ids']
            selected, = row['selected_ids']
            r, = row['rows']
            c, = row['cols']
            # The 9 x 8 layout is independently verified against the raw channel names.
            address_offsets[(r-1)*8 + c - selected] += 1
            after = 'end_of_file'
            if i+1 < len(trials):
                nxt = trials[i+1]['target']
                after = 'same' if nxt == row['target'] else 'different'
                next_cues[after] += 1
            counts['id_disagrees_with_cue'] += selected != target
            if not row['display_samples']:
                continue
            if row['shown_ids'] != [selected] or row['override_used']:
                raise ValueError('Review feedback override or change before interpreting')
            counts['display_enabled'] += 1
            if selected != target:
                conditional[after] += 1
    return dict(prompt_sequences=[dict(sequence=list(seq), files=n) for seq,n in sorted(sequences.items())],
                within_file_next_cues=dict(next_cues), rowcol_address_minus_selected_id=dict(address_offsets),
                **counts, id_disagrees_with_cue_display_enabled=dict(conditional),
                confirmed_first_resend_success_rate=None)


def stimulus_check(cache, pins, runs):
    import numpy as np
    from pyedflib import EdfReader
    matches = Counter()
    for run in runs:
        source = run['source']
        path = cache / Path(source).name
        if digest(path.read_bytes()) != pins[source]['sha256']:
            raise ValueError(f'Source mismatch: {source}')
        with EdfReader(str(path)) as edf:
            labels = edf.getSignalLabels()
            def state(name):
                return edf.readSignal(labels.index(name), digital=True)
            cells = [name for name in labels if re.fullmatch(r'.+_\d+_\d+', name)]
            coords = [tuple(map(int, k.rsplit('_', 2)[1:])) for k in cells]
            if set(coords) != {(r,c) for r in range(1,10) for c in range(1,9)}:
                raise ValueError('Unexpected grid')
            begin = state('StimulusBegin') > 0
            edges = np.flatnonzero(begin & ~np.r_[False, begin[:-1]])
            target_flash = state('StimulusType')[edges]
            active = np.stack([state(name)[edges] for name in cells])
        for row in run['trials']:
            start, stop = row['stim']
            ix = (start <= edges) & (edges < stop)
            if not ix.any() or not np.array_equal(np.unique(target_flash[ix]), [0,1]):
                matches['insufficient_flashes'] += 1
                continue
            candidates = np.flatnonzero((active[:,ix] == target_flash[ix]).all(axis=1))
            if len(candidates) != 1:
                matches['ambiguous'] += 1
                continue
            target = cells[candidates[0]].rsplit('_',2)[0]
            matches['matches_cue' if target == row['target'] else 'disagrees_with_cue'] += 1
    return dict(matches)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('cache', type=Path)
    parser.add_argument('result', type=Path)
    a = parser.parse_args()
    seal = json.loads((a.directory / 'receipt.json').read_bytes())
    raw = (a.directory / 'runs.jsonl').read_bytes()
    if digest(raw) != seal['ledger_sha256'] or digest(SOURCES.read_bytes()) != seal['sources_sha256']:
        raise ValueError('Seal mismatch')
    runs = [json.loads(line) for line in raw.splitlines()]
    pins = json.loads(SOURCES.read_bytes())
    if [run['source'] for run in runs] != list(pins):
        raise ValueError('Source roster mismatch')
    results = describe(runs)
    results['stimulus_check'] = stimulus_check(a.cache, pins, runs)
    write_json(a.result, results)
