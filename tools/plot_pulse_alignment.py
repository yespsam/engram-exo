"""Plot direction accuracy with fixed, known-time and estimated-time windows."""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt

from tools.plot_held_direction import configure_fonts


def draw(report):
    zh = configure_fonts()
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 3.9), sharey=True, layout="constrained")
    for ax, (batch, title) in zip(axes, (("same_day", "当天回忆" if zh else "Same-day recall"),
                                         ("next_day", "隔天回忆" if zh else "Next-day recall"))):
        levels = report["cohorts"][batch]["levels"]
        widths = [r["width_ms"] for r in levels]
        for model, label, color, marker, style in (
                ("fixed", "固定时窗" if zh else "Fixed window", "#475a6f", "o", "--"),
                ("known", "已知时刻" if zh else "Known time", "#007469", "s", "-"),
                ("estimated", "脑电估时" if zh else "EEG-estimated time", "#aa471d", "^", "-.")):
            values = [100 * r["accuracy"][model]["estimate"] for r in levels]
            ax.plot(widths, values, marker=marker, markersize=3.4, linestyle=style, label=label, color=color)
        ax.axhline(70, color="#8c6551", linestyle=":", linewidth=1)
        ax.set(title=title, xlabel="测试时最大时间偏移（毫秒）" if zh else "Maximum test jitter (ms)",
               xticks=[0, 40, 100, 200, 300, 400], ylim=(48, 84))
    axes[0].set_ylabel("期望左右平衡准确率（%）" if zh else "Expected balanced accuracy (%)")
    axes[1].legend(loc="upper right", ncol=3, columnspacing=.9, handlelength=1.5, fontsize=9, frameon=False)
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
