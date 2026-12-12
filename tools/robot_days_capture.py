"""Collect and seal each simulated day before the cold archive is assembled."""
from datetime import date, datetime, time, timedelta, timezone
from tempfile import TemporaryDirectory
from pathlib import Path

import numpy as np

from engram.active_packet import decode_sidecar, encode_sidecar
from engram.cartridge import HEADER, atomic_write, decode
from engram.paired_packets import paired_sidecar
from source_memory.paired_fixture import synthetic_capture
from source_memory.paired_send import CAL
from tools.active_send import TRAIN
from tools.paired_recall_inputs import capture_digests, load, verify_edges
from tools.paired_recall_page import ROOT, run_pages
from tools.reverse_audit_capture import intention
from tools.robot_archive_cases import p8
from tools.robot_demo import buttons, digest
from tools.simulated_nor_bench import module, require, save, succeeded

OUT = ROOT/'build/robot-days'
REF = ROOT/'docs/robot-days'
SUBJECT = 'synthetic-rm01'
DAYS = ((date(2000, 2, 5), 95101, 95201, 95301),
        (date(2000, 2, 7), 96101, 96201, 96301),
        (date(2000, 2, 9), 97101, 97201, 97301))


def collect(folder, day, study_seed, recall_seed, noise_seed, number, offset):
    epoch = datetime.combine(day, time(8), timezone.utc)
    run_pages(folder, study_epoch=int(epoch.timestamp())*1000, study_seed=study_seed, recall_seed=recall_seed)
    stamp = (day + timedelta(days=1)).isoformat() + 'T09:00:00Z'
    manifest, capture = folder/'receiver/manifest.json', folder/'receiver/capture.npz'
    log = load(manifest)
    key, trace = (load(folder/'private'/name) for name in ('key.json', 'page-trace.json'))
    study_sha = digest((folder/'private/study.json').read_bytes())
    require(study_sha == trace['study_sha256'] and key['studied_at'] == int(epoch.timestamp())*1000+24000,
            'wrong study file or date')
    presses = decode_sidecar(buttons(log, key, study_sha, stamp))
    bits = [intention(r['studied'], i) for i, r in enumerate(key['trials'], 1)]
    require(all(r['report'] == (None if i == 10 else ('left', 'right')[bits[i]])
                for i, r in enumerate(key['trials'])), 'synthetic intention differs')
    cap = synthetic_capture(log, TRAIN.tolist()+bits, missing=[CAL+11],
                            conflict_trial=CAL+9 if number == 2 else None, seed=noise_seed)
    first = int(np.flatnonzero(cap['green_left'] | cap['green_right'])[0])
    pad = trace['edges'][0][0]//4 - first
    require(pad >= 0, 'first flash predates recording')
    for name in ('green_left', 'green_right'):
        cap[name] = np.pad(cap[name], (pad, 0))
    cap['uv'] = np.pad(cap['uv'], ((pad, 0), (0, 0)))
    cap['sample'] = np.arange(len(cap['uv']))
    np.savez_compressed(capture, **cap)
    with np.load(capture, allow_pickle=False) as saved:
        optics = verify_edges(log, key, trace, saved)

    pred, ledger = folder/'prediction.json', folder/'signal.jsonl'
    succeeded(module('source_memory.paired_send', manifest, pred, '--capture', capture, '--packets', ledger,
                     '--policy', 'agreement', '--subject-id', SUBJECT, '--timestamp-utc', stamp))
    signals = ledger.read_bytes()
    require(signals == paired_sidecar(load(pred), SUBJECT, stamp, 'agreement'), 'signal export differs')
    wave = p8(capture)
    count = len(decode(wave).samples)
    segment = digest(wave[HEADER.size:])
    for i, (signal, press) in enumerate(zip(decode_sidecar(signals), presses)):
        require(signal['trial_id'] == press['trial_id'] and signal['session_id'] == press['session_id'],
                'wrong signal/button pairing')
        press['subject_id'] = SUBJECT
        fields = press['notes'].split('|')
        fields[0] = 'day1'
        fields.extend(map(str, [key['studied_at'], key['started_at'], number, offset, count, segment]))
        press['notes'] = '|'.join(fields)
    packets = signals + encode_sidecar(presses)
    dest = OUT/'input'/day.isoformat()
    atomic_write(dest/'waveform.exo', wave)
    atomic_write(dest/'packets.asend.jsonl', packets)
    return dict(number=number, study_date=day.isoformat(), session=log['session'], study_id=key['study_id'],
                study_sha256=study_sha, studied_at=key['studied_at'], started_at=key['started_at'],
                p8_start=offset, p8_count=count, p8_sha256=segment, optics=optics,
                manifest_sha256=digest(manifest.read_bytes()), capture_arrays=capture_digests(capture),
                prediction_sha256=digest(pred.read_bytes()), signals_sha256=digest(signals),
                packets_sha256=digest(packets), waveform_sha256=digest(wave))


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    days, offset = [], 0
    for n, schedule in enumerate(DAYS, 1):
        with TemporaryDirectory(dir=OUT) as tmp:
            day = collect(Path(tmp), *schedule, n, offset)
        days.append(day)
        offset += day['p8_count']
    for name in ('session', 'study_id', 'study_sha256', 'study_date'):
        require(len({d[name] for d in days}) == len(DAYS), 'reused '+name)
    save(OUT/'blind.json', dict(origin='synthetic', subject=SUBJECT, days=days))


if __name__ == '__main__':
    run()
