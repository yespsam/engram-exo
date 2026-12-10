"""Compare one known direction with two opposite physical probes in one synthetic session."""
import argparse
from collections import Counter
from datetime import date
from pathlib import Path

from tools.active_send import save
from tools.item_probe_capture import (ARMS, CAL, CUES, KEY, ROOT, SIDES, STUDY, AuditSchedule,
                                      captures, collect, verify_interference)
from tools.paired_item_probe import PACK, PRED, confirmed_reports, decode, packets
from tools.paired_packet_demo import digest
from tools.paired_recall_inputs import capture_digests, load
from tools.simulated_nor_bench import require

PUBLIC = ROOT/'docs/paired-two-probes'
PLAN = AuditSchedule(date(2000, 1, 22), 83101, 83201, 83301, 83401, PUBLIC)
CUE_STREAMS = {'probe': CUES, 'second': tuple('right' if d=='left' else 'left' for d in CUES)}
PHASES = ('original', *CUE_STREAMS)


def receipt(base, stage, arms=ARMS):
    if stage=='original':
        paths = [KEY, STUDY, 'page/timeline.json', 'page/links.json', 'page/second-links.json']
        paths.extend(f'{phase}/manifest.json' for phase in PHASES)
        streams = ('original',)
    else:
        paths = ['original/seal.json', 'paired/verdict.json']
        streams = CUE_STREAMS
    paths.extend(f'{arm}/{phase}/{name}' for arm in arms for phase in streams for name in (PRED, PACK))
    seal = dict(origin='synthetic', files={path:digest(base/path) for path in paths})
    if stage=='original':
        seal['arrays'] = {f'{arm}/{phase}':capture_digests(base/arm/phase/'capture.npz')
                          for arm in arms for phase in ('continuous', *PHASES)}
    return seal


def verify(base, stage):
    ref = PUBLIC/stage/'seal.json'
    require(ref.read_bytes()==(base/stage/'seal.json').read_bytes() and load(ref)==receipt(base,stage),
            f'{stage} inputs differ from the independent seal')


def classify(cues, labels):
    require(set(cues)==set(SIDES) and len(cues)==len(labels)==2, 'expected opposite physical cues')
    if None in labels:
        return 'indeterminate'
    require(set(labels)<=set(SIDES), 'unexpected physical label')
    if labels[0]==labels[1]:
        return 'unilateral_'+labels[0]
    return 'correct' if labels==cues else 'swapped'


def probe_verdicts(base, trajectories=ARMS):
    originals = [r['trial'] for r in load(base/'original/manifest.json')['trials']]
    seen = set(originals)
    require(len(seen)==len(originals)==CAL+12, 'invalid recall roster')
    instructions = []
    for phase,path in [('probe','links.json'),('second','second-links.json')]:
        links = load(base/'page'/path)
        manifest = load(base/phase/'manifest.json')
        probe_ids = [r['probe_trial'] for r in links]
        require([r['number'] for r in links]==list(range(1,13)) and
                [r['original_trial'] for r in links]==originals[CAL:] and
                [r['physical'] for r in links]==list(CUE_STREAMS[phase]) and
                [r['trial'] for r in manifest['trials']]==originals[:CAL]+probe_ids and
                len(set(probe_ids))==12 and seen.isdisjoint(probe_ids), 'invalid probe link or cue')
        seen.update(probe_ids)
        instructions.append(links)
    arms = {}
    for arm in trajectories:
        first, second = (packets(base,arm,phase) for phase in CUE_STREAMS)
        rows = []
        for i,(p,q) in enumerate(zip(first,second)):
            probes = [dict(trial=pkt['trial_id'], cue=links[i]['physical'], label=pkt['intent_label'],
                           status=pkt['delivery_status']) for pkt,links in zip((p,q),instructions)]
            cues = [r['cue'] for r in probes]
            labels = [r['label'] if r['status']=='delivered' else None for r in probes]
            rows.append(dict(number=i+1, original_trial=originals[CAL+i], probes=probes,
                             first_reversed=None if labels[0] is None else labels[0]!=cues[0],
                             classification=classify(cues,labels)))
        arms[arm] = rows
    return arms


def comparison_table(rows):
    known = [r for r in rows if r['original_opposite'] is not None and r['classification']!='indeterminate']
    result = dict(channel_matches=sum(r['channel_matches'] for r in rows), channel_total=len(rows),
                  unassessable=[r['number'] for r in rows if r not in known])
    for field in ('first_reversed','unilateral'):
        table = {k:[] for k in ('both','probe_only','original_only','neither')}
        for r in known:
            name = ('neither','original_only','probe_only','both')[2*r[field]+r['original_opposite']]
            table[name].append(r['number'])
        result[field] = table
    for opposite, name in [(True,'added_opposite'),(False,'added_matching')]:
        result[name] = [r['number'] for r in known if r['unilateral'] and not r['first_reversed']
                        and r['original_opposite']==opposite]
    return result


def grade(base):
    verify(base,'original')
    verify(base,'paired')
    verdicts = probe_verdicts(base)
    require(verdicts==load(base/'paired/verdict.json'), 'blind verdicts differ')
    ids = [r['original_trial'] for r in verdicts['neutral']]
    key, study, reports = confirmed_reports(base,ids,PLAN,len(PHASES))
    arms = {}
    for arm,bias in ARMS.items():
        rows = []
        for d,p,ref in zip(verdicts[arm],packets(base,arm,'original'),reports):
            report,status,label = ref['report'],p['delivery_status'],p['intent_label']
            applied = bias if d['number']%2==0 else 0
            expected = {0:'correct',-5:'unilateral_left',5:'unilateral_right'}[applied]
            cls = d['classification']
            rows.append(dict(**d, applied_bias=applied, channel_matches=cls==expected,
                             unilateral=None if cls=='indeterminate' else cls.startswith('unilateral_'),
                             report=report, original_status=status, original_label=label,
                             original_opposite=label!=report if status=='delivered' and report is not None else None))
        arms[arm] = dict(classes=dict(Counter(r['classification'] for r in rows)),
                         odd=comparison_table(rows[::2]), even=comparison_table(rows[1::2]), trials=rows)
    save(base/'score.json',dict(origin='synthetic', study_id=study['study_id'], session=key['session'],
                                studied_at=study['completed_at'], started_at=key['started_at'],
                                seals={s:digest(PUBLIC/s/'seal.json') for s in ('original','paired')}, arms=arms))


def run(stage, base):
    require(ROOT/'build' in base.resolve().parents,'use a dedicated build directory')
    if stage=='original':
        manifest,bits,edges = collect(base, PLAN, CUE_STREAMS)
        pad = captures(base, manifest,bits,edges,PLAN,PHASES)
        verify_interference(base,pad,edges,stride=len(PHASES))
        decode(base,'original',PLAN)
        for arm in ARMS:
            packets(base,arm,'original')
        save(base/'original/seal.json',receipt(base,'original'))
    elif stage=='paired':
        verify(base,'original')
        for phase in CUE_STREAMS:
            decode(base,phase,PLAN)
        save(base/'paired/verdict.json',probe_verdicts(base))
        save(base/'paired/seal.json',receipt(base,'paired'))
    else:
        grade(base)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=('original','paired','score'))
    parser.add_argument('base',type=Path)
    args = parser.parse_args()
    run(args.stage,args.base)
