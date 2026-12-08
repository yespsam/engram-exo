"""Count chronological within-session catFR1 first-recall comparisons, without EEG."""
import argparse
import csv
import io
import json
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from tools.catfr_first_category import REV, TABLE, trial
from tools.fr_neural_wave import blob_index
from tools.fr_order import git
from tools.fr_visible import prefix

DOSES = (0,1,2,4)


def coverage(questions, previous_sessions=()):
    best = {"before_layout_and_delay_match":-1,"matched":-1}
    for a,b in combinations(questions,2):
        if a["tool"]==b["tool"] or a["list"]==b["list"]:
            continue
        cutoff = min(a["study_start"],b["study_start"])
        held_words = {a["spoken"],b["spoken"]}
        earlier = [*previous_sessions, *(q for q in questions if q["recall_end"]<cutoff)]
        prior = [q for q in earlier if q["spoken"] not in held_words]
        dose = min(len({q["spoken"] for q in prior if q["tool"]==t}) for t in (0,1))
        best["before_layout_and_delay_match"] = max(dose,best["before_layout_and_delay_match"])
        if a["layout"]==b["layout"] and abs(a["delay"]-b["delay"])<=1.:
            best["matched"] = max(dose,best["matched"])
    return best


def inventory(repo):
    tree = blob_index(repo,REV)
    lex = json.loads(git(repo,"show",REV+":stimuli/semantic_categories/categories_EN.json"))
    people = defaultdict(list)
    sessions = qualifying_lists = 0
    for path,blob in tree.items():
        match = TABLE.fullmatch(path)
        if not match:
            continue
        person,session = match[1],int(match[2])
        stem = prefix(person,session,"catFR1")+"_acq-bipolar"
        if not all(stem+ext in tree for ext in ("_ieeg.edf","_ieeg.json","_channels.tsv")):
            continue
        sessions += 1
        visits = people[person]
        fs = float(json.loads(git(repo,"cat-file","blob",tree[stem+"_ieeg.json"]))["SamplingFrequency"])
        lists = defaultdict(list)
        text = git(repo,"cat-file","blob",blob).decode("utf-8-sig")
        for event in csv.DictReader(io.StringIO(text),delimiter="\t"):
            if int(event["list"])>0:
                lists[int(event["list"])].append(event)
        ticks = sorted((float(r["onset"]),int(r["sample"])) for rows in lists.values()
                       for r in rows if r["trial_type"]=="WORD" and int(r["sample"])>=0)
        if any(y>x and j<=i for (x,i),(y,j) in zip(ticks,ticks[1:])):
            continue
        questions = []
        for number,rows in lists.items():
            q = trial(rows,person,session,number,fs,lex)
            if q:
                q["study_start"] = min(float(r["onset"]) for r in rows if r["trial_type"]=="WORD")
                q["recall_end"] = next(float(r["onset"]) for r in rows if r["trial_type"]=="REC_END")
                questions.append(q)
        qualifying_lists += len(questions)
        visits.append((session,questions))
    within,combined = defaultdict(list),defaultdict(list)
    for p,visits in people.items():
        earlier = []
        for _,questions in sorted(visits):
            within[p].append(coverage(questions))
            combined[p].append(coverage(questions,earlier))
            earlier.extend(questions)
    def by_dose(records):
        return {str(d):{k:sum(any(v[k]>=d for v in visits) for visits in records.values())
                        for k in ("before_layout_and_delay_match","matched")} for d in DOSES}
    return dict(revision=REV,screened_people=len(people),screened_sessions=sessions,qualifying_lists=qualifying_lists,
                people_with_qualifying_lists=sum(any(q for _,q in visits) for visits in people.values()),
                same_visit_by_minimum_earlier_words_per_class=by_dose(within),
                including_lower_numbered_visits_by_minimum_earlier_words_per_class=by_dose(combined))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo",type=Path)
    print(json.dumps(inventory(parser.parse_args().repo),sort_keys=True,indent=2))
