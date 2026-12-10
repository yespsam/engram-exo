"""Post-opening Study P comparison with the published NS timing and accuracy tables."""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
from html.parser import HTMLParser
import json
from math import ceil, floor
from pathlib import Path

from tools.bigp3_backspace import GOAL, character, common

ROOT = common.DOC / 'bigp3-backspace'
BAND = Decimal('0.005')
PINS = {
    'runs.jsonl': 'eeda4509339110a6dab854c3188260e505105f76755a042c87f973e06566a116',
    'post-open.json': '892a634379624325ce228c2d71e13fb67b2064c9ac9304d4f2671ca68ffc38bf',
}
TABLE_SHA = '7325d280353b851724e697d98407a168462b673c69b41c3f93eacc872208f196'


class Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables = []
        self.table = self.row = self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == 'table':
            self.table = []
        elif tag == 'tr' and self.table is not None:
            self.row = []
        elif tag in ('td', 'th') and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.cell is not None:
            self.row.append(' '.join(''.join(self.cell).split()))
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            self.table.append(self.row)
            self.row = None
        elif tag == 'table' and self.table is not None:
            self.tables.append(self.table)
            self.table = None


def paper_rows(html):
    parser = Tables()
    parser.feed(html)
    parser.close()
    data = {}
    for column in ('NS Acc', 'NS Comp(min)', 'NS Sel/min'):
        table, = [t for t in parser.tables if t and t[0][0] == 'Subject' and column in t[0]]
        idx = table[0].index(column)
        rows = [(int(r[0]), r[idx]) for r in table[1:] if r and r[0].isdigit()]
        if [n for n,_ in rows] != list(range(1, 25)):
            raise ValueError('Published table roster changed')
        data[column] = [x for _,x in rows]
    return list(zip(data['NS Acc'], data['NS Comp(min)'], data['NS Sel/min']))


def candidates(rows):
    # Include the endpoints conservatively; values are printed to two decimals.
    by_length = defaultdict(list)
    for index, (acc, minutes, rate) in enumerate(rows, 1):
        a, t, r = map(Decimal, (acc, minutes, rate))
        lengths = range(max(1, ceil((t-BAND)*(r-BAND))), floor((t+BAND)*(r+BAND))+1)
        for n in lengths:
            errors = [k for k in range(n+1) if abs(100*Decimal(n-k)/n - a) <= BAND]
            by_length[n].append((index, errors))
    return by_length


def address_counts(runs):
    counts = Counter()
    for run in runs:
        w = run['width']
        for e in run['events']:
            if not all(len(e[k]) == 1 for k in ('ids','rows','cols')):
                counts['missing_or_nonunique'] += 1
                continue
            t, = e['ids']
            row, = e['rows']
            col, = e['cols']
            counts['comparable'] += 1
            for shift, key in [(-1, 'one_based_match'), (0, 'shifted_match')]:
                counts[key] += divmod(t+shift,w) == (row-1,col-1)
            counts['row_end_ids'] += t % w == 0
            counts['out_of_grid'] += row > len(run['grid'])//w or col > w
    return dict(counts)


def compare_text(events, field):
    counts = Counter(dict(match=0, different=0, missing=0))
    for letter, e in zip(GOAL, events[:-1]):
        key = e[field]
        outcome = 'missing' if key is None else 'match' if character(key) == letter else 'different'
        counts[outcome] += 1
    return dict(counts, terminal=events[-1][field])


def model_interval(events):
    buf = ''
    errors = 0
    for e in events[:-1]:
        key = e['id']
        if e['override'] or key is None:
            return None
        char = character(key)
        if key != 'Bs' and char is None:
            return None
        if GOAL.startswith(buf):
            errors += len(buf) == len(GOAL) or char != GOAL[len(buf)]
        else:
            errors += key != 'Bs'
        buf = buf[:-1] if key == 'Bs' else buf+char
    if buf != GOAL or events[-1]['id'] is not None or events[-1]['override']:
        return None
    return [errors, errors+1]


def audit(html, out):
    rows = paper_rows(html)
    table_hash = common.digest(json.dumps(rows, separators=(',', ':')).encode())
    if table_hash != TABLE_SHA:
        raise ValueError('Published NS table values differ')
    for name, checksum in PINS.items():
        if common.digest((ROOT/name).read_bytes()) != checksum:
            raise ValueError('Prior sealed input changed: '+name)
    runs = [json.loads(l) for l in (ROOT/'runs.jsonl').read_text().splitlines()]
    full = json.loads((ROOT/'post-open.json').read_bytes())['addresses']['id']['whole_text_then_missing_last']
    paper = candidates(rows)
    lengths = Counter(len(r['events']) for r in runs)
    comparison = []
    shortest = []
    complete = []
    for n, files in sorted(lengths.items()):
        possibilities = paper.get(n, [])
        errors = sorted({e for _,options in possibilities for e in options})
        comparable = bool(possibilities) and all(opts for _,opts in possibilities)
        comparison.append(dict(selections=n, edf_files=files, paper_rows=len(possibilities),
                               possible_errors=errors, all_rows_interpretable=comparable))
        for r in (r for r in runs if len(r['events']) == n):
            if n == len(GOAL)+1 and comparable and errors == [0]:
                shortest.append(dict(participant=r['participant'], **{
                    f: compare_text(r['events'], f) for f in ('id','coordinates')}))
            if r['participant'] in full:
                interval = model_interval(r['events'])
                overlaps = (any(interval[0] <= e <= interval[1] for e in errors)
                            if comparable and interval is not None else None)
                complete.append(dict(participant=r['participant'], selections=n,
                                     model_error_range=interval, paper_errors=errors, overlaps=overlaps))
    common.write_json(out, dict(post_open=True, canonical_paper_columns_sha256=table_hash,
                                prior_input_sha256=PINS, numeric_addresses=address_counts(runs),
                                by_selection_count=comparison, minimum_length=shortest,
                                previous_full_text_files=complete))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('article_html', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    audit(args.article_html.read_text(), args.output)
