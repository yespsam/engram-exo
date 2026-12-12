# 果蝇换边预测已封存，独立实测待核验 · 待用户确认

这一轮先回答模型自己预测什么，再查哪些公开资料能让别人检验这个预测。两批各有 64 条模拟轨迹。每只分别记录测试首分钟在哪一侧，可以从连续段重算每一次换边。两批均已独立重放，与封存文件逐字节相同。[运行前协议](FLY_WALK_EXTERNAL_PROTOCOL.md) · [模型代码锁定](https://github.com/yespsam/engram-exo/commit/27fa40eacd345cf840110a0642e8231a9856faa1) · [预测封存](https://github.com/yespsam/engram-exo/commit/782dd651569615ffb54027637540065ecd802deb)

## 模型给出的预测

| 首分钟，每批 64 只虚拟果蝇 | 第一批 | 第二批 |
| --- | ---: | ---: |
| 每只平均换边次数（零换边只数） | 19.11（1） | 21.31（0） |
| 高奖励侧占时，逐只平均 | 88.63% | 87.31% |
| 高奖励侧一次完整停留的典型时长 | 0.67 秒（61 只） | 0.57 秒（63 只） |
| 低奖励侧一次完整停留的典型时长 | 0.17 秒（63 只） | 0.15 秒（64 只） |
| 换边后停满一秒才计数，平均次数（零次只数） | 2.13（24） | 2.20（23） |
| 缺帧数 | 0 | 0 |

原始换边记录每一次连续两帧之间的跨线。完整停留要求能看到进入和离开，括号是至少有一次完整停留的个体数。每对中的两只共用行走噪声，64 条来自 32 对模拟。过去公开分析的 28 条真实单蝇轨迹平均换边 2.71 次，低奖励侧典型完整停留为 7.53 秒（17 只有完整停留）。这批历史观察解释了为什么要同时看跨线和停留，不计入新场次。[第一批逐只预测](fly-walk-external/initial.json) · [第二批逐只预测](fly-walk-external/replication.json) · [历史单蝇记录](ODOR_WALK_BOUT_RESULTS.md)

## 实测资料筛选

核对范围包括作者的数据说明、论文的实验方法和公开仓库。文献检索可见已发表的总体发现。本轮没有下载候选的逐只原始坐标或隔日偏好，也没有用候选行为结果挑场次。本表记录已核对的来源，数据缺口仅限本次筛选范围。

| 候选 | 与本次首分钟预测的关系 |
| --- | --- |
| Sehdev 等，单蝇气味与食物实验 | 具备单蝇、两种气味的位置及 15 Hz 测试坐标，仓库已经开封分析。重新分帧、分组或从镜像下载，仍是同一批。[Dryad 文件说明](https://doi.org/10.5061/dryad.77hs873) |
| Characterizing choice behavior，蔗糖训练后两种气味自由选择 | 圆形场地、相对的气味端口和连续个体轨迹都接近目标，但测试时多只果蝇同场。逐只追踪仍包含共同环境中的社交影响。[实验设计](https://pmc.ncbi.nlm.nih.gov/articles/PMC13723394/) |
| Reward expectations，单蝇概率奖励 Y 形场地 | 有逐只选择和气味奖励，但每轮选择后更新气味臂。一次到达奖励区与在两个固定端口之间来回跨线是不同事件。[Y 形场地方法](https://pmc.ncbi.nlm.nih.gov/articles/PMC10523640/) |
| Mohammad 等，双侧气味条件化 | 气味在两侧，实验使用狭长通道；论文的嗅觉条件化方法写明每场 4–6 只，强化为光刺激或电击。[论文方法](https://journals.plos.org/plosbiology/article?id=10.1371/journal.pbio.3002843) |
| Chabaud 等，T 形场地单蝇测试 | 每次单只自由选择，但训练配对的是惩罚气味，不能当作本模型的食物训练批次。[单蝇测试方法](https://www.frontiersin.org/journals/behavioral-neuroscience/articles/10.3389/fnbeh.2010.00192/full) |
| de Bivort 实验室，隔日气味偏好 | 作者标明 `24h-persist.mat` 有 141 只果蝇，每行对应同一只的两天，各列是整场偏好。这个文件可以用于后续的个体隔日预测，无法从两个偏好值倒推出首分钟换边和停留。[作者的文件说明](https://lab.debivort.org/odor-variability/) |

**独立实测仍待核验。** 还缺一批未开封的单蝇记录，在食物训练之后、无奖励的自由选择测试中提供可定位的起点、固定双侧气味和可对齐的逐帧记录。找到候选后，先锁定场次、采样处理和判定范围，再评分。目前没有独立实测分数。

<a id="screen-2026-12-12"></a>

## 2026-12-12 补查 · 首分钟轨迹

按原协议核对实验方法和测量单位，只筛选场次资格。以下三个候选均未进入开封评分，未调取逐只轨迹，也未产生新的模型预测。

| 公开研究 | 能与本项目对照的部分 | 决定是否纳入的条件 |
| --- | --- | --- |
| Ichinose 与 Tanimoto，记忆引导的气味选择 | 蔗糖训练后，从 T 形迷宫中央开始，同时提供两个气味。 | 约 50 只同场，录像为每秒 1 帧，以两臂各自的蝇数计算偏好。群体计数无法区分哪只折回；秒与秒之间也可能跨线多次，无法复原 15 Hz 的单蝇往返。[原文的装置、测试和计数方法](https://www.jstage.jst.go.jp/article/pjab/92/8/92_PJA9208B-03/_html) |
| Wiggin 等，Y 形轨道上的食物学习 | 单只成蝇自由行走，可追踪选择，也用到了蔗糖。 | 奖励取决于相对上一位置向左还是向右转，同一物理臂的奖励随上一步改变。无法给整分钟指定固定的高奖励气味侧。作者说明原始数据可向作者索取，本次只核对了公开方法。[原文的 Y-Track 设计和 Data availability statement](https://www.frontiersin.org/journals/behavioral-neuroscience/articles/10.3389/fnbeh.2021.681593/full) |
| 四象限气味场中的记忆与迎风行走（eLife 85756） | 有个体行走轨迹并记录条件化后的气味选择。 | 图 1 的训练通过光刺激激活糖感受神经元；选择发生在四象限气流场。该实验臂缺少本次所需的实际食物训练与固定双端口几何。[原文图 1 及实验设计](https://pmc.ncbi.nlm.nih.gov/articles/PMC10588983/) |

本次补查仍缺符合完整条件的独立批次。已封存的首分钟预测继续等待可比实测；一月候选的第二天保持封存。若有新的候选，须先凭方法说明确认批次、训练、几何和采样，再锁定实测对齐与容许差距。[原接入协议](FLY_WALK_EXTERNAL_PROTOCOL.md)

## 怎样复核

在仓库根目录使用项目研究环境，以下命令逐字节比较模型重放与公开预测。回执也可单独核对。[两份文件的 SHA-256](fly-walk-external/SHA256SUMS)

```sh
set -eu
mkdir -p build/fly-walk-external
for batch in initial replication; do
  python -m tools.fly_walk_external "$batch" > "build/fly-walk-external/$batch.json"
  cmp "build/fly-walk-external/$batch.json" "docs/fly-walk-external/$batch.json"
done
(cd docs/fly-walk-external && shasum -a 256 -c SHA256SUMS)
```
