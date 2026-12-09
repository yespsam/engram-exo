"""Score sealed joint content, recorded affect and paired interference independently."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from engram.cartridge import atomic_write
from engram.event_affect_reader import FILES, STAMP, witness
from engram.joint_reader import VISITS, ledger
from engram.packet_bank import program_archive, read_archive
from tools.joint_design import BATCHES, CONDITIONS, archive_codes, checked, interventions
from tools.ownership_score import keyed, provenance, tally, unlinked_worlds


def chronology_truth(blocks):
    visits = []
    if len(blocks) != 16:
        raise ValueError("wrong number of event blocks")
    for block in blocks:
        for cue in (0, 1):
            selected = [(feedback, feeling) for item, feedback, feeling in block if item == cue]
            if (len(block) != 4 or len(selected) != 2 or {v for _,v in selected} != {0,1}
                    or any(f not in (0,1) for f,_ in selected)):
                raise ValueError("invalid chronological event record")
            visits.extend([cue, k, f, v] for k,(f,v) in enumerate(selected))
    return visits


def check_trace(seed, tx, reference):
    if (tx["report"] != reference or (tx["changed"], tx["missing"]) != interventions(seed, tx["stream"])):
        raise ValueError("old reports or intervention differ from independent schedule")
    a,b = tx["intact"], tx["shuffled"]
    if (a["stable_first_wave_sha"] != b["stable_first_wave_sha"] or a["first_wave_sha"] == b["first_wave_sha"]
            or any(not re.fullmatch("[0-9a-f]{64}", t[k]) for t in (a,b)
                   for k in ("first_wave_sha","stable_first_wave_sha","second_wave_sha"))):
        raise ValueError("matched first transmissions or waveform receipts differ")
    stable = [i for i in range(4*VISITS) if i % 4 != 3 or i//4 not in tx["changed"]]
    if any(len(t["first"]) != 4*VISITS for t in (a,b)):
        raise ValueError("unexpected field roster")
    if any(a["first"][i] != b["first"][i] for i in stable):
        raise ValueError("stable first readings differ")
    ra, rb = (dict(zip(t["selected"], t["second"])) for t in (a,b))
    if any(ra[i] != rb[i] for i in set(stable) & ra.keys() & rb.keys()):
        raise ValueError("shared unchanged retest readings differ")
    return archive_codes(tx, seed)


def file_pins(codes):
    image = program_archive(witness(), ledger(codes), created_at=STAMP)
    _, raw, manifest = read_archive(image)
    return {n: sha256(member).hexdigest() for n,member in zip(FILES,(image,raw,manifest))}


def differences(a, b):
    if len(a) != len(b):
        raise ValueError("unequal paired answer rosters")
    return sum(x != y for x,y in zip(a,b))


def feelings(read, reference, form, tx, codes):
    n = Counter()
    for i, (_, _, feedback, original) in enumerate(reference):
        own_slot = codes[4*i+3]
        response = read["feelings"][i]
        event_ok = read["claims"][2*i+feedback] == "Y"
        n.update(visits=1, unknown=int(response == "?"), own_slot_difference=int(own_slot != response))
        if form == "missing" and i in tx["missing"]:
            n.update(erased=1, erased_unknown=int(response == "?"))
            continue
        bit = reference[i ^ 1][3] if form == "shuffled" and i in tx["changed"] else original
        target = "LR"[bit]
        bound = event_ok and response != "?"
        wrong = bound and response != target
        n.update(targets=1, event_correct=int(event_ok), correct=int(response == target),
                 eligible=int(bound), opposite=int(wrong), channel_wrong=int(wrong and response == own_slot),
                 opposite_with_reader_difference=int(wrong and response != own_slot))
    return n


def shuffled_pairs(original, read, reference, tx):
    n = Counter()
    for i, (_, _, _, old) in enumerate(reference):
        a,b = original["feelings"][i], read["feelings"][i]
        if i not in tx["changed"]:
            n.update(stable=1, stable_both=int("?" not in (a,b)),
                     stable_changed=int(a != b))
            continue
        target = "LR"[reference[i ^ 1][3]]
        n.update(changed=1, both=int("?" not in (a,b)), flipped=int(a == "LR"[old] and b == target),
                 new=int(b == target), old=int(b == "LR"[old]), unknown=int(b == "?"))
    return n


def fidelity_pass(n):
    return (n["eligible"] > 0 and 4*n["event_correct"] >= n["targets"]
            and 2*n["eligible"] >= n["event_correct"] and 10*n["opposite"] <= n["eligible"])


def evaluate(ownership, affect, ctrl, gains):
    checks = {}
    for cond in CONDITIONS:
        n = ownership[cond]
        if cond != "unlinked":
            other = n["other_unknown"] + n["false_claim"]
            own = n["own_unknown"] + n["correct_claim"]
            checks[cond+"_ownership"] = (other > 0 and own > 0 and 20*n["false_claim"] <= other
                                         and 4*n["correct_claim"] >= own)
    for form in ("intact", "shuffled", "missing"):
        checks[form+"_raw_fidelity"] = fidelity_pass(affect[form])
    s, m, u = ctrl["shuffled"], ctrl["missing"], ctrl["unlinked"]
    checks.update(
        swap=(all(v >= 4 for v in gains) and len(gains) == 16 and ctrl["swap"]["different_files"] == 0
              and ctrl["swap"]["claims_changed"] == ctrl["swap"]["feelings_changed"] == 0),
        shuffled_claims_stable=s["claims_changed"] == 0,
        shuffled_feelings_follow=(s["both"] > 0 and 4*s["both"] >= s["changed"]
                                  and 100*s["flipped"] >= 65*s["both"] and s["new"] >= 2*s["old"] and s["new"] > 0),
        missing=(m["claims_changed"] == m["retained_feelings_changed"] == 0 and m["mate_readable"] > 0
                 and m["borrowed_with_mate"] == 0 and affect["missing"]["erased_unknown"] == 256),
        unlinked=(u["different_files"] == u["named_guesses"] == u["claims_changed"] == u["feelings_changed"] == 0
                  and u["ambiguous_deliveries"] == 16 and ownership["unlinked"]["undetermined"] == 2048),
        reader_binding=all(n["own_slot_difference"] == 0 for n in affect.values()),
    )
    return checks


def score(batch, decisions, events, deliveries, transmissions):
    reads, routes = keyed(decisions), keyed(deliveries)
    required = {f"{s}/{c}/{p}" for s in BATCHES[batch] for c in CONDITIONS for p in (0,1)}
    if set(reads) != required or set(routes) != required:
        raise ValueError("wrong delivery roster")
    for rows in (events, transmissions):
        if Counter(r["seed"] for r in rows) != {s: 2 for s in BATCHES[batch]}:
            raise ValueError("wrong reference roster")
    ownership = {c: Counter(correct_claim=0,false_claim=0,abstention=0,undetermined=0) for c in CONDITIONS}
    affect = {c: Counter() for c in CONDITIONS}
    controls = {c: Counter() for c in CONDITIONS if c != "intact"}
    gains, per_read = [], {}
    for seed in BATCHES[batch]:
        logs = [e for e in events if e["seed"] == seed]
        anchors = {e["trace"]: e["actor"] for e in logs}
        actors = sorted(anchors.values())
        txs = {t["trace"]: t for t in transmissions if t["seed"] == seed}
        refs = {e["trace"]: chronology_truth(e["blocks"]) for e in logs}
        if (actors != ["old-K", "old-M"] or set(txs) != set(anchors) or {t["stream"] for t in txs.values()} != {0,1}
                or any(a[2] == b[2] for a,b in zip(*refs.values()))):
            raise ValueError("invalid independent source references")
        codes = {t: check_trace(seed, txs[t], refs[t]) for t in txs}
        pins = {t: {f: file_pins(v) for f,v in forms.items()} for t,forms in codes.items()}
        def key(cond, seat):
            return f"{seed}/{cond}/{seat}"
        tickets = [routes[key("intact", p)]["trace"] for p in (0,1)]
        if set(tickets) != set(anchors) or pins[tickets[0]]["intact"] == pins[tickets[1]]["intact"]:
            raise ValueError("original sources not distinct")
        for cond in CONDITIONS:
            for seat in (0,1):
                k = key(cond, seat)
                read, route = reads[k]["read"], routes[k]
                source_seat = 1-seat if cond == "swap" else seat
                original = reads[key("intact", source_seat)]["read"]
                ticket = tickets[source_seat]
                form = cond if cond in ("shuffled", "missing") else "intact"
                if (read.keys() != {"claims","feelings","files"} or read["files"] != route["files"]
                        or read["files"] != pins[ticket][form]
                        or not re.fullmatch(r"[Y?]{128}", read["claims"]) or not re.fullmatch(r"[LR?]{64}", read["feelings"])):
                    raise ValueError("unexpected blind answers, named output or archive hashes")
                tx, ref = txs[ticket], refs[ticket]
                reward = [v[2] for v in ref]
                control = controls.get(cond)
                if cond == "unlinked":
                    # This provenance projection has no intact routes, source pins or linked answers.
                    if route["trace"] is not None:
                        raise ValueError("ablated source link survived")
                    erased = dict.fromkeys(anchors)
                    options = provenance(actors, erased, None)
                    worlds = unlinked_worlds(logs, route, read)
                    counts = Counter(undetermined=len(read["claims"]))
                    control.update(ambiguous_deliveries=int(len(options) == len(worlds) == 2),
                                   named_guesses=int(read.get("original_owner") is not None),
                                   content_claims=read["claims"].count("Y"))
                else:
                    if route["trace"] != ticket or len(provenance(actors, anchors, route["trace"])) != 1:
                        raise ValueError("delivery differs from independent named event link")
                    counts = tally(read["claims"], reward)
                ownership[cond].update(counts)
                n = feelings(read, ref, form, tx, codes[ticket][form])
                affect[cond].update(n)
                delta = Counter()
                if control is not None:
                    delta.update(claim_questions=128, claims_changed=differences(read["claims"], original["claims"]))
                if cond in ("swap", "unlinked"):
                    delta.update(feeling_questions=64, feelings_changed=differences(read["feelings"], original["feelings"]),
                                 different_files=int(read["files"] != original["files"]))
                if cond == "swap":
                    same_seat = reads[key("intact", seat)]["read"]
                    gained = sum(same_seat["claims"][2*i+v] == "?" and read["claims"][2*i+v] == "Y"
                                 for i,v in enumerate(reward))
                    gains.append(gained)
                    delta.update(gained_incoming=gained)
                if cond == "shuffled":
                    delta.update(shuffled_pairs(original, read, ref, tx))
                    allocation_diff = set(tx["intact"]["selected"]) ^ set(tx["shuffled"]["selected"])
                    for i in range(VISITS):
                        if any(4*i+j in allocation_diff for j in range(3)):
                            delta["changed_claims_at_reallocated_visits"] += differences(
                                read["claims"][2*i:2*i+2], original["claims"][2*i:2*i+2])
                if cond == "missing":
                    for i,(a,b) in enumerate(zip(original["feelings"],read["feelings"])):
                        if i in tx["missing"]:
                            mate = read["feelings"][i ^ 1] != "?"
                            delta.update(mate_readable=int(mate), borrowed_with_mate=int(mate and b != "?"))
                        else:
                            delta.update(retained=1, retained_feelings_changed=int(a != b))
                if control is not None:
                    control.update(delta)
                per_read[k] = dict(ownership=counts, feelings=n, paired=delta)
    checks = evaluate(ownership, affect, controls, gains)
    return dict(passed=all(checks.values()), checks=checks, ownership=ownership, affect=affect,
                controls=controls, swap_min_gained=min(gains), by_delivery=per_read)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("directory", "receipts", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    logs = {b: checked(args.directory/b, args.receipts/b) for b in BATCHES}
    batches = {b: score(b, *rows) for b, rows in logs.items()}
    result = dict(passed=all(b["passed"] for b in batches.values()), batches=batches)
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
