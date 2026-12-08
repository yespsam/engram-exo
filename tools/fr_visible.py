"""Identify presented FR1 words from the same participant's earlier-session EEG."""
import argparse
import csv
import io
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from tools.fr_neural_wave import ANNEX_REV, EpochReader, RangeReader, Unusable, blob_index, raw_spec
from tools.fr_order import REV, digest, git, json_bytes
from tools.fr_order_neural import DOCS, cosine, table
from tools.fr_within_order import LANG, repeated_sources
from tools.pal_report import power_change


def prefix(person, session, task="FR1"):
    return f"sub-{person}/ses-{session}/ieeg/sub-{person}_ses-{session}_task-{task}"


def study_lists(repo, person, session, blob):
    grouped = defaultdict(list)
    raw = git(repo, "cat-file", "blob", blob).decode("utf-8-sig")
    for r in csv.DictReader(io.StringIO(raw), delimiter="\t"):
        if r["trial_type"] != "WORD" or int(r["list"]) <= 0:
            continue
        if (r["subject"], int(r["session"]), r["experiment"]) != (person, session, "FR1"):
            raise ValueError("Study event identity mismatch")
        grouped[int(r["list"])].append(r)
    ticks = sorted((float(r["onset"]), int(r["sample"])) for block in grouped.values() for r in block
                   if int(r["sample"]) >= 0)
    reset = any(q > t and j <= i for (t,i),(q,j) in zip(ticks,ticks[1:]))
    lists = {}
    for n,rows in grouped.items():
        rows.sort(key=lambda r: int(r["serialpos"]))
        if [int(r["serialpos"]) for r in rows] != list(range(1,13)):
            continue
        words = [r["item_name"].strip().upper() for r in rows]
        times = [float(r["onset"]) for r in rows]
        pools = {Path(r["stim_file"]).name for r in rows}
        if (len(set(words)) != 12 or any(w in ("", "N/A") for w in words)
                or len(pools) != 1 or not pools.issubset(LANG)
                or any(x >= y for x,y in zip(times,times[1:]))):
            continue
        lists[n] = dict(words=words, times=times, samples=[int(r["sample"]) for r in rows],
                        language=LANG[pools.pop()])
    return lists, reset


def unique_occurrences(lists, excluded_lists, excluded_words):
    found = defaultdict(list)
    for n, block in lists.items():
        if n not in excluded_lists:
            for pos,w in enumerate(block["words"],1):
                if w not in excluded_words:
                    found[w].append((n,pos,block["language"]))
    return {w: entries[0] for w,entries in found.items() if len(entries)==1}


def package(a, b, old, new):
    def arrange(words):
        slots = sorted((words[w][0], words[w][1], w) for w in (a,b))
        return [list(x[:2]) for x in slots], [x[2] for x in slots]
    source, source_words = arrange(old)
    query, query_words = arrange(new)
    return dict(source=source, query=query, answers=[source_words.index(w) for w in query_words])


def select_balanced(person, old, new):
    cells = defaultdict(list)
    for w in sorted(old.keys() & new.keys()):
        if old[w][2] == new[w][2]:
            cells[old[w][2], old[w][1], new[w][1]].append(w)
    choices = [[], []]
    for words in cells.values():
        for a,b in combinations(words,2):
            same = (old[a][0] < old[b][0]) == (new[a][0] < new[b][0])
            rank = digest(f"exo-visible-v1|{person}|{a}|{b}".encode())
            choices[int(not same)].append((rank,a,b))
    same, flipped = map(sorted, choices)
    for _,a,b in same:
        for _,c,d in flipped:
            if (len({a,b,c,d}) == 4 and len({old[w][0] for w in (a,b,c,d)}) == 4
                    and len({new[w][0] for w in (a,b,c,d)}) == 4):
                return [package(a,b,old,new), package(c,d,old,new)]
    return []


def session_reader(repo, tree, versions, cache, person, session, *, task="FR1", dataset="ds004789"):
    stem = prefix(person,session,task) + "_acq-bipolar"
    edf, sidecar, tsv = (stem + suffix for suffix in ("_ieeg.edf","_ieeg.json","_channels.tsv"))
    if not all(path in tree for path in (edf,sidecar,tsv)):
        raise Unusable("missing_bipolar_source")
    rate = float(json.loads(table(repo,tree,sidecar))["SamplingFrequency"])
    leads, ids = {}, {}
    for r in csv.DictReader(io.StringIO(table(repo,tree,tsv)), delimiter="\t"):
        if r["type"] in ("ECOG","SEEG") and r["reference"].lower()=="bipolar" and r.get("status","").lower()!="bad":
            name = r["name"]
            if name in leads:
                raise ValueError("Ambiguous channel metadata")
            leads[name] = float(r["sampling_frequency"])
            ids[name] = (name,r["type"],r["units"],r["reference"].lower())
    spec = raw_spec(repo,tree,versions,edf,dataset)
    src = RangeReader(spec,cache)
    return EpochReader(src,leads,rate), rate, ids


def patterns(reader, blocks, reset, slots, query):
    if reset:
        raise Unusable("presentation_clock_reset")
    epoch, rate, ids = reader
    masks, post, pre = [], [], []
    for n,pos in slots:
        block = blocks[n]
        indices, times = np.asarray(block["samples"]), np.asarray(block["times"])
        if np.min(indices)<0 or np.max(abs((indices-indices[0])/rate - (times-times[0])))>.1:
            raise Unusable("list_sample_clock")
        anchor = int(indices[pos-1])
        windows = [(-.65,.1)] + ([(-1.25,-.75)] if query else [])
        for j,(lo,hi) in enumerate(windows):
            baseline, probe = epoch.windows(anchor+round(lo*rate),anchor+round(hi*rate),round(.5*rate))
            for wave in (baseline,probe):
                saturated = (wave<=epoch.low[:,None]) | (wave>=epoch.high[:,None])
                masks.append((wave.max(axis=1)>wave.min(axis=1)) & (saturated.mean(axis=1)<=.01))
            (pre if j else post).append(power_change(baseline.astype(float),probe.astype(float),rate))
    good = np.logical_and.reduce(masks)
    index = {ids[name]:i for i,name in enumerate(epoch.labels) if good[i]}
    return index, np.array(post), np.array(pre)


def question(source, query):
    i, templates, _ = source
    j, post, pre = query
    leads = sorted(i.keys() & j.keys())
    if len(leads) < 4:
        raise Unusable("too_few_shared_channels")
    a, b = [i[ch] for ch in leads], [j[ch] for ch in leads]
    def scores(epochs):
        return [[round(cosine(target[b],template[a]),12) for template in templates] for target in epochs]
    return dict(channels=len(leads), post=scores(post), pre=scores(pre))


def prepare_person(repo,tree,versions,cache,person,sessions,old):
    first,second = sorted(sessions)[:2]
    relevant = {first,second}
    if old:
        relevant.update((old[0],old[2]))
    data = {s:study_lists(repo,person,s,sessions[s]) for s in relevant}
    earlier,later = data[first][0],data[second][0]
    exclude = defaultdict(set)
    words = set()
    if old:
        s,n,t,m,a,b,_ = old
        exclude[s].add(n)
        exclude[t].add(m)
        words.update((a,b))
    old_sequences = {tuple(block["words"]) for block in earlier.values()}
    repeated = {n for n,block in later.items() if tuple(block["words"]) in old_sequences}
    trials = select_balanced(person,unique_occurrences(earlier,exclude[first],words),
                             unique_occurrences(later,exclude[second] | repeated,words))
    panels = [("balanced",first,second,trials)]
    if old:
        def locations(session, number):
            block = data[session][0][number]
            return {w:(number,block["words"].index(w)+1,block["language"]) for w in (a,b)}
        panels.append(("original",s,t,[package(a,b,locations(s,n),locations(t,m))]))

    readers, rows = {}, []
    for group,reference,test,items in panels:
        row = dict(person=person, group=group, sessions=[reference,test], items=items)
        try:
            if not items:
                raise Unusable("no_balanced_questions")
            for session in (reference,test):
                if session not in readers:
                    readers[session] = session_reader(repo,tree,versions,cache,person,session)
            values = [question(patterns(readers[reference], *data[reference], item["source"], False),
                               patterns(readers[test], *data[test], item["query"], True)) for item in items]
        except Unusable as err:
            row["status"] = str(err)
        else:
            row.update(values=values,status="usable")
        rows.append(row)
    receipts = {}
    for s,(epoch,_,_) in readers.items():
        if epoch.source.parts:
            receipts[str(s)] = dict(spec=epoch.source.spec,parts=epoch.source.parts)
    return dict(rows=rows,receipts=receipts)


def prepare(repo, plan_path, cache, workers):
    plan = json.loads(plan_path.read_bytes())
    old_lock = json.loads((DOCS/"fr-within-order-lock.json").read_bytes())
    if digest(json_bytes(plan)) != old_lock["plan_sha256"]:
        raise ValueError("Previous behavioral question set differs from commitment")
    sources = repeated_sources(repo)
    tree = blob_index(repo,REV)
    versions = {k.split("/")[-1]:v for k,v in blob_index(repo,ANNEX_REV).items() if k.endswith(".edf.log.rmet")}
    def run(p):
        return prepare_person(repo,tree,versions,cache,p,sources[p],plan["selected"].get(p))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run,sorted(sources)))


def seal(records):
    panels = defaultdict(Counter)
    scheduled = []
    channels = defaultdict(list)
    parts = set()
    for entry in records:
        for receipt in entry["receipts"].values():
            parts.update((receipt["spec"]["annex"], key) for key in receipt["parts"])
        for r in entry["rows"]:
            panels[r["group"]][r["status"]] += 1
            if r["status"] == "usable":
                channels[r["group"]].extend(v["channels"] for v in r["values"])
            if r["items"]:
                scheduled.append([r["person"],r["group"],r["sessions"],r["items"]])
    return dict(revision=REV,annex_revision=ANNEX_REV,coverage={k:dict(v) for k,v in panels.items()},
                channel_range={group:[min(v),max(v)] for group,v in channels.items()},
                unique_edf_ranges=len(parts),
                edf_range_bytes=sum(int(stop)-int(start)+1 for _,key in parts for start,stop in [key.split("-")]),
                questions_sha256=digest(json_bytes(scheduled)),ledger_sha256=digest(json_bytes(records)))


def win(value):
    return .5 if abs(value)<=1e-10 else float(value>0)


def credit(matrix, answers):
    m = np.asarray(matrix)
    independent = np.mean([win(m[i,k]-m[i,1-k]) for i,k in enumerate(answers)])
    assigned = win(sum(m[i,k]-m[i,1-k] for i,k in enumerate(answers)))
    return float(independent), assigned


def comparison(deltas):
    wins = sum(d>0 for d in deltas)
    losses = sum(d<0 for d in deltas)
    p = float(binomtest(wins,wins+losses,alternative="greater").pvalue) if wins+losses else 1.
    return dict(wins=wins,losses=losses,ties=len(deltas)-wins-losses,p=p,
                difference=float(np.mean(deltas)) if deltas else None)


def measures(rows):
    post, control, assignment, order = [],[],[],[]
    queries = 0
    for row in rows:
        a,b,c,d = [],[],[],[]
        for item,val in zip(row["items"],row["values"]):
            answers = item["answers"]
            score,paired = credit(val["post"],answers)
            a.append(score)
            b.append(credit(val["pre"],answers)[0])
            c.append(paired)
            d.append(sum(k==i for i,k in enumerate(answers))/2)
            queries += len(answers)
        post.append(float(np.mean(a)))
        control.append(float(np.mean(b)))
        assignment.append(float(np.mean(c)))
        order.append(float(np.mean(d)))
    def totals(values):
        return dict(accuracy=float(np.mean(values)) if values else None,
                    correct_equivalent=float(sum(values)*queries/len(values)) if values else 0)
    return dict(people=len(rows),queries=queries,visible=totals(post),displaced=totals(control),
                forced_assignment=totals(assignment),chronological_order=totals(order),
                vs_half=comparison([v-.5 for v in post]),vs_displaced=comparison([x-y for x,y in zip(post,control)]))


def evaluate(records):
    panels = defaultdict(list)
    for entry in records:
        for row in entry["rows"]:
            if row["status"]=="usable":
                panels[row["group"]].append(row)
    primary = measures(panels["balanced"])
    original = measures(panels["original"])
    supported = primary["people"]>=20 and all(primary[k]["difference"]>0 and primary[k]["p"]<=.05
                                              for k in ("vs_half","vs_displaced"))
    return dict(balanced=primary,original=original,supported=supported,
                overlapping_people=len({r["person"] for r in panels["original"]} & {r["person"] for r in panels["balanced"]}))


def repeat_inventory(repo):
    """Count potential independent repeats from the study log, without reading waveforms."""
    tree = blob_index(repo, REV)
    sources = repeated_sources(repo)
    within_people = three_visit_people = triple_count = 0
    for person, sessions in sources.items():
        seen_lists = set()
        words_by_visit = {}
        within_session = False
        for session, blob in sorted(sessions.items()):
            stem = prefix(person, session) + "_acq-bipolar"
            if not all(stem + suffix in tree for suffix in ("_ieeg.edf", "_ieeg.json", "_channels.tsv")):
                continue
            lists, reset = study_lists(repo, person, session, blob)
            if reset:
                continue
            counts = Counter()
            for _, block in sorted(lists.items()):
                sequence = tuple(block["words"])
                if sequence in seen_lists:
                    continue
                seen_lists.add(sequence)
                counts.update((block["language"], w) for w in sequence)
            repeated = Counter(lang for (lang, _), n in counts.items() if n >= 2)
            within_session |= any(n >= 2 for n in repeated.values())
            if counts:
                words_by_visit[session] = set(counts)
        within_people += int(within_session)
        triples = 0
        for a, b, c in combinations(words_by_visit.values(), 3):
            shared = Counter(lang for lang, _ in a & b & c)
            triples += int(any(n >= 2 for n in shared.values()))
        three_visit_people += int(triples > 0)
        triple_count += triples
    return dict(revision=REV, people_searched=len(sources), people_with_two_repeat_words_in_a_session=within_people,
                people_with_two_words_in_three_sessions=three_visit_people, session_triples=triple_count)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    inventory=sub.add_parser("inventory")
    inventory.add_argument("repo",type=Path)
    build=sub.add_parser("prepare")
    for arg in ("repo","old_plan","cache","ledger"):
        build.add_argument(arg,type=Path)
    build.add_argument("--workers",type=int,default=8)
    score=sub.add_parser("score")
    score.add_argument("ledger",type=Path)
    score.add_argument("lock",type=Path)
    args=parser.parse_args()
    if args.action=="inventory":
        result=repeat_inventory(args.repo)
    elif args.action=="prepare":
        records=prepare(args.repo,args.old_plan,args.cache,args.workers)
        result=seal(records)
        args.ledger.write_bytes(json_bytes(records))
    else:
        records=json.loads(args.ledger.read_bytes())
        if seal(records)!=json.loads(args.lock.read_bytes()):
            raise ValueError("Feature ledger differs from commitment")
        result=evaluate(records)
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=="__main__":
    main()
