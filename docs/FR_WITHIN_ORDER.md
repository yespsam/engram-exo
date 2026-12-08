# 同一个人两次看到同一对词，口述顺序会跟着呈现改变吗？

**160 人中有 61 人符合条件（38.1%）。** 他们在不同会话中看到过同一对词，第二次看到的顺序与第一次相反，两次自由回忆时也都说出了这两个词。先不看口述顺序，每人锁定一个实例。揭开记录后，**34 人两次都按当次呈现顺序说，3 人两次都逆着呈现顺序说，24 人始终以同一顺序说**。所以 37 人改变了口述顺序，其中 34 人跟着呈现方向变。[评分前公开的方案和选题指纹](https://github.com/yespsam/engram-exo/tree/48c8c6304b42445fac0c0a4d95dcec86bfb2cf9e) · [评分结果](fr-within-order-result.json)

假设一个人先在一次会话中看到 A→B，在另一次看到 B→A，下面三种结果就可以直接区分。每次呈现和口述中间都可以夹着其他词。参与者可以自由选择作答顺序。

| 两次口述的结果 | 以这个人为例 | 每人预先选一题，61 人 | 全部 156 个实例 | 全部实例中至少出现过一次的人数 |
| --- | --- | ---: | ---: | ---: |
| 跟着呈现变 | 先 A→B，后 B→A | 34 | 80 | 39 |
| 两次都逆着呈现 | 先 B→A，后 A→B | 3 | 14 | 13 |
| 固定不变 | 两次都 A→B，或都 B→A | 24 | 62 | 36 |

在每人一题的主检验中，任何方向的口述翻转占 **37/61（60.7%，精确 95% 区间 47.3%–72.9%）**。预先规定的方向检验比较的是翻转者中“跟着变”与“都逆着”两种方向。人数为 **34 对 3**，单侧精确 p = 6.17 × 10⁻⁸，通过预定门槛。这个 p 值对应翻转的方向。若看每个人所有合格实例，61 人中有 **43 人**至少翻转过一次，**39 人**至少一次跟着呈现方向变。表格最右栏可重叠，同一个人可能在不同词对上表现不同。

## 这 61 人是怎样找到的

检查固定版本 FR1 的 440 张多会话参与者事件表。其中两份与同一人较早会话的整套呈现日志完全相同，按预先规则合并。8,445 张完整列表通过词项、位置、呈现时间和回忆时间窗核验。142 人有跨会话逆序呈现的同一对词，合计 10,366 个“同一词对、两张列表”组合；要求两次都说出两个词后，剩 61 人、156 个组合。即使放宽到不完整列表及缺回忆边界的列表，仍是这 61 人、156 个组合。[覆盖核查](fr-within-order-lock.json) · [数据与原始任务说明](https://github.com/OpenNeuroDatasets/ds004789/tree/d11145061fdd9b8996ce0ccd5ef30690bca560f6)

重复提到一个词时按首次口述判先后。若要求两个词在每次回忆都只提及一次，还剩 57 人、147 个组合。主检验的 61 题均能判定先后。独立复算直接取同一人在两张列表中都见过的词，重建了全部 156 个实例、61 道主检验题及各类计数；用回忆开始后的相对时间再次判断，所有实例的口述方向也一致。

## 相同整张词表重复出现时会怎样

锁定评分后又核查了跨会话的整表重用。8 人的 163 张后续列表曾以完全相同的 12 词顺序出现过。部分可能是真实重复呈现。为检查结论是否依赖这些记录，额外去掉每位参与者后来遇到的相同整表，得到 **59 人、154 个实例**。余下的 59 道主检验题均是原先为这些人锁定的题。每人一题时 **32 人跟着呈现变，3 人两次都相反，24 人保持不变**。这是事后稳健性检查。[去掉重复词表的汇总](fr-within-order-sensitivity.json)

这次是在同一个人、同一对词上比较，两次口述跟随呈现的现象难以仅靠固定的个人词序偏好解释。两次都从列表开头开始回想等检索策略仍能产生这一现象。可核验的证据是屏幕呈现与实际口述之间的关系，适用于两次都说出两个词的人。一个人在心里先想起什么、脑电能否读出这种差别，以及换载体后的体验是否连续，仍是各自独立的问题。

## 复现

在装有项目研究依赖的 Python 环境中，从项目根目录运行。数据目录使用[上一轮给出的固定版本获取方式](FR_ORDER.md)。主结果只使用行为事件表。公开仓库保存代码与汇总，逐人题单由公开数据在本地重建。

```sh
mkdir -p build
python -m tools.fr_within_order lock data/fr1 build/fr-within-plan.json > build/fr-within-lock.json
cmp docs/fr-within-order-lock.json build/fr-within-lock.json
python -m tools.fr_within_order score data/fr1 build/fr-within-plan.json docs/fr-within-order-lock.json > build/fr-within-result.json
cmp docs/fr-within-order-result.json build/fr-within-result.json
python -m tools.fr_within_order score data/fr1 build/fr-within-plan.json docs/fr-within-order-lock.json --drop-repeated-lists > build/fr-within-sensitivity.json
cmp docs/fr-within-order-sensitivity.json build/fr-within-sensitivity.json
```
