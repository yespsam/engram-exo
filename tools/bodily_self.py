"""Summarize paired ownership and location reports in Guterstam et al., experiment 5."""
import argparse
import hashlib
import json
from io import BytesIO
from pathlib import Path


DIGEST = "b696e979b25f826c00360debfa044fef60a7ac1c32caa96927db29141dd144b7"
SHEET = "Fig 7 (exp 5, questionnaire)"
VIEWS = ("1PP-1PP", "1PP-1PP-3PP", "3PP only")
CONDITIONS = [f"{timing} + {view}" for view in VIEWS for timing in ("SS", "AA")]
IDS = set(range(1, 31))


def read_conditions(rows):
    header = next(rows)
    if tuple(header) != ("Participant / Condition", "S1", "S2", "S3", "S4"):
        raise ValueError("Unexpected questionnaire columns")
    records = {}
    current = None
    for label, location, _, _, ownership in rows:
        if label in CONDITIONS:
            if label in records:
                raise ValueError(f"Duplicate condition {label}")
            current = records[label] = {}
        elif label == "Mean":
            current = None
        else:
            if current is None or type(label) is not int or label not in IDS or label in current:
                raise ValueError(f"Unexpected or duplicate participant {label}")
            if any(type(x) is not int or not -3 <= x <= 3 for x in (ownership, location)):
                raise ValueError(f"Invalid or missing response from participant {label}")
            current[label] = (ownership, location)
    if set(records) != set(CONDITIONS) or any(set(group) != IDS for group in records.values()):
        raise ValueError("Incomplete condition or participant coverage")
    return records


def endorsement(group, minimum):
    counts = {"both": 0, "ownership_only": 0, "location_only": 0, "neither": 0}
    for ownership, location in group.values():
        if ownership >= minimum:
            category = "both" if location >= minimum else "ownership_only"
        else:
            category = "location_only" if location >= minimum else "neither"
        counts[category] += 1
    return counts


def summarize(records):
    result = {}
    for name in CONDITIONS:
        group = records[name]
        result[name] = dict(people=len(group), positive=endorsement(group, 1),
                            at_least_two=endorsement(group, 2),
                            positive_ownership_with_neutral_location=sum(
                                own > 0 and loc == 0 for own, loc in group.values()),
                            positive_ownership_with_negative_location=sum(
                                own > 0 and loc < 0 for own, loc in group.values()))
    shifts = {}
    for view in VIEWS:
        sync, asynchronous = records[f"SS + {view}"], records[f"AA + {view}"]
        shifts[view] = {}
        for column, item in enumerate(("ownership", "location")):
            diffs = [sync[i][column] - asynchronous[i][column] for i in sorted(sync)]
            shifts[view][item] = dict(higher=sum(x > 0 for x in diffs), equal=diffs.count(0),
                                      lower=sum(x < 0 for x in diffs))
    return dict(source_doi="10.6084/m9.figshare.13295768.v1", sha256=DIGEST, experiment=5,
                people=len(IDS), primary_condition=CONDITIONS[0], conditions=result,
                synchronous_compared_to_asynchronous=shifts)


def analyze(path):
    from openpyxl import load_workbook

    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Workbook differs from the public Data S1 version 1")
    book = load_workbook(BytesIO(raw), read_only=True, data_only=True)
    try:
        rows = book[SHEET].iter_rows(max_col=5, values_only=True)
        return summarize(read_conditions(rows))
    finally:
        book.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("workbook", type=Path)
    print(json.dumps(analyze(cli.parse_args().workbook), indent=2))
