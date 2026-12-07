"""Extend the exact same-partner paired-report study with whole non-stimulation PAL2 lists."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from tools import pal_same_cue as study
from tools import pal_same_cue_signal as signal

PAL2_REVISION = "7a7e5916a6bc5a0f6686f2d089e3faaf222b417b"
# Keep the PAL1 keys byte-identical. PAL2 session zero is a distinct recording from PAL1 session zero.
PAL2_OFFSET = 1000
STRICT = "same_partner_tied"
DOCS = study.DESIGN.parent
SOURCES = signal.SOURCES.with_name("pal-strict-sources.json")


def read_result(name):
    return json.loads((DOCS / f"pal-strict-{name}.json").read_text())


def tables(root, task):
    return sorted(root.rglob(f"*_task-{task}_events.tsv"))


def clean_lists(rows):
    by_list = defaultdict(list)
    for row in rows:
        if int(row["list"]) > 0:
            by_list[int(row["list"])].append(row)
    retained = set()
    for number, items in by_list.items():
        marked = [r for r in items if r["trial_type"] in ("STUDY_PAIR","TEST_PROBE","PROBE_START")]
        if (marked and all(r["stim_list"]=="0" and r["stimulation"]=="0" for r in marked)
                and not any(r["trial_type"]=="STIM_ON" or r["stimulation"]=="1" for r in items)):
            retained.add(number)
    return retained


def add_pal2(root, people, channels):
    # Preserve the original lexical eligibility rule, including the original task's vocabulary.
    vocab = {row[key] for path in tables(root,"PAL1") for row in study.single.pal.tsv(path)
             if row["trial_type"]=="STUDY_PAIR" and int(row["list"])>0 for key in ("study_1","study_2")}
    vocab.difference_update(("","n/a","PASS"))
    inventory = {}
    for path in tables(root,"PAL2"):
        stem = path.name.removesuffix("_events.tsv")
        p, session, _ = stem.split("_")
        p, s = p[4:], int(session[4:])+PAL2_OFFSET
        if (p,s) in channels or stem in inventory:
            raise ValueError("Duplicate recording identifier")
        entry = inventory[stem] = {"events":study.single.pal.common.fingerprint(path)}
        meta = path.with_name(stem+"_acq-bipolar_ieeg.json")
        leads = path.with_name(stem+"_acq-bipolar_channels.tsv")
        if not meta.exists() or not leads.exists():
            entry["status"] = "no_bipolar_metadata"
            continue
        entry.update(meta=study.single.pal.common.fingerprint(meta),channels=study.single.pal.common.fingerprint(leads))
        rows = study.single.pal.tsv(path)
        try:
            study.single.verify_clock(rows)
        except study.single.AmbiguousClock:
            entry["status"] = "clock_reset"
            continue
        clean = clean_lists(rows)
        kept = [r for r in rows if int(r["list"]) in clean]
        reports = study.collect(kept,json.loads(meta.read_text()),s,vocab)
        contacts = [tuple(r[k] for k in ("name","type","units","reference")) for r in study.single.pal.tsv(leads)
                    if r["type"] in ("ECOG","SEEG") and r.get("status")!="bad"]
        if len(contacts)!=len({r[0] for r in contacts}):
            raise ValueError("Duplicate channel name: "+stem)
        people[p].extend(reports)
        channels[p,s] = contacts
        entry.update(status="usable",control_lists=sorted(clean),reports=len(reports))
    return inventory


def attrition(people, channels):
    categories = defaultdict(Counter)
    for p,rows in people.items():
        for a,b in study.alternatives(rows,channels,p):
            if a.partner!=b.partner or study.contextual_margin(a,b)!=(0,0):
                continue
            blocked = {(a.session,a.number),(b.session,b.number)}
            available = [{t.session for t in rows if t.said==w and t.cue!=a.cue
                          and (t.session,t.number) not in blocked} for w in (a.said,b.said)]
            left,right = available
            if not left and not right:
                reason = "neither_word"
            elif not left or not right:
                reason = "one_word"
            elif not left & right:
                reason = "different_reference_sessions"
            elif not any(set(channels[p,s]).intersection(channels[p,a.session],channels[p,b.session]) for s in left & right):
                reason = "no_common_lead"
            else:
                reason = "eligible"
            categories[p][reason] += 1
    return {p:dict(v) for p,v in sorted(categories.items())}


def assemble(root):
    people,channels,old_files = study.read_metadata(root/"data")
    if study.single.dyad.digest(old_files)!=json.loads(study.DESIGN.read_text())["metadata_sha256"]:
        raise ValueError("PAL1 inputs differ from the original enrollment")
    old_plan = study.make_plan(people,channels)[0]
    study.verify_plan(old_plan)
    prior = old_plan[STRICT]
    before = attrition(people,channels)
    inv = add_pal2(root/"data",people,channels)
    combined = study.make_plan(people,channels)[0][STRICT]
    old_people = {e["p"] for e in prior}
    added = [e for e in combined if e["p"] not in old_people]
    if [e for e in combined if e["p"] in old_people]!=prior:
        raise ValueError("Legacy strict tests or reference examples changed")
    plans = {"new_people":added,"combined":combined}
    design = dict(pal1=study.REVISION,pal2=PAL2_REVISION,sessions=len(inv),status=dict(Counter(v["status"] for v in inv.values())),
                  control_lists=sum(len(v.get("control_lists",[])) for v in inv.values()),
                  reports=sum(v.get("reports",0) for v in inv.values()),metadata_sha256=study.single.dyad.digest(inv),
                  before=before,after=attrition(people,channels),prior_strict=prior,
                  plans={k:dict(people=len({e["p"] for e in v}),pairs=len(v),sha256=study.single.dyad.digest(v))
                         for k,v in plans.items()})
    return people,channels,plans,design


def validate_plan(plan):
    expected = read_result("design")["plans"]
    if set(plan)!=set(expected) or any(study.single.dyad.digest(plan[k])!=v["sha256"] for k,v in expected.items()):
        raise ValueError("Locked strict pair selection changed")


def ledger(root, plan):
    hashes = study.freeze(root,plan)
    original = json.loads((DOCS/"pal-same-cue-banks.json").read_text())
    for p,s in signal.required_sessions(plan):
        key = f"{p}-{s}"
        if s<PAL2_OFFSET and hashes[key]!=original[key]:
            raise ValueError("Original PAL1 signal changed: "+key)
    return hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    opts = parser.add_subparsers(dest="action",required=True)
    for name in ("enroll","plan","seal","freeze","predict","score"):
        cmd = opts.add_parser(name)
        cmd.add_argument("root",type=Path)
        if name in ("freeze","predict","score"):
            cmd.add_argument("plan",type=Path)
        if name=="score":
            cmd.add_argument("choices",type=Path)
        if name=="seal":
            cmd.add_argument("raw",type=Path)
    args = parser.parse_args()
    if args.action in ("freeze","predict","score"):
        plan = json.loads(args.plan.read_text())
        validate_plan(plan)
    if args.action in ("enroll","plan","seal","score"):
        people,channels,registered,design = assemble(args.root)
        if design!=read_result("design"):
            raise ValueError("Strict enrollment differs")
    if args.action=="enroll":
        result = design
    elif args.action=="plan":
        result = registered
    elif args.action=="seal":
        for p,s in signal.required_sessions(registered):
            pal2 = s>=PAL2_OFFSET
            task,session = ("PAL2",s-PAL2_OFFSET) if pal2 else ("PAL1",s)
            stem = f"sub-{p}_ses-{session}_task-{task}_acq-bipolar_ieeg"
            meta, = (args.root/"data").rglob(stem+".json")
            fs = json.loads(meta.read_text())["SamplingFrequency"]
            signal.seal(args.raw/(stem+".edf"),signal.path_for(args.root,p,s),p,s,
                        [t for t in people[p] if t.session==s],channels[p,s],fs,
                        sources=SOURCES if pal2 else signal.SOURCES)
        result = ledger(args.root,registered)
    elif args.action=="freeze":
        result = ledger(args.root,plan)
    elif args.action=="predict":
        hashes = read_result("banks")
        banks = defaultdict(dict)
        for p,s in signal.required_sessions(plan):
            banks[p][s] = signal.read_bank(args.root,p,s,hashes[f"{p}-{s}"])
        result = {k:[signal.assign(e,banks[e["p"]]) for e in v] for k,v in plan.items()}
    else:
        choices = json.loads(args.choices.read_text())
        if choices!=read_result("choices"):
            raise ValueError("Predictions differ from the committed assignments")
        result = study.evaluate(people,plan,choices)
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=="__main__":
    main()
