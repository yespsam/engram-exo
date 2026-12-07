"""Screen the previous session for the exact word spoken in each later intrusion."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from tools import pal_confirm as confirm
from tools import pal_dyad as dyad
from tools import pal_expanded as expanded
from tools import pal_report as pal


def screen(first_data, expanded_data, confirm_data, second_data):
    records, design = dyad.enroll(second_data)
    if dyad.digest(design) != dyad.digest(json.loads(dyad.DESIGN.read_text())):
        raise ValueError("Second-session reports changed")
    details = {}
    for p, trials in records.items():
        if p in pal.PEOPLE:
            cache, sources = first_data, pal.SOURCES
        elif p in expanded.NEW:
            cache, sources = expanded_data, expanded.SOURCES
        else:
            cache, sources = confirm_data, confirm.SOURCES
        rows = pal.tsv(expanded.source(cache, p, "events.tsv", sources))
        meta = json.loads(expanded.source(cache, p, "acq-bipolar_ieeg.json", sources).read_text())
        omitted = expanded.outside_recording(rows, meta["SamplingFrequency"], meta["RecordingDuration"])
        contexts = defaultdict(set)
        for n, study, queries, _ in pal.phase_rows(rows):
            if n in omitted or len(study)!=6 or len(queries)!=6:
                continue
            for i, row in enumerate(study):
                a, b = row["study_1"], row["study_2"]
                contexts[a].add((i,b))
                contexts[b].add((i,a))
        second = pal.tsv(expanded.source(second_data, p, "events.tsv", dyad.SOURCES, session=1))
        words = {}
        pairs = {}
        for n, study, _, speech in pal.phase_rows(second):
            pairs[n] = [(r["study_1"],r["study_2"]) for r in study]
            for row in speech:
                words.setdefault((n, int(row["probepos"])-1), row["resp_word"])
        counts = Counter(intrusions=0, seen=0, seen_elsewhere=0, new_partner_and_position=0)
        for t in trials:
            if t.cue != t.said:
                word = words[t.number,t.query]
                a,b = pairs[t.number][t.said]
                if word not in (a,b):
                    raise ValueError("Reported word and enrolled pair disagree")
                partner = b if a == word else a
                earlier = contexts[word]
                counts["intrusions"] += 1
                counts["seen"] += bool(earlier)
                counts["seen_elsewhere"] += any(i != t.said for i, _ in earlier)
                counts["new_partner_and_position"] += any(i != t.said and w != partner for i,w in earlier)
        details[p] = dict(counts)
    total = {k:sum(v[k] for v in details.values()) for k in ("intrusions","seen","seen_elsewhere","new_partner_and_position")}
    return dict(totals=total, people_with_other_position=sum(v["seen_elsewhere"]>0 for v in details.values()),
                people_with_new_context=sum(v["new_partner_and_position"]>0 for v in details.values()),
                participants=details)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("first_data","expanded_data","confirm_data","second_data"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    print(json.dumps(screen(**vars(args)), indent=2, sort_keys=True))
