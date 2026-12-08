# 最后一次看到词时的脑电，能否预测随后说出哪个词

问题限定在同一张词表的两个候选词中。两词都显示三次，长度与最后一次显示时长相同，末次位置相距最多三格。口述记录提供答案：在该表的有效自由回忆时段，一个词被准确说出一次，另一个词没有被提及。参与者可能记得未报告的词。[固定版本数据](https://github.com/OpenNeuroDatasets/ds005411/blob/25d6f8c3ca6fca57f411366cdcb573bad2a4478d/README)

## 结果

上一轮日志清点有 45 人、348 张词表各含至少一对候选。严格区分早晚列表、剔除跨训练和测试的目标词并配平末次呈现顺序后，23 人进入本轮，涵盖 50 个访问记录。全部通过质控，每人保留 84 至 215 条匹配的双极通道。共有 70 道训练题、84 道留出题。每人仅有 2 至 8 道训练题，其中 17 人只有 2 道。每人有 2 至 8 道测试题。

| 预测依据 | 留出题得分 | 按人等权正确率 | 按人重抽样 95% 区间 |
| --- | ---: | ---: | ---: |
| 本人训练，末次呈现后脑电 | 45 / 84 | 52.54% | 42.39%–62.68% |
| 本人训练，末次呈现前脑电 | 43 / 84 | 48.19% | 38.04%–57.97% |
| 只用三次呈现位置 | 42.5 / 84 | 46.92% | 34.96%–58.51% |
| 其他人训练，末次呈现后脑电 | 41 / 84 | 51.09% | 41.30%–60.87% |
| 其他人训练，末次呈现前脑电 | 47 / 84 | 53.99% | 41.30%–65.94% |

主方法比二选一的机会期望 42 题多答对 3 题，总正确率为 53.57%。按预案各人等权后，比 50% 高 2.54 个百分点。23 人中，6 人高于机会水平、4 人低于、13 人持平（单侧 p=0.377）。主方法相对呈现前对照的平均差为 +4.35 个百分点（95% 区间 −9.42 至 +18.85，单侧 p=0.696），相对时序对照为 +5.62 个百分点（−11.59 至 +23.37，p=0.407）。三项比较都未过预定门槛。位置对照分差相同时记半分。跨人辅助分析每位留出者可用的他人训练题为 8 至 68 道。[题单摘要](repfr-report-plan.json) · [封存分数摘要](repfr-report-features.json) · [完整评分](repfr-report-result.json)

同一批留出事件上，判断短片段处于刺激前或后的对照得到 197 / 336，按人等权为 60.24%（95% 区间 54.89%–65.67%，单侧 p=0.00636）。这个结果说明该取样能测到一般的呈现反应。本轮未检出能可靠预测随后口述的额外信号。每道题预先指定两个词且两者的报告结局不同，测试的只是两者排序。对没有说出的词，无法从这里判断是否已遗忘。

## 独立复验的样本余量

主结果封存后，仅用日志清点下一轮可用的样本。如果训练和测试都限定于前三轮完全未用的列表和目标词，625 张剩余列表里有 189 张能组成同类型候选题，分布在 40 人中。若希望每人至少 8 道训练、4 道测试，光按每人列表数判断就最多只有 3 人。若要求至少 4 道训练、2 道测试，上限也只有 12 人。这还是执行早晚切分、顺序配平、跨侧词汇排除和波形质控前的上限，无法满足 20 人的确认样本门槛。下一步可先查一批有更多个人训练样本且有逐词口述记录的独立参与者，保留“随后是否报告”这个行为终点。[容量清点](repfr-report-capacity.json) · [清点程序](../tools/repfr_report_capacity.py)

## 读波形前锁定的设计

- 沿用前两轮对完整列表、双极颅内通道、旧列表副本和旧目标词的排除。每表最多提一题。按每人的访问编号、场内实际时间，先用较早列表训练，再用较晚列表测试。两侧的目标词均不能出现在对方任何有候选题的列表，自己的目标词只使用一次。训练和测试各自有一半题的正确词较早显示、一半较晚。每侧至少两题。在可行切分中优先最大化两侧题数的较小值，再最大化总题数，然后取较早切分。固定哈希决定配题顺序。选题可用口述标签，测试时的分类器只接收呈现期间各候选词的脑电特征。
- 主方法在本人较早题目上拟合分类器。对每个候选词取末次呈现后 150 至 650 毫秒的五个频带对数相对功率，沿用上轮的去均值、Hann 窗及 4–8、8–14、14–30、30–50、70–100 Hz 频带。用两类训练均值和合并类内方差训练线性判别器，标准差下限为 0.25。比较同题两个分数，选较高者。分差绝对值不超过 1e-10 计半分。
- 呈现前对照取同一批词末次出现前 550 至 50 毫秒，独立训练、独立作答。时序对照只输入该词三次出现的表内位置（从零起算后除以 26），用相同训练题和判别器预测。另检验模型能否区分一般的呈现前与呈现后，每个候选词各贡献一前一后两段。所有口述音频、开口时间、反应时间和词名均不作为预测特征。
- 辅助分析用其他参与者的训练列表建立可跨人的模型。对每个词、每个频带取所有合格通道的第 25、50、75 百分位，再按相同线性规则拟合。每次留出一整个人，用其原先锁定的测试题评分。删除与该人测试题有词汇泄漏的训练题组：训练列表中不得含该人任何测试目标词，训练目标词不得出现在其入选测试列表。每组两题保持呈现先后平衡。没有合格训练组时不计该人的辅助结果。这个分析在主结论之外单列。
- 要求上一词在窗口开始前留有余量（在目标前至少 575 毫秒结束），相邻两位置是不同词，目标持续至少 675 毫秒。所用列表的日志相对时间与采样时钟误差不超过 100 毫秒。删除任何入选窗口平直或饱和超过 1% 的通道，通过所有场次同名、同类型、同单位及参考方式匹配，至少保留 4 条。若未通过则整人移出且不补题。
- 主要终点是每人测试题二选一正确率的等权平均，另报总命中。至少 20 人，主方法同时高于 50%、呈现前对照和时序对照（按人单侧精确符号检验均 p≤0.05，且平均差为正），才判为得到超出这些对照的口述预测证据。按人重抽样 20,000 次（种子 7803）给出 95% 区间。这套题在已知两词口述结局相异的条件下评估排序，不能据此估计任意一个词被说出的绝对概率。

## 核验与复现

独立程序从原始 WORD、REC_START、REC_WORD、REC_END 日志重建答案和时间边界，从 EDF 字节区间逐电极重取波形，再拟合本人和跨人模型。逐题核实了三次呈现、配对、词表隔离、报告次数、他人训练组的排除条件和命中数。所有方法的分数最大绝对差约为 1.14 × 10⁻¹³。主流程重新生成的题单、逐段预测和汇总结果与封存文件逐字节一致。[独立核验程序](../tools/repfr_report_audit.py)

先按[上轮说明](REPFR_STATE.md)准备固定版本 RepFR1 仓库和前两轮题单，在项目根目录运行。公开仓库只含程序、承诺哈希和汇总。逐词标签、预测与原始脑电在本地重建。

```sh
mkdir -p work/repfr-report
python -m tools.repfr_report plan work/repfr-word/ds005411 work/repfr-word/plan.json work/repfr-state/plan.json work/repfr-report/plan.json > work/repfr-report/plan-lock.json
cmp work/repfr-report/plan-lock.json docs/repfr-report-plan.json
python -m tools.repfr_report prepare work/repfr-word/ds005411 work/repfr-report/plan.json work/repfr-word/cache work/repfr-report/ledger.json > work/repfr-report/features.json
cmp work/repfr-report/features.json docs/repfr-report-features.json
python -m tools.repfr_report score work/repfr-report/plan.json work/repfr-report/ledger.json > work/repfr-report/result.json
cmp work/repfr-report/result.json docs/repfr-report-result.json
python -m tools.repfr_report_audit work/repfr-word/ds005411 work/repfr-word/cache work/repfr-word/plan.json work/repfr-state/plan.json work/repfr-report/plan.json work/repfr-report/ledger.json work/repfr-report/result.json
python -m tools.repfr_report_capacity work/repfr-word/ds005411 work/repfr-word/plan.json work/repfr-state/plan.json work/repfr-report/plan.json > work/repfr-report/capacity.json
cmp work/repfr-report/capacity.json docs/repfr-report-capacity.json
```
