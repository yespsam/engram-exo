"""Cross-session identification of a single visually presented PAL1 recall cue."""
import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
import json
from pathlib import Path

import numpy as np

from tools import pal_crossword as cross
from tools import pal_dyad as dyad
from tools import pal_expanded as expanded
from tools import pal_report as pal

DESIGN = pal.DOCS / "pal-single-design.json"
LEDGER = pal.DOCS / "pal-single-banks.json"


@dataclass(frozen=True)
class Probe:
    number: int
    query: int
    position: int
    side: int
    word: str
    partner: str
    onset: int
    delay_us: int

    @property
    def bin(self):
        return int(self.delay_us >= 2_000_000) + int(self.delay_us >= 3_000_000)


THIRD_SOURCES = pal.SOURCES.with_name("pal-tie-confirm-sources.json")


def sources(p, session):
    if session == 0:
        return cross.first_sources(p)
    if session == 1:
        return dyad.SOURCES
    if session == 2:
        return THIRD_SOURCES
    raise ValueError(f"Unsupported PAL1 session: {session}")


class AmbiguousClock(ValueError):
    """The behavioral clock goes forward while valid raw samples go backward."""


def verify_clock(events):
    cues = sorted((r for r in events if r["trial_type"] in ("TEST_PROBE","PROBE_START")
                   and int(r["list"])>0 and int(r["sample"])>=0),key=lambda r:float(r["onset"]))
    if any(int(b["sample"])<=int(a["sample"]) and float(b["onset"])>float(a["onset"])
           for a,b in zip(cues,cues[1:])):
        raise AmbiguousClock("Prompt sample indices restart across the session")


def collect(data, person, session):
    source = sources(person,session)
    def path(suffix):
        return expanded.source(data,person,suffix,source,session=session)
    meta = json.loads(path("acq-bipolar_ieeg.json").read_text())
    fs = meta["SamplingFrequency"]
    events = pal.tsv(path("events.tsv"))
    verify_clock(events)
    channels = pal.tsv(path("acq-bipolar_channels.tsv"))
    used = [(r["name"],r["type"],r["units"],r["reference"]) for r in channels
            if r["type"] in ("ECOG","SEEG") and r.get("status")!="bad"]
    if len(set(r[0] for r in used)) != len(used):
        raise ValueError("Duplicate bipolar derivation")
    trials, lists = [], {}
    for n,study,queries,speech in pal.phase_rows(events):
        if len(study)!=6 or len(queries)!=6:
            continue
        pairs = [(r["study_1"],r["study_2"]) for r in study]
        words = [w for pair in pairs for w in pair]
        if len(set(words))!=12 or any(w in ("","n/a") for w in words):
            continue
        if [int(r["serialpos"]) for r in study]!=list(range(1,7)):
            raise ValueError("Study order differs from sample order")
        lists[n] = pairs
        positions = []
        for j,q in enumerate(queries):
            word = q["probe_word"]
            pos,side = divmod(words.index(word),2)
            if int(q["probepos"])!=j+1 or int(q["serialpos"])!=pos+1:
                raise ValueError("Cue position differs from event table")
            positions.append(pos)
            onset = int(q["sample"])
            if float(q["duration"])<.75 or onset-round(.75*fs)<0 or onset+round(.75*fs)>int(fs*meta["RecordingDuration"]):
                continue
            assigned = [r for r in speech if int(r["probepos"])==j+1]
            if not assigned:
                continue
            first = assigned[0]
            delay = (int(first["sample"])-onset)/fs
            rt = float(first["response_time"])
            if not (1<=min(delay,rt) and delay<=5.05 and abs(delay-rt)<=.05):
                continue
            if j<5 and int(first["sample"])>=int(queries[j+1]["sample"]):
                continue
            trials.append(Probe(n,j,pos,side,word,pairs[pos][1-side],onset,round(1e6*delay)))
        if sorted(positions)!=list(range(6)):
            raise ValueError("Repeated cue position within list")
    return trials,lists,used,fs


def make_items(old, new, lists):
    by_word = defaultdict(list)
    for i,t in enumerate(old):
        by_word[t.word].append(i)
    items = []
    counts = Counter(missing_target=0,one_candidate=0)
    for index,t in enumerate(new):
        pairs = lists[t.number]
        vocabulary = {w for pair in pairs for w in pair}
        candidates = {}
        for pos,pair in enumerate(pairs):
            for word in pair:
                refs = [i for i in by_word[word] if old[i].query!=t.query
                        and old[i].position!=pos and old[i].partner not in vocabulary]
                if refs:
                    candidates[word]=refs
        if t.word not in candidates:
            counts["missing_target"]+=1
        elif len(candidates)<2:
            counts["one_candidate"]+=1
        else:
            items.append((index,candidates))
    return items,counts


def match_pairs(old, new, items, lists):
    """Pair disjoint test trials. Both assignments use precisely the same old templates."""
    groups = defaultdict(list)
    for index,opts in items:
        t = new[index]
        groups[t.query,t.position,t.side,len(t.word),t.bin].append((index,opts[t.word]))
    edges = []
    for group in groups.values():
        for z,(i,refs_a) in enumerate(group):
            a = new[i]
            for j,refs_b in group[z+1:]:
                b = new[j]
                gap = abs(a.delay_us-b.delay_us)
                if a.number==b.number or a.word==b.word or gap>250_000:
                    continue
                blocked = {w for n in (a.number,b.number) for pair in lists[n] for w in pair}
                ref_a = [k for k in refs_a if old[k].partner not in blocked]
                ref_b = [k for k in refs_b if old[k].partner not in blocked]
                if ref_a and ref_b:
                    edges.append((gap,i,j,ref_a,ref_b))
    used = set()
    selected = []
    for _,i,j,aa,bb in sorted(edges):
        if i not in used and j not in used:
            selected.append((i,j,aa,bb))
            used.update((i,j))
    return selected


def enroll(data, *, test_session=1):
    test_sources = {1:dyad.SOURCES, 2:THIRD_SOURCES}[test_session]
    tasks,design = {},{}
    for p in dyad.people(test_sources):
        try:
            old,_,old_ch,_ = collect(data,p,0)
            new,lists,new_ch,_ = collect(data,p,test_session)
        except AmbiguousClock:
            design[p] = dict(eligible=0,reason="ambiguous_sample_clock")
            continue
        aligned = cross.align(old_ch,new_ch)
        if not aligned[0]:
            raise ValueError(f"No common derivation for {p}")
        items,excluded = make_items(old,new,lists)
        pairs = match_pairs(old,new,items,lists)
        tasks[p] = old,new,lists,aligned,items,pairs
        design[p] = dict(old=len(old),new=len(new),eligible=len(items),controlled_pairs=len(pairs),
                         candidates=dict(Counter(str(len(opts)) for _,opts in items)),
                         person_words=len({new[i].word for i,_ in items}),common_channels=len(aligned[0]),
                         excluded=dict(excluded),old_sha256=dyad.digest([asdict(t) for t in old]),
                         new_sha256=dyad.digest([asdict(t) for t in new]),items_sha256=dyad.digest(items),
                         pairs_sha256=dyad.digest(pairs),channels_sha256=dyad.digest([old_ch,new_ch,aligned]))
    return tasks,design


def standardized(features, aligned):
    matrices = [array[:,cols,:].astype(float).reshape(len(array),-1)
                for array,cols in zip(features,aligned)]
    spreads = [x.std(axis=0) for x in matrices]
    keep = (spreads[0]>1e-8) & (spreads[1]>1e-8)
    if keep.sum()<2:
        raise ValueError("Too few varying aligned cue features")
    return [(x[:,keep]-x[:,keep].mean(axis=0))/sd[keep] for x,sd in zip(matrices,spreads)]


def template_scores(training,observations,refs):
    patterns = np.stack([training[indices].mean(axis=0) for indices in refs])
    return pal.common.correlations(observations,patterns)


def position_counts(old):
    freq = np.ones((6,3,6,2))
    for t in old:
        freq[t.query,t.bin,t.position,t.side] += 1
    return freq


def position_rule(freq, pairs, trial, names):
    side_pos = {word:(pos,side) for pos,pair in enumerate(pairs) for side,word in enumerate(pair)}
    return np.array([freq[trial.query,trial.bin][side_pos[name]] for name in names])


def score_person(task, signals):
    old,new,lists,aligned,items,pairs = task
    arrays = {m:standardized([a[m] for a in signals],aligned) for m in ("erp","band")}
    freq = position_counts(old)
    groups = defaultdict(list)
    for i,t in enumerate(new):
        groups[t.query,t.bin].append(i)
    decisions = []
    tie_rows = []
    for i,options in items:
        t = new[i]
        names = list(options)
        target = names.index(t.word)
        rule = position_rule(freq,lists[t.number],t,names)
        wrong = [k for k in groups[t.query,t.bin] if new[k].number!=t.number]
        start,stop = arrays["erp"]
        scores = template_scores(start,stop[[i]+wrong],options.values())
        early = float(pal.first_credit(scores[0],target))
        trial = dict(erp=early,chance=1/len(names),position=float(pal.first_credit(rule,target)))
        if wrong:
            trial["other_list"] = float(np.mean([pal.first_credit(z,target) for z in scores[1:]]))
        leaders = rule == rule.max()
        if leaders.sum()>1:
            alternatives = np.where(leaders,scores,-np.inf)
            tied_result = dict(neural=float(pal.first_credit(alternatives[0],target)),
                               position=trial["position"])
            if wrong:
                tied_result["other_list"] = float(np.mean([pal.first_credit(z,target) for z in alternatives[1:]]))
            tie_rows.append((t.word,tied_result))
        start,stop = arrays["band"]
        freq_scores = template_scores(start,stop[[i]],options.values())
        trial["band"] = float(pal.first_credit(freq_scores[0],target))
        decisions.append((t.word,trial))
    matched = []
    for i,j,a,b in pairs:
        result = {"chance":.5}
        for method,(train,test) in arrays.items():
            sim = template_scores(train,test[[i,j]],[a,b])
            margin = (sim[0,0]-sim[0,1])+(sim[1,1]-sim[1,0])
            result[method] = float(pal.credits(margin))
        matched.append((f"{i}/{j}",result))
    return decisions,matched,tie_rows


def expected_path(root,p,session):
    return root/"banks"/f"{p}-{session}.nor"


def freeze(root, design, *, test_session=1):
    return {p:[pal.common.fingerprint(expected_path(root,p,s)) for s in (0,test_session)]
            for p,v in design.items() if v["eligible"]}


def run(root, *, ties=False):
    from tools.pal_single_signal import unpack
    tasks,design = enroll(root/"data")
    if design!=json.loads(DESIGN.read_text()):
        raise ValueError("Frozen single-word enrollment changed")
    if freeze(root,design)!=json.loads(LEDGER.read_text()):
        raise ValueError("Frozen single-word features changed")
    main,pairwise,persons,tied = {},{},{},{}
    for p,task in tasks.items():
        if not task[4]:
            continue
        signals = []
        for session in (0,1):
            trials,_,channels,_ = collect(root/"data",p,session)
            signals.append(unpack(expected_path(root,p,session),p,session,trials,channels))
        rows,pairs,tied[p] = score_person(task,signals)
        main[p],pairwise[p] = rows,pairs
        persons[p] = dict(n=len(rows),erp=sum(x["erp"] for _,x in rows),band=sum(x["band"] for _,x in rows),
                          pairs=len(pairs),paired_erp=sum(x["erp"] for _,x in pairs),
                          decisions_sha256=dyad.digest([rows,pairs]))
    if ties:
        tied_summary = {k:cross.summarize(tied,"neural",k) for k in ("position","other_list")}
        original = sum(score["position"] for group in main.values() for _,score in group)
        improvement = tied_summary["position"]["hits"] - tied_summary["position"]["reference_hits"]
        return dict(tied=tied_summary,original=original,combined=original+improvement,
                    n=sum(map(len,main.values())))
    comparisons = {k:cross.summarize(main,"erp",k) for k in ("chance","position","other_list","band")}
    pairs = {k:cross.summarize(pairwise,k,"chance") for k in ("erp","band")}
    required = [comparisons[k] for k in ("chance","position","other_list")]+[pairs["erp"]]
    passed = all(r["hits"]>r["reference_hits"] and r["balanced"]>r["reference_balanced"]
                 and r["sign"]["p"]<=.05 for r in required)
    return dict(main=comparisons,pairs=pairs,participants=persons,passed=bool(passed))


def cli():
    from tools.pal_single_signal import seal
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="action",required=True)
    for name in ("enroll","seal","freeze","score","ties"):
        sub = verbs.add_parser(name)
        sub.add_argument("root",type=Path,help="Directory containing data/ and banks/")
        if name=="seal":
            sub.add_argument("edf_dir",type=Path)
            sub.add_argument("person",choices=dyad.people(dyad.SOURCES))
            sub.add_argument("session",type=int,choices=(0,1))
    args = parser.parse_args()
    if args.action=="seal":
        s,p = args.session,args.person
        trials,_,channels,fs = collect(args.root/"data",p,s)
        edf = expanded.source(args.edf_dir,p,"acq-bipolar_ieeg.edf",sources(p,s),session=s)
        output = seal(edf,expected_path(args.root,p,s),p,s,trials,channels,fs)
    elif args.action=="enroll":
        output = enroll(args.root/"data")[1]
    elif args.action=="freeze":
        output = freeze(args.root,json.loads(DESIGN.read_text()))
    else:
        output = run(args.root,ties=args.action=="ties")
    print(json.dumps(output,sort_keys=True,indent=2))


if __name__=="__main__":
    cli()
