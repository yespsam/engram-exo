"""Summarize the published single-fly test trajectories on the registered minute and windows."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import io
import json
import math
from pathlib import Path
from statistics import mean
from zipfile import ZipFile


SHA = '7eb320804ef56b6a4e62e6d76ac9325d9b8c9f4e78c34ebf04655d5e47b2ffdb'
MEMBER = 'Supplementary_data_SocialForaging_Sehdev2019_final.csv'


def read_recordings(path):
    if sha256(path.read_bytes()).hexdigest() != SHA:
        raise ValueError('Unexpected source ZIP')
    starts, recordings = {}, defaultdict(dict)
    coords = ('Fly.x','Fly.y','CSplus.x','CSplus.y','CSminus.x','CSminus.y')
    phases = Counter()
    with ZipFile(path) as z, z.open(MEMBER) as raw:
        reader = csv.reader(io.TextIOWrapper(raw), delimiter=' ', skipinitialspace=True)
        # The exported R table includes an unnamed leading row-number column.
        fields = ['row'] + next(reader)
        for values in reader:
            if len(values) != len(fields):
                raise ValueError('Unexpected source table layout')
            row = dict(zip(fields, values))
            phase = row['Phase'].lower()
            phases[phase] += 1
            if phase != 'test':
                continue
            video = row['Filename']
            frame = int(row['Frame'])
            starts[video] = min(starts.get(video, frame), frame)
            if row['Group.Size'].lower() != 'single' or row['No.Flies'] != '1':
                continue
            slots = recordings[video,row['Arena']]
            point = tuple(row[k] for k in coords)
            if frame not in slots:
                slots[frame] = point
            elif slots[frame] != point:
                slots[frame] = None  # Inconsistent positions cannot yield a unique observation.
    if not recordings:
        raise ValueError(f'No single-fly test records in {dict(phases)}')
    return starts, recordings, phases


def minute_sides(slots, start_frame):
    """Yield 2 near CS+, 0 near CS-, 1 for a tie and None for missing coordinates."""
    for frame in range(start_frame, start_frame + 900):
        point = slots.get(frame)
        if point is None or 'NA' in point:
            yield None
            continue
        x,y,px,py,mx,my = map(float, point)
        if not all(map(math.isfinite,(x,y,px,py,mx,my))) or (px,py)==(mx,my):
            yield None
            continue
        dp,dm = (x-px)**2+(y-py)**2, (x-mx)**2+(y-my)**2
        yield 1 if dp == dm else 2 * int(dp < dm)


def observed(path):
    starts, recordings, phases = read_recordings(path)
    units = []
    for (video, arena), slots in sorted(recordings.items()):
        valid, near = [0]*6, [0.]*6
        for i, side in enumerate(minute_sides(slots, starts[video])):
            if side is not None:
                valid[i // 150] += 1
                near[i // 150] += side / 2
        windows = [2*n/v-1 if v>=75 else None for n,v in zip(near,valid)]
        pi = 2*sum(near)/sum(valid)-1 if None not in windows else None
        units.append(dict(video=video, arena=arena, start_frame=starts[video], valid=valid,
                          near_plus=near, windows=windows, minute=pi))
    complete = [r for r in units if r['minute'] is not None]
    eligible = [[r['windows'][i] for r in units if r['windows'][i] is not None] for i in range(6)]
    return dict(doi='10.5061/dryad.77hs873', mirror='https://zenodo.org/records/5003595',
                sha256=SHA, phase_rows=dict(phases), total_units=len(units),
                complete_units=len(complete), valid_frames=sum(sum(r['valid']) for r in complete),
                mean_minute=mean(r['minute'] for r in complete) if complete else None,
                window_units=[len(v) for v in eligible],
                windows=[mean(v) if v else None for v in eligible], units=units)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip', type=Path)
    print(json.dumps(observed(parser.parse_args().zip), indent=2, allow_nan=False))
