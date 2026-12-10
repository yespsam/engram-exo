# 知道一只果蝇昨天的偏好，今天能猜得更准吗？ · 待用户确认

**直接照用它昨天的偏好，主检验未通过。** Honegger 等记录了同一批果蝇相隔约 24 小时在两种气味间的选择。我们用第一天的记录预测第二天有多大比例的时间待在 3-辛醇（OCT）一侧。141 只都能配对。直接用自己的昨天，平均猜错 16.84 个百分点；用其余果蝇昨天的平均值，平均猜错 15.65 个百分点。[作者的文件说明](https://lab.debivort.org/odor-variability/) · [运行前协议](FLY_NEXT_DAY_PROTOCOL.md) · [逐只评分](fly-next-day/score.json)

| 用什么预测第二天 | 平均绝对误差（百分点，越小越好） | 比群体对照少错多少（百分点） | 逐只比对照更准／持平／更差 |
| --- | ---: | ---: | ---: |
| 其余果蝇昨天的平均值 | 15.65 | 基准 | — |
| 这只果蝇自己的昨天（主预测） | 16.84 | −1.19 | 71／0／70 |
| 自己与其余平均各占一半（预定次要预测） | 14.06 | +1.59 | 81／0／60 |

例如，预测一只会在 OCT 一侧待 60% 的时间，实际只待了 45%，误差就是 15 个百分点。主预测在 71 只上更接近，但在另外 70 只上多错的幅度合计更大。两者各取一半在这批记录上减少了平均误差。这个固定权重在开封前已经登记，是否适用于另一批果蝇仍需独立检验。[盲预测与封存回执](https://github.com/yespsam/engram-exo/commit/05045462ccf94b588361b27174e79f4ceff16fc2)

这些数值来自真实果蝇的偏好测量，经本项目二次分析。原作者已报告跨日相关；本项目从未用第二天的值拟合预测。第二天的实际值从项目预测流程中隔离，但原始资料一直公开。这一比较能说明用个体昨天的读数如何影响对今天的预测。实验没有训练或移交一段记忆，也没有检验数字果蝇能否复现这个个体。[原论文](https://pmc.ncbi.nlm.nih.gov/articles/PMC7519279/)

## 单蝇首分钟换边的实测筛查

本次另查了三种方法。单蝇找食物气味的实验只有中央一个目标；单蝇选择酵母和蔗糖的实验在观察期间仍可进食；视觉条件化实验有糖奖励和自由行走，但测试线索是视觉图案。三个设计都不能拿来给已封存的双气味、无奖励换边预测评分。该项仍待独立轨迹。[单目标找食](https://pmc.ncbi.nlm.nih.gov/articles/PMC3969902/) · [食物斑块研究](https://elifesciences.org/articles/19920) · [视觉条件化](https://bio-protocol.org/en/bpdetail?id=4875&type=0) · [先前筛选及两批预测](FLY_WALK_EXTERNAL_SCREEN.md)

## 复核

源文件、两天拆分文件和预测的摘要均记入公开回执。评分程序先验证回执、预测和第二天文件，才输出结果。用项目研究环境执行以下命令可以逐字节复现。[封存回执](fly-next-day/receipt.json) · [预测](fly-next-day/predictions.json) · [评分](fly-next-day/score.json)

```sh
set -eu
d=build/fly-next-day
pub=docs/fly-next-day
mkdir -p "$d"
curl -fLsS https://lab.debivort.org/odor-variability/24h-persist.mat -o "$d/24h-persist.mat"
python -m tools.fly_next_day split "$d/24h-persist.mat" "$d"
python -m tools.fly_next_day predict "$d/day1.json" "$d/predictions.json"
python -m tools.fly_next_day seal "$d/day1.json" "$d/day2.json" "$d/predictions.json" "$d/receipt.json"
python -m tools.fly_next_day score "$d/day2.json" "$d/predictions.json" "$d/receipt.json" "$d/score.json" \
  --receipt-sha256 ea0072b749c542719f472005bbfd3cfbc1475d6d5e275a113213bb09abb6cd8e
for f in receipt predictions score; do cmp "$d/$f.json" "$pub/$f.json"; done
```

原始测量归 Honegger、Smith、Churgin、Turner 和 de Bivort。数据在 Zenodo 以 CC BY 4.0 发布。公开预测与评分文件中的原始读数和衍生读数保留这一署名；本项目增加了分日拆分、预测及误差计算。[原始数据与许可](https://zenodo.org/records/3365688)
