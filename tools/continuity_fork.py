"""A fork control for identifying process provenance from observable answers."""
import argparse
import csv
import hashlib
import io
import json
import multiprocessing
import random
from collections import Counter
from contextlib import ExitStack, contextmanager
from pathlib import Path

from engram.affect import replay
from engram.cartridge import atomic_write

SEED = '793a4623e7b60f074d5b6f0b83ce2ff9f9797d74b0ed27328931f36401e1e556'
COMMITMENT = '8a441accfccd1adf845b03cc99f35b5f68f3ccd0764c378b17082cf1a336328c'
SOURCES = Path(__file__).parent/'affect'/'sources.json'
COUNT = 32


def save(path, obj):
    atomic_write(path, (json.dumps(obj, indent=2, allow_nan=False)+'\n').encode())


def verified_table(cache, spec):
    data = (cache/Path(spec['path']).name).read_bytes()
    if hashlib.sha256(data).hexdigest() != spec['sha256']:
        raise ValueError('Original table fingerprint changed')
    return list(csv.DictReader(io.StringIO(data.decode()), delimiter='\t'))


def histories(banks, cache):
    for person, spec in json.loads(SOURCES.read_text()).items():
        session = replay((banks/(person+'.nor')).read_bytes())
        if session['person'] != person or session['dataset'] != 'OpenNeuro ds003751':
            raise ValueError('Wrong person or dataset in bank')
        table = verified_table(cache/person, spec['tsv_beh'])
        ratings = {Path(r['stimuliName']).stem: [float(r[k]) for k in ('valence','arousal')] for r in table}
        if len(ratings) != len(table):
            raise ValueError('Repeated film in rating table')
        marks = [r for r in verified_table(cache/person, spec['tsv']) if r['trial_type']=='stm']
        reference = {}
        for idx, r in enumerate(marks):
            film, seq = r['label'].rsplit('_', 1)
            if int(seq) != idx+1:
                raise ValueError('Unverified event sequence')
            reference[f'old/{idx}'] = [film, round(float(r['onset']))-1, ratings[film]]
        bank = {f"old/{e['index']}": [e['film'], e['onset_sample'], e['self_report']] for e in session['events']}
        if bank != reference:
            raise ValueError('Historical record disagrees with external source')
        yield person, bank, reference


def worker(channel, snapshot, writable):
    records = json.loads(snapshot)
    with channel:
        while True:
            action, value = channel.recv()
            if action == 'stop':
                return
            if action == 'write':
                if writable:
                    records.update(value)
                result = None
            elif action == 'read':
                result = [records.get(k) for k in value]
            elif action == 'snapshot':
                result = json.dumps(records, sort_keys=True, separators=(',', ':'))
            else:
                raise ValueError('Unknown worker operation')
            channel.send(result)


@contextmanager
def start_reader(snapshot, writable=True, target=worker):
    ctx = multiprocessing.get_context('spawn')
    local, child = ctx.Pipe()
    process = ctx.Process(target=target, args=(child, snapshot, writable))
    process.start()
    child.close()

    def ask(action, payload=None):
        local.send((action, payload))
        if not local.poll(20):
            raise TimeoutError('No answer from the reader')
        return local.recv()

    try:
        yield ask, process.pid
    finally:
        try:
            if process.is_alive():
                local.send(('stop', None))
        finally:
            local.close()
            process.join(5)
            if process.is_alive():
                process.terminate()
                process.join()
            exit_code = process.exitcode
            process.close()
            if exit_code != 0:
                raise RuntimeError(f'Reader exit code {exit_code}')


def exact(answers, expected):
    if len(answers) != len(expected):
        raise ValueError('Incomplete response transcript')
    return sum(a == b for a, b in zip(answers, expected))


def blind_choice(pair, expected):
    scores = [exact(transcript, expected) for transcript in pair]
    return int(scores[1] > scores[0])  # A tie selects the first displayed transcript.


def new_pairs(rng, count):
    cues = [f'new/{rng.getrandbits(128):032x}' for _ in range(count)]
    sides = [0, 1]*(count//2)
    rng.shuffle(sides)
    return dict(zip(cues, sides))


def shuffled_keys(rng, pairs):
    keys = list(pairs)
    rng.shuffle(keys)
    return keys


def session(person, history, reference, seed, audit_dir=None):
    rng = random.Random(hashlib.sha256(seed+person.encode()).digest())
    with ExitStack() as stack:
        def start(data, writable=True):
            return stack.enter_context(start_reader(data, writable))
        original, first_pid = start('{}')
        original('write', history)
        snapshot = original('snapshot')
        replica, second_pid = start(snapshot)
        tape, tape_pid = start(snapshot, False)
        pids = [first_pid, second_pid, tape_pid]
        if len(set(pids)) != 3:
            raise ValueError('Distinct running processes required')
        readers = (original, replica, tape)
        old_keys = shuffled_keys(rng, reference)
        old_expected = [reference[k] for k in old_keys]
        old = [read('read', old_keys) for read in readers]

        shared, private = new_pairs(rng, COUNT), new_pairs(rng, COUNT)
        all_cues = list(shared)+list(private)
        if len(set(all_cues)) != 2*COUNT:
            raise ValueError('Challenge keys must be distinct')
        if any(read('read', all_cues) != [None]*len(all_cues) for read in readers):
            raise ValueError('Challenge existed before delivery')
        for read in readers:
            read('write', shared)
        keys = shuffled_keys(rng, shared)
        expected = [shared[k] for k in keys]
        replies = [read('read', keys) for read in readers]
        transcripts = [old[i]+replies[i] for i in (0, 1)]
        common_ground = old_expected+expected
        first = rng.randrange(2)
        orders = [(first, 1-first), (1-first, first)]
        displayed = [[transcripts[j] for j in order] for order in orders]
        origin_calls = [blind_choice(pair, common_ground) for pair in displayed]
        origin_truth = [order.index(0) for order in orders]

        recipients = [0, 1]*(COUNT//2)
        rng.shuffle(recipients)
        delivery = dict(zip(private, recipients))
        for i, read in enumerate(readers[:2]):
            read('write', {k: side if delivery[k]==i else 1-side for k, side in private.items()})
        tape('write', private)
        private_keys = shuffled_keys(rng, private)
        branch = [read('read', private_keys) for read in readers]
        interventions, destinations, right = [], [], 0
        for i, k in enumerate(private_keys):
            flip = rng.randrange(2)
            pair = [[branch[flip][i]], [branch[1-flip][i]]]
            intended = [private[k]]
            interventions.append(dict(pair=pair, wanted=intended))
            dest = delivery[k]^flip
            destinations.append(dest)
            right += int(blind_choice(pair, intended)==dest)
        after = [read('read', old_keys+keys) for read in readers]
        stats = dict(history=len(reference), challenges=COUNT, all_new_queries_unknown=True,
                     original_history=exact(old[0], old_expected), restored_history=exact(old[1], old_expected),
                     tape_history=exact(old[2], old_expected), original_new=exact(replies[0], expected),
                     restored_new=exact(replies[1], expected), tape_new=exact(replies[2], expected),
                     tape_new_answered=sum(v is not None for v in replies[2]),
                     common_identical=transcripts[0]==transcripts[1],
                     indistinguishable_views=displayed[0]==displayed[1],
                     origin_correct=exact(origin_calls, origin_truth), origin_views=len(orders),
                     private_recipient_correct=right,
                     private_different=sum(a!=b for a,b in zip(branch[0],branch[1])),
                     tape_private_unknown=all(v is None for v in branch[2]),
                     old_and_shared_retained=after[0]==after[1]==common_ground,
                     tape_retained=after[2]==old_expected+[None]*COUNT)
        if audit_dir:
            save(audit_dir/person/'blind.json', dict(expected=common_ground, origin=displayed,
                                                     private=interventions))
            save(audit_dir/person/'key.json', dict(before_snapshot_pid=first_pid,
                 new_restored_pid=second_pid, read_only_pid=tape_pid, displayed_pids=[
                     [pids[j] for j in order] for order in orders], private_recipients=destinations))
        return stats


def run(banks, cache, output, audit_dir=None, seed=bytes.fromhex(SEED)):
    totals, sessions = Counter(), {}
    for person, data, ref in histories(banks, cache):
        row = session(person, data, ref, seed, audit_dir)
        sessions[person] = row
        totals.update({k: int(v) for k,v in row.items()})
    digest = hashlib.sha256(seed).hexdigest()
    save(output, dict(seed=seed.hex(), seed_sha256=digest, registered_draw=digest==COMMITMENT,
                      sessions=len(sessions), totals=dict(totals), by_session=sessions))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('banks','cache','output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--audit-dir', type=Path, help='local blinded answers and process provenance keys')
    parser.add_argument('--seed', default=SEED, help='hexadecimal draw, defaults to the registered one')
    args = parser.parse_args()
    run(args.banks, args.cache, args.output, args.audit_dir, bytes.fromhex(args.seed))
