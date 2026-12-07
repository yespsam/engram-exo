"""Read shuffled word-pair memories before the first annotated vocal response."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path

import numpy as np

from engram.cartridge import atomic_write
from tools import film_recall as common
from tools.film_opposite import credits
from tools.wave_archive import program_nor, read_nor

SOURCES = Path(__file__).with_name("pal-report-sources.json")
DOCS = SOURCES.parents[1] / "docs"
SUPPORT = DOCS / "pal-report-support.json"
LEDGER = DOCS / "pal-report-banks.json"
PEOPLE = ("R1001P", "R1002P", "R1003P", "R1016M", "R1018P", "R1023J", "R1028M",
          "R1031M", "R1035M", "R1036M", "R1042M", "R1050M")
BANDS = ((4, 8), (8, 14), (14, 30), (30, 50), (70, 100))


def source(cache, p, suffix):
    return common.source(cache, f"sub-{p}_ses-0_task-PAL1_{suffix}", SOURCES)


def tsv(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def phase_rows(rows):
    lists = defaultdict(lambda: defaultdict(list))
    for row in rows:
        number = int(row["list"])
        if number > 0:
            kind = row["trial_type"]
            # The Unity task uses PROBE_START for the same recall-probe onset.
            lists[number]["TEST_PROBE" if kind == "PROBE_START" else kind].append(row)
    for number, phases in sorted(lists.items()):
        if not (phases["STUDY_PAIR"] or phases["TEST_PROBE"]):
            continue
        by_sample = lambda v: int(v["sample"])
        yield (number, sorted(phases["STUDY_PAIR"], key=by_sample), sorted(phases["TEST_PROBE"], key=by_sample),
               sorted(phases["REC_EVENT"], key=by_sample))


def assess(rows, fs):
    judgments = []
    lists, excluded = Counter(), Counter()
    for number, study, probes, speech in phase_rows(rows):
        lists["observed"] += 1
        if len(study) != 6 or len(probes) != 6:
            lists["incomplete"] += 1
            continue
        lexicon = {r[k]: i for i, r in enumerate(study) for k in ("study_1", "study_2")}
        if len(lexicon) != 12 or any(w in ("", "n/a") for w in lexicon):
            lists["ambiguous_words"] += 1
            continue
        order = [lexicon[r["probe_word"]] for r in probes]
        if (sorted(order) != list(range(6)) or [int(r["serialpos"])-1 for r in study] != list(range(6))
                or [int(r["probepos"])-1 for r in probes] != list(range(6))
                or [int(r["serialpos"])-1 for r in probes] != order):
            raise ValueError("Study/probe positions disagree with recorded words or timestamps")
        if order == list(range(6)):
            lists["same_order"] += 1
            continue
        lists["shuffled"] += 1
        for j, probe in enumerate(probes):
            events = [v for v in speech if int(v["probepos"]) == j+1]
            if not events:
                excluded["no_vocal_event"] += 1
                continue
            first = events[0]
            delay = (int(first["sample"]) - int(probe["sample"])) / fs
            rt = float(first["response_time"])
            if abs(delay - rt) > .05 or delay > 5.05 or min(delay, rt) < 1:
                excluded["outside_time_rule"] += 1
                continue
            word = first["resp_word"]
            if word not in lexicon or word == probe["probe_word"]:
                excluded["first_event_not_an_unprompted_list_word"] += 1
                continue
            judgments.append((number, j, order[j], lexicon[word]))
    return judgments, dict(lists), dict(excluded)


def enrollment(cache):
    truth, support = {}, {}
    for p in PEOPLE:
        fs = json.loads(source(cache, p, "acq-bipolar_ieeg.json").read_text())["SamplingFrequency"]
        rows, lists, excluded = assess(tsv(source(cache, p, "events.tsv")), fs)
        wrong = sum(c != y for _, _, c, y in rows)
        support[p] = dict(lists=lists, excluded=excluded, reported=len(rows), other_pair=wrong,
                          label_sha256=hashlib.sha256(json.dumps(rows).encode()).hexdigest())
        truth[p] = rows
    return truth, support


def power_change(before, after, fs):
    width = before.shape[-1]
    freq = np.fft.rfftfreq(width, 1/fs)
    taper = np.hanning(width)
    def power(signal):
        windowed = (signal - signal.mean(axis=-1, keepdims=True)) * taper
        spectrum = np.abs(np.fft.rfft(windowed, axis=-1))**2
        return np.stack([np.mean(spectrum[..., (freq >= lo) & (freq < hi)], axis=-1)
                         for lo, hi in BANDS], axis=-1)
    return np.log(np.maximum(power(after), 1e-12)) - np.log(np.maximum(power(before), 1e-12))


def seal(cache, directory):
    from pyedflib import EdfReader
    directory.mkdir(exist_ok=True, parents=True)
    ledger = {}
    for p in PEOPLE:
        # Only clock, list and phase are available while building the participant's archive.
        marks = [{k: r[k] for k in ("list", "sample", "trial_type")} for r in tsv(source(cache, p, "events.tsv"))]
        lists, anchors = [], []
        for number, study, probes, _ in phase_rows(marks):
            if len(study) == len(probes) == 6:
                lists.append(number)
                anchors.extend(int(v["sample"]) for v in study + probes)
        channels = tsv(source(cache, p, "acq-bipolar_channels.tsv"))
        meta = json.loads(source(cache, p, "acq-bipolar_ieeg.json").read_text())
        fs = int(meta["SamplingFrequency"])
        start = np.asarray(anchors) - round(.75 * fs)
        offsets = start[:, None] + np.arange(round(.5 * fs))
        with EdfReader(str(source(cache, p, "acq-bipolar_ieeg.edf"))) as edf:
            if not np.all(edf.getSampleFrequencies() == fs) or edf.getSignalLabels() != [r["name"] for r in channels]:
                raise ValueError("Bipolar channel clock or names disagree with sidecar")
            if start.min() < 0 or offsets.max() + fs >= edf.getNSamples().min():
                raise ValueError("Epoch crosses the recording boundary")
            features = []
            for ch, row in enumerate(channels):
                if row["type"] not in ("ECOG", "SEEG") or row.get("status") == "bad":
                    continue
                # A channel's fixed digital-to-physical scale cancels in the log power change.
                trace = edf.readSignal(ch, digital=True)
                features.append(power_change(trace[offsets], trace[offsets + fs], fs))
        values = np.stack(features, axis=1).astype("<f4").reshape(len(lists), 2, 6, len(features), len(BANDS))
        if not np.isfinite(values).all():
            raise ValueError("Non-finite band power")
        payload = common.pack(version=np.array(1), person=np.array(p), lists=np.asarray(lists, "<i2"), values=values)
        image = program_nor(payload)
        if read_nor(image) != payload:
            raise ValueError("NOR readback differs")
        path = directory / (p + ".nor")
        atomic_write(path, image)
        with np.load(io.BytesIO(read_nor(path.read_bytes())), allow_pickle=False) as bank:
            committed = decision_digest(similarities(bank["values"]))
        ledger[p] = dict(sha256=common.fingerprint(path), decision_sha256=committed, lists=len(lists), channels=len(features),
                         sample_rate=fs, payload_bytes=len(payload))
    return ledger


def similarities(values):
    features = values.astype(float).reshape(len(values), 2, 6, -1)
    training = features[:, 0].reshape(len(values)*6, -1)
    center, spread = training.mean(axis=0), training.std(axis=0)
    used = spread > 1e-8
    scaled = (features[..., used] - center[used]) / spread[used]
    return np.stack([common.correlations(batch[1], batch[0]) for batch in scaled])


def decision_digest(scores):
    margins = scores[..., :, None] - scores[..., None, :]
    decisions = (margins > 1e-12).astype("i1") - (margins < -1e-12).astype("i1")
    return hashlib.sha256(decisions.tobytes()).hexdigest()


def timing_model(truth, held, errors):
    # Equal training-subject weight; one pseudo-observation per study position at every test position.
    model = np.zeros((6, 6))
    for p, rows in truth.items():
        if p != held:
            counts = np.ones((6, 6))
            for _, j, c, y in rows:
                if not errors or c != y:
                    counts[j, y] += 1
            model += counts / counts.sum(axis=1, keepdims=True)
    return model


def first_credit(row, target):
    winners = np.abs(row - row.max()) <= 1e-12
    return float(winners[target]) / winners.sum()


def exact_reference(differences):
    possible = np.array([0.])
    for d in differences:
        possible = np.concatenate((possible + d, possible - d))
    n = len(possible)
    hits = int(np.sum(possible >= sum(differences) - 1e-12))
    return dict(at_least=hits, permutations=n, p=hits/n)


def read_scores(directory, p, ledger):
    path = directory / (p + ".nor")
    if common.fingerprint(path) != ledger[p]["sha256"]:
        raise ValueError("Archive differs from commitment")
    with np.load(io.BytesIO(read_nor(path.read_bytes())), allow_pickle=False) as blob:
        if int(blob["version"]) != 1 or str(blob["person"]) != p:
            raise ValueError("Unexpected archive")
        all_scores = similarities(blob["values"])
        if decision_digest(all_scores) != ledger[p]["decision_sha256"]:
            raise ValueError("Candidate comparisons differ from commitment")
        return dict(zip(blob["lists"].tolist(), all_scores))


def matched_order(cache, directory, ledger_path):
    truth, support = enrollment(cache)
    if support != json.loads(SUPPORT.read_text()):
        raise ValueError("Behavioral enrollment differs from commitment")
    ledger = json.loads(ledger_path.read_text())
    tables = {p: read_scores(directory, p, ledger) for p in PEOPLE}
    cells = defaultdict(lambda: ([], []))
    for p, rows in truth.items():
        for number, j, cue, y in rows:
            order = hashlib.sha256(f"PAL1/clock/{number}/{j+1}/{p}".encode()).digest()
            cells[number, j][y//3].append((order, p, cue, y))
    result = Counter(pairs=0, early_credit=0., late_credit=0., both_correct=0, wrong_word_reports=0)
    matched = []
    for (number, j), (early, late) in sorted(cells.items()):
        for left, right in zip(sorted(early), sorted(late)):
            hit = []
            for half, (_, p, cue, y) in enumerate((left, right)):
                v = tables[p][number][j]
                best = np.flatnonzero(np.abs(v-v.max()) <= 1e-12)
                hit.append(float((best//3 == half).mean()))
                result["wrong_word_reports"] += int(cue != y)
                matched.append([number, j+1, p, y+1])
            result["pairs"] += 1
            result["early_credit"] += hit[0]
            result["late_credit"] += hit[1]
            result["both_correct"] += int(hit == [1., 1.])
    return dict(result, shared_clock_credit=result["pairs"], trials=len(matched),
                accuracy=(result["early_credit"] + result["late_credit"])/len(matched),
                matched_sha256=hashlib.sha256(json.dumps(matched).encode()).hexdigest())


def score(cache, directory, ledger_path):
    truth, support = enrollment(cache)
    if support != json.loads(SUPPORT.read_text()):
        raise ValueError("Behavioral enrollment differs from commitment")
    ledger = json.loads(ledger_path.read_text())
    people = {}
    for p, rows in truth.items():
        scores = read_scores(directory, p, ledger)
        timing = timing_model(truth, p, False)
        err_timing = timing_model(truth, p, True)
        summary = Counter(reports=len(rows), errors=0, reported_over_cue=0., forced_ties=0,
                          timing_over_cue=0., brain_first=0., timing_first=0., cue_first=0, error_first=0.)
        for number, j, cue, y in rows:
            v = scores[number][j]
            first = first_credit(v, y)
            summary["brain_first"] += first
            summary["timing_first"] += first_credit(timing[j], y)
            summary["cue_first"] += int(cue == y)
            if cue != y:
                summary["errors"] += 1
                summary["error_first"] += first
                credit = float(credits(v[y] - v[cue]))
                summary["reported_over_cue"] += credit
                summary["forced_ties"] += int(credit == .5)
                summary["timing_over_cue"] += float(credits(err_timing[j, y] - err_timing[j, cue]))
        people[p] = dict(summary)
    total = {k: sum(s[k] for s in people.values()) for k in next(iter(people.values()))}
    eligible = [s for s in people.values() if s["errors"]]
    brain = [s["reported_over_cue"]/s["errors"] for s in eligible]
    time = [s["timing_over_cue"]/s["errors"] for s in eligible]
    chance_ref = exact_reference([b-.5 for b in brain])
    time_ref = exact_reference([b-t for b,t in zip(brain,time)])
    passed = (total["errors"]>=40 and len(brain)>=8 and np.mean(brain)>.5 and np.mean(brain)>np.mean(time)
              and max(chance_ref["p"],time_ref["p"])<=.05)
    return dict(people=people, total=total, error_participants=len(brain),
                brain_equal_person=float(np.mean(brain)), timing_equal_person=float(np.mean(time)),
                chance_reference=chance_ref, timing_reference=time_ref, passed=bool(passed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="verb", required=True)
    for verb in ("fetch", "enroll", "seal", "score", "matched"):
        sub = verbs.add_parser(verb)
        sub.add_argument("cache", type=Path)
        if verb in ("seal", "score", "matched"):
            sub.add_argument("directory", type=Path)
        if verb in ("score", "matched"):
            sub.add_argument("--ledger", type=Path, default=LEDGER)
    args = parser.parse_args()
    if args.verb == "fetch":
        common.fetch(args.cache, SOURCES)
        return
    if args.verb == "enroll":
        result = enrollment(args.cache)[1]
    elif args.verb == "seal":
        result = seal(args.cache, args.directory)
    elif args.verb == "matched":
        result = matched_order(args.cache, args.directory, args.ledger)
    else:
        result = score(args.cache, args.directory, args.ledger)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
