"""Reconstruct sides from the two sealed batches and count switches in the observed first minute."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
from statistics import mean, median

from engram.cartridge import atomic_write
from tools.game_save import encode
from tools.odor_memory import CUES, Memory
from tools.odor_walk import rows, seal, walk_sides, write_rows
from tools.odor_walk_observed import minute_sides, read_recordings
from tools.wave_archive import program_nor

PUBLIC = Path(__file__).resolve().parents[1] / 'docs/odor-walk-handoff'
PINS = {'initial': '5883c86895f501b1724c05fb0648a21b76c3644e391c6918c0f252a36b03ea78',
        'replication': '6e7406d6a93c802512fe1266e091ada447740ce897c0bbd783547ab90d2cd714'}
LOW, TIE, HIGH = 0, 1, 2
SIDES = {'high': HIGH, 'low': LOW}
FPS = 15


def verified_json(path, pin):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError(f'Changed input: {path.name}')
    return json.loads(raw)


def segments(frames):
    return [[side, sum(1 for _ in grouped)] for side, grouped in groupby(frames)]


def measure(runs):
    """Gaps and ties carry no adjacent-side information. Censored runs still count in occupancy."""
    frames = Counter()
    exits = Counter()
    opportunities = Counter()
    clipped = Counter()
    complete = {HIGH: [], LOW: []}
    confirmed = None
    stable_switches = 0
    first = None
    for i, (side, length) in enumerate(runs):
        frames[side] += length
        if side not in (HIGH, LOW):
            confirmed = None
            continue
        if first is None:
            first = side
        previous = runs[i-1][0] if i else None
        following = runs[i+1][0] if i+1 < len(runs) else None
        ended = following in (HIGH, LOW)
        exits[side] += int(ended)
        opportunities[side] += length - 1 + int(ended)
        if previous in (HIGH, LOW) and ended:
            complete[side].append(length)
        else:
            clipped[side] += 1
        if length >= FPS:
            stable_switches += int(confirmed is not None and confirmed != side)
            confirmed = side
    valid = frames[HIGH] + frames[LOW] + frames[TIE]
    return dict(occupancy=(frames[HIGH] + frames[TIE]/2)/valid if valid else None,
                first=first, exits=exits, opportunities=opportunities, clipped=clipped,
                complete=complete, stable_switches=stable_switches,
                switches=sum(exits.values()), ties=frames[TIE], missing=frames[None])


def summarize(tracks):
    units = [measure(r['runs']) for r in tracks]
    total = len(units)
    result = dict(n=total, occupancy=mean(r['occupancy'] for r in units),
                  switches_mean=mean(r['switches'] for r in units),
                  switches_median=median(r['switches'] for r in units),
                  switches_zero=sum(r['switches']==0 for r in units),
                  stable_switches_mean=mean(r['stable_switches'] for r in units),
                  stable_switches_zero=sum(r['stable_switches']==0 for r in units),
                  start_high=sum(r['first']==HIGH for r in units),
                  missing=sum(r['missing'] for r in units), ties=sum(r['ties'] for r in units))
    for key, side in SIDES.items():
        observed = [r['complete'][side] for r in units if r['complete'][side]]
        exits = sum(r['exits'][side] for r in units)
        seconds = sum(r['opportunities'][side] for r in units) / FPS
        result[key] = dict(entries=sum(r['exits'][HIGH-side] for r in units), exits=exits,
                           exposure_seconds=seconds, exits_per_second=exits/seconds if seconds else None,
                           clipped_runs=sum(r['clipped'][side] for r in units),
                           complete_runs=sum(map(len, observed)), units_with_complete=len(observed),
                           typical_complete_seconds=median([median(v)/FPS for v in observed]) if observed else None)
    return result


def in_windows(frames):
    sums, valid = [], []
    for i in range(0, len(frames), 150):
        usable = [n for n in frames[i:i+150] if n is not None]
        sums.append(sum(usable))
        valid.append(len(usable))
    return sums, valid


def simulated(batch):
    base = PUBLIC / batch
    if verified_json(base/'receipt.json', PINS[batch]) != seal(base):
        raise ValueError(f'{batch} ledger mismatch')
    archives = {}
    for row in rows(base/'archives.jsonl'):
        raw = encode(row['state'])
        if sha256(program_nor(raw)).hexdigest() != row['archive']:
            raise ValueError('Cold bank digest mismatch')
        archives[row['archive']] = Memory.load(raw)
    requests = {r['token']:r for r in rows(base/'requests.jsonl')}
    behaviors = {r['token']:r['near_a_twice'] for r in rows(base/'behavior.jsonl')}
    own = {(r['pair'],r['target']):r['token'] for r in rows(base/'references.jsonl') if r['arm']=='own'}
    tracks = {'source': [], 'own': []}
    for row in rows(base/'training.jsonl'):
        pair, target = row['pair'], row['target']
        token = own[pair,target]
        request = requests[token]
        original = Memory()
        for port, reward in row['events']:
            original.experience(CUES[int(port != row['train_a_side'])], reward)
        restored = archives[request['archive']]
        if original.weights != restored.weights or request['a_side'] != -row['train_a_side']:
            raise ValueError('Wrong weights or odor arrangement')
        cases = [('source', original, row['source_seed'], row['source']),
                 ('own', restored, request['seed'], behaviors[token])]
        for label, memory, seed, sealed_counts in cases:
            frames = list(walk_sides(memory, request['a_side'], seed))
            if len(frames) != 900 or in_windows(frames)[0] != sealed_counts:
                raise ValueError('Replay does not match the six sealed window counts')
            high_frames = frames if target == 0 else [HIGH-n for n in frames]
            tracks[label].append(dict(pair=pair, target='AB'[target], runs=segments(high_frames)))
    return tracks


def measured(path):
    published = verified_json(PUBLIC/'observed.json',
                              '221a5f5cee805b665181a225ee3ea77c97c820a20ef8260b1ee6dc343c4753dd')
    reference = {(r['video'],r['arena']):r for r in published['units']}
    starts, recordings, _ = read_recordings(path)
    if set(recordings) != set(reference):
        raise ValueError('Single-fly selection changed')
    tracks = []
    for (video, arena), slots in sorted(recordings.items()):
        old = reference[video,arena]
        frames = list(minute_sides(slots, starts[video]))
        counts, valid = in_windows(frames)
        if (starts[video] != old['start_frame'] or valid != old['valid'] or
                counts != [2*n for n in old['near_plus']]):
            raise ValueError('Original observed coordinates or frame coverage differ')
        if min(valid) >= 75:
            tracks.append(dict(video=video, arena=arena, runs=segments(frames)))
    if len(tracks) != published['complete_units']:
        raise ValueError('Complete-minute selection changed')
    return tracks, (1 + published['mean_minute']) / 2


def analyse(zip_path, out):
    if out.resolve().is_relative_to(PUBLIC.resolve()):
        raise ValueError('Choose an output directory outside the original sealed study')
    primary = verified_json(PUBLIC/'score.json',
                            '109954895ebe5dc5d4975beb00bb9ecaa21a3876fef4b2a707c65b79506e0107')
    groups, expected = {}, {}
    for batch in PINS:
        for case, tracks in simulated(batch).items():
            key = f'{batch}-{case}'
            groups[key] = tracks
            original = primary['batches'][batch]['groups']
            expected[key] = 0.5 + mean(original[t]['conditions'][case]['mean'] for t in 'AB')/2
    groups['observed'], expected['observed'] = measured(zip_path)
    summary = {key:summarize(tracks) for key,tracks in groups.items()}
    for key, stats in summary.items():
        if abs(stats['occupancy'] - expected[key]) > 1e-12:
            raise ValueError(f'{key} occupancy differs from original publication')
    for key, tracks in groups.items():
        write_rows(out/(key+'.jsonl'), tracks)
    atomic_write(out/'score.json', (json.dumps(summary, indent=2, allow_nan=False)+'\n').encode())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source_zip', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    analyse(args.source_zip, args.output)
