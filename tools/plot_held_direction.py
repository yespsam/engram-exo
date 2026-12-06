"""Plot the frozen held-out rank profile and reference profile."""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager


def configure_fonts():
    fonts = ["Hiragino Sans GB", "Noto Sans CJK SC", "Microsoft YaHei", "SimHei"]
    installed = {f.name for f in font_manager.fontManager.ttflist}
    chinese = next((f for f in fonts if f in installed), None)
    plt.rcParams.update({"svg.fonttype": "none", "svg.hashsalt": "held-direction", "font.size": 11,
                         "font.family": [chinese or "DejaVu Sans", "sans-serif"],
                         "axes.spines.right": False, "axes.spines.top": False})
    return chinese


def draw(report):
    tuning = report["tuning"]
    chinese = configure_fonts()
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


def draw_replication(report):
    chinese = configure_fonts()
    fig, ax = plt.subplots(figsize=(6.8, 3.3), layout="constrained")
    ax.axhline(0, color="#6e7982", linewidth=1, linestyle=":")
    ax.axvline(0, color="#cbd5db", linewidth=1, zorder=0)
    for mode, label, marker, color in (("scalp", "头皮脑电", "o", "#086d62"), ("ocular", "眼电", "s", "#8c4862")):
        t = report["tuning"][mode]
        x = np.r_[t["offset_degrees"], 180]
        y = np.r_[t["excess_rank"], t["excess_rank"][0]]
        ax.plot(x, y, label=label if chinese else mode.capitalize(), color=color,
                marker=marker, markersize=4, linestyle="-" if mode == "scalp" else "--")
    ax.set(xlabel="相对真实方向的角度（度）" if chinese else "Offset from studied direction (degrees)",
           ylabel="高于随机配对的平均排名" if chinese else "Mean rank minus pairing baseline",
           title="同次回忆的头皮脑电与眼电" if chinese else "Scalp and eye signals on the same recalls",
           xticks=np.arange(-180, 181, 45), ylim=(-.26, .26))
    ax.legend(loc="upper left", frameon=False, ncols=2, fontsize=10)
    ax.grid(axis="y", alpha=.15)
    return fig


def draw_study(report):
    chinese = configure_fonts()
    fig, ax = plt.subplots(figsize=(7.6, 3.4), layout="constrained")
    cases = ("study_early", "recall_early", "study_late", "recall_late")
    ax.axvline(0, color="#6f777e", linewidth=1, linestyle=":")
    for mode, color, mark, offset in (("scalp", "#086d62", "o", -.14), ("ocular", "#8c4862", "s", .14)):
        profiles = [report["profiles"][f"{k}_{mode}"] for k in cases]
        val = np.array([p["adjusted_slope"] for p in profiles])
        low, high = np.array([p["slope_interval_95"] for p in profiles]).T
        label = {"scalp": "头皮脑电", "ocular": "眼电"}[mode] if chinese else mode.capitalize()
        ax.errorbar(val, np.arange(4) + offset, xerr=[val - low, high - val], fmt=mark, color=color,
                    markersize=5, capsize=3, label=label)
    labels = (["学习 · 圆点可见", "回忆 · 同一早窗", "学习 · 圆点已消失", "回忆 · 同一晚窗"] if chinese else
              ["Study · dot visible", "Recall · early", "Study · dot absent", "Recall · late"])
    ax.set(yticks=np.arange(4), yticklabels=labels, ylim=(3.5, -.5),
           xlabel="每靠近真实方向 45° 的平均排名变化（95% 区间）" if chinese else
                  "Adjusted rank slope per 45° toward the target (95% interval)",
           title="学习与回忆的配对八方向测试" if chinese else "Direction tuning in paired study and recall")
    ax.legend(loc="upper center", bbox_to_anchor=(.5, -.18), ncols=2, frameon=False)
    ax.grid(axis="x", alpha=.15)
    return fig


def draw_voltage_comparisons(report):
    chinese = configure_fonts()
    keys = ("early_scalp_minus_direction_alpha", "early_scalp_minus_binary_alpha", "early_scalp_minus_early_ocular")
    labels = (["电位 − 八方向 α 波", "电位 − 二分类 α 波", "电位 − 同窗眼电"] if chinese else
              ["Voltage − direction alpha", "Voltage − binary alpha", "Voltage − eye signals"])
    fig, ax = plt.subplots(figsize=(7.2, 3.1), layout="constrained")
    ax.axvline(0, color="#6f777e", linewidth=1, linestyle=":")
    for cond, color, mark, shift in (("study", "#086d62", "o", -.13), ("recall", "#8c4862", "s", .13)):
        stats = [report["conditions"][cond]["comparisons"][k] for k in keys]
        point = 100 * np.array([v["gain"] for v in stats])
        lo, hi = 100 * np.array([v["paired_interval_95"] for v in stats]).T
        label = {"study": "圆点可见", "recall": "无圆点回忆"}[cond] if chinese else cond.capitalize()
        ax.errorbar(point, np.arange(len(keys)) + shift, xerr=[point - lo, hi - point], fmt=mark, color=color,
                    markersize=5, capsize=3, label=label)
    ax.set(yticks=np.arange(len(keys)), yticklabels=labels, ylim=(2.5, -.5),
           xlabel="平衡准确率差（百分点，配对 95% 区间）" if chinese else "Balanced accuracy difference (pp, paired 95% intervals)",
           title="同一组记录上的早期电位准确率差" if chinese else "Early-voltage accuracy differences on matched recalls")
    ax.legend(loc="upper center", bbox_to_anchor=(.5, -.22), ncols=2, frameon=False)
    ax.grid(axis="x", alpha=.15)
    return fig


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("svg", type=Path)
    args = parser.parse_args()
    report = json.loads(args.report.read_text())
    if "visible_voltage_passes_target" in report:
        fig = draw_voltage_comparisons(report)
    elif "profiles" in report:
        fig = draw_study(report)
    else:
        fig = draw_replication(report) if "ocular" in report["tuning"] else draw(report)
    fig.savefig(args.svg, format="svg", metadata={"Date": None})
    args.svg.write_text("\n".join(line.rstrip() for line in args.svg.read_text().splitlines()) + "\n")
