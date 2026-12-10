"""Draw first-minute occupancy strips directly from the published side runs."""
import argparse
from io import BytesIO
from pathlib import Path
import json

import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch
import numpy as np


def draw(directory, output):
    panels = [('initial-own', '模拟 · 初测'), ('replication-own', '模拟 · 复验'), ('observed', '真实单蝇')]
    colors = ['#6b7275', '#ead9ab', '#eef0ef', '#147462']  # missing, low, tie, high
    plt.rcParams.update({'font.family': 'sans-serif', 'font.sans-serif':
                         ['Heiti SC','Noto Sans CJK SC','WenQuanYi Zen Hei','DejaVu Sans'],
                         'svg.fonttype':'none', 'svg.hashsalt':'odor-side-runs'})
    fig, axs = plt.subplots(3, 1, sharex=True, figsize=(10, 5.6),
                            gridspec_kw={'height_ratios':[64,64,28]})
    fig.subplots_adjust(left=.14, right=.99, bottom=.11, top=.89, hspace=.14)
    for ax, (key, label) in zip(axs, panels):
        tracks = [json.loads(s) for s in (directory/(key+'.jsonl')).read_text().splitlines()]
        frame_rows = [[-1 if side is None else side for side, n in t['runs'] for _ in range(n)]
                      for t in tracks]
        ax.imshow(np.array(frame_rows), vmin=-1.5, vmax=2.5, cmap=ListedColormap(colors),
                  interpolation='none', aspect='auto', extent=(0,60,len(tracks),0))
        ax.set_yticks([])
        ax.set_ylabel(f'{label}\n{len(tracks)} 条',rotation=0,ha='right',va='center',labelpad=8)
        for spine in ax.spines.values():
            spine.set_visible(False)
    axs[-1].set_xlabel('测试时间（秒）')
    handles = [Patch(facecolor=colors[i],label=s) for i,s in [(3,'高奖励侧'),(1,'低奖励侧'),
                                                               (0,'缺测')]]
    fig.legend(handles=handles,loc='upper center',ncol=3,frameon=False)
    buffer = BytesIO()
    fig.savefig(buffer, format='svg', dpi=120, metadata={'Date':None})
    output.write_bytes(b'\n'.join(line.rstrip() for line in buffer.getvalue().splitlines()) + b'\n')
    plt.close(fig)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('svg',type=Path)
    args = parser.parse_args()
    draw(args.directory, args.svg)
