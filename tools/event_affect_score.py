"""Score two independent answers per visit after verifying the sealed reports, interventions and transmissions."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from engram.cartridge import atomic_write
from engram.event_affect_reader import FILES, STAMP, answers, ledger, witness
from engram.packet_bank import program_archive, read_archive
from tools.event_affect_design import BATCHES, CONDITIONS, checked_logs, erase, merged, reassociate, schedule


def keyed(rows, key):
    result = {key(row):row for row in rows}
    if len(result) != len(rows):
        raise ValueError("duplicate sealed record")
    return result


def visit_counts(row, target, has_feeling=True):
    item, place, value = target
    event_unknown = row["object"] is None or row["position"] is None
    event_ok = (row["object"], row["position"]) == (("cup","ball")[item], ("left","right")[place])
    feeling_unknown = row["feeling"] is None
    feeling_ok = has_feeling and row["feeling"] == ("unpleasant","pleasant")[value]
    bound = event_ok and has_feeling and not feeling_unknown
    return Counter(visits=1, feeling_targets=int(has_feeling), event_correct=int(event_ok),
                   feeling_correct=int(feeling_ok), both_correct=int(event_ok and feeling_ok),
                   event_correct_feeling_answered=int(bound), event_correct_feeling_wrong=int(bound and not feeling_ok),
                   event_abstain=int(event_unknown), feeling_abstain=int(feeling_unknown),
                   either_abstain=int(event_unknown or feeling_unknown), both_abstain=int(event_unknown and feeling_unknown))


def error_gates(c):
    bound, correct = c["event_correct_feeling_answered"], c["event_correct"]
    return dict(event_coverage=c["visits"] > 0 and 4*correct >= c["visits"],
                feeling_coverage=correct > 0 and 2*bound >= correct,
                binding_error_limit=bound > 0 and 10*c["event_correct_feeling_wrong"] <= bound)


def comparison(a, b, before, after):
    both = a is not None and b is not None
    source, destination = (("unpleasant","pleasant")[k] for k in (before, after))
    return Counter(visits=1, both_answered=int(both), both_match_assigned=int(a == source and b == destination),
                   shuffled_matches_new=int(b == destination), shuffled_matches_original=int(b == source),
                   shuffled_unknown=int(b is None), answers_same=int(both and a == b))


def shuffle_gates(c):
    n = c["both_answered"]
    return dict(overlap=c["visits"] > 0 and 4*n >= c["visits"],
                follows_new=n > 0 and 100*c["both_match_assigned"] >= 65*n,
                new_over_old=c["shuffled_matches_new"] > 0 and c["shuffled_matches_new"] >= 2*c["shuffled_matches_original"])


def verify_traffic(a, b, seed, changed):
    codes = [merged(t, seed) for t in (a,b)]
    for t in (a,b):
        for name, length in (("first_wave_sha",192), ("second_wave_sha",64)):
            if len(t[name]) != length or not all(re.fullmatch("[0-9a-f]{64}", v) for v in t[name]):
                raise ValueError("invalid physical wave digest roster")
    for i,(x,y) in enumerate(zip(a["first_wave_sha"],b["first_wave_sha"])):
        altered = (i % 3 == 2 and i//3 in changed)
        if (x != y) != altered or (not altered and a["first"][i] != b["first"][i]):
            raise ValueError("first wave or readout does not match the planned intervention")
    ra, rb = ({i:(h,c) for i,h,c in zip(t["selected"],t["second_wave_sha"],t["second"])} for t in (a,b))
    for i in ra.keys() & rb.keys():
        if (i % 3 != 2 or i//3 not in changed) and ra[i] != rb[i]:
            raise ValueError("unchanged matched retest wave or readout differs")
    return codes


def verify_cold(codes, read, issued):
    image = program_archive(witness(), ledger(codes), created_at=STAMP)
    _, sidecar, meta = read_archive(image)
    pins = {n:sha256(raw).hexdigest() for n,raw in zip(FILES,(image,sidecar,meta))}
    if issued != pins or read["files"] != pins or read["visits"] != answers(codes):
        raise ValueError("cold archive digest, format or visit answers differ")


def score(batch, decision_rows, report_rows, intervention_rows, transmission_rows):
    seeds = BATCHES[batch]
    decisions = keyed(decision_rows, lambda r:(r["seed"],r["condition"]))
    reports, interventions, traces = [keyed(rows, lambda r:r["seed"]) for rows in (report_rows,intervention_rows,transmission_rows)]
    if (set(decisions) != {(s,c) for s in seeds for c in CONDITIONS}
            or any(set(t) != set(seeds) for t in (reports,interventions,traces))):
        raise ValueError("unexpected sealed roster")
    totals = {cond:Counter() for cond in CONDITIONS}
    retained, changed_counts, stable_counts, missing = Counter(), Counter(), Counter(), Counter()
    scenes = {}
    for seed in seeds:
        environment, design = schedule(seed)
        original = reports[seed]["visits"]
        if original != environment or interventions[seed] != dict(seed=seed,environment=environment,**design):
            raise ValueError("old report or intervention differs from independently logged schedule")
        shifted = reassociate(original, design)
        changed = {i for i in range(64) if original[i][2] != shifted[i][2]}
        dropped = set(design["missing_slots"])
        mates = {i:j for a,b in design["pairs"] for i,j in ((a,b),(b,a))}
        if (len(changed) != 32 or len(dropped) != 16 or any(mates[i] in dropped for i in dropped)
                or any(original[i][:2] != original[j][:2] or original[i][2] == original[j][2] for i,j in mates.items())):
            raise ValueError("invalid matched pair design")
        trace = traces[seed]
        a,b = verify_traffic(trace["intact"], trace["shuffled"], seed, changed)
        codes = dict(intact=a, shuffled=b, missing=erase(a,dropped))
        reads = {c:decisions[seed,c]["read"] for c in CONDITIONS}
        scene = {}
        for cond,read in reads.items():
            verify_cold(codes[cond], read, trace["files"][cond])
            target = shifted if cond == "shuffled" else original
            count = Counter()
            for i,(row,truth) in enumerate(zip(read["visits"],target)):
                available = cond != "missing" or i not in dropped
                measures = visit_counts(row, truth, available)
                count.update(measures)
                if cond == "missing" and available:
                    retained.update(measures)
            scene[cond] = count
            totals[cond].update(count)
        for i, old in enumerate(original):
            intact, shuffled, masked = (reads[c]["visits"][i] for c in CONDITIONS)
            comp = comparison(intact["feeling"], shuffled["feeling"], old[2], shifted[i][2])
            (changed_counts if i in changed else stable_counts).update(comp)
            missing["event_changes"] += int(any(masked[k] != intact[k] for k in ("object","position")))
            if i in dropped:
                mate_known = reads["missing"]["visits"][mates[i]]["feeling"] is not None
                missing.update(erased=1, unknown=int(masked["feeling"] is None), mate_readable=int(mate_known),
                               filled_with_mate_readable=int(mate_known and masked["feeling"] is not None))
            else:
                missing["retained_changes"] += int(masked["feeling"] != intact["feeling"])
        scenes[str(seed)] = scene
    checks = {c:error_gates(totals[c]) for c in ("intact","shuffled")}
    checks["missing_retained"] = error_gates(retained)
    checks["changed_pairs"] = shuffle_gates(changed_counts)
    checks["missing"] = dict(erased_unknown=missing["erased"] == missing["unknown"] == 16*len(seeds),
                             mate_control=missing["mate_readable"] > 0 and missing["filled_with_mate_readable"] == 0,
                             unaffected_preserved=missing["event_changes"] == missing["retained_changes"] == 0)
    return dict(passed=all(all(g.values()) for g in checks.values()), checks=checks, by_condition=totals,
                missing_retained=retained, changed=changed_counts, unchanged=stable_counts, missing=missing, by_scene=scenes)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("directory","receipts","output"):
        cli.add_argument(name,type=Path)
    args = cli.parse_args()
    batches = {b:score(b,*checked_logs(args.directory/b, args.receipts/b/"receipt.json")) for b in BATCHES}
    atomic_write(args.output, (json.dumps(dict(passed=all(v["passed"] for v in batches.values()), batches=batches),indent=2)+"\n").encode())
