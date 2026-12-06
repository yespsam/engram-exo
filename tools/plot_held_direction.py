"""Plot the frozen held-out rank profile and reference profile."""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager


def draw(report):
    tuning = report["tuning"]
    fonts = ["Hiragino Sans GB", "Noto Sans CJK SC", "Microsoft YaHei", "SimHei"]
    installed = {f.name for f in font_manager.fontManager.ttflist}
    chinese = next((f for f in fonts if f in installed), None)
    plt.rcParams.update({"svg.fonttype": "none", "svg.hashsalt": "held-direction", "font.size": 11,
                         "font.family": [chinese or "DejaVu Sans", "sans-serif"],
                         "axes.spines.right": False, "axes.spines.top": False})
    fig, ax = plt.subplots(figsize=(6.8, 3.3), layout="constrained")
    x = np.r_[tuning["offset_degrees"], 180]
    ax.axvline(0, color="#cbd5db", linewidth=1, zorder=0)
    for key, label, color, style in (
        ("baseline_rank", ("随机配对基线", "Random pairing"), "#666f79", "--"),
        ("observed_rank", ("真实配对", "Observed pairing"), "#086d62", "-"),
    ):
        y = tuning[key]
        ax.plot(x, np.r_[y, y[0]], style, label=label[0 if chinese else 1], color=color,
                marker="o" if key == "observed_rank" else None, markersize=4)
    ax.set(xlabel="相对真实方向的角度（度）" if chinese else "Offset from studied direction (degrees)",
           ylabel="平均排名（8 为最高）" if chinese else "Mean channel rank (8 = highest)",
           title="留出图片的八方向脑电分数" if chinese else "Eight-direction responses on held-out objects",
           xticks=x, yticks=np.arange(4.3, 4.81, .1), ylim=(4.27, 4.81))
    ax.legend(loc="upper left", frameon=False, fontsize=10)
    ax.grid(axis="y", alpha=.15)
    return fig


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("svg", type=Path)
    args = parser.parse_args()
    fig = draw(json.loads(args.report.read_text()))
    fig.savefig(args.svg, format="svg", metadata={"Date": None})
    args.svg.write_text("\n".join(line.rstrip() for line in args.svg.read_text().splitlines()) + "\n")
