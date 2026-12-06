"""A fixed two-class baseline with distinct preprocessing, fit, predict and scoring stages."""
import csv
import hashlib
import json
import math
import re
from statistics import mean

from engram.cartridge import SOURCES

PROTOCOL = "exo-source-memory/1"
TRIALS = 16
COMMON = {"protocol", "session", "pair", "phase", "origin"}


def exact(obj, names):
    if not isinstance(obj, dict) or set(obj) != set(names):
        raise ValueError("unexpected or missing fields")


def token(value, length=16):
    return isinstance(value, str) and bool(re.fullmatch(f"[a-f0-9]{{{length}}}", value))


def metadata(obj, extra):
    exact(obj, COMMON | set(extra))
    if (obj["protocol"] != PROTOCOL or not token(obj["session"]) or not token(obj["pair"], 8)
            or obj["phase"] not in ("calibration", "evaluation")
            or obj["origin"] not in ("synthetic", "recorded")):
        raise ValueError("invalid session identity, phase or provenance")
    return {key: obj[key] for key in sorted(COMMON)}


def indexed(rows):
    if not isinstance(rows, list) or len(rows) != TRIALS:
        raise ValueError("expected one complete 16-trial session")
    if not all(isinstance(row, dict) and token(row.get("id")) for row in rows):
        raise ValueError("invalid opaque trial ID")
    result = {row["id"]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError("duplicate trial ID")
    return result


def digest(obj):
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def offset(rate, ms):
    return -((-rate * ms) // 1000)  # ceil(rate * ms / 1000), also for negative offsets


def make_epochs(record, manifest, stream):
    meta = metadata(manifest, {"trial_ids"})
    ids = manifest["trial_ids"]
    if not isinstance(ids, list) or len(ids) != TRIALS or not all(token(x) for x in ids) or len(set(ids)) != TRIALS:
        raise ValueError("invalid manifest trial IDs")
    expected_label = "sm-" + meta["session"] + ":Pz"
    if record.label != expected_label or meta["origin"] != SOURCES[record.source] or record.events:
        raise ValueError("recording session, provenance or event dictionary mismatch")
    rows = csv.DictReader(stream)
    if rows.fieldnames != ["session", "cue_sample", "choices_sample"]:
        raise ValueError("expected two acquisition-clock edges and the session ID")
    edges = list(rows)
    if len(edges) != TRIALS:
        raise ValueError("missing or extra optical pulses")
    rate = record.rate
    previous_end = -1
    epochs = []
    for trial_id, row in zip(ids, edges):
        if None in row or row["session"] != meta["session"]:
            raise ValueError("marker session mismatch")
        cue, choices = int(row["cue_sample"]), int(row["choices_sample"])
        start = cue + offset(rate, -200)
        end = cue + offset(rate, 800)
        # The optical patch is on for the 1.2 s cue. Reject dropped/late gates.
        if (start < 0 or start <= previous_end or choices >= len(record.samples)
                or not offset(rate, 1100) <= choices-cue <= offset(rate, 1350) or end > choices):
            raise ValueError("invalid marker order, duration or pre-response window")
        epochs.append({"id": trial_id, "uv": list(record.samples[start:end])})
        previous_end = choices
    return {**meta, "rate": rate, "epochs": epochs}


def feature_vectors(epochs):
    meta = metadata(epochs, {"rate", "epochs"})
    rate = epochs["rate"]
    if type(rate) is not int or not 16 <= rate <= 4096:
        raise ValueError("invalid rate")
    start = offset(rate, -200)
    rows = indexed(epochs["epochs"])
    result = {}
    for trial_id, row in rows.items():
        exact(row, {"id", "uv"})
        uv = row["uv"]
        if (not isinstance(uv, list) or len(uv) != offset(rate, 800)-start
                or not all(type(v) in (float, int) and math.isfinite(v) for v in uv)):
            raise ValueError("invalid EEG epoch")
        if max(uv)-min(uv) > 150:
            result[trial_id] = None
            continue
        baseline = mean(uv[:-start])
        result[trial_id] = [mean(uv[offset(rate,a)-start:offset(rate,b)-start]) - baseline
                            for a, b in ((200, 400), (400, 600), (600, 800))]
    return meta, result


def paired_key(meta, key, ids):
    other = metadata(key, {"trials"})
    rows = indexed(key["trials"])
    if meta != other or set(ids) != set(rows):
        raise ValueError("key and trials belong to different sessions")
    rooms = []
    for row in rows.values():
        if row.get("room") not in ("A", "B") or row.get("choice") not in ("A", "B", "unknown"):
            raise ValueError("invalid truth or behavioral choice")
        rooms.append(row["room"])
    if rooms.count("A") != TRIALS // 2:
        raise ValueError("unbalanced answer key")
    return rows


def fit(epochs, key):
    meta, vectors = feature_vectors(epochs)
    if meta["phase"] != "calibration":
        raise ValueError("only the calibration session may fit the model")
    rows = paired_key(meta, key, vectors)
    centers = {}
    for room in ("A", "B"):
        group = [vec for i, vec in vectors.items() if rows[i]["room"] == room and vec is not None]
        if len(group) < 2:
            raise ValueError("insufficient usable calibration trials")
        centers[room] = list(map(mean, zip(*group)))
    return {**meta, "centers": centers, "rate": epochs["rate"]}


def predict(model, epochs):
    info = metadata(model, {"centers", "rate"})
    meta, vectors = feature_vectors(epochs)
    if (info["phase"] != "calibration" or meta["phase"] != "evaluation"
            or info["session"] == meta["session"] or info["pair"] != meta["pair"]
            or info["origin"] != meta["origin"] or model["rate"] != epochs["rate"]):
        raise ValueError("prediction requires a separate matched evaluation session")
    centers = model["centers"]
    exact(centers, {"A", "B"})
    if not all(isinstance(v, list) and len(v) == 3 and all(type(x) in (float, int) and math.isfinite(x) for x in v)
               for v in centers.values()):
        raise ValueError("invalid centroids")
    guesses = []
    for trial_id, vec in vectors.items():
        answer = None
        if vec is not None:
            dist = {k: sum((x-y)**2 for x, y in zip(vec, center)) for k, center in centers.items()}
            if dist["A"] != dist["B"]:
                answer = min(dist, key=dist.get)
        guesses.append({"id": trial_id, "prediction": answer})
    return {**meta, "model_sha256": digest(model), "epochs_sha256": digest(epochs), "guesses": guesses}


def score(predictions, key):
    meta = metadata(predictions, {"guesses", "model_sha256", "epochs_sha256"})
    guesses = indexed(predictions["guesses"])
    if meta["phase"] != "evaluation" or not all(token(predictions[k], 64) for k in ("model_sha256", "epochs_sha256")):
        raise ValueError("invalid prediction artifact")
    truth = paired_key(meta, key, guesses)
    matrix = {room: {"A": 0, "B": 0, "abstain": 0} for room in ("A", "B")}
    choice_agree = choice_total = unknown = 0
    for i, row in guesses.items():
        exact(row, {"id", "prediction"})
        outcome = row["prediction"]
        if outcome not in (None, "A", "B"):
            raise ValueError("invalid guess")
        actual, choice = truth[i]["room"], truth[i]["choice"]
        matrix[actual][outcome or "abstain"] += 1
        unknown += choice == "unknown"
        if outcome is not None and choice != "unknown":
            choice_total += 1
            choice_agree += outcome == choice
    covered = {k: v["A"]+v["B"] for k,v in matrix.items()}
    balanced = mean(matrix[k][k]/covered[k] for k in matrix) if all(covered.values()) else None
    return {**meta, "confusion_by_assigned_room": matrix, "coverage": sum(covered.values())/TRIALS,
            "balanced_accuracy_on_covered": balanced, "unknown_choices": unknown,
            "agreement_with_choice": {"agree": choice_agree, "comparable": choice_total},
            "prediction_sha256": digest(predictions)}
