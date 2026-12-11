"""Describe the published failures from sealed frames, without simulating or rescoring."""
from math import isclose
from pathlib import Path
from statistics import mean

from tools.fly_crossing_depth import side
from tools.fly_exploration_step import own_unit, unpack
from tools.fly_fresh_clock import manifest
from tools.odor_walk import STEPS, rows
from tools.odor_walk_bouts import verified_json


ROOT = Path(__file__).resolve().parents[1] / 'docs/fly-fresh-clock'
RECEIPT = 'eb9330c6cdfd759ca251498f3d56334eee2806a6275ff52a1a61bb4e78abd29f'
SCORE = '3de585fd0f2b133a7cb00062a9f56e9c332fac257712c8f47df6bfd4ab03d18b'
RULES = ('baseline', 'slow_clock')
BATCHES = {'initial': '新初测', 'replication': '新复验'}


def batch_rows(base, published):
    sources = {(r['pair'], r['target']): r for r in rows(base / 'source.jsonl')}
    blind = {r['token']: r for r in rows(base / 'blind.jsonl')}
    deliveries = {(r['pair'], r['target'], r['arm']): blind[r['token']]
                  for r in rows(base / 'references.jsonl')}
    result = []
    for line, training in enumerate(rows(base / 'training.jsonl'), 1):
        pair, target = training['pair'], training['target']
        group = 'AB'[target]
        history = f'[{pair:02d}-{group}](fly-fresh-clock/{base.name}/training.jsonl#L{line})'
        high_port = training['train_a_side'] * (1 if target == 0 else -1)
        food = [sum(reward for port, reward in training['events'] if port == p)
                for p in (high_port, -high_port)]
        record = dict(history=history, pair=pair, group=group, food=f'{food[0]}/{food[1]}')
        for rule in RULES:
            unit = {}
            for arm in ('source', 'own', 'empty'):
                row = sources[pair, target] if arm == 'source' else deliveries[pair, target, arm]
                packed = row['states'][rule]
                frames = unpack(packed)
                near = sum(side(v) for v in frames)
                unit[arm] = (near - STEPS) * (1 if target == 0 else -1)
                if arm == 'own':
                    unit['shallow'] = own_unit(frames, target)['returned_shallow']
                if arm == 'empty' and packed != deliveries[pair, 1-target, arm]['states'][rule]:
                    raise ValueError('Empty A/B records must share the same path for this comparison')
            unit['gap'] = unit['own'] - unit['source']
            record[rule] = unit
        result.append(record)

    # Reconcile signed group means with the unrounded published values.
    for group in 'AB':
        sealed = published['handoff']['groups'][group]
        members = [r['slow_clock'] for r in result if r['group'] == group]
        for arm in ('source', 'own', 'empty', 'gap'):
            expected = sealed['own_minus_source'] if arm == 'gap' else sealed['conditions'][arm]['mean']
            check(mean(r[arm] for r in members) / STEPS, expected)
    for rule in RULES:
        expected = published['means'][rule]
        check(mean(r[rule]['shallow'] for r in result), expected['returned_shallow'])
        check((1 + mean(r[rule]['own'] for r in result) / STEPS) / 2, expected['occupancy'])
    return result


def check(actual, expected):
    if not isclose(actual, expected, abs_tol=1e-12, rel_tol=0):
        raise ValueError(f'Published aggregate mismatch: {actual} vs {expected}')


def reference_flag(value, limit):
    return '超' if abs(value) > limit else '内'


def table(columns):
    return ['| ' + ' | '.join(columns) + ' |', '|' + ' --- |' * len(columns)]


def breakdown(root=ROOT):
    if manifest(root) != verified_json(root / 'receipt.json', RECEIPT):
        raise ValueError('A sealed ledger has changed')
    published = verified_json(root / 'score.json', SCORE)
    batches = {b: batch_rows(root / b, published['batches'][b]) for b in BATCHES}
    lines = [
        '# 整体走慢失败拆分 · 逐只明细',
        '',
        '点击编号可回到该批训练日志的原行。配对编号沿用账本的 00–31，A、B 标出训练时的高奖励气味。「食物 高/低」是该只在两种气味各八次训练中实际获得食物的次数。',
        '',
        '偏好指数以整数分子列出，除以 900 即为原指数。正值偏向该只训练时的高奖励气味。每只的有符号分子除以（900 × 32），就是它对本组均值的贡献。',
        '「超/内」只标注个体数值相对于既有组界线的位置，按绝对值严格比较，恰在边界记「内」。原判据作用于有符号数的组均值，本实验没有逐只及格线。',
    ]
    for b, members in batches.items():
        lines += ['', f'## {BATCHES[b]} A 组自己档偏离旧实例', '',
                  '差为自己档减旧实例。原、慢两列标记的参照线均为 ±90/900（±0.10）。', '']
        lines += table(['训练历史', '食物 高/低', '原 · 旧', '原 · 自己', '原 · 差', '慢 · 旧',
                        '慢 · 自己', '慢 · 差', '差的变化（慢−原）', '原 / 慢'])
        for r in members:
            if r['group'] == 'A':
                old, slow = (r[k] for k in RULES)
                lines.append(f"| {r['history']} | {r['food']} | {old['source']} | {old['own']} | {old['gap']} "
                             f"| {slow['source']} | {slow['own']} | {slow['gap']} | {slow['gap']-old['gap']} "
                             f"| {reference_flag(old['gap'], 90)} / {reference_flag(slow['gap'], 90)} |")
    lines += ['', '## 新初测空档偏向', '',
              '每行是一对。A、B 读同一空档，走过相同路径，按照各自相反的高奖励气味计分。两组同一对的超线标记相同。参照线为 ±135/900（±0.15）。', '']
    lines += table(['训练历史 A / B', '原 · 空档 A', '慢 · 空档 A', 'A 变化', '原 · 空档 B', '慢 · 空档 B', 'B 变化', '原 / 慢'])
    pairs = {(r['pair'], r['group']): r for r in batches['initial']}
    for i in range(32):
        a, b = pairs[i, 'A'], pairs[i, 'B']
        old, slow = (a[k]['empty'] for k in RULES)
        lines.append(f"| {a['history']} / {b['history']} | {old} | {slow} | {slow-old} "
                     f"| {b['baseline']['empty']} | {b['slow_clock']['empty']} | {old-slow} "
                     f"| {reference_flag(old, 135)} / {reference_flag(slow, 135)} |")
    lines += ['', '## 新复验自己档的浅返与高奖励侧占时', '',
              '浅返单位为次。占时以 900 帧中靠近高奖励侧的等效帧数列出，平局帧计一半。每行的帧差除以（64 × 900）再乘 100，即为对整批占时差的贡献（百分点）。浅返差除以 64 即为对整批每只均数变化的贡献。协议只比较两种规则的整批均数与历史参照的距离。', '']
    lines += table(['训练历史', '食物 高/低', '原 · 浅返', '慢 · 浅返', '次数差', '原 · 高奖励帧',
                    '慢 · 高奖励帧', '帧差'])
    for r in batches['replication']:
        old, slow = (r[k] for k in RULES)
        before, after = ((unit['own'] + STEPS) / 2 for unit in (old, slow))
        lines.append(f"| {r['history']} | {r['food']} | {old['shallow']} | {slow['shallow']} "
                     f"| {slow['shallow']-old['shallow']} | {before:g} | {after:g} | {after-before:g} |")
    return '\n'.join(lines)


if __name__ == '__main__':
    print(breakdown())
