"""Post-opening sensitivity analysis of the two Study P keyboard addresses."""
import argparse
from collections import Counter
import json
from pathlib import Path

from tools.bigp3_backspace import FIELDS, GOAL, common, receipt, replay, tally


def audit(directory, output):
    raw = (directory / 'runs.jsonl').read_bytes()
    if receipt(raw) != json.loads((directory / 'receipt.json').read_bytes()):
        raise ValueError('Sealed inputs or method differ')
    runs = [json.loads(line) for line in raw.splitlines()]
    addresses = {}
    for field in FIELDS:
        rows = []
        for r in runs:
            events = r['events']
            row = replay(events, field)
            # Test the exact same reference text before the final event. Never
            # replace an absent last address with the expected termination key.
            prefix = replay(events[:-1], field)
            text_then_missing = (prefix['stop'] == 'end_of_file' and prefix['final_text'] == GOAL
                                 and events[-1][field] is None and not events[-1]['override'])
            rows.append(dict(participant=r['participant'], text_then_missing=text_then_missing, **row))
        matched = [r for r in rows if r['text_then_missing']]
        addresses[field] = dict(whole_text_then_missing_last=[r['participant'] for r in matched],
                                matched_subset=tally(matched), all_traceable_prefixes=tally(rows),
                                stop_reasons=dict(Counter(r['stop'] for r in rows)), runs=rows)
    last = Counter(r['events'][-1]['id'] or 'unavailable' for r in runs)
    common.write_json(output, dict(post_open=True, last_selection_ids=dict(last), addresses=addresses))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sealed', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    audit(args.sealed, args.output)
