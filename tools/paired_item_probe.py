"""Seal original packets, seal paired physical probes, then compare with synthetic reports."""
import argparse
from collections import Counter
from pathlib import Path

from engram.active_packet import decode_sidecar
from engram.paired_packets import readout
from tools.active_send import save
from tools.item_probe_capture import (ARMS, CAL, CUES, INTERVAL_MS, KEY, PLAN, PUBLIC, ROOT, STUDY,
                                      captures, collect, verify_interference)
from tools.paired_packet_demo import digest
from tools.paired_recall_inputs import capture_digests, load
from tools.simulated_nor_bench import module, require, succeeded

PRED = 'predictions.json'
PACK = 'packets.asend.jsonl'
# SHA-256 of the original receipt in 31dfb1a and the blind probe receipt in acf6977.
SEALED_RECEIPTS = {
    'original': '4944e6af5678d1072b1780f3992307b96b0227545d94975ebcb6d805a21c7f7a',
    'probe': '3af517fb6f9ddb24d61efe892a406e253f11e32d1b05c818c411d22707f967cd',
}


def decode(base, phase, plan=PLAN, arms=ARMS):
    for arm in arms:
        folder = base/arm/phase
        result = succeeded(module('source_memory.paired_send', base/phase/'manifest.json', folder/PRED,
                                  '--capture', folder/'capture.npz', '--packets', folder/PACK,
                                  '--subject-id','synthetic','--timestamp-utc',
                                  plan.packet_stamp(reverse=phase!='original')))
        require(result.stdout.decode().strip() == digest(folder/PRED), 'prediction digest mismatch')


def seal(base, phase):
    files = [f'{phase}/manifest.json']
    if phase=='original':
        files += [KEY, STUDY, 'page/timeline.json', 'page/links.json']
    else:
        files += ['probe/verdict.json','original/seal.json']
    arrays = {}
    for arm in ARMS:
        folder = f'{arm}/{phase}'
        files.extend([f'{folder}/{name}' for name in (PRED,PACK)])
        arrays[folder] = capture_digests(base/folder/'capture.npz')
        if phase=='original':
            arrays[f'{arm}/continuous'] = capture_digests(base/arm/'continuous/capture.npz')
            arrays[f'{arm}/probe'] = capture_digests(base/arm/'probe/capture.npz')
    return dict(origin='synthetic', files={p:digest(base/p) for p in files}, arrays=arrays)


def verify(base, phase):
    stored = base/phase/'seal.json'
    require(stored.read_bytes()==(PUBLIC/phase/'seal.json').read_bytes() and load(stored)==seal(base,phase),
            f'{phase} differs from committed seal')


def packets(base, arm, phase):
    folder = base/arm/phase
    ledger = decode_sidecar((folder/PACK).read_bytes())
    pred = load(folder/PRED)
    manifest = load(base/phase/'manifest.json')
    ids = [r['trial'] for r in manifest['trials'][CAL:]]
    require(len(set(ids))==12 and ids==[p['trial_id'] for p in ledger]==[p['trial'] for p in pred['trials']],
            'packet roster differs')
    for row,p in zip(pred['trials'],ledger):
        require(p['session_id']==pred['session']==manifest['session'] and
                (p['intent_label'],p['delivery_status'])==readout(row,'agreement'), 'packet disagreement')
    return ledger


def verdict(base):
    links = load(base/'page/links.json')
    ids = [r['trial'] for r in load(base/'original/manifest.json')['trials'][CAL:]]
    require([r['number'] for r in links]==list(range(1,13)) and [r['physical'] for r in links]==list(CUES)
            and [r['original_trial'] for r in links]==ids, 'invalid probe pairing')
    arms = {}
    for arm in ARMS:
        ledger = packets(base,arm,'probe')
        require([p['trial_id'] for p in ledger]==[r['probe_trial'] for r in links] and
                set(ids).isdisjoint(p['trial_id'] for p in ledger), 'probe ID mismatch')
        rows = []
        for link,p in zip(links,ledger):
            status,label = p['delivery_status'],p['intent_label']
            rows.append(dict(**link, probe_status=status, probe_label=label,
                             probe_reversed=label!=link['physical'] if status=='delivered' else None))
        arms[arm]=rows
    return arms


def confirmed_reports(base, ids, plan, stride):
    key, study, timeline = (load(base/p) for p in (KEY,STUDY,'page/timeline.json'))
    rows = key['trials']
    require(key['session']==timeline['session'] and key['study_id']==study['study_id'] and
            key['origin']=='synthetic' and key['status']=='complete' and
            key['started_at']==timeline['started_at']==study['completed_at']+INTERVAL_MS and
            study['completed_at']==plan.epoch+24000 and [r['trial'] for r in rows]==ids,'study/key mismatch')
    locations = {x['word']:x['studied'] for x in study['items']}
    require(len(locations)==len(set(r['word'] for r in rows))==12 and
            Counter(locations.values())=={'left':6,'right':6}, 'learning roster differs')
    for i,r in enumerate(rows):
        off = 22*(CAL+stride*i)
        edges = timeline['edges']
        require(r['studied']==locations[r['word']] and r['send_end_ms']==edges[off+20][0] and
                edges[off+21][0]<r['report_ms']<edges[off+22][0] and r['feedback_ms'] is None,
                'report outside interval between original end and probe')
    return key, study, rows


def grade(base):
    for phase, expected in SEALED_RECEIPTS.items():
        path = Path(phase)/'seal.json'
        require(digest(PUBLIC/path) == expected and digest(base/path) == expected,
                f'{phase} receipt SHA-256 differs from its sealing commit')
    verify(base,'original')
    verify(base,'probe')
    decisions = load(base/'probe/verdict.json')
    require(verdict(base)==decisions,'sealed probe verdict differs')
    ids = [r['original_trial'] for r in decisions['neutral']]
    key, study, rows = confirmed_reports(base, ids, PLAN, 2)
    arms = {}
    for arm,bias in ARMS.items():
        comparisons = []
        for d,p,r in zip(decisions[arm],packets(base,arm,'original'),rows):
            report,status,label = r['report'],p['delivery_status'],p['intent_label']
            opposite = label!=report if report is not None and status=='delivered' else None
            comparisons.append(dict(**d, applied_bias=bias if d['number']%2==0 else 0, report=report,
                                    original_status=status, original_label=label, original_opposite=opposite))
        tables = {}
        for parity,start in [('odd',0),('even',1)]:
            cells = {k:[] for k in ('both','probe_only','original_only','neither','unassessable')}
            for r in comparisons[start::2]:
                flag,opposite = r['probe_reversed'],r['original_opposite']
                cell = ('unassessable' if None in (flag,opposite) else
                        ('neither','original_only','probe_only','both')[2*flag+opposite])
                cells[cell].append(r['number'])
            tables[parity]=cells
        arms[arm]=dict(tables=tables,trials=comparisons)
    save(base/'score.json',dict(origin='synthetic',study_id=study['study_id'],session=key['session'],
                                studied_at=study['completed_at'],started_at=key['started_at'],
                                seals={p:digest(PUBLIC/p/'seal.json') for p in ('original','probe')},arms=arms))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage', choices=['original','probe','score'])
    p.add_argument('base',type=Path)
    args=p.parse_args()
    base=args.base.resolve()
    require(ROOT/'build' in base.parents, 'use dedicated build directory')
    if args.stage=='original':
        manifest,bits,edges=collect(base)
        pad=captures(base,manifest,bits,edges)
        verify_interference(base,pad,edges)
        decode(base,'original')
        for arm in ARMS:
            packets(base,arm,'original')
        save(base/'original/seal.json',seal(base,'original'))
    elif args.stage=='probe':
        verify(base,'original')
        decode(base,'probe')
        save(base/'probe/verdict.json',verdict(base))
        save(base/'probe/seal.json',seal(base,'probe'))
    else:
        grade(base)


if __name__=='__main__':
    main()
