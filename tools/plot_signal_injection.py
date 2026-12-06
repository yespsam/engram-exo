"""Plot the synthetic amplitude response and the weak-signal detection boundary."""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt

from tools.plot_held_direction import configure_fonts


def draw(report):
    zh = configure_fonts()
    fig, (full, weak) = plt.subplots(1, 2, figsize=(9.6, 3.65), layout="constrained")
    series = (("same_day", "当天回忆" if zh else "Same-day recall", "#006c72", "o"),
              ("next_day", "隔天回忆" if zh else "Next-day recall", "#9d4520", "s"))
    for name, label, color, marker in series:
        levels = report["cohorts"][name]["levels"]
        x = [r["amplitude_uv"] for r in levels]
        acc = [100*r["accuracy"] for r in levels]
        full.plot(x, acc, marker=marker, markersize=3.3, color=color, label=label)
        small = [r for r in levels if .5 <= r["amplitude_uv"] <= 2]
        weak.plot([r["amplitude_uv"] for r in small], [100*r["gain_adjusted_lower"] for r in small],
                  marker=marker, markersize=4, color=color)
    limit = report["replicated_detection"]["lowest_passing_uv"]
    for ax in (full, weak):
        if limit is not None:
            ax.axvline(limit, color="#686868", linestyle=":", linewidth=1)
        ax.grid(axis="y", alpha=.15)
        ax.set_xlabel("每对电极的注入峰值差（µV）" if zh else "Peak injected pair difference (µV)")
    full.axhline(50, color="#777777", linestyle="--", linewidth=.9)
    full.set(ylim=(40, 103), title="全部强度" if zh else "Full amplitude sweep",
             ylabel="左右平衡准确率（%）" if zh else "Balanced accuracy (%)")
    full.legend(frameon=False, loc="center right", bbox_to_anchor=(1, .4))
    weak.axhline(0, color="#555555", linewidth=1)
    weak.set(xticks=[.5, 1, 1.375, 2], xticklabels=["0.5", "1", "1.375", "2"],
             title="弱信号区间" if zh else "Weak-signal region",
             ylabel="相对零注入的增益下限（百分点）" if zh else "Adjusted lower bound of gain (pp)")
    return fig


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    figure = draw(json.loads(args.report.read_text()))
    if args.output.suffix.lower() == ".svg":
        figure.savefig(args.output, metadata={"Date": None})
        args.output.write_text("\n".join(line.rstrip() for line in args.output.read_text().splitlines()) + "\n")
    else:
        figure.savefig(args.output, dpi=160)
