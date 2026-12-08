# 用两个早期参考词校准个人阈值，能否改善对新词的逐词判断？

上轮 42 位测试者的动物和工具词逐个判断答对 44/84，同一人的两个词按分数排序答对 29/42。本轮固定原先 66 人的训练数据、模型权重和词汇划分。每位新参与者用同次访问中先看到的一个动物词和一个工具词设置个人阈值，再在该人后来看到的两个留出词上比较两种阈值。[原始模型和评分](CATFR_VISIBLE_CATEGORY.md)

## 读取新波形前的方案

- 筛查 catFR1、catFR2 及 catFR3 的固定版本和双极记录目录。按三套任务共用的参与者编号排除本项目此前两轮报告场次研究、开口前类别研究和看词类别研究所有已用的训练与测试人员。catFR2 与 catFR3 只纳入整张列表未标记刺激、其中每个看词事件均明确标为无刺激，且列表没有刺激事件的记录。catFR3 的通用词池文件名须配合四类资料核对，即任务、词池名、原英文词典和事件类别。[catFR1](https://github.com/OpenNeuroDatasets/ds004809/tree/2af9e88db8d4517883dd71733b5be654aa80f088) · [catFR2](https://github.com/OpenNeuroDatasets/ds005491/tree/9020ba1cb794206461b515d3cbe593d826cc122e) · [catFR3](https://github.com/OpenNeuroDatasets/ds005558/tree/5224509a4360d3de022326982b99bf4236ab644b)
- 四个词来自同一次访问中四张词序互不相同的列表，两张参考列表都结束后才开始两张测试列表。参考词来自训练词汇的一半，测试词来自另一半，且是该词在本场正式列表中的首次呈现。核对目标词的字典类别、相邻词、呈现前空白、显示时长和事件时钟。较晚的两个测试词严格匹配列表位置、字母数和呈现时长。此前训练的 66 人不再增减。
- 原标准也要求较早的两个参考词匹配位置、字母数和呈现时长。另设探索组，只放宽**参考词**的位置和字母数，同样要求两词显示时长相等。每人至多取一题，有原标准题时优先，组内以固定 SHA-256 排序决定。测试题资格和计分在读取波形前固定，两个组分别报告。
- 使用呈现后 150–650 毫秒的模型分数。原阈值为零，个人阈值为两个参考词分数的算术平均值。测试词得分高于阈值判工具，低于阈值判动物，差在 1e-10 内计半分。不根据参考词预测成功与否翻转类别方向。另对呈现前 550–50 毫秒的对照模型独立执行同一流程。参考电极从两段参考记录中筛定，每个后续词只在这些电极中剔除该次不合格通道。任何后续波形都不会改变先前的个人阈值。两种阈值使用同一测试分数。
- 主要比较为同一人同一组测试词上个人阈值减固定阈值的正确率差。按人等权，按人重抽样 20,000 次给出描述性区间。原标准验证至少 20 人，三项预设比较均要求平均差为正且按人单侧精确符号检验 p≤0.05，即校准后优于固定阈值、优于 50%、优于呈现前校准模型。另报告同人两词排序，用于核验减去同一阈值后排序不变。探索组即使观察到增加，也需独立复验。

## 数据覆盖和阈值校准结果

| 数据集 | 有双极记录目录的人数 | 排除已用编号后 | 有严格匹配的测试词对 | 满足原四列表标准 | 仅符合探索组 |
| --- | ---: | ---: | ---: | ---: | ---: |
| catFR1 | 244 | 89 | 14 | 0 | 4 |
| catFR2 | 18 | 2 | 0 | 0 | 0 |
| catFR3 | 7 | 0 | 0 | 0 | 0 |

人数按数据集分别统计。catFR2 与 catFR3 的数据集编号不同于 catFR1，参与者编号仍有重叠。原标准样本为 0，无法估计其校准效果。4 位探索组参与者均来自 catFR1，他们的 16 次词呈现全部通过质控。[题单与人数](catfr-personal-calibration-plan.json)

| 在同一批后期新词上判断 | 固定阈值 | 用两个早期词校准 |
| --- | ---: | ---: |
| 呈现后 150–650 毫秒 | 3/8 | 4/8 |
| 呈现前 550–50 毫秒 | 4/8 | 6/8 |

呈现后，1 人比固定阈值多答对一个词，3 人的命中数不变，配对单侧 p=0.50。四人均恰好答对两个词中的一个。两人的两个新词都被判成动物，另两人的两个新词都被判成工具。四人中，呈现后工具词得分高于动物词的有 0 人，呈现前有 3 人。移动同一个人的阈值不会改变两个词的排序。小样本中按人重抽样有些区间会退化成一个点，无法据此判断真实准确率或总体效应。[完整结果](catfr-personal-calibration-result.json)

独立实现根据原始事件、英文词典和 EDF 记录重建了 16 次词呈现，在已封存的训练特征上独立拟合原模型，复算 32 个分数，最大绝对差 2.78 × 10⁻¹⁶。校准前后总得分和按人配对检验一致。主流程重复生成的题单、分数和结果逐字节相同。[独立核验](catfr-personal-calibration-audit.json)

## 另行锁定的同人排序复查

为核对上轮出现的 29/42 同人排序命中，另取不在本轮校准题单、也不在此前研究中的 catFR1 参与者。同一人看见动物、工具各一个，仍要求两个留出词在本场正式列表中首次出现，来自不同列表且位置、长度、时长相同。沿用原模型的选题哈希与工具词早晚配平，不需要这批参与者提供较早的校准词。训练者、训练输入与上一轮完全相同。两项主比较是呈现后排序是否优于 50% 以及是否优于同题呈现前排序，至少 20 人且两项单侧按人精确符号检验均 p≤0.05、方向为正才能确认。此复查与个人阈值实验的人员和成绩都分别报告。

### 排序复查结果

剩余 10 人有合格的测试词对，按呈现先后配平后入组 8 人，全部通过质控。呈现后配对答对 **3/8**（对 50% 的单侧 p=0.855），呈现前答对 **5/8**。对同一个人逐题比较，呈现后有 0 人改善、2 人下降、6 人持平。工具词先出现时答对 2/4，后出现时答对 1/4。上轮的 29/42 没有在这批小样本中重现。逐词固定阈值结果为呈现后 9/16、呈现前 8/16。[复查题单](catfr-category-ranking-check-plan.json) · [完整结果](catfr-category-ranking-check-result.json)

独立 EDF 复算核验了这 8 人的 64 个测试分数，并核验开发数据、人员隔离、词汇隔离与首次呈现。最大绝对误差约 2.20 × 10⁻¹⁴。题单、波形特征和汇总重跑后逐字节相同。[独立核验](catfr-category-ranking-check-audit.json)

## 后续开发数据的脑区覆盖

现有模型对所有合格电极一起取功率的四分位数，电极来自哪个脑区没有作为输入。我们检查了原始 66 位训练者在所选访问的电极和通道表。63 人具有所用标准空间的两张表，也都有至少两个脑区各自匹配到四条双极通道。计数要求通道两个触点的半球和个体解剖标签 `ind.region` 同时一致，由此排除跨区或标记不明的通道。左侧和右侧颞中回各有 35 人达到四条通道，左右名单可能重合。这些是元数据覆盖人数，按波形质控后可能减少。下一种可在开发数据上比较的模型，是按脑区分别提取相同频带特征，再用相同的受试者划分和词汇划分与原模型比较。[脑区覆盖清点](catfr-region-inventory.json)

## 复现

沿用上轮工作目录、固定版本 catFR1、排除用的题单和原模型的特征账本。两个外部数据源只需 Git 元数据，若该库有可用波形，提取工具按版本号读取需要的 EDF 字节。[原模型输入准备](CATFR_VISIBLE_CATEGORY.md)

```sh
out=work/catfr-personal-calibration
check=work/catfr-category-ranking-check
cache=work/catfr-first-category/cache
mkdir -p "$out" "$check"
git clone --bare --depth=1 --branch 1.0.0 https://github.com/OpenNeuroDatasets/ds005491.git "$out/ds005491"
git clone --bare --depth=1 --branch 1.0.0 https://github.com/OpenNeuroDatasets/ds005558.git "$out/ds005558"
git -C "$out/ds005491" fetch --depth=1 origin e83bf323c0149aa487213fd6959fc1b461e83b2a
git -C "$out/ds005558" fetch --depth=1 origin bd95c510100a870a588ffe3a3b76bb75011b2356
python -m tools.catfr_personal_calibration plan work "$out/plan.json" > "$out/plan-lock.json"
cmp "$out/plan-lock.json" docs/catfr-personal-calibration-plan.json
python -m tools.catfr_personal_calibration prepare work "$out/plan.json" "$cache" "$out/ledger.json" > "$out/features.json"
cmp "$out/features.json" docs/catfr-personal-calibration-features.json
python -m tools.catfr_personal_calibration score "$out/plan.json" "$out/ledger.json" > "$out/result.json"
cmp "$out/result.json" docs/catfr-personal-calibration-result.json
python -m tools.catfr_personal_calibration_audit work "$cache" "$out/plan.json" "$out/ledger.json" "$out/result.json"
python -m tools.catfr_category_ranking_check plan work "$check/plan.json" > "$check/plan-lock.json"
cmp "$check/plan-lock.json" docs/catfr-category-ranking-check-plan.json
python -m tools.catfr_category_ranking_check prepare work "$check/plan.json" "$cache" "$check/ledger.json" > "$check/features.json"
cmp "$check/features.json" docs/catfr-category-ranking-check-features.json
python -m tools.catfr_category_ranking_check score "$check/plan.json" "$check/ledger.json" > "$check/result.json"
cmp "$check/result.json" docs/catfr-category-ranking-check-result.json
python -m tools.catfr_personal_calibration_audit work "$cache" "$check/plan.json" "$check/ledger.json" "$check/result.json" --ranking
python -m tools.catfr_region_inventory work > "$check/regions.json"
cmp "$check/regions.json" docs/catfr-region-inventory.json
```
