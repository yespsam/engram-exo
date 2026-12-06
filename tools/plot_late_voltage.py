"""Plot recall accuracy of the frozen visual classifier, with ordinary and adjusted intervals."""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt

from tools.plot_held_direction import configure_fonts


def draw(report):
    zh = configure_fonts()
    fig, ax = plt.subplots(figsize=(7.4, 3.6), layout="constrained")
    starts = report["window_starts_ms"]
    for row, start in enumerate(starts):
        key = str(start)
        score = report["conditions"]["recall"][key]["scalp"]
        if key in report["delayed_tests"]:
            lo, hi = report["delayed_tests"][key]["scalp"]["family_interval"]
            ax.hlines(row, 100*lo, 100*hi, color="#94a4ad", linewidth=2,
                      label=("多重比较校正区间" if zh else "Multiplicity-adjusted interval") if row == 1 else None)
        lo, hi = score["interval_95"]
        ax.hlines(row, 100*lo, 100*hi, color="#086d62", linewidth=5,
                  label=("逐窗 95% 区间" if zh else "Pointwise 95% interval") if row == 0 else None)
        ax.scatter(100*score["accuracy"], row, color="#112f35", s=28, zorder=3)
    ax.axvline(50, color="#777777", linewidth=1, linestyle=":")
    ax.set(yticks=range(len(starts)), yticklabels=[f"{v}–{v+300} ms" for v in starts], ylim=(4.5, -.5),
           xlabel="无圆点回忆的左右平衡准确率（%）" if zh else "Recall balanced accuracy (%)",
           title="固定早期视觉模型后，各回忆时窗的表现" if zh else "Frozen visual model across recall windows")
    ax.legend(loc="upper center", bbox_to_anchor=(.5, -.20), ncols=2, frameon=False)
    ax.grid(axis="x", alpha=.13)
    return fig


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("svg", type=Path)
    args = parser.parse_args()
    fig = draw(json.loads(args.report.read_text()))
    fig.savefig(args.svg, format="svg", metadata={"Date": None})
    args.svg.write_text("\n".join(line.rstrip() for line in args.svg.read_text().splitlines()) + "\n")
