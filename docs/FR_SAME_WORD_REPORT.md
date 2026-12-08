# 同一个人看见同一个词，模型能判断哪一次后来被说出来了吗？

本实验使用 FR1 公开颅内脑电。每道题有同一个人的两次访问和两个词。每个词两次出现时，其表内位置、呈现时长和语言都相同。甲词只在第一场说出，乙词只在第二场说出。目标是仅根据看到词时的波形，把两个词分别分配给后来报告它们的那一场。[FR1 数据说明](https://github.com/OpenNeuroDatasets/ds004789/blob/d11145061fdd9b8996ce0ccd5ef30690bca560f6/README)

## 评分前锁定的方法

- 沿用上一轮事件清点的人员、完整列表、重复词序、口述时段及信号窗口筛选。每对访问只取一题，两词在每场分属不同列表。有多种合法组合时，选固定盐 `exo-fr-same-word-report-v1`、参与者编号、两场编号及两词按字典排序的 SHA-256 最小组合。题单及答案在提取新波形前封存。口述未提及只表示本次自由回忆没有报告这个词。[事件清点](fr-same-word-report-inventory.json)
- 训练仅使用前一实验 57 位单场参与者各自锁定的 8 道训练题。每两题构成一组，正确词在列表中的早晚方向相反。测试对象是另一批多场参与者。对于每道测试题，只要训练组的任一列表包含测试目标词，或训练组的任一目标词出现在这道测试题的四张列表中，整组排除。至少需要 10 名可用训练者和 20 道训练题。[训练队列](FR_REPORT_DOSE.md)
- 每个出现取呈现前 550 至 50 毫秒和呈现后 150 至 650 毫秒，在五个固定频带计算中心化对数功率。训练者只根据自己的 16 次训练词呈现做波形质控。测试时两场各检验两个词的前后窗口，只保留两场名称、类型、单位和参考一致且均通过质控的电极，至少四个。每次出现独立提取各频带跨电极的第 25、50、75 百分位。复用固定的带方差下限线性分类器，每道保留训练题等权。模型输入仅有频谱，无词名或口述资料。质控失败不补题。
- 主指标为整题命中。对每个词分别计算第二场减第一场的报告分，差值较大的词分给第二场，另一个分给第一场。这个比较可抵消同一道题中两词共有的场次分数偏移。两个可行分配的机会水平为 50%。另外逐词独立选择得分最高的一场，报告它的正确率。分差绝对值不超过 1e-10 计半分。
- 分别用呈现前和呈现后的信号训练并判断报告方向。另训练前后时窗分类器，作为对信号和对齐的核查。先在每人内部平均，再让每人等权。用固定种子 7803 按人重抽样 20,000 次给出 95% 区间，同时列出实际题数及得分。主检验至少需要 20 人，呈现后的整题准确率对 50% 以及对呈现前模型的平均差均为正，且两项单侧按人精确符号检验均 p≤0.05，才判定通过。独立逐词与时窗结果用于描述。同一个人的多道题可能共用场次或词，因此统计推断以人为单位。

## 结果

24 人的 48 对访问全部通过信号质控。呈现后模型正确分配了 **31/48 题**，按人等权为 **55.65%**（95% 区间 **37.50%–73.51%**）。按人对机会水平的单侧检验 p=0.262，呈现后对呈现前 p=0.240，两项均未通过预定门槛。该样本尚不能确认看到词时的信号能可靠预测它在哪一场被说出。[完整评分](fr-same-word-report-result.json)

| 判断 | 得分 / 判断数 | 按人等权正确率 | 按人重抽样的 95% 区间 |
| --- | ---: | ---: | ---: |
| 两词同时分配，呈现后 | 31 / 48 | 55.65% | 37.50%–73.51% |
| 两词同时分配，呈现前 | 23 / 48 | 49.01% | 30.56%–67.16% |
| 每词独立选场，呈现后 | 62 / 96 | 60.22% | 49.26%–70.98% |
| 每词独立选场，呈现前 | 47 / 96 | 52.03% | 39.88%–63.99% |
| 判断波形取自呈现前还是呈现后 | 213 / 384 | 56.99% | 52.83%–61.64% |

18 人各贡献 1 题，3 人各 2 题，其余 3 人分别贡献 3、7、14 题。直接把所有题放在一起算得到 64.58%，会给题多的人更大权重。按人计算，有 13 人的呈现后整题准确率高于 50%，9 人低于，2 人持平。呈现后减呈现前的按人平均差为 +6.65 个百分点，95% 区间为 −24.31 至 +37.70 个百分点。

训练波形来自另外 57 人。剔除词汇重叠后，每道题使用了 48 至 57 人的 192 至 324 道训练题。每次判断只在给定词和给定场次之间进行。未口述的词也可能仍被记得。这个任务没有测量可自由提取的记忆内容，也没有人的记忆写入或载体转移。[题单指纹](fr-same-word-report-plan.json) · [揭晓答案前封存的分数指纹](fr-same-word-report-features.json)

## 独立核验与复现

第二套程序由 FR1 事件记录重建训练及测试口述答案，从原始 EDF 字节复算 768 个分数，并核对整题、逐词、时窗分类的总得分、按人区间和主检验。分数最大绝对误差为 8.33 × 10⁻¹⁶。主流程重复运行时，题单、逐段决策和评分文件逐字节相同。[核验结果](fr-same-word-report-audit.json) · [核验代码](../tools/fr_same_word_report_audit.py)

在项目根目录运行。准备固定版本 FR1、RepFR1 元数据仓库和已有研究的本地输入。沿用以往的 `work/fr-order/plan.json`、`work/fr-within/plan.json`、`work/fr-visible/ledger.json`、`work/fr-three/plan.json`、`work/fr-onset/plan.json`、`work/fr-wave-word/plan.json`、`work/fr-report-dose/plan.json`。程序检查这些输入与已封存的指纹一致。[外部训练题单](FR_REPORT_DOSE.md) · [跨场词题单](FR_WAVE_WORD.md) · [旧列表排除流程](FR_ONSET.md)

```sh
out=work/fr-same-word-report
fr=work/fr-report-dose/ds004789
rep=work/repfr-word/ds005411
mkdir -p "$out"
python -m tools.fr_same_word_report plan "$fr" "$rep" work "$out/plan.json" > "$out/plan-lock.json"
cmp "$out/plan-lock.json" docs/fr-same-word-report-plan.json
python -m tools.fr_same_word_report prepare "$fr" "$out/plan.json" work/fr-eeg-cache "$out/ledger.json" > "$out/features.json"
cmp "$out/features.json" docs/fr-same-word-report-features.json
python -m tools.fr_same_word_report score "$out/plan.json" "$out/ledger.json" > "$out/result.json"
cmp "$out/result.json" docs/fr-same-word-report-result.json
python -m tools.fr_same_word_report_audit "$fr" "$rep" work/fr-eeg-cache "$out/plan.json" "$out/ledger.json" "$out/result.json"
python -m tools.fr_same_word_control_inventory "$fr" "$rep" work "$out/plan.json" > "$out/control-inventory.json"
cmp "$out/control-inventory.json" docs/fr-same-word-control-inventory.json
```

## 下一轮可用的数据

排除这一轮的 24 位测试者后，还有 67 人有符合条件的同词报告变化。其中 **56 人**还看过另一个可作对照的词。该对照词在两场都被说出或两场都未说出，且在两场都与目标词分属不同列表。每个词保持自己在两场的呈现位置、时长与语言。80 对场次可提供这样的组合。从每人取一题可以配成 28 人在较早场报告目标词、28 人在较晚场报告目标词。下一轮可用对照词估计同一个人的场次分数偏移，检验校正后能否定位目标词被报告的那一场。这是根据事件记录得到的覆盖人数，波形质控和预测表现仍待检验。[清点结果](fr-same-word-control-inventory.json)
