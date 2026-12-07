"""Plot the first mid-stride checkpoint and the unpaired real walking clip."""
import argparse
import json
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np


def plot(result, path):
    mpl.rcParams.update({"font.family": "sans-serif", "font.sans-serif":
                         ["STHeiti", "Noto Sans CJK SC", "DejaVu Sans"],
                         "axes.unicode_minus": False, "svg.fonttype": "none",
                         "svg.hashsalt": "engram-fly-stride", "font.size": 11,
                         "axes.spines.top": False, "axes.spines.right": False})
    case = result["seeds"][0]["cases"][0]
    sample = case["foot_height_mm"]
    fig, (top, bottom) = plt.subplots(2, 1, figsize=(8, 6.7), layout="constrained")
    for key, label, color, style, width in (
        ("reference", "持续行走", "#38495c", "-", 3.8),
        ("pose_cpg", "恢复姿态、速度和节律", "#24a49c", "--", 2.2),
        ("pose_reset", "仅恢复姿态和速度", "#be5135", "-", 2),
    ):
        top.plot(sample["ms"], sample[key], label=label, color=color, ls=style, lw=width)
    for landing, color in ((case["reference_landing"], "#21857f"),
                           (case["branches"]["pose_reset"]["landing"], "#be5135")):
        if landing is not None:
            top.axvline(landing["ms"], ls=":", lw=1.5, color=color)
    top.set(title="模拟中的同一次抬脚   ·   虚线竖标表示落地时刻",
            xlabel="交接后经过的时间（毫秒）", ylabel="左前足末段中心高度（毫米）", xlim=(0, 45))
    top.legend(frameon=False, fontsize=9)
    real = result["walking"]
    height = np.array(real["relative_height"])
    bottom.plot(range(real["frames"][0], real["frames"][1] + 1),
                (height - height.min()) / np.ptp(height), color="#3f638f", marker="o", ms=3)
    bottom.set(title="实拍果蝇的独立片段   ·   左前爪相对胸部的起伏",
               xlabel="原始视频帧号", ylabel="归一化高度", ylim=(-.05, 1.08))
    for ax in (top, bottom):
        ax.grid(axis="y", color="#d9dfe5", lw=.6)
    fig.savefig(path, dpi=160, metadata={"Date": None} if path.suffix == ".svg" else {})
    plt.close(fig)
    if path.suffix == ".svg":
        path.write_text("\n".join(line.rstrip() for line in path.read_text().splitlines()) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    plot(json.loads(args.results.read_text()), args.output)
