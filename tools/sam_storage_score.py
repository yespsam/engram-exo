"""Verify a sealed sam ledger independently of the writer, including actual cut bytes."""
import argparse
import gzip
import json
from pathlib import Path

from engram.cartridge import CAPACITY, PAGE
from tools.simulated_nor_bench import ERASED, OFF_NS, digest, require, save

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT/'docs/sam-storage'


def score(ledger):
    cases = ROOT/'site/robot/cases'
    old, full = [(ROOT/'docs'/f'robot-{name}'/'replay.json').read_bytes() for name in ('days','banks')]
    pins = json.loads((cases/'banks/seal.json').read_bytes())['pins']
    target = gzip.decompress((cases/'banks/archive.bin').read_bytes())
    require(digest(target)==pins[1] and len(target)==CAPACITY, 'unexpected target')
    require(json.loads(full)['days'][:3] == json.loads(old)['days'], 'history differs')
    pages = [a for a in range(PAGE,CAPACITY,PAGE) if target[a:a+PAGE]!=ERASED]
    selected = sorted((a for a in pages if a!=318720),
                      key=lambda a:digest(('sam-20261212-v1:'+str(a)).encode()))[:100]
    rows = [json.loads(line) for line in ledger.splitlines()]
    order = [f'random-{i:03d}' for i in range(1,101)] + [
        'commit-start','commit-half','before-publish','complete',
        'unplug-1','flip-1','unplug-2','flip-2','bad-backup','bad-manifest','stale-manifest']
    require([r['case'] for r in rows]==order, 'missing, duplicate or displaced observation')
    checks = {}
    times = []
    def check(name, ok):
        checks[name] = checks.get(name, True) and bool(ok)
    def rejected(result, reason):
        return result == dict(exit=1,error=reason,stdout_bytes=0,replay=None)
    def replay(result, expected):
        return result == dict(exit=0,error='',stdout_bytes=len(expected),replay=digest(expected))

    for n,row in enumerate(rows):
        name = row['case']
        if n < 108:
            first,second = row['power']
            times.append(second['off_ns'])
            check('outage',first['off_ns'] >= second['off_ns'] >= OFF_NS and all(
                p['off_transfer_refused'] is True and p['power_on_status']==0 and
                p['power_on_jedec']=='EF 40 15' for p in (first,second)))
            check('old_bank',row['cold'][0]==pins[0] and row['cmp'][0]==0)
        if n < 104:
            check('generation',row['version']==(1 if n < 103 else 2))
            if n < 102:
                addr = selected[n] if n<100 else 0
                polled = name!='commit-start'
                check('injection',row['address']==addr and row['order_ok'] is True and
                      row['verified']==(pages.index(addr) if addr else len(pages)) and
                      row['status']==(3 if polled else None) and row['when']==('busy' if polled else 'before_poll'))
                check('interrupted_writer',row['writer_exit']==2 and not row['writer_stdout'] and
                      row['writer_error']=='spi: sam simulated interruption')
                if addr:
                    expected = (ERASED + target[PAGE:addr+128]).ljust(CAPACITY,b'\xff')
                else:
                    expected = (target[:128]+ERASED[:128] if polled else ERASED)+target[PAGE:]
                check('cut_bytes',row['cold'][1]==digest(expected) and row['erased']==(expected[:PAGE]==ERASED)
                      and row['cmp']==[0,int(expected!=target)])
            else:
                check('complete_writer',row['writer_exit']==0 and not row['writer_error'] and
                      row['when']==('written' if n==102 else 'publish') and row['cmp']==[0,0] and row['cold']==pins)
        if n < 103:
            check('old_only',replay(row['robot'],old))
        elif n < 108:
            check('four_days',replay(row['robot'],full))
        if 104 <= n < 108:
            check('restore',row['replaced']==int(name[-1]) and row['cmp']==[0,0] and row['cold']==pins)
            check('damaged',rejected(row['rejected'],'missing' if 'unplug' in name else 'integrity'))
        if name=='bad-backup':
            check('bad_backup',rejected(row['rejected'],'missing') and row['reason']=='backup unavailable'
                  and row['wrote'] is False)
        if name in ('bad-manifest','stale-manifest'):
            check('manifest',rejected(row['rejected'],'checkpoint'))

    # Count lost records conservatively if the exact trace is unavailable.
    lost = premature = bad = 0
    for i,r in enumerate(rows[:108]):
        ref = old if i<103 else full
        if not replay(r['robot'],ref):
            lost += 36 if i<103 else 48
            if i<103 and r['robot']['stdout_bytes']:
                premature += 1
    for r in rows[104:]:
        bad += int(bool(r['rejected']['stdout_bytes']))
    return dict(robot='sam',source='synthetic',ledger_sha256=digest(ledger),
                random_distinct=len({r['address'] for r in rows[:100]}),
                random_exact=sum(replay(r['robot'],old) for r in rows[:100]),
                consecutive=[dict(case=r['case'],cmp=r['cmp'],version=r['version'],
                                  replay_sha256=r['robot']['replay']) for r in rows[100:104]],
                recoveries=sum(replay(r['robot'],full) for r in rows[104:108]),
                refused=sum(r['rejected']['exit']!=0 and not r['rejected']['stdout_bytes'] for r in rows[104:]),
                outages=len(times),minimum_common_ns=min(times),maximum_common_ns=max(times),
                committed_records_unverified=lost,unexpected_pending_outputs=premature,
                damaged_outputs=bad,checks=checks,passed=all(checks.values()) and not (lost or premature or bad))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('log',type=Path)
    parser.add_argument('--sha256',required=True)
    parser.add_argument('--out',type=Path,default=ROOT/'build/sam-storage/score.json')
    args = parser.parse_args()
    data = args.log.read_bytes()
    require(digest(data)==args.sha256, 'ledger digest mismatch')
    result = score(data)
    save(args.out,result)
    print(json.dumps(result,indent=2))
    require(result['passed'],'registered software checks failed')
