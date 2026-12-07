"""Seal report-trained EEG decisions, then check them after a process restart."""
import argparse
import hashlib
import io
import json
import zipfile
from pathlib import Path

import numpy as np
from scipy.stats import hypergeom

from engram.cartridge import atomic_write
from tools.continuity_fork import start_reader
from tools.game_save import encode
from tools.memory_transfer import dump, score
from tools.recognition import apply_ridge
from tools.spatial_recall import side
from tools.spatial_storage import posterior
from tools.spatial_transfer import (
    SOURCE_RESULT, TARGET_LOCK, paired_window, read_target, target_features, trial_selection,
)
from tools.wave_archive import program_nor, read_nor, zip_entry


MODELS = Path(__file__).with_name("recall-bit-models.json")
SCHEMA = "exo-sutterer-exp2-inferred-side/1"


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def load_model(blob, name):
    return {k: np.array(v) for k, v in json.loads(blob)[name].items()}


def inference_worker(channel, model_blob, writable):
    model = load_model(model_blob, "posterior_alpha")
    with channel:
        while True:
            action, payload = channel.recv()
            if action == "stop":
                return
            if action != "seal":
                raise ValueError("Expected a batch of EEG windows")
            person, indices, wave = payload
            if wave.shape != (len(indices), 8, 200) or not np.isfinite(wave).all():
                raise ValueError("Expected eight posterior channels for every decision")
            guesses = apply_ridge(model, posterior(wave)).tolist()
            record = encode(dict(schema=SCHEMA, model_sha256=digest(model_blob), person=person,
                                 indices=indices, guesses=guesses))
            commitment = digest(record)
            channel.send((commitment, program_nor(record)))


def selected_records(cache, fetch):
    cache.mkdir(parents=True, exist_ok=True)
    split = json.loads(SOURCE_RESULT.read_bytes())
    specs = json.loads(TARGET_LOCK.read_bytes())
    for person in sorted(map(int, specs)):
        record = read_target(cache, person, specs[str(person)], fetch, split)
        keep, _ = trial_selection(record["names"], record["condition"], record["angles"],
                                  record["artifact"], record["held"])
        yield person, record, keep


def seal(cache, output, fetch):
    manifest = {}
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        with start_reader(MODELS.read_bytes(), target=inference_worker) as (ask, _):
            for person, record, keep in selected_records(cache, fetch):
                wave = paired_window(record["data"], keep, record["channels"][:8], record["times"], 400, 1200)
                commitment, image = ask("seal", (person, keep.tolist(), wave))
                manifest[str(person)] = commitment
                zip_entry(archive, f"{person}.nor", image, zipfile.ZIP_DEFLATED)
        zip_entry(archive, "commitments.json", encode(manifest))
    atomic_write(output, stream.getvalue())


def replay(path):
    expected_people = set(json.loads(TARGET_LOCK.read_bytes()))
    model_hash = digest(MODELS.read_bytes())
    results = {}
    with zipfile.ZipFile(path) as archive:
        manifest = json.loads(archive.read("commitments.json"))
        expected_names = {f"{p}.nor" for p in expected_people} | {"commitments.json"}
        if (set(manifest) != expected_people or set(archive.namelist()) != expected_names
                or len(archive.namelist()) != len(expected_names)):
            raise ValueError("Missing, repeated or unexpected bank")
        for person, commitment in manifest.items():
            record = read_nor(archive.read(f"{person}.nor"))
            row = json.loads(record)
            if (digest(record) != commitment or set(row) != {"schema", "model_sha256", "person", "indices", "guesses"}
                    or row["schema"] != SCHEMA or row["model_sha256"] != model_hash
                    or type(row["person"]) is not int or row["person"] != int(person)):
                raise ValueError("Guess bank does not match its source")
            keys, guesses = row["indices"], row["guesses"]
            if (not keys or len(keys) != len(guesses) or keys != sorted(set(keys))
                    or any(type(k) is not int or k < 0 for k in keys)
                    or any(type(v) is not int or v not in (0, 1) for v in guesses)):
                raise ValueError("Invalid trial indices or decisions")
            results[int(person)] = row
    return results


def replay_worker(channel, archive, writable):
    with channel:
        while True:
            action, _ = channel.recv()
            if action == "stop":
                return
            if action != "read":
                raise ValueError("Read-only receiver")
            channel.send(replay(archive))


def conditional_test(ids, studied, reports, guesses):
    """Null: reports are exchangeable within a given participant and studied side."""
    observed = int(np.count_nonzero(guesses == reports))
    distribution = np.array([1.0])
    expected = 0.0
    for person, position in sorted(set(zip(ids, studied))):
        mask = (ids == person) & (studied == position)
        n, r, g = int(mask.sum()), int(reports[mask].sum()), int(guesses[mask].sum())
        shared = np.arange(max(0, r + g - n), min(r, g) + 1)
        matches = n - r - g + 2 * shared
        pmf = np.zeros(n + 1)
        pmf[matches] = hypergeom.pmf(shared, n, r, g)
        expected += float(matches @ pmf[matches])
        distribution = np.convolve(distribution, pmf)
    distribution /= distribution.sum()
    return dict(observed_matches=observed, expected_matches=expected,
                one_sided_p=min(1., float(distribution[observed:].sum())))


def wrong_counts(studied, reports, choices):
    wrong = (reports >= 0) & (reports != studied)
    counts = {}
    for label, mask in (("all", wrong), ("reported_left", wrong & (reports == 0)),
                        ("reported_right", wrong & (reports == 1))):
        counts[label] = dict(trials=int(mask.sum()), follows_report=int((choices[mask] == reports[mask]).sum()),
                             follows_studied=int((choices[mask] == studied[mask]).sum()))
    return counts


def evaluate(cache, archive, fetch):
    # The receiver has already returned and exited when behavioral scoring starts.
    with start_reader(archive, writable=False, target=replay_worker) as (ask, _):
        restored = ask("read")
    blob = MODELS.read_bytes()
    head = load_model(blob, "posterior_alpha")
    eye = load_model(blob, "ocular")
    batches = []
    items = None
    for person, record, keep in selected_records(cache, fetch):
        packet = restored[person]
        if packet["indices"] != keep.tolist():
            raise ValueError("Receiver's trial list differs from the scoring key")
        if items is not None and items != record["held"]:
            raise ValueError("Held-out objects differ between participants")
        items = record["held"]
        features = target_features(record, keep)
        pre = paired_window(record["data"], keep, record["channels"][:8], record["times"], -800, 0)
        guesses = np.array(packet["guesses"])
        if not np.array_equal(guesses, apply_ridge(head, features["posterior_alpha"])):
            raise ValueError("Stored decisions differ from direct waveform scoring")
        batches.append((np.full(len(keep), person), record["names"][keep], side(record["angles"][keep]),
                        side(record["clicks"][keep]), guesses, apply_ridge(eye, features["ocular"]),
                        apply_ridge(head, posterior(pre))))
    ids, objects, studied, reports, guesses, ocular, pre = (np.concatenate(parts) for parts in zip(*batches))
    valid = reports >= 0
    cond = conditional_test(ids[valid], studied[valid], reports[valid], guesses[valid])
    models = dict(posterior=guesses, ocular=ocular, before_cue=pre)
    metrics = {name: score(reports, pred, ids, objects, items) for name, pred in models.items()}
    deltas = {name: score(reports, guesses, ids, objects, items, pred)
              for name, pred in models.items() if name != "posterior"}
    conflicts = {name: wrong_counts(studied, reports, pred) for name, pred in models.items()}
    wrong = conflicts["posterior"]["all"]
    passed = (metrics["posterior"]["ci95"][0] > .5 and all(v["ci95"][0] > 0 for v in deltas.values())
              and cond["one_sided_p"] < .05 and wrong["follows_report"] > wrong["follows_studied"])
    return dict(model_file_sha256=digest(blob), archive_sha256=digest(archive.read_bytes()),
                banks=len(restored), held_objects=len(items), exact_readback_trials=len(guesses),
                reports_scored=int(valid.sum()), reports_unknown=int((~valid).sum()),
                matches_report=metrics, posterior_minus_control=deltas, conflicting_reports=conflicts,
                conditional_test=cond, evidence_criterion_met=bool(passed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("seal", "read", "score"):
        cmd = commands.add_parser(action)
        cmd.add_argument("archive", type=Path)
        if action != "read":
            cmd.add_argument("cache", type=Path)
            cmd.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.action == "seal":
        seal(args.cache, args.archive, args.fetch)
    elif args.action == "read":
        print(dump(replay(args.archive)).decode(), end="")
    else:
        print(dump(evaluate(args.cache, args.archive, args.fetch)).decode(), end="")


if __name__ == "__main__":
    main()
