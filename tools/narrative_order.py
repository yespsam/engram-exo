"""Test retelling word order on matched earlier accounts that make opposite predictions."""
import argparse
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations
from pathlib import Path

from tools.narrative_handoff import ZIP_SHA, build_cases, read_table


HALF = Fraction(1, 2)
STOP = frozenset("""
about after again also always another around because been before being both came come
could days didn does doing done down during each else even ever every everyone everything
felt finally first from getting going gone good great hadn happen happened have having here
hers herself himself into just knew know last later like little made make many more most much
myself never next once only other others ours over really said same some someone something
soon still such sure take than that their theirs them themselves then there these they things
think this those though thought through time told took upon very want wanted went were what
whatever when where whether which while whole whom will with within without would years
your yours yourself
""".split())


def tokens(story):
    return re.findall(r"[a-z]+", story.lower())


def fold(author):
    key = hashlib.sha256(("engram-order-v1/" + author).encode()).digest()
    return int.from_bytes(key[:8], "big") % 5


def single_positions(words):
    counts = Counter(words)
    return {word: i for i, word in enumerate(words) if counts[word] == 1}


def position_baseline(cases):
    by_word = defaultdict(lambda: defaultdict(list))
    for case in cases:
        words = tokens(case.original["story"])
        if len(words) < 2:
            continue
        for word, i in single_positions(words).items():
            by_word[word][case.original["WorkerId"]].append(Fraction(i, len(words) - 1))
    return {word: sum(sum(values) / len(values) for values in authors.values()) / len(authors)
            for word, authors in by_word.items() if len(authors) >= 3}


def select_pairs(record_id, original, imagined, summary, later_counts):
    shared = (original.keys() & imagined.keys()) - set(summary) - STOP
    words = sorted(word for word in shared if len(word) >= 4)
    reference_eligible = set()
    choices = {}
    for a, b in combinations(words, 2):
        old_delta = original[a] - original[b]
        foil_delta = imagined[a] - imagined[b]
        if min(abs(old_delta), abs(foil_delta)) < 5:
            continue
        mode = "conflict" if (old_delta < 0) != (foil_delta < 0) else "consensus"
        reference_eligible.add(mode)
        if later_counts[a] != 1 or later_counts[b] != 1:
            continue
        rank = hashlib.sha256(f"{record_id}/{a}/{b}".encode()).digest()
        if mode not in choices or rank < choices[mode][0]:
            choices[mode] = (rank, a, b)
    return reference_eligible, {mode: item[1:] for mode, item in choices.items()}


def generic_score(a, b, positions, a_first):
    if a not in positions or b not in positions or positions[a] == positions[b]:
        return HALF
    return int((positions[a] < positions[b]) == a_first)


def sign_comparison(differences):
    wins = sum(value > 0 for value in differences)
    losses = sum(value < 0 for value in differences)
    n = wins + losses
    p = sum(math.comb(n, i) for i in range(wins, n + 1)) / 2**n
    return dict(wins=wins, losses=losses, ties=len(differences) - n, one_sided_p=p,
                mean_difference=float(sum(differences) / len(differences)) if differences else None)


def summarize(rows):
    by_author = defaultdict(list)
    for author, original, generic in rows:
        by_author[author].append((original, generic))
    original_means, generic_means = [], []
    for answers in by_author.values():
        original_means.append(Fraction(sum(old for old, _ in answers), len(answers)))
        generic_means.append(Fraction(sum(base for _, base in answers), len(answers)))
    n = len(by_author)
    return dict(items=len(rows), authors=n, initial_correct=sum(old for _, old, _ in rows),
                generic_correct=sum(base == 1 for _, _, base in rows),
                generic_ties=sum(base == HALF for _, _, base in rows),
                initial_author_mean=float(sum(original_means) / n) if n else None,
                generic_author_mean=float(sum(generic_means) / n) if n else None,
                initial_vs_half=sign_comparison([s - HALF for s in original_means]),
                initial_vs_generic=sign_comparison([s - b for s, b in zip(original_means, generic_means)]))


def run(cases):
    training = [c for c in cases if fold(c.original["WorkerId"]) == 0]
    heldout = [c for c in cases if fold(c.original["WorkerId"]) != 0]
    baseline = position_baseline(training)
    coverage = Counter()
    trials = {"conflict": [], "consensus": []}
    for case in heldout:
        original = single_positions(tokens(case.original["story"]))
        imagined = single_positions(tokens(case.imagined["story"]))
        later = tokens(case.later["story"])
        eligible, choices = select_pairs(case.original["AssignmentId"], original, imagined,
                                         tokens(case.original["summary"]), Counter(later))
        coverage.update(eligible)
        actual = single_positions(later)
        for mode, (a, b) in choices.items():
            a_first = actual[a] < actual[b]
            source = int((original[a] < original[b]) == a_first)
            generic = generic_score(a, b, baseline, a_first)
            trials[mode].append((case.original["WorkerId"], source, generic))
    primary = summarize(trials["conflict"])
    controls = trials["consensus"]
    supported = primary["authors"] >= 30 and all(
        primary[key]["mean_difference"] > 0 and primary[key]["one_sided_p"] <= 0.05
        for key in ("initial_vs_half", "initial_vs_generic"))
    return dict(zip_sha256=ZIP_SHA, triplets=len(cases), development_items=len(training),
                development_authors=len({c.original["WorkerId"] for c in training}),
                heldout_items=len(heldout), heldout_authors=len({c.original["WorkerId"] for c in heldout}),
                reference_eligible={mode: coverage[mode] for mode in trials},
                conflict=primary, supported=supported,
                consensus=dict(items=len(controls), authors=len({r[0] for r in controls}),
                               both_sources_correct=sum(r[1] for r in controls)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    cases, _ = build_cases(read_table(parser.parse_args().zip))
    print(json.dumps(run(cases), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
