"""Decode a reported word from encoding templates in the participant's previous session."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, asdict
import io
import json
from pathlib import Path

import numpy as np

from tools import pal_confirm as confirm
from tools import pal_dyad as dyad
from tools import pal_expanded as expanded
from tools import pal_report as pal
from tools.wave_archive import read_nor

DESIGN = pal.DOCS / "pal-crossword-design.json"


@dataclass
class Candidate:
    word: str
    position: int
    side: int
    occurrences: list


@dataclass
class Item:
    number: int
    query: int
    delay_bin: int
    cue_side: int
    target: str
    candidates: list
    controls: list


def first_sources(person):
    if person in pal.PEOPLE:
        return pal.SOURCES
    return expanded.SOURCES if person in expanded.NEW else confirm.SOURCES


def inputs(root, person, session):
    src = dyad.SOURCES if session else first_sources(person)
    def get(suffix):
        return expanded.source(root/"data", person, suffix, src, session=session)
    events = pal.tsv(get("events.tsv"))
    meta = json.loads(get("acq-bipolar_ieeg.json").read_text())
    omitted = expanded.outside_recording(events, meta["SamplingFrequency"], meta["RecordingDuration"])
    phases = {n:(ss,q,r) for n,ss,q,r in pal.phase_rows(events)
              if n not in omitted and len(ss)==6 and len(q)==6}
    channels = [(c["name"],c["type"],c["units"],c["reference"])
                for c in pal.tsv(get("acq-bipolar_channels.tsv"))
                if c["type"] in ("ECOG","SEEG") and c.get("status") != "bad"]
    if len({c[0] for c in channels}) != len(channels):
        raise ValueError(f"Duplicate channel name: {person}, session {session}")
    return phases, channels


def align(old, new):
    index = {entry:i for i,entry in enumerate(new)}
    common = [(i,index[c]) for i,c in enumerate(old) if c in index]
    return ([i for i,_ in common], [j for _,j in common])


def options(pairs, cue, previous):
    vocabulary = {word for pair in pairs for word in pair}
    answer = []
    for pos, pair in enumerate(pairs):
        if pos == cue:
            continue
        for side, word in enumerate(pair):
            refs = [(n,i) for n,i,partner in previous[word] if i != pos and partner not in vocabulary]
            if refs:
                answer.append(Candidate(word,pos,side,refs))
    return answer


def enroll_person(root, person, records):
    first,old = inputs(root,person,0)
    second,new = inputs(root,person,1)
    channels = align(old,new)
    prior = defaultdict(list)
    for n,(studies,_,_) in first.items():
        for i,row in enumerate(studies):
            a,b = row["study_1"],row["study_2"]
            prior[a].append((n,i,b))
            prior[b].append((n,i,a))
    items = []
    counts = Counter(intrusions=0, missing_target=0, too_few_candidates=0, no_channels=0)
    for t in records:
        if t.said == t.cue:
            continue
        counts["intrusions"] += 1
        studies,queries,speech = second[t.number]
        pairs = [(s["study_1"],s["study_2"]) for s in studies]
        cue_side = pairs[t.cue].index(queries[t.query]["probe_word"])
        candidates = options(pairs,t.cue,prior)
        controls = [(other.number,other.query) for other in records if other.number!=t.number
                    and other.query==t.query and other.bin==t.bin]
        target = next(r["resp_word"] for r in speech if int(r["probepos"])-1==t.query)
        if target not in pairs[t.said]:
            raise ValueError(f"First report and enrolled position disagree: {person}")
        if not channels[0]:
            counts["no_channels"] += 1
        elif target not in {c.word for c in candidates}:
            counts["missing_target"] += 1
        elif len(candidates)<2:
            counts["too_few_candidates"] += 1
        else:
            items.append(Item(t.number,t.query,t.bin,cue_side,target,candidates,controls))
    return items, channels, counts


def file_for(root, p, session):
    return root/str(session)/(p+"-voice.nor")


def partner_index(item):
    target = next(c for c in item.candidates if c.word==item.target)
    return next((i for i,c in enumerate(item.candidates)
                 if c.position==target.position and c.word!=target.word), None)


def prepare(root):
    records, old_design = dyad.enroll(root/"data")
    if dyad.digest(old_design) != dyad.digest(json.loads(dyad.DESIGN.read_text())):
        raise ValueError("Prior behavioral enrollment differs")
    newer = json.loads(dyad.BANKS.read_text())
    first_ledgers = {**json.loads(expanded.LEDGER.read_text()), **json.loads(confirm.LEDGER.read_text())}
    tasks = {}
    design = {}
    for p,rows in records.items():
        items,channels,counts = enroll_person(root,p,rows)
        tasks[p] = items,channels
        entry = dict(counts, n=len(items), common_channels=len(channels[0]),
                     paired_words=sum(partner_index(t) is not None for t in items),
                     with_control=sum(bool(t.controls) for t in items),
                     candidate_sizes=dict(Counter(str(len(t.candidates)) for t in items)),
                     word_count=len({t.target for t in items}),
                     item_sha256=dyad.digest([asdict(t) for t in items]),
                     alignment_sha256=dyad.digest(channels))
        if items:
            hashes = [pal.common.fingerprint(file_for(root,p,s)) for s in (0,1)]
            if hashes[1] != newer[p]["voice"] or (p in first_ledgers and hashes[0]!=first_ledgers[p]["voice"]):
                raise ValueError(f"Source image changed for {p}")
            entry["voice_banks"] = hashes
        design[p] = entry
    return tasks, design


def load_features(path, person, session, columns):
    with np.load(io.BytesIO(read_nor(path.read_bytes())),allow_pickle=False) as bank:
        if (int(bank["version"])!=2 or str(bank["person"])!=person or str(bank["mode"])!="voice"
                or int(bank.get("session",0))!=session):
            raise ValueError("Unexpected session or archive")
        names = bank["lists"].tolist()
        values = np.take(bank["values"],columns,axis=3).astype(float)
        valid = bank["voice_valid"]
    values = values.reshape(len(names),2,6,-1)
    study = values[:,0].reshape(-1,values.shape[-1])
    return dict(index={n:i for i,n in enumerate(names)}, values=values, mean=study.mean(axis=0),
                scale=study.std(axis=0), valid=valid)


def standardize(bank, phase, use):
    return (bank["values"][:,phase][:,:,use]-bank["mean"][use])/bank["scale"][use]


def clock_choices(item, prior):
    values = np.array([prior[item.delay_bin,item.query,c.position] for c in item.candidates])
    leaders = values.max()-values <= 1e-12
    expected_side = np.array([c.side != item.cue_side for c in item.candidates])
    preferred = leaders & expected_side
    return (preferred if preferred.any() else leaders).astype(float)


def aligned_banks(root, p, channels):
    old,new = [load_features(file_for(root,p,s),p,s,channels[s]) for s in (0,1)]
    use = (old["scale"]>1e-8) & (new["scale"]>1e-8)
    if use.sum()<2:
        raise ValueError(f"Insufficient nonconstant features: {p}")
    return old,new,use


def word_templates(item, first_index, study):
    return np.stack([np.mean([study[first_index[n],i] for n,i in c.occurrences],axis=0)
                     for c in item.candidates])


def evaluate_person(root, p, items, channels, prior):
    old,new,use = aligned_banks(root,p,channels)
    study = standardize(old,0,use)
    recall = standardize(new,1,use)
    results = []
    for t in items:
        templates = word_templates(t,old["index"],study)
        queries = [(new["index"][n],j) for n,j in [(t.number,t.query),*t.controls]]
        if not all(new["valid"][i,j] for i,j in queries):
            raise ValueError("Missing speech window")
        neural = pal.common.correlations(np.stack([recall[i,j] for i,j in queries]),templates)
        target = next(i for i,c in enumerate(t.candidates) if c.word==t.target)
        hit = lambda row: float(pal.first_credit(row,target))
        scores = dict(neural=hit(neural[0]), chance=1/len(templates), clock=hit(clock_choices(t,prior)))
        if t.controls:
            scores["other_list"] = float(np.mean([hit(v) for v in neural[1:]]))
        partner = partner_index(t)
        if partner is not None:
            scores["within_pair"] = float(pal.credits(neural[0,target]-neural[0,partner]))
        results.append((t.target,scores))
    return results


def summarize(people, method, comparator):
    subjects = []
    total = score = control = 0
    distinct = 0
    for rows in people.values():
        words = defaultdict(list)
        for word, record in rows:
            if method not in record or comparator not in record:
                continue
            words[word].append((record[method],record[comparator]))
            total += 1
            score += record[method]
            control += record[comparator]
        if words:
            distinct += len(words)
            subjects.append(np.mean([np.mean(v,axis=0) for v in words.values()],axis=0))
    if not subjects:
        raise ValueError("Empty comparison")
    observed = np.asarray(subjects)
    return dict(trials=total,people=len(subjects),person_words=distinct,hits=score,reference_hits=control,
                balanced=observed[:,0].mean(),reference_balanced=observed[:,1].mean(),
                sign=confirm.exact((observed[:,0]-observed[:,1]).tolist()))


def presentation_check(root, tasks):
    groups = {}
    for p,(items,channels) in tasks.items():
        if not items:
            continue
        old,new,use = aligned_banks(root,p,channels)
        study = standardize(old,0,use)
        shown = standardize(new,0,use)
        recall = standardize(new,1,use)
        rows = []
        for t in items:
            # Only the target among the retained candidates was on screen at encoding.
            partner = partner_index(t)
            candidates = [i for i in range(len(t.candidates)) if i != partner]
            target = next(i for i,c in enumerate(t.candidates) if c.word == t.target)
            truth = candidates.index(target)
            if len(candidates)<2:
                continue
            n = new["index"][t.number]
            if not new["valid"][n,t.query]:
                raise ValueError("Missing speech window")
            features = np.stack([shown[n,t.candidates[target].position],recall[n,t.query]])
            templates = word_templates(t,old["index"],study)[candidates]
            visible,voice = pal.common.correlations(features,templates)
            rows.append((t.target,dict(visible=float(pal.first_credit(visible,truth)),
                                       voice=float(pal.first_credit(voice,truth)),
                                       chance=1/len(templates))))
        groups[p] = rows
    return dict(visible_vs_chance=summarize(groups,"visible","chance"),
                speech_vs_chance=summarize(groups,"voice","chance"),
                visible_vs_speech=summarize(groups,"visible","voice"))


def evaluate(root, *, presentation=False):
    tasks, design = prepare(root)
    if design != json.loads(DESIGN.read_text()):
        raise ValueError("Frozen enrollment or feature inputs changed")
    if presentation:
        return presentation_check(root,tasks)
    prior = np.asarray(json.loads(expanded.MODEL.read_text())["clocks"]["error"])
    groups = {p:evaluate_person(root,p,items,channels,prior) for p,(items,channels) in tasks.items() if items}
    for rows in groups.values():
        for _,record in rows:
            record["half"] = .5
    main = {key:summarize(groups,"neural",key) for key in ("chance","clock","other_list")}
    within = summarize(groups,"within_pair","half")
    comparisons = [*main.values(),within]
    passed = all(v["hits"]>v["reference_hits"] and v["balanced"]>v["reference_balanced"]
                 and v["sign"]["p"]<=.05 for v in comparisons)
    details = {p:[dict(number=t.number,query=t.query,**scores) for t,(_,scores) in zip(tasks[p][0],rows)]
               for p,rows in groups.items()}
    return dict(main=main,within_pair=within,passed=bool(passed),by_participant=details)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("enroll","score","presentation"))
    parser.add_argument("inputs",type=Path)
    args = parser.parse_args()
    output = prepare(args.inputs)[1] if args.action=="enroll" else evaluate(args.inputs,presentation=args.action=="presentation")
    print(json.dumps(output,sort_keys=True,indent=2))
