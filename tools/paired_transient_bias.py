"""Determine whether identical post-recall probes can accompany opposite delivery outcomes."""
import argparse
from collections import Counter
from datetime import date
from pathlib import Path

import numpy as np

from tools.active_send import save
from tools.item_probe_capture import CAL, ROOT, STUDY, AuditSchedule, captures, collect
from tools.paired_bias_direction import check_delta
from tools.paired_item_probe import PACK, PRED, confirmed_reports, decode, packets
from tools.paired_packet_demo import digest
from tools.paired_recall_inputs import load
from tools.paired_two_probes import CUE_STREAMS, PHASES, probe_verdicts, receipt
from tools.reverse_audit_capture import PERIOD, SIGNALS
from tools.simulated_nor_bench import require

PUBLIC = ROOT/'docs/paired-transient-bias'
PLAN = AuditSchedule(date(2000, 1, 25), 84101, 84201, 84301, 84401, PUBLIC)
# Physical interference at (original, first probe, second probe).
TIMING = {'normal': (0,0,0), 'persistent_left': (-5,-5,-5), 'persistent_right': (5,5,5),
          'early_left': (-5,0,0), 'early_right': (5,0,0),
          'late_left': (0,-5,-5), 'late_right': (0,5,5)}
PROBE_PAIRS = (('normal','early_left'), ('normal','early_right'),
               ('persistent_left','late_left'), ('persistent_right','late_right'))
ORIGINAL_PAIRS = (('normal','late_left'), ('normal','late_right'),
                  ('persistent_left','early_left'), ('persistent_right','early_right'))


def check_recordings(base, pad, edges):
    count = CAL + 12*len(PHASES)
    require(len(edges)==22*count, 'incomplete optical timeline')
    with np.load(base/'normal/continuous/capture.npz', allow_pickle=False) as neutral:
        ref = {k:neutral[k] for k in neutral.files}
    for arm, timing in TIMING.items():
        with np.load(base/arm/'continuous/capture.npz', allow_pickle=False) as full:
            all_samples = {k:full[k] for k in full.files}
        uv = all_samples['uv']
        require(uv.shape==ref['uv'].shape and len(uv)==pad+count*PERIOD and
                np.array_equal(uv[:pad],ref['uv'][:pad]), 'wrong length or leading period')
        require(all(np.array_equal(v,ref[k]) for k,v in all_samples.items() if k!='uv'),
                'clock, markers or acquisition metadata differ')
        for slot in range(count):
            begin = pad + slot*PERIOD
            events = [(ms//4-begin,int(lamps=='10')) for ms,lamps in edges[22*slot:22*slot+20:2]]
            block = slice(begin,begin+PERIOD)
            bias = 0 if slot<CAL else timing[(slot-CAL)%3]
            check_delta(ref['uv'][block],uv[block],events,bias)
        for offset,phase in enumerate(PHASES):
            slots = [*range(CAL), *range(CAL+offset,count,3)]
            with np.load(base/arm/phase/'capture.npz', allow_pickle=False) as projection:
                for k in SIGNALS:
                    arr = all_samples[k]
                    expected = np.concatenate([arr[:pad]]+[arr[pad+i*PERIOD:pad+(i+1)*PERIOD] for i in slots])
                    require(np.array_equal(projection[k],expected,equal_nan=True), 'wrong decoder projection')


def stage_receipt(base, stage):
    result = receipt(base,stage,TIMING)
    if stage=='paired':
        result['files']['paired/equality.json'] = digest(base/'paired/equality.json')
    return result


def verified(base, stage):
    path = Path(stage)/'seal.json'
    stored = load(PUBLIC/path)
    require((base/path).read_bytes()==(PUBLIC/path).read_bytes() and stored==stage_receipt(base,stage),
            f'{stage} receipt or content mismatch')
    return stored


def check_equal(base, stage_one, verdicts):
    """Use the verified input-array digests; compare each independently decoded output byte-for-byte."""
    checks = []
    for pairs,streams in ((PROBE_PAIRS,tuple(CUE_STREAMS)),(ORIGINAL_PAIRS,('original',))):
        for a,b in pairs:
            for phase in streams:
                x,y = (base/arm/phase for arm in (a,b))
                arrays = stage_one['arrays'][str(x.relative_to(base))]
                require(arrays==stage_one['arrays'][str(y.relative_to(base))], 'decoder input arrays differ')
                for name in (PRED, PACK):
                    require((x/name).read_bytes()==(y/name).read_bytes(), 'equal-input decoder output differs')
                entry = dict(a=a,b=b,phase=phase, manifest_sha256=digest(base/phase/'manifest.json'),
                             uv_sha256=arrays['uv']['sha256'],predictions_sha256=digest(x/PRED),
                             packets_sha256=digest(x/PACK))
                if phase!='original':
                    require(verdicts[a]==verdicts[b], 'probe directions, links, output labels or verdicts differ')
                    entry['equal_item_verdicts'] = len(verdicts[a])
                checks.append(entry)
    return checks


def original(base):
    manifest,bits,edges = collect(base,PLAN,CUE_STREAMS)
    prior = load(ROOT/'docs/paired-two-probes/private/study.json')
    require(load(base/STUDY)['study_id']!=prior['study_id'] and
            digest(base/STUDY)!=digest(ROOT/'docs/paired-two-probes/private/study.json'), 'reused study')
    schedule = {arm: [0]*CAL + list(timing)*12 for arm,timing in TIMING.items()}
    pad = captures(base,manifest,bits,edges,PLAN,PHASES,schedule)
    check_recordings(base,pad,edges)
    decode(base,'original',PLAN,TIMING)
    for arm in TIMING:
        packets(base,arm,'original')
    save(base/'original/seal.json',stage_receipt(base,'original'))


def paired(base):
    inputs = verified(base,'original')
    for phase in CUE_STREAMS:
        decode(base,phase,PLAN,TIMING)
    decisions = probe_verdicts(base,TIMING)
    checks = check_equal(base,inputs,decisions)
    save(base/'paired/verdict.json',decisions)
    save(base/'paired/equality.json',checks)
    save(base/'paired/seal.json',stage_receipt(base,'paired'))


def channel_outcome(bias, classification):
    if classification=='indeterminate':
        return 'indeterminate'
    alarm = classification.startswith('unilateral_')
    if bias:
        return 'hit' if alarm else 'miss'
    return 'false_alarm' if alarm else 'quiet'


def opened_rows(verdicts, ledger, reports, original_bias):
    rows = []
    for d,p,r in zip(verdicts,ledger,reports):
        require(d['original_trial']==p['trial_id']==r['trial'], 'unmatched original trial')
        report,status,label = r['report'],p['delivery_status'],p['intent_label']
        outcome = 'unassessable'
        if report is not None and status=='delivered':
            outcome = 'correct' if label==report else 'wrong'
        rows.append(dict(**d, report=report, original_status=status, original_label=label, delivery=outcome,
                         channel=channel_outcome(original_bias,d['classification'])))
    return rows


def paired_comparison(a, b):
    cells = {name:[] for name in ('a_correct_b_wrong','a_wrong_b_correct','both_correct','both_wrong','unassessable')}
    require(len(a)==len(b)==12,'incomplete paired comparison')
    for x,y in zip(a,b):
        require((x['number'],x['original_trial'],x['report'],x['probes'],x['classification'])==
                (y['number'],y['original_trial'],y['report'],y['probes'],y['classification']), 'pair mismatch')
        u,v=x['delivery'],y['delivery']
        if 'unassessable' in (u,v):
            cell='unassessable'
        elif u==v:
            cell='both_'+u
        else:
            cell=f'a_{u}_b_{v}'
        cells[cell].append(x['number'])
    return cells


def score(base, pins):
    require(set(pins)=={'original','paired'}, 'need two independently recorded receipt hashes')
    for phase,expected in pins.items():
        path=Path(phase)/'seal.json'
        require(digest(base/path)==expected==digest(PUBLIC/path), f'{phase} receipt SHA-256 mismatch')
    inputs=verified(base,'original')
    verified(base,'paired')
    decisions=probe_verdicts(base,TIMING)
    require(decisions==load(base/'paired/verdict.json') and
            check_equal(base,inputs,decisions)==load(base/'paired/equality.json'), 'blind comparison changed')
    ids=[r['original_trial'] for r in decisions['normal']]
    key,study,reports=confirmed_reports(base,ids,PLAN,len(PHASES))
    arms={}
    for arm,(orig,probe,_) in TIMING.items():
        rows=opened_rows(decisions[arm], packets(base,arm,'original'), reports, orig)
        counts={}
        for c in ('hit','miss','false_alarm','quiet','indeterminate'):
            counts[c]=dict(Counter(r['delivery'] for r in rows if r['channel']==c))
        arms[arm]=dict(original_bias=orig, probe_bias=probe, counts=counts, trials=rows)
    pairs=[dict(a=a,b=b, cells=paired_comparison(arms[a]['trials'],arms[b]['trials'])) for a,b in PROBE_PAIRS]
    save(base/'score.json',dict(origin='synthetic', study_id=study['study_id'],session=key['session'],
                                receipts=pins, trajectories=arms, identical_probe_pairs=pairs))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage', choices=('original','paired','score'))
    p.add_argument('base',type=Path)
    args=p.parse_args()
    base=args.base.resolve()
    require(ROOT/'build' in base.parents, 'use a dedicated directory in build')
    if args.stage=='score':
        score(base,load(PUBLIC/'opening-pins.json'))
    else:
        (original if args.stage=='original' else paired)(base)
