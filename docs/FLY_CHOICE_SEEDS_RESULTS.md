# 清空学习记录和换一份记录，哪种更常选 A？ · 待用户确认

**在这版虚拟果蝇模型里，清空记录后通常更常选 A。** 每个种子都做相同的 32 次选择。第一批有 247/256 个种子出现这个方向，第二批有 248/256 个；两批的中位差都是多选 6 次。原来在单个种子上见到的「至少多 5 次」也分别在两批的多数种子上出现。[运行前协议](FLY_CHOICE_SEEDS_PROTOCOL.md) · [完整评分及差值分布](fly-choice-seeds/score.json)

每种气味训练 16 次。原组较常在 A 找到食物，换档组拿到较常在 B 找到食物的那只果蝇的学习记录，清空组的偏好权重归零。每个种子内，训练经历和每道测试题的随机数相同。两批按预先公布的规则各取 256 个不同的新种子，前一份公众记录的种子未纳入。

| 每 32 次选择 | 初测（256 个种子） | 复验（256 个种子） |
| --- | ---: | ---: |
| 原组平均选 A 次数 | 22.00 | 21.60 |
| 换档组平均选 A 次数 | 10.11 | 10.02 |
| 清空组平均选 A 次数 | 16.21 | 15.79 |
| 清空比换档多选 A 的平均次数 | 6.11 | 5.77 |
| 中位差（最小至最大） | 6（0 至 15） | 6（0 至 14） |
| 清空选 A 更多／相同／更少的种子数 | 247／9／0 | 248／8／0 |
| 清空至少多选 5 次 A 的种子数 | 176/256（68.75%） | 167/256（65.23%） |

预定的两项判断分别要求每批至少有 129 个种子达到对应条件。两项都通过。逐题看，换档组选 B、清空组选 A 的次数分别为 1,564 和 1,476；反方向都是 0。每批共有 8,192 个配对选择，判断时每个种子只计一次。清空组落在两组有学习记录的结果之间：原组更常去 A，拿到对侧记录后更常去 B，清空组则接近一半。多选 A 在这里衡量的是对气味的偏好，不是记忆质量。

## 哪些种子打成平手

| 批次 | 换档后的权重 | 清空选 A 更多 | 次数相同 | 清空选 A 更少 |
| --- | --- | ---: | ---: | ---: |
| 初测 | 负（偏向 B） | 247 | 8 | 0 |
| 初测 | 零 | 0 | 0 | 0 |
| 初测 | 正（偏向 A） | 0 | 1 | 0 |
| 复验 | 负（偏向 B） | 248 | 7 | 0 |
| 复验 | 零 | 0 | 0 | 0 |
| 复验 | 正（偏向 A） | 0 | 1 | 0 |

17 个平手种子的两份记录都有不同的选择阈值，但 32 次测试抽签都没有落在两个阈值之间，所以这 32 道题逐题给出相同选择。两批各有一份换档后的权重偏向 A，也都打成了平手。两批均未观测到反向差异。

可用下面两个例子独立重做。它们是各批按预定索引遇到的第一个平手。在[公众实验台](https://yespsam.github.io/engram-exo/#community)里分别选择换档、清空，训练次数均设为 16。也可以使用下面的本地命令，无须提交到公众库。

| 批次 | 种子 | 换档权重 | 只有落在此区间才会改变答案（含左端，不含右端） | 两组各自选 A |
| --- | ---: | ---: | --- | ---: |
| 初测 | 1057120874 | −147 | [28652, 32768) | 16/32 |
| 复验 | 2416489648 | −52 | [31312, 32768) | 18/32 |

这次改变的是软件代理使用哪一份记录。模型本身规定权重怎样改变选择概率，实验量出了这个机制在不同训练经历下通常有多大，以及短测验何时看不出差别。生物果蝇、人的记忆和第一人称身份均不在这次测量范围内。

## 复算与原始账本

[预先提交协议](https://github.com/yespsam/engram-exo/commit/84b021a0d9a5566a11a04b9a93ac5d3b74ec023e) → [锁定程序](https://github.com/yespsam/engram-exo/commit/4fff5fc080572fcef17b03f691e791f199c1ebf1) → [封存两批账本](https://github.com/yespsam/engram-exo/commit/480cdb2839c1ea54b572baa28e9e060c259b7b96) → 单独核验并评分。1024 份单条件运行的原始结果摘要均与独立实现逐题复算的结果一致。另在空目录重放，四份文件、回执和评分均逐字节相同；分别改动一份选择账本、一份参照账本的一个字节，评分均非零退出，标准输出为空。

[初测选择](fly-choice-seeds/initial-decisions.jsonl) · [初测参照](fly-choice-seeds/initial-references.jsonl) · [复验选择](fly-choice-seeds/replication-decisions.jsonl) · [复验参照](fly-choice-seeds/replication-references.jsonl) · [SHA-256 回执](fly-choice-seeds/receipt.json)。每行对应一个种子，选择账本的 A/B 字符按测试顺序排列。参照账本中每次训练用一个八进制数字表示，三个二进制位由高到低分别为气味是否为 B、原果蝇有无食物、另一只果蝇有无食物。测试抽签保留原整数。这些是项目组的合成实验，不计作访客提交。

在仓库根目录运行：

```sh
mkdir -p build/fly-choice-seeds
for b in initial replication; do
  node tools/fly_choice_seeds.mjs "$b" > "build/fly-choice-seeds/$b-decisions.jsonl"
  python3 -m tools.fly_choice_seeds references "$b" > "build/fly-choice-seeds/$b-references.jsonl"
done
git show 480cdb2:docs/fly-choice-seeds/receipt.json > build/fly-choice-seeds/opening.json
python3 -m tools.fly_choice_seeds score build/fly-choice-seeds --receipt build/fly-choice-seeds/opening.json > build/fly-choice-seeds/score.json
cmp build/fly-choice-seeds/score.json docs/fly-choice-seeds/score.json
```
