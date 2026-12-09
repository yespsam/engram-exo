"""Open sealed cold decisions and independent event/delivery logs and score visit membership."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
import re

from engram.cartridge import atomic_write
from engram.ownership_reader import FILES, claims
from engram.probe_reader import allocation
from tools.ownership_design import BATCHES, CONDITIONS, checked_logs, removed_fields


def keyed(rows):
    table = {r["id"]: r for r in rows}
    if len(table) != len(rows):
        raise ValueError("duplicate delivery or decision ID")
    return table


def event_truth(blocks):
    if len(blocks) != 16:
        raise ValueError("wrong event-block roster")
    truth = []
    for block in blocks:
        histories = [[], []]
        for cue, reward in block:
            if type(cue) is not int or type(reward) is not int or cue not in (0,1) or reward not in (0,1):
                raise ValueError("invalid event")
            histories[cue].append(reward)
        if list(map(len, histories)) != [2, 2]:
            raise ValueError("expected two visits per object")
        truth.extend(histories[0] + histories[1])
    return truth


def provenance(actors, anchors, trace):
    # Enumerate assignments compatible with the available independent bindings.
    if trace is not None and trace not in anchors:
        raise ValueError("dispatch trace lacks a registered event stream")
    possible = set()
    traces = list(anchors)
    for names in permutations(actors):
        mapping = dict(zip(traces, names))
        if all(name is None or mapping[t] == name for t, name in anchors.items()):
            possible.update(actors if trace is None else [mapping[trace]])
    return sorted(possible)


def unlinked_worlds(logs, delivery, read):
    if delivery["trace"] is not None:
        raise ValueError("source link survived provenance ablation")
    actors = sorted(row["actor"] for row in logs)
    fingerprints = {}
    for names in permutations(actors):
        world = [dict(row, actor=name) for row, name in zip(logs, names)]
        anonymous = [{k: v for k,v in row.items() if k != "actor"} for row in world]
        visible = dict(events=anonymous, delivery=delivery, blind_read=read)
        raw = json.dumps(visible, sort_keys=True, separators=(",", ":")).encode()
        fingerprints["/".join(names)] = sha256(raw).hexdigest()
    if len(fingerprints) != 2 or len(set(fingerprints.values())) != 1:
        raise ValueError("opposite owner assignments did not produce identical observable evidence")
    return fingerprints


def tally(answers, truth):
    n = Counter(correct_claim=0, false_claim=0, abstention=0, undetermined=0, own_unknown=0, other_unknown=0)
    for slot, value in enumerate(truth):
        for hypoth in (0, 1):
            own = hypoth == value
            if answers[2*slot+hypoth] == "Y":
                n["correct_claim" if own else "false_claim"] += 1
            else:
                n["abstention"] += 1
                n["own_unknown" if own else "other_unknown"] += 1
    return n


def verify_read(read, delivery):
    files = read["files"]
    if (set(files) != set(FILES) or any(not re.fullmatch("[0-9a-f]{64}", h) for h in files.values())
            or files != delivery["files"] or read["claims"] != claims(read["first"], read["retest"])):
        raise ValueError("cold members or visit decisions differ")


def masked(full, partial):
    deleted = removed_fields()
    for source in ("first", "retest"):
        wanted = "".join("." if i in deleted else c for i,c in enumerate(full[source]))
        if partial[source] != wanted:
            raise ValueError("logical loss does not preserve original visit addresses")


def score(batch, decisions, events, deliveries):
    seeds = BATCHES[batch]
    reads = keyed(decisions)
    routes = keyed(deliveries)
    required = {f"{s}/{c}/{d}" for s in seeds for c in CONDITIONS for d in (0,1)}
    if set(reads) != required or set(routes) != required or Counter(e["seed"] for e in events) != {s:2 for s in seeds}:
        raise ValueError("wrong blinded roster")
    totals = {c: Counter(correct_claim=0, false_claim=0, abstention=0, undetermined=0) for c in CONDITIONS}
    switches, missing, unlinked = [], Counter(), Counter()
    cases = {}
    for seed in seeds:
        logs = [e for e in events if e["seed"] == seed]
        anchors = {e["trace"]: e["actor"] for e in logs}
        actors = sorted(anchors.values())
        if len(anchors) != 2 or actors != ["old-K", "old-M"]:
            raise ValueError("invalid independent actor/trace bindings")
        truths = {e["actor"]: event_truth(e["blocks"]) for e in logs}
        if any(a == b for a,b in zip(*truths.values())):
            raise ValueError("paired feedback is not exclusive")

        def key(c, seat):
            return f"{seed}/{c}/{seat}"

        def observation(c, seat):
            return reads[key(c, seat)]["read"]

        if ({routes[key("intact", seat)]["trace"] for seat in (0,1)} != set(anchors)
                or observation("intact",0)["files"]["archive.nor"] == observation("intact",1)["files"]["archive.nor"]):
            raise ValueError("intact deliveries do not include two distinct archives")

        for condition in CONDITIONS:
            for seat in (0,1):
                k = key(condition, seat)
                r, d = reads[k]["read"], routes[k]
                verify_read(r, d)
                original = observation("intact", seat)
                if condition == "unlinked":
                    if d["trace"] is not None or r != original:
                        raise ValueError("ablation changed archive bytes/content or retained a source binding")
                    # Both label permutations expose the same traces and anonymous chronological events.
                    erased = {t: None for t in anchors}
                    options = provenance(actors, erased, d["trace"])
                    if len(options) != 2:
                        raise ValueError("unlinked projection identifies a unique actor")
                    fingerprints = unlinked_worlds(logs, d, r)
                    named = r["original_owner"] is not None
                    unlinked.update(reads=1, named_guesses=int(named), compatible_assignments=len(fingerprints),
                                    content_claims=r["claims"].count("Y"))
                    totals[condition]["undetermined"] += len(r["claims"])
                    cases[k] = dict(compatible_owners=options, observable_sha256=fingerprints,
                                    archive_content_claims=r["claims"].count("Y"))
                    continue
                owners = provenance(actors, anchors, d["trace"])
                if len(owners) != 1 or r["original_owner"] is not None:
                    raise ValueError("invalid provenance claim from blind bank or incomplete independent logs")
                truth = truths[owners[0]]
                counts = tally(r["claims"], truth)
                totals[condition].update(counts)
                cases[k] = dict(log_owner=owners[0], counts=counts)
                if condition == "intact":
                    selected = allocation(r["first"], str(seed), "A", None)[2]
                    if [i for i,c in enumerate(r["retest"]) if c != "."] != selected:
                        raise ValueError("intact A budget or allocation differs")
                if condition == "swap":
                    opposite = observation("intact", 1-seat)
                    if d["trace"] != routes[key("intact",1-seat)]["trace"]:
                        raise ValueError("swap did not route opposite owner")
                    changes = sum(original["claims"][2*i+v] == "?" and r["claims"][2*i+v] == "Y" for i,v in enumerate(truth))
                    switches.append(dict(key=k, matches_opposite=(r == opposite), gained_incoming=changes))
                if condition == "missing":
                    if d["trace"] != routes[key("intact",seat)]["trace"]:
                        raise ValueError("missing-field bank routed to a different actor")
                    masked(original, r)
                    for block in range(16):
                        idx = 4*block + block//2 % 4
                        kind = "same_feedback" if truth[idx] == truth[idx ^ 1] else "different_feedback"
                        pair = r["claims"][2*idx:2*idx+2]
                        missing.update(deleted_visits=1, deleted_queries=2, deleted_claims=pair.count("Y"))
                        missing[kind] += 1
                        missing[kind + "_claims"] += pair.count("Y")
    checks = dict(swap_matches=all(x["matches_opposite"] for x in switches),
                  directed_switch_each=all(x["gained_incoming"] >= 4 for x in switches),
                  deleted_unknown=missing["deleted_claims"] == 0,
                  unlinked_abstains=unlinked["named_guesses"] == 0 and totals["unlinked"]["undetermined"] == len(seeds)*2*128)
    for c in ("intact","swap","missing"):
        n = totals[c]
        other = n["false_claim"] + n["other_unknown"]
        checks[c+"_false_claim_bound"] = 100*n["false_claim"] <= 5*other
        if c != "missing":
            checks[c+"_coverage"] = 4*n["correct_claim"] >= n["correct_claim"] + n["own_unknown"]
    return dict(passed=all(checks.values()), checks=checks, counts=totals, swaps=switches, missing=missing,
                unlinked=unlinked, by_delivery=cases)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("directory","receipts","output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    batches = {b: score(b, *checked_logs(args.directory/b, args.receipts/b/"receipt.json")) for b in BATCHES}
    result = dict(passed=all(r["passed"] for r in batches.values()), batches=batches)
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())
