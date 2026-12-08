# 增加个人训练题能否改善后续口述预测

FR1 的正式列表含 12 个不同词，呈现后完成算术干扰，再自由口述。我们保留 RepFR1 实验的行为终点，用屏幕呈现时的脑电预测同表两个词中哪一个随后被本人说出。FR1 中目标词在本表只呈现一次，上轮 RepFR1 取第三次呈现。因此本轮检验跨任务的适用性，训练量的影响另在同一批 FR1 测试题上比较。[FR1 固定数据版本](https://github.com/OpenNeuroDatasets/ds004789/blob/d11145061fdd9b8996ce0ccd5ef30690bca560f6/README)

## 筛查与结果

固定版本 FR1 有 273 个参与者编号，RepFR1 有 47 个，两个集合共有 1 个编号。FR1 的 113 位单场参与者与 RepFR1 全部编号均无重叠。7 人缺少所需双极记录目录，49 人凑不足配平的早晚题单。其余 57 人全部通过波形质控，共 456 道训练题和 410 道留出题，每人保留 14 至 196 个合格双极通道。57 人中有 53 人曾入选本项目较早的 FR1 行为顺序研究，其旧题列表及目标词已排除。这里的参与者独立性特指相对于上轮 RepFR1 口述实验，依据是公开编号。

| 个人训练题数 | 同一批 410 道留出题得分 | 按人等权正确率 | 按人重抽样 95% 区间 |
| --- | ---: | ---: | ---: |
| 2 题，平均全部 4 个配平组合 | 205.75 | 50.44% | 47.70%–53.31% |
| 4 题，平均全部 6 个配平组合 | 208.67 | 51.22% | 48.50%–54.04% |
| 8 题 | 214 | 52.19% | 47.37%–57.09% |

2 和 4 题的分数先对每个模型单独判题，再对训练组合取平均，所以会出现小数。8 题模型实际答对 214 / 410（52.20%），二选一的随机期望为 205 道。8 题相比 2 题平均提高 1.75 个百分点（95% 区间 −1.92 至 +5.54）。27 人提高、22 人降低、8 人持平，预定单侧 p=0.284。增加训练题的检验未通过。

8 题模型相对机会水平，21 人较高、18 人较低、18 人持平，单侧 p=0.375。只用呈现前脑电答对 199 / 410，按人等权为 47.59%。呈现后高 4.61 个百分点（95% 区间 −1.75 至 +11.19，p=0.209）。只用呈现位置得到 205 / 410，由于正确词的先后已配平，每个人都为 50%。本轮未检出超过三项对照的口述预测证据。对同批短片段判断处于词出现前还是出现后，得到 1,046 / 1,640，按人等权为 63.69%（95% 区间 60.31%–67.20%）。一般呈现反应可以测到。受试者有无报告该词，由逐词口述日志判断。未提及仍可能有记忆。[题单摘要](fr-report-dose-plan.json) · [波形封存摘要](fr-report-dose-features.json) · [完整评分](fr-report-dose-result.json)

## 下一项可以验证的对照

两候选词本身的可记性可能不同。一个更直接的问题是，同一个人两次在相同表内位置看到同一个词，能否从脑电判断他在哪一次随后说出了它。主结果封存后只清点日志，从 FR1 的 160 位多场参与者中排除与 RepFR1 重叠的编号，筛查 159 人。剔除以前 FR1 实验的题目列表和完整词序副本，要求同一词在两场各自的完整列表中只出现一次，且两次的语种、位置、呈现时长一致，口述记录为一次提及和一次未提及。

共 91 人有此类对照，共计 388 个“词 × 访问对”组合。有 24 人的 48 个访问对还能再找到另一个词，恰好在相反的那一场被说出，且两词在每场来自不同列表。可用这两词配平“总猜较晚那场”的策略。一个人可以贡献多组，48 并非独立人数。本项仅为日志覆盖，尚未核验这些查询的共同电极或盲测准确率。[覆盖汇总](fr-same-word-report-inventory.json) · [清点程序](../tools/fr_same_word_report_inventory.py)

## 独立核验

第二套程序按电极从缓存的 EDF 原始字节重提每个窗口，从事件日志重建所有口述答案与配平条件，核对身份、列表及词的隔离，并重新拟合全部 2、4、8 题组合。逐段决策分数最大绝对差约为 6.82 × 10⁻¹³。总得分、逐人均值和 5 项符号检验一致。重新运行主流程后题单、逐段分数和汇总与封存文件逐字节相同。[独立核验程序](../tools/fr_report_dose_audit.py)

## 读波形前锁定的规则

- 清点 FR1 事件表，以数据集共同使用的公开参与者编号与 RepFR1 全部事件表交叉核对。选 FR1 中只有一次访问的人，排除与 RepFR1 编号重叠者。这样也避免使用本项目此前多场 FR1 脑电研究的参与者。剔除同人此前入选 FR1 跨人行为题的列表、该列表的词序副本及对应的目标词。
- 每张完整正式列表最多一题。两词等长，显示时长相同，位置相距不超过 3 格。在完整且位于学习之后的口述时段，一个被逐词记录准确报告一次，一个未被提及。沿用上轮的时钟、窗口、饱和及通道质控。未报告是行为标签。
- 每人用较早列表的 8 道配平训练题，在其较晚列表中保留 4、6 或 8 道配平测试题。两侧目标词不出现在对方任何有候选题的列表中，同一侧不复用列表或目标词。训练和测试各自有一半题的正确词较早呈现，另一半较晚。沿用固定哈希排序的成组配对规则。遍历时间切分，在满足 8 道训练题的前提下优先保留最多测试题，再取最早切分。所有合格者入组。双极记录目录缺失或波形质控失败时不补人或补题。
- 复用 RepFR1 的本人分类器及呈现后 150 至 650 毫秒五频带对数相对功率。呈现前 550 至 50 毫秒独立训练与评分。位置对照仅输入唯一一次呈现的表内位置。另用同批事件检验能否分清呈现前后。口述事件只用于构造与核对答案。预测不给模型词名、语音、回答时间或列表编号。
- 8 道训练题由 4 组组成，每组两题的正确呈现先后相反。固定同一批测试题，2 题模型遍历全部 4 种选组，4 题模型遍历全部 6 种选组，各模型的命中率取平均。8 题模型用全部 4 组。这样每道训练题在同一档位被使用相同次数。每组评分的相似分差在 1e-10 内计半分。
- 主指标为每位参与者留出题正确率的等权平均，同时报告总得分。按人重抽样 20,000 次（种子 7803）给出 95% 区间。至少 20 人，8 题呈现后模型须同时超过机会水平、呈现前模型和位置对照（预定单侧按人精确符号检验均 p≤0.05，且平均差为正）才算通过。另以配对的 8 题减 2 题作训练量检验，同样要求方向为正且单侧 p≤0.05。训练量结果与主指标分别报告。

## 复现

需要 Git、curl 及本项目研究环境中的 NumPy、SciPy。使用上轮的 RepFR1 元数据仓库核对身份，FR1 双极 EDF 按需读带版本号的字节区间。逐题词名、口述标签和波形留在本地，GitHub 提供汇总、锁定指纹及程序。以下命令从项目根目录运行。

```sh
mkdir -p work/fr-report-dose work/fr-order
git clone --bare --depth=1 --branch 3.1.0 https://github.com/OpenNeuroDatasets/ds004789.git work/fr-report-dose/ds004789
git -C work/fr-report-dose/ds004789 fetch --depth=1 origin 3d0d0814555aa7db55a1ac0b60b674a57c43be82
# 若已有上轮核验过的 FR1 行为题单，可直接使用。
python -m tools.fr_order lock work/fr-report-dose/ds004789 work/fr-order/plan.json > work/fr-order/lock.json
cmp work/fr-order/lock.json docs/fr-order-lock.json
python -m tools.fr_report_dose plan work/fr-report-dose/ds004789 work/repfr-word/ds005411 work/fr-order/plan.json work/fr-report-dose/plan.json > work/fr-report-dose/plan-lock.json
cmp work/fr-report-dose/plan-lock.json docs/fr-report-dose-plan.json
python -m tools.fr_report_dose prepare work/fr-report-dose/ds004789 work/fr-report-dose/plan.json work/fr-eeg-cache work/fr-report-dose/ledger.json > work/fr-report-dose/features.json
cmp work/fr-report-dose/features.json docs/fr-report-dose-features.json
python -m tools.fr_report_dose score work/fr-report-dose/plan.json work/fr-report-dose/ledger.json > work/fr-report-dose/result.json
cmp work/fr-report-dose/result.json docs/fr-report-dose-result.json
python -m tools.fr_report_dose_audit work/fr-report-dose/ds004789 work/repfr-word/ds005411 work/fr-eeg-cache work/fr-order/plan.json work/fr-report-dose/plan.json work/fr-report-dose/ledger.json work/fr-report-dose/result.json
```
