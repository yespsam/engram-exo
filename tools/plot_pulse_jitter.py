"""Plot recall accuracy under uniform, trial-specific timing shifts."""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt

from tools.plot_held_direction import configure_fonts


def draw(report):
    zh = configure_fonts()
    fig, ax = plt.subplots(figsize=(7.4, 3.8), layout="constrained")
    series = (("same_day", "当天回忆" if zh else "Same-day recall", "#006c72", "o"),
              ("next_day", "隔天回忆" if zh else "Next-day recall", "#9d4520", "s"))
    for batch, label, color, marker in series:
        levels = report["cohorts"][batch]["levels"]
        x = [r["max_offset_ms"] for r in levels]
        scores = [r["accuracy"] for r in levels]
        ax.fill_between(x, [100*s["interval_95"][0] for s in scores], [100*s["interval_95"][1] for s in scores],
                        color=color, alpha=.11, linewidth=0)
        ax.plot(x, [100*s["estimate"] for s in scores], color=color, label=label, marker=marker, markersize=4)
    for y in (50, 70):
        ax.axhline(y, linestyle="--", color="#777777", linewidth=.8)
    ax.set(ylim=(40, 90), xticks=[0, 40, 80, 120, 160, 200, 300, 400],
           title="固定 1.375 µV 脉冲，改变每次出现的时间" if zh else "Fixed 1.375 µV pulse with variable timing",
           xlabel="随机提前或推迟的最大幅度（毫秒）" if zh else "Maximum random advance or delay (ms)",
           ylabel="期望左右平衡准确率（%）" if zh else "Expected balanced accuracy (%)")
    ax.legend(frameon=False, loc="upper right")
    return fig


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    fig = draw(json.loads(args.report.read_text()))
    if args.output.suffix.lower() == ".svg":
        fig.savefig(args.output, metadata={"Date": None})
        args.output.write_text("\n".join(line.rstrip() for line in args.output.read_text().splitlines()) + "\n")
    else:
        fig.savefig(args.output, dpi=150)
