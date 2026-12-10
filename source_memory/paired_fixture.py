"""Generate and score a labeled synthetic paired-send session without recording anyone."""
import argparse
from pathlib import Path
from uuid import UUID

import numpy as np

from source_memory.paired_send import CAL, LEADS, SCHEMA, TEST, blind_predict
from tools.active_send import TRAIN, save
from tools.paired_memory_score import grade


def synthetic_capture(log, encoded, missing=(), conflict_trial=None, *, seed=519, strength=3, right_bias=0):
    if log["origin"] != "synthetic" or len(encoded) != len(log["trials"]):
        raise ValueError("Fixtures require an explicitly synthetic session")
    rng = np.random.default_rng(seed)
    period = 2600
    n = len(encoded)*period
    uv = rng.normal(0, 1, (n, len(LEADS))).astype("float32")
    left, right = np.zeros(n, dtype=np.uint8), np.zeros(n, dtype=np.uint8)
    for i, (row, bit) in enumerate(zip(log["trials"], encoded)):
        starts = period*i + 100 + 215*np.arange(10)
        sides = np.asarray(row["green_left"])
        inverted = set()
        if i == conflict_trial:
            # Reverse the last two responses on each side, preserving the ten-flash majority.
            for side in (0, 1):
                inverted.update(starts[sides == side][-2:])
        for at, side in zip(starts, sides):
            (left if side else right)[at:at+63] = 1
            amplitude = (2*int(bit)-1) * (2*side-1)
            if at in inverted:
                amplitude = -amplitude
            response = strength*amplitude + right_bias*(2*side-1)
            uv[at+45:at+75, :8:2] += response
            uv[at+45:at+75, 1:8:2] -= response
        end = int(starts[-1]) + 215
        left[end:end+63] = 1
        right[end+1:end+64] = 1
        if i in missing:
            uv[starts[0], 0] = np.nan
    return dict(session=log["session"], origin="synthetic", rate_hz=250, unit="uV", channels=LEADS,
                sample=np.arange(n), uv=uv, green_left=left, green_right=right)


def fixture(*, frozen=False):
    rng = np.random.default_rng(940)
    session = UUID(int=940 if frozen else 941)
    base = dict(protocol=SCHEMA, session=str(session), origin="synthetic", status="complete")
    trials = []
    for i in range(CAL+TEST):
        while True:
            bits = rng.permutation([0, 1]*5).tolist()
            s = "".join(map(str, bits))
            if "1111" not in s and "0000" not in s:
                break
        trials.append(dict(trial=str(UUID(int=i+1)), green_left=bits))
    log = dict(**base, trials=trials)
    key = dict(**base, trials=[])
    encoded = TRAIN.tolist()
    for i, row in enumerate(trials[CAL:]):
        studied = i % 2
        reported = studied ^ int(i % 4 >= 2)
        encoded.append(reported ^ int(i % 4 in (1, 3)))
        key["trials"].append(dict(trial=row["trial"], studied=("left", "right")[studied],
                                  report=None if i == 10 else ("left", "right")[reported],
                                  send_end_ms=(i+CAL)*10400+9000, report_ms=(i+CAL)*10400+9800,
                                  feedback_ms=None))
    conflict_trial = None if frozen else CAL+9
    return log, key, synthetic_capture(log, encoded, missing=[CAL+11], conflict_trial=conflict_trial)


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("output", type=Path)
    cmd.add_argument("--inputs-only", action="store_true", help="leave prediction and scoring to separate processes")
    cmd.add_argument("--frozen", action="store_true", help="generate the original 03ac session from 80ce03a")
    args = cmd.parse_args()
    directory = args.output
    directory.mkdir(exist_ok=True, parents=True)
    if any(directory.iterdir()):
        cmd.error("Choose an empty fixture directory")
    log, key, capture = fixture(frozen=args.frozen)
    save(directory/"manifest.json", log)
    save(directory/"key.json", key)
    np.savez_compressed(directory/"capture.npz", **capture)
    if args.inputs_only:
        return
    with np.load(directory/"capture.npz", allow_pickle=False) as raw:
        predictions = blind_predict(log, raw)
    save(directory/"predictions.json", predictions)
    save(directory/"score.json", grade(predictions, key))


if __name__ == "__main__":
    main()
