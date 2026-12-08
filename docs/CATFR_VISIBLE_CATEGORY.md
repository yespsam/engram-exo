# 看到一个新词时，颅内脑电能辨认动物和工具吗？

沿用开口前试验的类别、五频带功率、跨电极四分位数和固定线性分类器，在屏幕上有明确答案的时段重新训练和测试。主问题是能否仅凭一次词呈现的脑电判断类别。口述和回忆表现均不参与选题或训练。[上一轮回忆试验](CATFR_FIRST_CATEGORY.md) · [catFR1 原始实验说明](https://github.com/OpenNeuroDatasets/ds004809/blob/2af9e88db8d4517883dd71733b5be654aa80f088/README)

## 在提取波形前锁定的方案

- 使用固定版本 2.2.0 的英文类别表。在五个动物子类和两个工具子类内分别用固定哈希把词汇对半分给训练和测试。全体测试者共用同一套留出词，测试目标词的波形不会参与训练。沿用先前报告场次实验和开口前类别试验的人只可分到训练侧。其余人员按固定哈希分组，约三分之一分至训练侧。排除上次口述类别试验已经选中的同人同场列表。
- 每名入组者出一题，包含同一次访问的两张不同完整列表，每张取一个词。一个动物词和一个工具词的列表位置、字母数、显示时长相同。各目标的前词都属于动物和工具以外的类别，前词结束到目标出现至少 575 毫秒。在合格题中按固定哈希选择，训练和测试各自配平工具词较早或较晚显示的人数。先锁定人员、词与位置，质控失败不另找替代题。
- 在出现前 550 至 50 毫秒和出现后 150 至 650 毫秒各取一段。复用固定的时钟、削波和平坦通道筛选，两词四个窗口用同一组良好双极电极（至少四个）。分别训练两个分类器。只有训练者的频谱和所看词的类别进入拟合。每名训练者提供一个动物及一个工具示例，至少十名训练者。
- 主指标为逐词独立正负阈值分类的正确率，每人两个词等权。另考查把同一人的两个词按模型得分高低分配给两个类别，以及能否区分词出现前后的时窗。绝对分差 ≤1e-10 计半分。固定词汇划分，按测试人重抽样 20,000 次取 95% 区间。记录实际词数、两类命中和工具词先后两个方向的表现。
- 至少 20 名可用测试者，呈现后逐词正确率必须高于 50% 且优于呈现前的逐词模型，同时呈现后同人配对也必须高于 50%。三项比较均需按人单侧精确符号检验 p≤0.05 且平均差为正。整套规则用于一次性判定。区间和检验针对固定留出词及训练集，不能据此推断所有语言或词汇。

## 结果

66 位训练者和 42 位测试者的波形全部通过质控。训练集实际使用了 18 个动物词和 11 个工具词，测试集使用了另外 18 个动物词和 11 个工具词。每位测试者贡献两个词，共 84 次逐词判断。模型在词出现后独立答对 **44/84（52.38%）**，词出现前也答对 44/84。主指标对 50% 的单侧检验 p=0.363，对呈现前模型 p=0.623，未通过预定门槛。[题单](catfr-visible-category-plan.json) · [完整评分](catfr-visible-category-result.json)

| 判断方式 | 命中数 | 正确率 | 按测试人重抽样的 95% 区间 |
| --- | ---: | ---: | ---: |
| 每个词独立判断，呈现后 | 44 / 84 | 52.38% | 46.43%–59.52% |
| 每个词独立判断，呈现前 | 44 / 84 | 52.38% | 45.24%–59.52% |
| 同一人的两词比较，呈现后 | 29 / 42 | 69.05% | 54.76%–83.33% |
| 同一人的两词比较，呈现前 | 21 / 42 | 50.00% | 35.71%–64.29% |
| 判断一段波形来自呈现前还是呈现后 | 89 / 168 | 52.98% | 47.02%–58.93% |

呈现后同人配对高于 50%（预设单侧 p=0.0098）。工具词较早呈现时答对 15/21，较晚时答对 14/21。对单个词按固定阈值判断时，动物词答对 30/42，工具词答对 14/42。25 人的两个词都被判为动物，9 人的两个词都被判为工具。因此即使两个分数的高低顺序正确，固定阈值仍可能漏掉其中一类。

作为事后检查，将同人配对的呈现后和呈现前直接相比，16 人改善，8 人下降，18 人持平，单侧精确符号检验 p=0.0758。尚不能据此确认配对表现的改善来自呈现后的特定信号。该结果支持在独立资料上复验同人排序，以及检验用另一组已知类别词校准个人阈值的作用。当前任务只检验屏幕上显示的英文词。

## 独立核验与复现

独立实现从事件日志核对类别、训练与测试词汇隔离、顺序和显示位置，从 EDF 字节重建 216 次呈现，复算测试者的 336 个分数。特征一致，分数最大绝对差为 2.06 × 10⁻¹⁴，所有命中数与预定主检验一致。重跑主流程后，题单、波形分数及评分文件逐字节相同。[独立核验](catfr-visible-category-audit.json)

从项目根目录运行。沿用前序研究的固定数据仓库、本地题单和 EDF 缓存。[输入准备](CATFR_FIRST_CATEGORY.md)

```sh
out=work/catfr-visible-category
repo=work/catfr-first-category/ds004809
cache=work/catfr-first-category/cache
mkdir -p "$out"
python -m tools.catfr_visible_category plan "$repo" work "$out/plan.json" > "$out/plan-lock.json"
cmp "$out/plan-lock.json" docs/catfr-visible-category-plan.json
python -m tools.catfr_visible_category prepare "$repo" "$out/plan.json" "$cache" "$out/ledger.json" > "$out/features.json"
cmp "$out/features.json" docs/catfr-visible-category-features.json
python -m tools.catfr_visible_category score "$out/plan.json" "$out/ledger.json" > "$out/result.json"
cmp "$out/result.json" docs/catfr-visible-category-result.json
python -m tools.catfr_visible_category_audit "$repo" "$cache" "$out/plan.json" "$out/ledger.json" "$out/result.json" work
python -m tools.catfr_category_calibration_inventory "$repo" work > "$out/calibration-inventory.json"
cmp "$out/calibration-inventory.json" docs/catfr-category-calibration-inventory.json
```

## 个人校准实验的数据清点

排除本轮和前述报告场次、开口前类别研究的所有已用人员后，catFR1 中仍有 89 人具备所需记录目录。要求同一场先用训练词汇中的一个动物词和一个工具词作参考，再用留出词汇的一对新词测试，且四词来自不同列表，每一对都按本轮规则匹配。14 人有合格的参考词对，14 人有合格的测试词对，**0 人**在同一次访问满足完整的先校准后测试条件。该清点只使用事件元数据。[清点结果](catfr-category-calibration-inventory.json)
