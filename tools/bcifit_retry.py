"""Audit publicly released CopyPhrase markers without inferring typed characters from flashes."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import string
import subprocess

from engram.cartridge import atomic_write

REV = 'c380fbd437b80306e16f7ce4f7c89818924db152'
ALPHABET = set(string.ascii_uppercase + '_<')
COLUMNS = {'onset', 'duration', 'trial_type', 'sample', 'value'}
PACKAGE = Path(__file__).resolve().parents[1]
DOC = PACKAGE / 'docs/bcifit-retry'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args])


def pinned_header(repo, cache, path):
    url_key = Path(git(repo, 'show', REV + ':' + path).decode()).name
    size_digest = re.fullmatch(r'SHA256E-s(\d+)--([0-9a-f]{64})\.(?:vmrk|vhdr)', url_key)
    if not size_digest:
        raise ValueError(f'Unexpected annex key {url_key}')
    raw = (cache / path).read_bytes()
    if len(raw) != int(size_digest[1]) or sha(raw) != size_digest[2]:
        raise ValueError(f'Annex content mismatch: {path}')
    return raw


def events(raw):
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')), delimiter='\t')
    if set(reader.fieldnames or ()) != COLUMNS:
        raise ValueError(f'Unreviewed event table columns: {reader.fieldnames}')
    by_sample = defaultdict(list)
    codes = Counter()
    for row in reader:
        sample = int(row['sample'])
        by_sample[sample].append(row['trial_type'])
        codes[sample, int(row['value'])] += 1
    return by_sample, codes


def audit_targets(by_sample):
    history = []
    candidates = []
    ambiguous = []
    target_flashes = 0
    other = Counter()
    for sample, labels in sorted(by_sample.items()):
        symbols = [s for s in labels if s in ALPHABET]
        tags = [s for s in labels if s in ('target', 'nontarget')]
        other.update(s for s in labels if s not in ALPHABET and s not in ('target', 'nontarget'))
        if len(tags) != 1 or len(symbols) != 1 or len(labels) != 2:
            ambiguous.append(sample)
            history.clear()
            continue
        if tags[0] == 'nontarget':
            continue
        target_flashes += 1
        sym = symbols[0]
        if history and sym == history[-1][0]:
            continue
        history.append((sym, sample))
        history = history[-3:]
        if (len(history) == 3 and sym in string.ascii_uppercase
                and history[0][0] == sym and history[1][0] == '<'):
            candidates.append([sym, *(t for _, t in history)])
    return dict(target_flashes=target_flashes, ambiguous_samples=ambiguous,
                unreviewed_labels=dict(other), candidates=candidates)


def compare_markers(raw, codes):
    markers = Counter()
    other = Counter()
    for line in raw.decode('utf-8-sig').splitlines():
        if not re.match(r'^Mk\d+=', line):
            continue
        marker_type, desc, pos, *_ = line.split('=', 1)[1].split(',')
        stimulus = re.fullmatch(r'S\s*(\d+)', desc)
        if marker_type == 'Stimulus' and stimulus:
            markers[int(pos)-1, int(stimulus[1])] += 1  # BrainVision positions are 1-based.
        else:
            other[marker_type + '/' + desc] += 1
    return dict(table_only=sum((codes - markers).values()), marker_only=sum((markers - codes).values()),
                other_markers=dict(other))


def load_run(repo, cache, tsv_path):
    base = tsv_path.removesuffix('_events.tsv')
    def source(ext):
        return git(repo, 'show', REV + ':' + base + ext)
    raw = source('_events.tsv')
    dictionary = source('_events.json')
    eeg_meta = json.loads(source('_eeg.json'))
    marker = pinned_header(repo, cache, base + '_eeg.vmrk')
    header = pinned_header(repo, cache, base + '_eeg.vhdr')
    common = dict(line.split('=', 1) for line in header.decode('utf-8-sig').splitlines()
                  if line.startswith(('DataFile=', 'MarkerFile=')))
    expected = Path(base).name + '_eeg'
    if common != {'DataFile': expected + '.eeg', 'MarkerFile': expected + '.vmrk'}:
        raise ValueError(f'Header refers to a different file: {base}')
    by_sample, codes = events(raw)
    return dict(run=base, layout=eeg_meta['TaskName'], participant=base.split('/')[0],
                events_sha256=sha(raw), dictionary_sha256=sha(dictionary),
                header_sha256=sha(header), marker_sha256=sha(marker),
                dictionary_keys=sorted(json.loads(dictionary)), samples=len(by_sample),
                rows=sum(codes.values()), **audit_targets(by_sample), **compare_markers(marker, codes))


def extract(repo, cache, out):
    paths = git(repo, 'ls-tree', '-r', '--name-only', REV).decode().splitlines()
    pattern = re.compile(r'_task-(Matrix|RSVP)CopyPhrase_run-\d+_events\.tsv$')
    tests = [p for p in paths if pattern.search(p)]
    if not tests:
        raise ValueError('No copy-phrase runs in snapshot')
    # Keep a complete roster of paths outside the standard recording files for review.
    suffix = re.compile(r'_(eeg|events|channels|coordsystem|electrodes|scans)\.(json|tsv|eeg|vhdr|vmrk)$')
    extra = [p for p in paths if not suffix.search(p)]
    rows = [load_run(repo, cache, p) for p in tests]
    payload = b''.join((json.dumps(r, separators=(',', ':')) + '\n').encode() for r in rows)
    atomic_write(out / 'runs.jsonl', payload)
    manifest = dict(source_commit=REV, ledger_sha256=sha(payload), runs=len(rows),
                    other_paths=extra, code_sha256=sha(Path(__file__).read_bytes()),
                    protocol_sha256=sha((PACKAGE / 'docs/BCIFIT_RETRY_PROTOCOL.md').read_bytes()))
    atomic_write(out / 'receipt.json', (json.dumps(manifest, indent=2) + '\n').encode())


def summarize(out, result):
    seal = json.loads((out / 'receipt.json').read_bytes())
    raw = (out / 'runs.jsonl').read_bytes()
    if (sha(raw) != seal['ledger_sha256'] or seal['source_commit'] != REV
            or sha(Path(__file__).read_bytes()) != seal['code_sha256']
            or sha((PACKAGE / 'docs/BCIFIT_RETRY_PROTOCOL.md').read_bytes()) != seal['protocol_sha256']):
        raise ValueError('Seal mismatch')
    rows = [json.loads(line) for line in raw.splitlines()]
    if len(rows) != seal['runs'] or len({r['run'] for r in rows}) != len(rows):
        raise ValueError('Incomplete or duplicate run roster')
    layouts = {}
    for name in sorted({r['layout'] for r in rows}):
        group = [r for r in rows if r['layout'] == name]
        layouts[name] = dict(runs=len(group), participants=len({r['participant'] for r in group}),
                             candidates=sum(len(r['candidates']) for r in group),
                             runs_with_candidates=sum(bool(r['candidates']) for r in group))
    unreviewed = sorted({label for r in rows for label in r['unreviewed_labels']})
    other_markers = sorted({label for r in rows for label in r['other_markers']})
    totals = dict(source_commit=REV, runs=len(rows), participants=len({r['participant'] for r in rows}),
                  rows=sum(r['rows'] for r in rows), target_flashes=sum(r['target_flashes'] for r in rows),
                  layouts=layouts, ambiguous_samples=sum(len(r['ambiguous_samples']) for r in rows),
                  unmatched_table_rows=sum(r['table_only'] for r in rows),
                  unmatched_stimulus_markers=sum(r['marker_only'] for r in rows),
                  unreviewed_event_labels=unreviewed, other_marker_types=other_markers,
                  event_dictionary_key_sets=sorted({tuple(r['dictionary_keys']) for r in rows}))
    # This extractor counts target-flash patterns only. Any additional decision evidence
    # must be reconciled against same-position targets before a success rate can be scored.
    atomic_write(result, (json.dumps(totals, indent=2) + '\n').encode())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    stages = parser.add_subparsers(dest='stage', required=True)
    audit = stages.add_parser('extract')
    for key in ['repo', 'cache', 'out']:
        audit.add_argument(key, type=Path)
    result = stages.add_parser('summarize')
    result.add_argument('out', type=Path)
    result.add_argument('result', type=Path)
    args = parser.parse_args()
    if args.stage == 'extract':
        extract(args.repo, args.cache, args.out)
    else:
        summarize(args.out, args.result)
