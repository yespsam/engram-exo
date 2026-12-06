"""Plot the paired timing-training comparison on each held-out recall cohort."""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt

from tools.plot_held_direction import configure_fonts


def draw(report):
    zh = configure_fonts()
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.7), sharey=True, layout="constrained")
    for ax, (batch, title) in zip(axes, (("same_day", "当天回忆" if zh else "Same-day recall"),
                                         ("next_day", "隔天回忆" if zh else "Next-day recall"))):
        levels = report["cohorts"][batch]["levels"]
        widths = [r["max_offset_ms"] for r in levels]
        for model, label, color, marker, style in (
                ("aligned_training", "准时训练" if zh else "Aligned training", "#475a6f", "o", "--"),
                ("jitter_training", "偏移训练" if zh else "Jitter training", "#007469", "s", "-")):
            values = [100 * r[model]["estimate"] for r in levels]
            ax.plot(widths, values, marker=marker, markersize=3.4, linestyle=style, label=label, color=color)
        ax.axhline(70, color="#8c6551", linestyle=":", linewidth=1)
        ax.set(title=title, xlabel="测试时最大时间偏移（毫秒）" if zh else "Maximum test jitter (ms)",
               xticks=[0, 40, 100, 200, 300, 400], ylim=(48, 80))
    axes[0].set_ylabel("期望左右平衡准确率（%）" if zh else "Expected balanced accuracy (%)")
    axes[1].legend(loc="upper right", frameon=False)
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
