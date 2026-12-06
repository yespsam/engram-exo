"""Plot the published offset curve and held-out trial scores from the IEM report."""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


def draw(report):
    plt.rcParams.update({"font.size": 9, "svg.fonttype": "none", "svg.hashsalt": "engram-exo-iem",
                         "axes.spines.right": False, "axes.spines.top": False})
    fig, (a, b) = plt.subplots(1, 2, figsize=(8.6, 3.15), layout="constrained")
    group = report["group"]
    x = np.r_[group["offset_degrees"], 180]
    y = np.r_[group["mean_curve"], group["mean_curve"][0]]
    sem = np.r_[group["curve_sem"], group["curve_sem"][0]]
    a.fill_between(x, y - sem, y + sem, color="#b6ded7", alpha=.8)
    a.plot(x, y, marker="o", markersize=4, color="#176a63")
    a.set(title="Direction tuning across 27 participants", xlabel="Offset from studied direction (degrees)",
          ylabel="Mean channel response (a.u.)", xticks=[-180, -90, 0, 90, 180], ylim=(0, .55))
    a.text(.02, .97, "Shading: ±1 SEM", va="top", transform=a.transAxes, color="#425b59")

    b.axvline(50, linewidth=1.1, linestyle="--", color="#5c6470")
    b.axvline(70, linewidth=1.1, linestyle=":", color="#865e38")
    for j, (key, color) in enumerate((("scalp", "#176a63"), ("ocular", "#6c788c"), ("click", "#3e5583"))):
        score = report["single_trial"]["scores"][key]
        acc = 100 * score["accuracy"]
        lo, hi = 100 * np.array(score["interval"]["percentile_95"])
        b.errorbar(acc, j, xerr=[[acc - lo], [hi - acc]], fmt="o", markersize=5, capsize=3, color=color)
        b.text(acc, j - .20, f"{acc:.2f}%", ha="center", va="bottom", color=color)
    b.set(title="One prediction per held-out recall", xlabel="Balanced accuracy (%)",
          xlim=(40, 100), ylim=(2.65, -.75), yticks=[0, 1, 2], yticklabels=["Scalp EEG", "Eye signals", "Click"])
    b.text(50, 2.52, "chance", color="#5c6470", ha="center")
    b.text(70, 2.52, "project target", color="#865e38", ha="center")
    for ax in (a, b):
        ax.title.set_fontweight("semibold")
        ax.set_axisbelow(True)
        ax.grid(axis="y", alpha=.16)
    return fig


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("svg", type=Path)
    args = parser.parse_args()
    fig = draw(json.loads(args.report.read_text()))
    fig.savefig(args.svg, format="svg", metadata={"Date": None})
    lines = args.svg.read_text().splitlines()
    args.svg.write_text("\n".join(line.rstrip() for line in lines) + "\n")
