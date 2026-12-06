"""Run the fixed, participant-held-out Remember/Know benchmark."""
import argparse
import json
from pathlib import Path

import numpy as np

from tools.recognition_data import (AFTER, BEFORE, LOCK, N_CHANNELS, check_snapshot,
                                    digest, inputs, read_archive)

from tools.recognition_objects import crossed_interval, split, target_catalog

WINDOWS = [(300, 500), (500, 800)]
SCALP = ["Fz", "Cz", "CPz", "Pz"]


def potentials(raw, columns):
    signals = raw[:, :, columns].astype(np.float64)
    baseline = signals[:, :BEFORE].mean(axis=1)
    return np.column_stack([signals[:, BEFORE + start:BEFORE + end].mean(axis=1) - baseline
                            for start, end in WINDOWS])


def fit_ridge(x, y, *, penalty=1.0):
    # Only development participants contribute preprocessing values or coefficients.
    med = np.nanmedian(x, axis=0)
    med = np.where(np.isfinite(med), med, 0)
    x = np.where(np.isfinite(x), x, med)
    mean, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale == 0] = 1
    x = (x - mean) / scale
    weight = len(y) / (2 * np.bincount(y)[y])
    center = np.average(x, axis=0, weights=weight)
    design = x - center
    gram = np.einsum("ij,ik,i->jk", design, design, weight) + penalty * np.eye(x.shape[1])
    rhs = np.sum(design * (weight * (2 * y - 1))[:, None], axis=0)
    coef = np.linalg.solve(gram, rhs)
    return dict(median=med, mean=mean, scale=scale, center=center, coef=coef)


def ridge_scores(model, test):
    test = np.where(np.isfinite(test), test, model["median"])
    test = (test - model["mean"]) / model["scale"]
    score = np.sum((test - model["center"]) * model["coef"], axis=1)
    if not np.isfinite(score).all():
        raise ValueError("Non-finite classifier score")
    return score


def apply_ridge(model, test):
    return (ridge_scores(model, test) >= 0).astype(int)


def predict(x, y, test):
    return apply_ridge(fit_ridge(x, y), test)


def individual(y, preds, ids):
    out = []
    for sub in np.unique(ids):
        mask = ids == sub
        matrix = np.bincount(y[mask] * 2 + preds[mask], minlength=4).reshape(2, 2)
        counts = matrix.sum(axis=1)
        recalls = [float(matrix[i, i] / n) if n else None for i, n in enumerate(counts)]
        out.append(dict(subject=int(sub), matrix=matrix.tolist(), recall=recalls,
                        balanced_accuracy=float(np.mean(recalls)) if all(counts) else None))
    return out


def evaluate(y, pred, ids, tasks):
    table = individual(y, pred, ids)
    valid = [r for r in table if r["balanced_accuracy"] is not None]
    if not valid:
        raise ValueError("No evaluable participants")
    scores = [r["balanced_accuracy"] for r in valid]
    observed = float(np.mean(scores))
    rng = np.random.default_rng(519)
    boot = rng.choice(scores, size=(10000, len(scores))).mean(axis=1)
    # Precompute the participant/class weights. Every permutation preserves both counts.
    weights = np.zeros(len(y))
    for row in valid:
        for cls in (0, 1):
            m = (ids == row["subject"]) & (y == cls)
            weights[m] = 0.5 / (len(valid) * m.sum())
    groups = [np.flatnonzero((ids == s) & (tasks == t)) for s in np.unique(ids) for t in np.unique(tasks)]
    null = []
    for _ in range(1000):
        # Permuting predictions is equivalent to permuting labels within each group.
        shuffled = pred.copy()
        for g in groups:
            shuffled[g] = rng.permutation(pred[g])
        null.append(float(weights @ (shuffled == y)))
    return dict(subjects=table, macro_balanced_accuracy=observed,
                macro_recall=np.mean([r["recall"] for r in valid], axis=0).tolist(),
                pooled_confusion=np.sum([r["matrix"] for r in table], axis=0).tolist(),
                participant_bootstrap_95=np.quantile(boot, [.025, .975]).tolist(),
                permutation_mean=float(np.mean(null)),
                permutation_p=(1 + sum(v >= observed - 1e-12 for v in null)) / 1001)


def participant_signals(snapshot, cache):
    """Yield verified, stimulus-aligned windows in the original target order."""
    check_snapshot(snapshot)
    for sub, source in json.loads(LOCK.read_text()).items():
        names, trials, _ = inputs(snapshot, cache, sub)
        archive = cache / f"{sub}.zip"
        data = read_archive(archive, trials)
        if digest(data) != source["epoch_sha256"]:
            raise ValueError(f"Epoch hash mismatch for {sub}")
        raw = np.frombuffer(data, "<f4").reshape(len(trials), BEFORE + AFTER, N_CHANNELS)
        scalp = potentials(raw, [names.index(name) for name in SCALP])
        ocular = potentials(raw, [names.index("Fp2")])
        if not np.isfinite(scalp).all() or not np.isfinite(ocular).all():
            raise ValueError("Unexpected non-finite EEG")
        yield sub, trials, scalp, ocular, len(data), archive.stat().st_size


def run(snapshot, cache, gaze_dir, *, hold_out_objects=False):
    sensors = {"scalp": [], "ocular_fp2": []}
    if gaze_dir:
        sensors["gaze"] = []
    subjects, tasks, labels, objects = [], [], [], []
    catalog = None
    gaze_matched, prompt_delays = [], []
    matched_rows = 0
    total_raw = total_zip = aligned = count_targets = 0
    for sub, trials, scalp, ocular, raw_size, archive_size in participant_signals(snapshot, cache):
        if hold_out_objects:
            current_catalog = target_catalog(trials)
            if catalog is not None and catalog != current_catalog:
                raise ValueError("Participants have different object catalogs")
            catalog = current_catalog
        mask = np.array([r["rk_judg"] in ("Know", "Remember") for _, r in trials])
        sensors["scalp"].extend(scalp[mask])
        sensors["ocular_fp2"].extend(ocular[mask])
        if gaze_dir:
            gaze = json.loads((gaze_dir / f"{sub}.json").read_text())
            if gaze["samples"] != [p for p, _ in trials]:
                raise ValueError(f"Gaze IDs differ from EEG for {sub}")
            sensors["gaze"].extend(np.array(gaze["features"], dtype=float)[mask])
            gaze_matched.extend(np.array(gaze["matched"], dtype=bool)[mask])
            matched_rows += gaze["all_rows_matched"]
            prompt_delays.extend(gaze["prompt_ms"])
        for use, (_, row) in zip(mask, trials):
            if use:
                labels.append(int(row["rk_judg"] == "Remember"))
                tasks.append(row["task"])
                subjects.append(int(sub[4:]))
                if hold_out_objects:
                    objects.append(row["obj"])
        aligned += 300
        count_targets += len(trials)
        total_raw += raw_size
        total_zip += archive_size
    y, ids, task = np.array(labels), np.array(subjects), np.array(tasks)
    dev = ids <= 20
    fit, held = dev, ~dev
    if hold_out_objects:
        objects = np.asarray(objects)
        fit, held, split_report = split(ids, objects, catalog)
    result = {}
    if gaze_dir:
        sensors["scalp_gaze_matched"] = sensors["scalp"]
        sensors["scalp_plus_gaze"] = np.column_stack([sensors["scalp"], sensors["gaze"]])
    for name, rows in sensors.items():
        x = np.asarray(rows)
        selected = np.array(gaze_matched) if "gaze" in name else np.ones(len(y), dtype=bool)
        train, test = selected & fit, selected & held
        preds = predict(x[train], y[train], x[test])
        result[name] = evaluate(y[test], preds, ids[test], task[test])
        if hold_out_objects and name == "scalp":
            test_objects = [item for scene in split_report["catalog"].values() for item in scene["test"]]
            split_report["crossed_bootstrap"] = crossed_interval(
                y[test], preds, ids[test], objects[test], catalog, test_objects)
            reference = predict(x[dev], y[dev], x[test])
            split_report["all_object_reference_on_same_test"] = evaluate(
                y[test], reference, ids[test], task[test])
            split_report["all_object_reference_training_counts"] = np.bincount(y[dev]).tolist()
    gaze_summary = None
    if gaze_dir:
        g = np.array(gaze_matched)
        gaze_summary = dict(all_rows_matched=matched_rows, prompt_ms_range=[min(prompt_delays), max(prompt_delays)],
                            train_counts=np.bincount(y[fit & g]).tolist(),
                            test_counts=np.bincount(y[held & g]).tolist())
        pair = [model["balanced_accuracy"] - control["balanced_accuracy"]
                for model, control in zip(result["scalp_plus_gaze"]["subjects"], result["gaze"]["subjects"])
                if model["balanced_accuracy"] is not None and control["balanced_accuracy"] is not None]
        rng = np.random.default_rng(519)
        delta = rng.choice(pair, size=(10000, len(pair))).mean(axis=1)
        gaze_summary["paired_combined_minus_gaze"] = float(np.mean(pair))
        gaze_summary["paired_bootstrap_95"] = np.quantile(delta, [.025, .975]).tolist()
    report = dict(dataset="ds005189 1.0.2", class_order=["Know", "Remember"], aligned=aligned,
                archived_target_epochs=count_targets, uncompressed_bytes=total_raw, zip_bytes=total_zip,
                training_counts=np.bincount(y[fit]).tolist(), test_counts=np.bincount(y[held]).tolist(),
                gaze_control=gaze_summary, models=result)
    if hold_out_objects:
        report["object_holdout"] = split_report
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--gaze-dir", type=Path)
    parser.add_argument("--hold-out-objects", action="store_true",
                        help="reserve five targets per scene as well as ten participants")
    args = parser.parse_args()
    result = run(args.snapshot, args.cache, args.gaze_dir, hold_out_objects=args.hold_out_objects)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
