"""Compare a running dictionary with a sequential restore into a separate SQLite process."""
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import random
import sqlite3
from time import monotonic_ns

from tools.continuity_fork import (
    SEED, blind_choice, exact, histories, new_pairs, save, shuffled_keys, start_reader,
)


def database_reader(channel, snapshot, writable):
    if not writable:
        raise ValueError('The destination must accept new input')
    with channel, closing(sqlite3.connect(':memory:')) as db:
        db.execute('CREATE TABLE history (cue TEXT PRIMARY KEY, value TEXT NOT NULL)')

        def store(values):
            with db:
                db.executemany('INSERT OR REPLACE INTO history VALUES (?,?)',
                               [(k, json.dumps(v)) for k, v in values.items()])

        store(json.loads(snapshot))
        while True:
            action, value = channel.recv()
            if action == 'stop':
                return
            if action == 'write':
                store(value)
                result = None
            elif action == 'read':
                result = []
                for cue in value:
                    row = db.execute('SELECT value FROM history WHERE cue=?', (cue,)).fetchone()
                    result.append(None if row is None else json.loads(row[0]))
            else:
                raise ValueError('Unknown destination operation')
            channel.send(result)


def session(person, history, reference, audit_dir):
    rng = random.Random(hashlib.sha256(b'serial/'+bytes.fromhex(SEED)+person.encode()).digest())
    before, after = new_pairs(rng, 16), new_pairs(rng, 16)
    if set(before) & set(after):
        raise ValueError('Challenge keys must be distinct')
    pre_truth = dict(reference, **before)
    pre_keys = shuffled_keys(rng, pre_truth)
    expected_pre = [pre_truth[k] for k in pre_keys]
    post_truth = dict(pre_truth, **after)
    post_keys = shuffled_keys(rng, post_truth)
    expected_post = [post_truth[k] for k in post_keys]
    events = []

    with start_reader('{}') as (control, control_pid):
        with start_reader('{}') as (source, source_pid):
            for read in (control, source):
                read('write', history)
                read('write', before)
            pre_control, pre_source = [reader('read', pre_keys) for reader in (control, source)]
            snapshot = source('snapshot')
            events.append(['source_snapshot', monotonic_ns(), source_pid])
        # Exiting start_reader joins the child and requires a zero exit status.
        events.append(['source_joined_exit_zero', monotonic_ns(), source_pid])
        with start_reader(snapshot, target=database_reader) as (destination, destination_pid):
            events.append(['destination_started', monotonic_ns(), destination_pid])
            if len({control_pid, source_pid, destination_pid}) != 3:
                raise ValueError('Distinct process identifiers required in this session')
            for read in (control, destination):
                if read('read', list(after)) != [None]*len(after):
                    raise ValueError('Post-handoff challenge already known')
                read('write', after)
            post_control, post_destination = [read('read', post_keys) for read in (control, destination)]
            events.append(['reference_and_destination_answered', monotonic_ns(), control_pid])

    complete = [pre_control+post_control, pre_source+post_destination]
    expected = expected_pre+expected_post
    left = rng.randrange(2)
    orders = [(left, 1-left), (1-left, left)]
    views = [[complete[j] for j in order] for order in orders]
    origin_truth = [order.index(0) for order in orders]
    correct = exact([blind_choice(pair, expected) for pair in views], origin_truth)
    post_answers = dict(zip(post_keys, post_destination))
    log_ok = (events[0][2]==events[1][2] and events[1][1] <= events[2][1] <= events[3][1]
              and events[2][2]!=events[1][2] and events[3][2]==control_pid)
    if audit_dir:
        save(audit_dir/person/'blind.json', dict(expected=expected, origin=views))
        save(audit_dir/person/'key.json', dict(events=events, reference_pid=control_pid,
             # A handoff changes PID between the first and the second phase.
             paths=[[[control_pid,control_pid] if j==0 else [source_pid,destination_pid]
                     for j in order] for order in orders]))
    return dict(history=len(history), pre_labels=len(before), new_labels=len(after),
                destination_history_correct=sum(post_answers[k]==v for k,v in reference.items()),
                carried_labels_correct=sum(post_answers[k]==v for k,v in before.items()),
                destination_new_correct=sum(post_answers[k]==v for k,v in after.items()),
                observations_per_path=len(expected), reference_exact=exact(complete[0], expected),
                handoff_exact=exact(complete[1], expected), paths_identical=complete[0]==complete[1],
                blind_correct=correct, views=len(views), log_verified=log_ok)


def run(banks, cache, output, audit_dir=None):
    rows, totals = {}, Counter()
    for person, history, reference in histories(banks, cache):
        row = session(person, history, reference, audit_dir)
        rows[person] = row
        totals.update({k:int(v) for k,v in row.items()})
    save(output, dict(sessions=len(rows), totals=dict(totals), by_session=rows))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('banks','cache','output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--audit-dir', type=Path)
    args = parser.parse_args()
    run(args.banks, args.cache, args.output, args.audit_dir)
