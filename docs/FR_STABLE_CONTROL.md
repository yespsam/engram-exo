# 用同一个人的对照词校正两场脑电差异

## 评分前锁定的方案

在上一轮 24 位测试者以外，56 人各出一题。目标词两场都出现，仅一场在自由回忆时被说出。另一个词两场都被说出，或两场都未被说出。每个词保持自己在两场的列表位置、显示时长和语言，且两词在每场来自不同列表。行为标签来自完整口述时段。训练沿用此前 57 位单场参与者的训练题，与两批测试者均无身份重叠。[候选人数清点](fr-same-word-control-inventory.json)

- 对只能提供一个方向的参与者采用其唯一方向。能提供两个方向的人按固定盐 `exo-fr-stable-control-v1` 与编号的 SHA-256 排序，依次填满早场目标 28 人及晚场目标 28 人。对每个人在所选方向用固定哈希从合法的场次、目标词和对照词组合中取一题，不看波形。如质控失败，记录原因，不补题。
- 与上一轮共用提取和拟合代码、训练者、词汇排除、共同双极电极筛选、时窗、频带和固定模型。两词先按字典顺序给出电极窗口，解码器不给词名、词的角色或报告次数。评估校正时使用预先指定的目标与对照身份。该题检验已知目标词的报告场次。[固定模型及输入](FR_SAME_WORD_REPORT.md)
- 分别求目标词和对照词的“晚场减早场”模型得分。用目标词差值减去对照词差值。结果为正时选晚场，为负时选早场。绝对值 ≤1e-10 计半分。主指标为呈现后 150–650 毫秒的校正命中率；同样方法单独训练、评估呈现前 550–50 毫秒。另报告不扣除对照的准确率、按报告方向的命中数和区分呈现前后时窗的表现。
- 每人一题，报告单人等权均值、按人重抽样 20,000 次的 95% 区间（种子 7803）及单侧精确符号检验。沿用上一轮的通过标准，至少 20 位可用参与者，校正后主指标对 50% 和对呈现前校正模型的平均差均大于零且两项 p≤0.05。报告质控后的早晚方向计数，如失衡须同时报告只猜较多方向的基线。主检验未通过时，停止扩充这一模型的报告场次实验，转向回忆内容。

## 结果

56 位测试者的波形全部可用，早、晚方向各 28 人。主模型答对 **28/56**，按人的 95% 区间为 **37.5%–62.5%**。早场报告与晚场报告各答对 14/28。相对 50% 的单侧检验 p=0.553。呈现前校正模型也答对 28/56。呈现后相对呈现前，13 人改善、13 人变差、30 人持平，单侧 p=0.577。不校正时呈现后答对 25/56，呈现前答对 27/56。在单独的时窗识别对照中，448 个时窗有 247 个被分到正确的前后时段（55.13%）。目标判断未通过预定门槛，本项目停止为这套报告场次模型扩样。[完整评分](fr-stable-control-result.json)

独立程序从口述及原始 EDF 字节重新构建了训练与测试标签并复算 896 个测试分数。正确数及主检验一致，最大绝对数值误差 8.89 × 10⁻¹⁶。重新运行主流程，题单、分数和评分文件逐字节一致。对照词的两场口述均为一次的有 11 题，两场均未提及的有 45 题。该任务的行为标签描述口述，无法区分哪些未报告的词仍被记得。[独立核验](fr-stable-control-audit.json)

## 复现

在项目根目录使用前序实验相同的元数据仓库、排除题单和本地 EDF 缓存。[输入准备](FR_SAME_WORD_REPORT.md)

```sh
out=work/fr-stable-control
fr=work/fr-report-dose/ds004789
rep=work/repfr-word/ds005411
prior=work/fr-same-word-report/plan.json
mkdir -p "$out"
python -m tools.fr_stable_control plan "$fr" "$rep" work "$prior" "$out/plan.json" > "$out/plan-lock.json"
cmp "$out/plan-lock.json" docs/fr-stable-control-plan.json
python -m tools.fr_stable_control prepare "$fr" "$out/plan.json" work/fr-eeg-cache "$out/ledger.json" > "$out/features.json"
cmp "$out/features.json" docs/fr-stable-control-features.json
python -m tools.fr_stable_control score "$out/plan.json" "$out/ledger.json" > "$out/result.json"
cmp "$out/result.json" docs/fr-stable-control-result.json
python -m tools.fr_same_word_report_audit "$fr" "$rep" work/fr-eeg-cache "$out/plan.json" "$out/ledger.json" "$out/result.json" --stable-after "$prior"
```
