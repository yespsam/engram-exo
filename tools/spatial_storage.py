"""Test archival fidelity and prediction changes on the published spatial holdout."""
import argparse
import io
import json
from pathlib import Path
import zipfile

import numpy as np

from engram.cartridge import atomic_write
from tools.recognition import predict
from tools.spatial_recall import LOCK, item_split, log_alpha, measure, read_epochs, source_file
from tools.wave_archive import LENGTH, METHODS, decode, encode, nor_roundtrip, zip_entry


def posterior(wave):
    bands = log_alpha(wave)
    return bands[:, ::2] - bands[:, 1::2]


def run(cache, export=None):
    specs = json.loads(LOCK.read_text())
    people = sorted(map(int, specs))
    if len(people) != 27:
        raise ValueError("Expected the published spatial-recall cohort")
    totals = {m: dict(archive_bytes=0, programmed_bytes=0, changed_values=0,
                      max_abs_error_uv=0., squared_error=0., identical_archives_after_readback=0,
                      identical_waveforms=0) for m in METHODS}
    restored_features = {m: [] for m in METHODS}
    train_x, train_y, test_x, test_y, test_ids = [], [], [], [], []
    raw_bytes = 0
    exported = {}
    catalog = None
    for person in people:
        source = specs[str(person)]
        trials, wave, times = read_epochs(source_file(cache, person, source, fetch=False))
        if catalog is None:
            catalog = set(trials["pairings"])
            train_items, test_items = item_split(catalog)
        if set(trials["pairings"]) != catalog:
            raise ValueError("Stimulus vocabulary differs")
        training = person in people[:18]
        select = np.isin(trials["names"], train_items if training else test_items)
        window = np.ascontiguousarray(wave[select, :8][:, :, (times >= 400) & (times < 1200)])
        reference = posterior(window)
        y = trials["target"][select]
        if training:
            train_x.extend(reference)
            train_y.extend(y)
            continue
        test_x.extend(reference)
        test_y.extend(y)
        test_ids.extend([person] * len(y))
        raw_bytes += window.nbytes
        indices = trials["source_indices"][select]
        original = window.astype("<f8", copy=False).tobytes()
        for method in METHODS:
            blob = encode(window, indices, person, source["sha256"], method)
            received = nor_roundtrip(blob)
            meta, restored = decode(received)
            if (not np.array_equal(meta["source_trial_zero_based"], indices) or
                    meta["subject"] != person or meta["source_file_sha256"] != source["sha256"]):
                raise ValueError("Read back the wrong source trials")
            same = restored.tobytes() == original
            if method != "float16-deflate" and not same:
                raise ValueError("Lossless reconstruction failed")
            stats = totals[method]
            stats["archive_bytes"] += len(blob)
            stats["programmed_bytes"] += len(blob) + LENGTH.size
            stats["identical_archives_after_readback"] += 1
            stats["identical_waveforms"] += int(same)
            difference = restored - window
            stats["changed_values"] += int(np.count_nonzero(difference))
            stats["max_abs_error_uv"] = max(stats["max_abs_error_uv"], float(np.abs(difference).max()))
            stats["squared_error"] += float(np.sum(difference ** 2))
            restored_features[method].extend(posterior(restored))
            if export and method == "deflate":
                exported[f"sub-{person}.zip"] = received

    x, y, truth, ids = map(np.asarray, (train_x, train_y, test_y, test_ids))
    # Evaluate all variants in one call to share a single fitted model and threshold.
    matrices = [test_x] + [restored_features[m] for m in METHODS]
    outputs = np.split(predict(x, y, np.vstack(matrices)), len(matrices))
    original_pred = outputs[0]
    for method, labels in zip(METHODS, outputs[1:]):
        stats = totals[method]
        stats["rmse_uv"] = float(np.sqrt(stats.pop("squared_error") / (raw_bytes // 8)))
        stats["savings_from_raw_archive"] = 1 - stats["archive_bytes"] / totals["raw"]["archive_bytes"]
        stats["changed_predictions"] = int(np.count_nonzero(labels != original_pred))
        stats["balanced_accuracy"] = measure(truth, labels, ids)["macro_balanced_accuracy"]
    if export:
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as z:
            guide = """这份归档保存了 Sutterer 等人实验 1 的 459 个脑电窗口，每个子 ZIP 对应一名公开研究参与者。
原数据 https://osf.io/r5wsf/ 。每个窗口含提示后 400–1,200 ms 的 8 路电压，采样率 250 Hz。
metadata.json 列出电极、源试次索引和 SHA-256。索引从 0 开始，可在源数据中查找实验标签。
解开外层 ZIP，在 ENGRAM//EXO 仓库的 Python 环境中读取一个子归档：
from pathlib import Path
from tools.wave_archive import decode
metadata, wave = decode(Path("sub-26.zip").read_bytes())
print(wave.shape)  # 试次、电极、采样点
"""
            zip_entry(z, "说明.txt", guide.encode())
            for name, blob in exported.items():
                zip_entry(z, name, blob)
        atomic_write(export, output.getvalue())
    return dict(dataset="Sutterer et al. 2019, experiment 1, day 2", test_people=people[18:],
                train_trials=len(y), test_trials=len(truth), reference_samples=raw_bytes // 8,
                reference_sample_bytes=raw_bytes, reference=measure(truth, original_pred, ids), methods=totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--export", type=Path, help="save the nine directly DEFLATE-compressed lossless archives in a ZIP")
    args = parser.parse_args()
    if args.export and args.export.resolve() == args.report.resolve():
        parser.error("Report and exported archive must have different paths")
    result = run(args.cache, args.export)
    atomic_write(args.report, (json.dumps(result, indent=2, allow_nan=False) + "\n").encode())
