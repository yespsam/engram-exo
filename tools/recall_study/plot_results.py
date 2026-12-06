"""Plot error tolerance on simulated pulses and decoding accuracy on unmodified recalls."""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from tools.plot_held_direction import configure_fonts


def draw(folder):
    chinese = configure_fonts()
    def label(zh, en):
        return zh if chinese else en

    def read(name):
        return json.loads((folder / f"{name}.json").read_text())["results"]

    budgets = read("budget")["cohorts"]
    real = read("real")
    fig, (left, right) = plt.subplots(1, 2, figsize=(10.4, 4.4), layout="constrained")
    colors = ["#087469", "#934367"]
    groups = [label("当天", "Same day"), label("隔天", "Next day")]
    radii = list(range(0, 201, 20))
    measures = ["fixed", "selected", "ocular", "click"]
    for idx, (key, color, group) in enumerate(zip(("same_day", "next_day"), colors, groups)):
        cohort = budgets[key]
        accuracy = [100 * cohort["grid"][f"accuracy_{r}"]["value"] for r in radii]
        left.plot(radii, accuracy, marker="o", color=color, markersize=4, label=group)
        left.axhline(100 * cohort["fixed"], color=color, lw=1.2, ls="--")
        for j, measure in enumerate(measures):
            score = real[key]["scores"][measure]
            mean = 100 * score["value"]
            lo, hi = (100 * v for v in score["ci95"])
            right.errorbar(mean, j + (-.11, .11)[idx], xerr=[[mean-lo], [hi-mean]],
                           color=color, fmt=("o", "s")[idx], markersize=5, capsize=3)
    left.set(title=label("模拟脉冲 · 对齐容许多大误差", "Simulated pulse · alignment tolerance"),
             xlabel=label("定位误差均匀分布的半宽（毫秒）", "Half-width of uniform timing error (ms)"),
             ylabel=label("左右平衡准确率（%）", "Left/right balanced accuracy (%)"),
             xticks=range(0, 201, 40), ylim=(54, 78))
    handles, labels = left.get_legend_handles_labels()
    handles.append(Line2D([], [], color="#53606b", ls="--"))
    left.legend(handles, labels + [label("同色虚线为固定时窗", "Dashed: fixed window")],
                loc="upper right", frameon=False, fontsize=9)
    right.axvline(50, ls=":", color="#737d80")
    right.set(title=label("真实回忆 · 模型和参与者的判断", "Unmodified recalls · model and participant"),
              xlabel=label("左右平衡准确率及 95% 区间（%）", "Balanced accuracy and 95% interval (%)"),
              yticks=range(4), yticklabels=[label("固定时窗", "Fixed window"), label("新模型", "Selected model"),
                                            label("仅眼电", "Eye signals"), label("本人作答", "Participant")],
              ylim=(3.5, -.5), xlim=(36, 100))
    right.legend([Line2D([], [], color=c, marker=m, ls="") for c, m in zip(colors, ("o", "s"))],
                 groups, loc="upper right", frameon=False, fontsize=9)
    left.grid(axis="y", alpha=.16)
    right.grid(axis="x", alpha=.16)
    return fig


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    figure = draw(args.results)
    metadata = {"Date": None} if args.output.suffix == ".svg" else {}
    figure.savefig(args.output, dpi=145, metadata=metadata)
    if args.output.suffix == ".svg":
        lines = args.output.read_text().splitlines()
        args.output.write_text("\n".join(line.rstrip() for line in lines) + "\n")
    plt.close(figure)
