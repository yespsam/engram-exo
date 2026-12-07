"""Find trials with the same person's identical visual cue and different first reports."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
import json
from pathlib import Path

from tools import pal_single as single

REVISION = "1be0ba9c8907e6aa0ec5dedb337b9d19063d00e6"
DESIGN = single.pal.DOCS / "pal-same-cue-design.json"


@dataclass(frozen=True)
class Report:
    session: int
    number: int
    query: int
    cue: str
    partner: str
    said: str
    onset: int
    voice: int
    delay: int
    vocabulary: tuple

    @property
    def key(self):
        return self.session, self.number, self.query


def collect(rows, meta, session, vocabulary):
    single.verify_clock(rows)
    fs = meta["SamplingFrequency"]
    limit = int(fs * meta["RecordingDuration"])
    reports = []
    for n, study, probes, speech in single.pal.phase_rows(rows):
        if len(study) != 6 or len(probes) != 6:
            continue
        pairs = [(r["study_1"], r["study_2"]) for r in study]
        words = tuple(w for pair in pairs for w in pair)
        if len(set(words)) != 12 or any(w in ("", "n/a") for w in words):
            continue
        for j, probe in enumerate(probes):
            cue = probe["probe_word"]
            if cue not in words or int(probe["probepos"]) != j + 1:
                continue
            position, side = divmod(words.index(cue), 2)
            if int(probe["serialpos"]) != position + 1:
                continue
            start = int(probe["sample"])
            end = int(probes[j+1]["sample"]) if j < 5 else limit
            assigned = [r for r in speech if int(r["probepos"]) == j + 1]
            if not assigned or start - round(.75 * fs) < 0:
                continue
            first = assigned[0]
            voice = int(first["sample"])
            rt = float(first["response_time"])
            delay = (voice - start) / fs
            if (not 1 <= min(delay, rt) or delay > 5.05 or abs(delay - rt) > .05
                    or voice >= min(end, limit) or float(probe["duration"]) < .75):
                continue
            # Ignore a nonmatching annotation only when the Unity task assigns it to the previous probe.
            if probe["trial_type"] != "PROBE_START" and any(start <= int(r["sample"]) < voice for r in speech):
                continue
            word = first["resp_word"]
            if word not in vocabulary or word in (cue, "PASS"):
                continue
            reports.append(Report(session,n,j,cue,pairs[position][1-side],word,start,voice,
                                  round(1e6 * delay),words))
    return reports


def read_metadata(root):
    files = sorted(root.glob("*_task-PAL1_events.tsv"))
    if not files:
        files = sorted(root.glob("sub-*/ses-*/ieeg/*_task-PAL1_events.tsv"))
    if not files:
        raise ValueError("No PAL1 event tables found")
    vocab = set()
    for path in files:
        for r in single.pal.tsv(path):
            if r["trial_type"] == "STUDY_PAIR" and int(r["list"]) > 0:
                vocab.update((r["study_1"],r["study_2"]))
    vocab.difference_update(("", "n/a", "PASS"))
    people, channels, inventory = defaultdict(list), {}, {}
    for path in files:
        stem = path.name.removesuffix("_events.tsv")
        p, s, _ = stem.split("_")
        p, s = p[4:], int(s[4:])
        metapath = path.with_name(stem + "_acq-bipolar_ieeg.json")
        chanpath = path.with_name(stem + "_acq-bipolar_channels.tsv")
        entry = inventory[stem] = dict(events_sha256=single.pal.common.fingerprint(path))
        if not metapath.exists() or not chanpath.exists():
            entry["status"] = "no_bipolar_metadata"
            continue
        entry.update(meta_sha256=single.pal.common.fingerprint(metapath),
                     channels_sha256=single.pal.common.fingerprint(chanpath))
        rows = single.pal.tsv(path)
        try:
            reports = collect(rows, json.loads(metapath.read_text()), s, vocab)
        except single.AmbiguousClock:
            entry["status"] = "clock_reset"
            continue
        leads = [(r["name"],r["type"],r["units"],r["reference"]) for r in single.pal.tsv(chanpath)
                 if r["type"] in ("ECOG","SEEG") and r.get("status") != "bad"]
        if len(leads) != len({r[0] for r in leads}):
            raise ValueError("Duplicate electrode name: " + stem)
        entry.update(status="usable",reports=len(reports))
        people[p].extend(reports)
        channels[p,s] = leads
    return people,channels,inventory


def alternatives(reports, channels, p):
    by_cue = defaultdict(list)
    for trial in sorted(reports, key=lambda t:t.key):
        by_cue[trial.cue].append(trial)
    for trials in by_cue.values():
        for a,b in combinations(trials,2):
            if a.said != b.said and (a.session,a.number) != (b.session,b.number):
                if set(channels[p,a.session]).intersection(channels[p,b.session]):
                    yield a,b


def contextual_margin(a,b):
    # Compare the correct assignment of the two reports with their swap.
    def margin(score):
        return score(a,a.said)+score(b,b.said)-score(a,b.said)-score(b,a.said)
    return (margin(lambda t,w:int(w==t.partner)), margin(lambda t,w:int(w in t.vocabulary)))


def screen(people, channels):
    counts = {k:Counter() for k in ("different_reports","within_session","same_partner","partner_rule_tie",
                                        "both_context_rules_tie","same_partner_context_tied","both_answers_in_both_lists")}
    for p, rows in people.items():
        for a,b in alternatives(rows,channels,p):
            partner, membership = contextual_margin(a,b)
            for kind,condition in (
                ("different_reports",True), ("within_session",a.session==b.session),
                ("same_partner",a.partner==b.partner), ("partner_rule_tie",partner==0),
                ("both_context_rules_tie",partner==0 and membership==0),
                ("same_partner_context_tied",a.partner==b.partner and partner==membership==0),
                ("both_answers_in_both_lists",all(w in a.vocabulary and w in b.vocabulary for w in (a.said,b.said)))):
                if condition:
                    counts[kind][p] += 1
    return {k:dict(people=len(v),pairs=sum(v.values())) for k,v in sorted(counts.items())}


def make_plan(people, channels):
    plans, counts = {}, defaultdict(Counter)
    for p, rows in sorted(people.items()):
        by_word = defaultdict(list)
        for t in rows:
            by_word[t.said].append(t)
        groups = defaultdict(list)
        for a,b in alternatives(rows,channels,p):
            names = sorted((a.said,b.said))
            omit = {(a.session,a.number),(b.session,b.number)}
            groups_by_word = []
            for word in names:
                available = defaultdict(list)
                for t in by_word[word]:
                    if t.cue != a.cue and (t.session,t.number) not in omit:
                        available[t.session].append(t)
                groups_by_word.append(available)
            base = set(channels[p,a.session]) & set(channels[p,b.session])
            sources = []
            left,right = groups_by_word
            for s in left.keys() & right.keys():
                shared = sorted(base.intersection(channels[p,s]))
                if shared:
                    sources.append((min(len(left[s]),len(right[s])),len(shared),-s))
            if not sources:
                continue
            s = -max(sources)[2]
            partner,membership = contextual_margin(a,b)
            tiers = ["all"]
            if partner == membership == 0:
                tiers.append("context_tied")
                if a.partner == b.partner:
                    tiers.append("same_partner_tied")
            entry = dict(p=p,cue=a.cue,tests=[list(a.key),list(b.key)],words=names,
                         reference_session=s,refs=[[list(t.key) for t in sorted(v[s],key=lambda t:t.key)]
                                                   for v in groups_by_word])
            key = abs(a.delay-b.delay),a.key,b.key
            for tier in tiers:
                counts[tier][p] += 1
                groups[tier,a.cue].append((key,entry))
        for (tier,cue), choices in sorted(groups.items()):
            plans.setdefault(tier,[]).append(min(choices,key=lambda item:item[0])[1])
    return plans,{k:dict(people=len(v),pairs=sum(v.values())) for k,v in sorted(counts.items())}


def registration(people, channels, inventory, plans, templated):
    return dict(revision=REVISION, tables=len(inventory), status=dict(Counter(v["status"] for v in inventory.values())),
                metadata_sha256=single.dyad.digest(inventory),
                reports=sum(map(len,people.values())),people_with_reports=sum(bool(v) for v in people.values()),
                all_pairings=screen(people,channels), with_independent_templates=templated,
                selected={k:dict(pairs=len(v),people=len({e["p"] for e in v}),sha256=single.dyad.digest(v))
                          for k,v in plans.items()})


def prepare(data):
    people,channels,inventory = read_metadata(data)
    plans,count = make_plan(people,channels)
    design = registration(people,channels,inventory,plans,count)
    if design != json.loads(DESIGN.read_text()):
        raise ValueError("Source events, recording coverage or pair enrollment changed")
    return people,channels,plans


def verify_plan(plan):
    expected = json.loads(DESIGN.read_text())["selected"]
    if set(plan)!=set(expected) or any(single.dyad.digest(plan[k])!=v["sha256"] for k,v in expected.items()):
        raise ValueError("Unlabelled pair plan differs from registration")


def freeze(root, plan):
    from tools import pal_same_cue_signal as signal
    return {f"{p}-{s}":single.pal.common.fingerprint(signal.path_for(root,p,s))
            for p,s in signal.required_sessions(plan)}


def predict(root, plan, ledger):
    from tools import pal_same_cue_signal as signal
    verify_plan(plan)
    banks = defaultdict(dict)
    for p,s in signal.required_sessions(plan):
        banks[p][s] = signal.read_bank(root,p,s,ledger[f"{p}-{s}"])
    return {k:[signal.assign(e,banks[e["p"]]) for e in items] for k,items in sorted(plan.items())}


def evaluate(people, plan, choices):
    import numpy as np
    lookup = {p:{t.key:t for t in rows} for p,rows in people.items()}
    results = {}
    for tier,items in plan.items():
        if len(items)!=len(choices[tier]):
            raise ValueError("Missing trial assignment")
        subjects, strata = defaultdict(list),defaultdict(list)
        for e,choice in zip(items,choices[tier]):
            if choice not in (-1,0,1):
                raise ValueError("Invalid prediction")
            rows = lookup[e["p"]]
            a,b = [rows[tuple(k)] for k in e["tests"]]
            orientation = 1 if a.said==e["words"][0] else -1
            if sorted((a.said,b.said))!=e["words"]:
                raise ValueError("Spoken answers differ from enrollment")
            hit = float(single.pal.credits(choice*orientation))
            partner,member = contextual_margin(a,b)
            context = float(single.pal.credits(partner or member))
            times = [np.mean([rows[tuple(k)].delay for k in group]) for group in e["refs"]]
            normal = abs(a.delay-times[0])+abs(b.delay-times[1])
            swapped = abs(a.delay-times[1])+abs(b.delay-times[0])
            latency = float(single.pal.credits((swapped-normal)*orientation))
            subjects[e["p"]].append([hit,.5,context,latency])
            strata["correct" if context==1 else "wrong" if context==0 else "tie"].append(hit)
        scores = np.array([np.mean(v,axis=0) for v in subjects.values()])
        totals = np.sum([r for v in subjects.values() for r in v],axis=0)
        names = ("eeg","chance","context","latency")
        balanced = dict(zip(names,scores.mean(axis=0).tolist()))
        exact = {name:single.cross.confirm.exact((scores[:,0]-scores[:,i]).tolist())
                 for i,name in enumerate(names) if i}
        results[tier] = dict(pairs=len(items),people=len(subjects),hits=dict(zip(names,totals.tolist())),
                             balanced=balanced,sign=exact,
                             context_strata={k:dict(pairs=len(v),eeg=sum(v)) for k,v in strata.items()},
                             participants={p:dict(pairs=len(v),hits=np.sum(v,axis=0).tolist()) for p,v in subjects.items()})
    return results


def main():
    from tools import pal_same_cue_signal as signal
    arg = argparse.ArgumentParser(description=__doc__)
    sub = arg.add_subparsers(dest="action",required=True)
    for name in ("enroll","plan","seal","freeze","predict","score"):
        cmd = sub.add_parser(name)
        cmd.add_argument("root",type=Path,help="Directory with data/ and banks/")
        if name=="seal":
            cmd.add_argument("raw",type=Path,help="Directory of verified source EDFs")
        if name in ("freeze","predict","score"):
            cmd.add_argument("plan",type=Path)
        if name=="score":
            cmd.add_argument("choices",type=Path)
    args = arg.parse_args()
    docs = DESIGN.parent
    if args.action in ("freeze","predict","score"):
        plan = json.loads(args.plan.read_text())
        verify_plan(plan)
        if args.action=="freeze":
            result = freeze(args.root,plan)
        elif args.action=="predict":
            result = predict(args.root,plan,json.loads((docs/"pal-same-cue-banks.json").read_text()))
        else:
            choices = json.loads(args.choices.read_text())
            if choices != json.loads((docs/"pal-same-cue-choices.json").read_text()):
                raise ValueError("Predictions differ from the locked choices")
            people,_,_ = prepare(args.root/"data")
            result = evaluate(people,plan,choices)
    else:
        people,channels,plan = prepare(args.root/"data")
        if args.action=="seal":
            for p,s in signal.required_sessions(plan):
                stem = f"sub-{p}_ses-{s}_task-PAL1_acq-bipolar_ieeg"
                sidecar = args.root/"data"/(stem+".json")
                if not sidecar.is_file():
                    sidecar = args.root/"data"/f"sub-{p}"/f"ses-{s}"/"ieeg"/(stem+".json")
                fs = json.loads(sidecar.read_text())["SamplingFrequency"]
                signal.seal(args.raw/(stem+".edf"),signal.path_for(args.root,p,s),p,s,
                            [t for t in people[p] if t.session==s],channels[p,s],fs)
            result = freeze(args.root,plan)
        else:
            result = plan if args.action=="plan" else json.loads(DESIGN.read_text())
    print(json.dumps(result,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
