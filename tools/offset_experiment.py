"""Fit a reusable threshold profile, then blind-test held-out directions and archive-only episodes."""
import argparse
import json
from pathlib import Path

from engram.codebook_reader import archive_tag, first_map
from engram.paired_packets import MODELS
from engram.probe_reader import IDS, allocation, bound_session
from tools.active_send import save
from tools.active_send_archive import child
from tools.budget_stress import calibration, seal, signal, wave_hash
from tools.codebook_design import CONDITIONS
from tools.codebook_episodes import read_isolated
from tools.offset_receiver import FixedReceiver, known_block, rows_at
from tools.offset_rules import AUDIT_SEEDS, BATCHES, FIT_SEED, ZERO, arm_session, fit_thresholds, load_profile, readings
from tools.paired_packet_demo import digest
from tools.probe_design import pack, session_id
from tools.recode_episodes import histories
from tools.retry_simulation import cold_events
from tools.screen_episodes import skewed_histories


def fit(out):
    receiver = FixedReceiver(calibration())
    profile, known = known_block(FIT_SEED, receiver)
    profile.update(known=known, thresholds=fit_thresholds(known, profile["scores"]),
                   training_wave_sha256=wave_hash(range(len(receiver.calibration)), receiver.calibration))
    path = out / "profile.json"
    save(path, profile)
    save(out / "receipt.json", {path.name:digest(path)})


def model_version(adjusted, pin):
    return "paired-offset-v1-" + pin[:16] if adjusted else MODELS["agreement"]


def send_mapping(base, mapping, bits, seed, condition, channel, receiver, thresholds, pin):
    mixed = mapping == "M"
    mask = first_map(str(seed)) if mixed else [False]*len(bits)
    physical = [b ^ flip for b, flip in zip(bits, mask)]
    ids = range(len(IDS))
    first = [signal(physical, seed, i, 1, channel, 0) for i in ids]
    scores, legacy = receiver.measure(first)
    chosen, pins = {}, {}
    for adjusted, cutoff in enumerate((ZERO, thresholds)):
        arm = mapping + str(adjusted)
        session = arm_session(seed, condition, arm, pin)
        directory = base / arm / "first"
        cold_events(directory, session, IDS, first, rows_at(scores, cutoff, legacy), 1,
                    model_version=model_version(adjusted, pin))
        pins[arm] = digest(directory / "archive.nor")
        chosen[arm] = allocation(readings(scores, cutoff), str(seed), "A", None)[2]
    retest_ids = sorted(set().union(*chosen.values()))
    second = [signal(physical, seed, i, 2, channel, 0) for i in retest_ids]
    more, previous = receiver.measure(second)
    offsets = {i: j for j, i in enumerate(retest_ids)}
    for adjusted, cutoff in enumerate((ZERO, thresholds)):
        arm = mapping + str(adjusted)
        selected = chosen[arm]
        idx = [offsets[i] for i in selected]
        bound = bound_session(arm_session(seed, condition, arm, pin), archive_tag(mixed, False), pins[arm], None)
        cold_events(base / arm / "free", bound, [IDS[i] for i in selected], [second[j] for j in idx],
                    rows_at([more[j] for j in idx], cutoff, [previous[j] for j in idx]), 2,
                    model_version=model_version(adjusted, pin))
    return dict(first_scores=scores, retest_ids=retest_ids, retest_scores=more, first_wave_sha256=wave_hash(ids, first),
                retest_wave_sha256=wave_hash(retest_ids, second))


def send(batch, out, profile, receipt):
    thresholds, pin = load_profile(profile, receipt)
    receiver = FixedReceiver(calibration())
    audit, labels = known_block(AUDIT_SEEDS[batch], receiver)
    audit.update(id="known", profile_sha256=pin,
                 zero=readings(audit["scores"], ZERO), adjusted=readings(audit["scores"], thresholds))
    save(out / "known.json", audit)
    refs = dict(known=labels)
    for seed in BATCHES[batch]:
        cases = {"balanced":histories(seed), "left":skewed_histories(seed, 0), "right":skewed_histories(seed, 1)}
        refs[str(seed)] = {p:{r:[pack(x[r]) for x in rows] for r in ("world","old")} for p,(_,rows) in cases.items()}
        for cond, (channel, content) in CONDITIONS.items():
            base = out / "banks" / session_id(seed, cond)
            evidence = {m:send_mapping(base, m, cases[content][0], seed, cond, channel, receiver, thresholds, pin)
                        for m in ("A", "M")}
            save(base / "evidence.json", evidence)
    save(out / "references.json", refs)


def predict(batch, out, profile, receipt):
    child("tools.offset_experiment", "send", batch, out, profile, receipt)
    _, pin = load_profile(profile, receipt)
    rows = [json.loads((out / "known.json").read_bytes())]
    for seed in BATCHES[batch]:
        for cond in CONDITIONS:
            sid = session_id(seed, cond)
            base = out / "banks" / sid
            row = dict(id=sid, profile_sha256=pin, evidence=json.loads((base / "evidence.json").read_bytes()))
            for arm in ("A0","A1","M0","M1"):
                version = model_version(arm.endswith("1"), pin)
                for name in ("first", "free"):
                    manifest = json.loads((base / arm / name / "archive.manifest.json").read_bytes())
                    if manifest["model_version"] != version:
                        raise ValueError("archive labels a different receiver model")
                result = read_isolated(base / arm, arm[0], False)
                row[arm] = {k:result[k] for k in ("id","first","second","retests","first_sha","second_sha","answers")}
                row[arm]["model_version"] = version
            rows.append(row)
    seal(out, rows, json.loads((out / "references.json").read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="stage", required=True)
    sub.add_parser("fit").add_argument("output", type=Path)
    for stage in ("send","predict"):
        cmd = sub.add_parser(stage)
        cmd.add_argument("batch", choices=BATCHES)
        for key in ("output","profile","receipt"):
            cmd.add_argument(key, type=Path)
    args = cli.parse_args()
    if args.stage == "fit":
        fit(args.output)
    else:
        (send if args.stage == "send" else predict)(args.batch, args.output, args.profile, args.receipt)
