# 辛醇和空气之间，昨天的偏好能预测今天吗？ · 待用户确认

**在 100 只有两天记录的真实果蝇中，自己的昨天和群体平均各取一半，比只用群体平均少错 1.78 个百分点。** 两个采集日分别比较，方向一致。这是把上次固定的办法用于另一种气味条件后的结果。原 141 只是在两种气味（OCT 与 MCH）之间选择，十月这批是在 3-辛醇（OCT）与空气之间选择。[运行前协议](FLY_OCT_AIR_NEXT_DAY_PROTOCOL.md) · [首次 141 只评分](FLY_NEXT_DAY_RESULTS.md) · [本次逐只评分](fly-oct-air/score.json)

## 三种预测

预测目标为第二天在 OCT 一侧的时间比例，误差单位为百分点。每只等权。群体值取其他所有有首测记录个体的平均，预测时排除自己；按采集日展示时沿用同一份已封存预测。

| 预测依据 | 10 月 9 日开始（43 只） | 10 月 10 日开始（57 只） | 合计平均绝对误差 | 逐只比群体更准／持平／更差 |
| --- | ---: | ---: | ---: | ---: |
| 其余果蝇昨天的平均 | 18.69 | 15.65 | 16.95 | 基准 |
| 这只果蝇自己的昨天 | 15.71 | 16.76 | 16.31 | 51／0／49 |
| 自己与其余平均各取一半 | 16.57 | 14.13 | **15.18** | **61／0／39** |

本轮预定主判据是最后一种的平均误差严格低于群体基准，已满足。只看自己的昨天，两天表现方向不同。10 月 9 日它在三种办法中误差最小；10 月 10 日它的误差高于群体平均。这些差异只描述已测的日期和气味。个体当天的波动、测量误差或两批的差别都可能影响预测，现有记录不能区分它们。

## 日期、方向和配对

- 旧 141 行资料于 2019 年 8 月 14 日公开。新场次覆盖十月连续两个起始日。14 份测量的文件内时间戳均与首日、次日安排吻合，两批有独立于旧资料的采集时间。原作者已公开跨日相关性；本项目按预定方法另行检验预测误差。[旧数据发布日期](https://zenodo.org/records/3365688) · [新数据来源与许可](https://zenodo.org/records/14252278)
- 七组的首测与复测文件里，刺激标签都是 Air 和 OCT，参考侧字段都是 Air。依研究对参考侧占时的定义，使用气味期原始占时的补数统一到 OCT 一侧。两天同时整体交换左右标签，三种办法的绝对误差均不变。[参考侧测量方法](https://dash.harvard.edu/entities/publication/612df4c1-81ec-48ba-b454-2ab1458476dd) · [作者分析脚本](https://github.com/dlavrent/OLOI_experiments/blob/5b659e8167472f4f875a2b8b05f92147326d9af7/fly_behavior/PAPERFIGURE_oct_vs_air_persistence/persistence_24h/oct_air_persistence_24h.m)
- 七组共 105 个位置。首日有 103 个有效读数。按作者提供的随机换位表把次日通道归回首日位置后，100 只有两天读数。首日缺 191009-45、191010-60；次日还缺 191009-37、191010-38、191010-47。这五个位置保留在账本。本文沿用预登记的全部有效配对；另外重算作者的速度筛选会从 100 只降到 97 只，与其图注相符。[逐只与缺测账本](fly-oct-air/score.json) · [原文图注](https://elifesciences.org/reviewed-preprints/90511v3/figures)
- 独立复算从两天的 processed 文件重新展开空通道，用随机位置的逆排列归回首日个体，逐只核对全部三种误差；重放预测、回执、评分均逐字节一致。更换次日文件一个字节会在输出评分前失败。[代码锁定](https://github.com/yespsam/engram-exo/commit/80a41254bf99d86505551f0ad6102351ff3075e8) · [预测和回执封存](https://github.com/yespsam/engram-exo/commit/94b8b444565e7bf1470c590c2a917668b4037fe9)

## 另一项仍待核实的来源问题

另查 Honegger 等实验室网站的 `behaviorScripts.zip`，其中 `Fig_1E.m` 与以前核过的 Zenodo 脚本字节相同（SHA-256 为 `a01d448f477923315a90b97af958acd8742db56a74fbfe7a94115fda23d4dadf`），只从成品表绘图。网站的 `flat_files.zip` 有 31 份单列行为 CSV 和一份天气 CSV。附录中的季节分析与这些表不能给隔日表的每行指派采集日期。Smith 的学位论文说明了跨日保存个体身份所用的方法；在核对的材料中未找到旧表行号到采集记录的映射。[实验室文件说明](https://lab.debivort.org/odor-variability/) · [论文及附录](https://www.med.upenn.edu/ngg/assets/user-content/documents/jc-2020-2021/idiosyncratic-neural-coding-and-neuromodulation-of-olfactory-individuality-paper-2.pdf) · [Smith 学位论文](https://dash.harvard.edu/entities/publication/612df4c1-81ec-48ba-b454-2ab1458476dd)

一月候选的四场**首测**文件内时间戳落在 2019 年 1 月 23–25 日，参考侧均标记为 MCH，刺激标签为 MCH 与 OCT。它们与旧表的关系仍缺采集批次证据，本轮未打开其第二天。十月结果不改变一月的待核验状态，也不改变首次主检验的未通过判定。[一月来源审查](FLY_NEXT_DAY_COHORT_AUDIT_RESULTS.md)

## 从公开数据复算

原始测量与配对表归 Churgin、Lavrentovich 及合作者。项目在公开读数上增加了方向统一、身份对齐、预测和误差计算；数据署名与 CC BY 4.0 许可见[数据发布页](https://zenodo.org/records/14252278)。在含 SciPy 的研究环境，从仓库根目录运行以下命令。输入清单固定到作者 Git 提交，每份文件读取时均校验 Git 对象摘要。[输入清单](fly-oct-air/inputs.json) · [封存回执](fly-oct-air/receipt.json)

```sh
set -eu
d=build/fly-oct-air
pub=docs/fly-oct-air
base=https://raw.githubusercontent.com/dlavrent/OLOI_experiments/5b659e8167472f4f875a2b8b05f92147326d9af7
mkdir -p "$d"
python -c 'import json; print("\n".join(json.load(open("docs/fly-oct-air/inputs.json"))))' > "$d/files.txt"
while IFS= read -r f; do
  mkdir -p "$d/${f%/*}"
  curl -fLsS "$base/$f" -o "$d/$f"
done < "$d/files.txt"
python -m tools.fly_oct_air session "$d" "$d/day1.json" --day 1
python -m tools.fly_oct_air predict "$d/day1.json" "$d/predictions.json"
python -m tools.fly_oct_air session "$d" "$d/day2.json" --day 2
python -m tools.fly_oct_air seal "$d/day1.json" "$d/day2.json" "$d/predictions.json" "$d/receipt.json"
python -m tools.fly_oct_air score "$d/day2.json" "$d/predictions.json" "$d/receipt.json" "$d/score.json" \
  --receipt-sha256 71df4fecb74603830cb01c4c9c94073e8cd95cb639fdab7d2447c086cf787426
for f in predictions receipt score; do cmp "$d/$f.json" "$pub/$f.json"; done
```
