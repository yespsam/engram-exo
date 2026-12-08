# 开口前能否辨认第一个口述词的类别？

## 读波形前的设计

使用 catFR1 2.2.0 公开颅内脑电及其原始英文类别表。学习一张包含 12 个词的列表后，参与者先做算术题，再自由回忆。这里从开口前的波形检验第一条口述是动物还是工具。第一个标注的发声必须是正确口述的本表词，且回忆开始至少 1.5 秒。更早出现的非词发声也会使这张表出局。校验时钟、完整词表及口述类别。[固定版本实验说明](https://github.com/OpenNeuroDatasets/ds004809/blob/2af9e88db8d4517883dd71733b5be654aa80f088/README)

动物取原始类别中的农场动物、鸟类、海洋动物、动物园动物和昆虫。工具取工具和厨房工具。每张表恰有四个动物词、四个工具词和四个第三类别词。每道测试题来自两个不同的人，12 个位置上的三类排列完全一致，两人开口延迟相差不超过 1 秒，一人先说动物、一人先说工具。每人至多出现一次。对合法题按固定哈希贪心选取，因此题数只表示本规则实际选中的数量。[英文类别原表](https://github.com/OpenNeuroDatasets/ds004809/blob/2af9e88db8d4517883dd71733b5be654aa80f088/stimuli/semantic_categories/categories_EN.json)

- 以前报告场次实验的训练者、24 位测试者和 56 位验证者仅可参与训练。其余人按固定哈希划分训练和测试。训练者需各提供一张先说动物、一张先说工具的列表。每题排除训练口述词出现在任一测试词表的训练者，至少保留四名完整训练者。测试时只用预设候选类别、发声起点和波形，实际说出的词和口述类别用于独立评分。
- 取首次标注发声前 750 至 250 毫秒为主窗口，前 1250 至 750 毫秒为较早对照窗口。分别计算五频带中心化对数功率和跨良好电极的三个四分位数，复用固定线性分类器。训练中两个类别在每人内部配平。词表和呈现位置不会进入分类器。另只用开口延迟的对数训练一个行为对照。
- 主任务在每对参与者中把“工具”分给得分较高者，“动物”分给另一人。独立逐人正负阈值结果单列。并列计半分。按互不重叠的人对重抽样计算描述性 95% 区间。至少 20 对且主窗口相对 50%、较早窗口和延迟模型的均差均为正，三项预设单侧符号检验均 p≤0.05，才作肯定判断。题单只有 8 对，因此这次是可行性试验，任何命中率均需在更大独立样本验证。没有连续语音校准时，发声标注存在误差，靠近说话的波形还可能包含发音准备。

## 结果

在 244 位有双极记录目录的参与者中，113 人的 183 张列表符合预设条件。测试一侧有 40 人、65 张候选列表。按全部 12 个呈现位置匹配，且两人开口延迟相差至多 1 秒、无人复用后，留下 **8 对、16 人**。另有 16 位训练者各提供两个不同类别的首次口述，按每道测试题做词汇排除后，模型使用其中 6 至 14 人。[题单指纹](catfr-first-category-plan.json)

| 判断方式 | 答对 | 正确率 |
| --- | ---: | ---: |
| 开口前 750 至 250 毫秒，给两人分配类别 | 4 / 8 对 | 50.0% |
| 开口前 1250 至 750 毫秒，同样分配 | 3 / 8 对 | 37.5% |
| 只用开口延迟，同样分配 | 3 / 8 对 | 37.5% |
| 开口前 750 至 250 毫秒，逐人独立判断 | 7 / 16 人 | 43.75% |

主指标按人对重抽样的描述性 95% 区间为 12.5%–87.5%，对机会水平的单侧精确符号检验 p=0.637。8 对不足以支持确证性结论。该模型在这批新参与者身上没有可靠识别出随后口述的动物或工具类别。口述词提供了可核对的标签，任务本身无法确定发声准备与回忆在信号中各占多少。[全部评分](catfr-first-category-result.json)

独立程序逐条核对第一声发声的类型、时间、类别、原始词及词表位置，从 EDF 字节重建训练和测试的 48 个事件。特征一致，48 个测试决策分数的最大绝对误差约为 1.61 × 10⁻¹⁵。重新提取和评分得到逐字节相同的题单、分数及汇总。[独立核验结果](catfr-first-category-audit.json)

## 复现

将前序两次实验的本地题单放在文中指定位置，用于隔离测试人群。运行环境需要 Git、curl、NumPy 与 SciPy。公开仓库提供汇总和可复现代码，原始 EDF 只按所需字节区间缓存。

```sh
out=work/catfr-first-category
repo="$out/ds004809"
prior=work/fr-same-word-report/plan.json
control=work/fr-stable-control/plan.json
mkdir -p "$out"
git clone --bare --depth=1 --branch 2.2.0 https://github.com/OpenNeuroDatasets/ds004809.git "$repo"
git -C "$repo" fetch --depth=1 origin b34853fa0a1043d67d4397c34e0df946034539d4
python -m tools.catfr_first_category plan "$repo" "$prior" "$control" "$out/plan.json" > "$out/plan-lock.json"
cmp "$out/plan-lock.json" docs/catfr-first-category-plan.json
python -m tools.catfr_first_category prepare "$repo" "$out/plan.json" "$out/cache" "$out/ledger.json" > "$out/features.json"
cmp "$out/features.json" docs/catfr-first-category-features.json
python -m tools.catfr_first_category score "$out/plan.json" "$out/ledger.json" > "$out/result.json"
cmp "$out/result.json" docs/catfr-first-category-result.json
python -m tools.catfr_first_category_audit "$repo" "$out/cache" "$out/plan.json" "$out/ledger.json" "$out/result.json" "$prior" "$control"
```
