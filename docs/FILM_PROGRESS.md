# 口述进度相近时，芯片能分清两个人回想的场景吗？

七名上轮未使用的参与者贡献了 43 对同片回忆。每道题给出两个不同的候选场景，接收端根据两个人各自存档的脑活动，把场景分给相应的人。**脑活动配对答对 31/43 对。事后只看每人讲到这部片的什么位置，便能答对 42/43 对。** 本轮通过了预先设定的配对门槛，但这些题目几乎都能靠叙述顺序解决，尚不能据此确定存档能在脱离顺序线索时辨认具体场景。[事前方案与扫描坐标说明](https://github.com/yespsam/engram-exo/blob/4de71ba1232fa060e2235e80759065cd1f5e8805/docs/FILM_PROGRESS_PROTOCOL.md) · [揭盲前的芯片与分数指纹](https://github.com/yespsam/engram-exo/blob/f2cc18bedd1a75ae8aaa40bf1e5859c27f006e43/docs/film-progress-ledger.json)

## 两个人、两个候选场景

我们首先为七人封存了 1,245 个九秒的自由口述窗口。接收端用每人自己的观影模板，对全部窗口与候选场景的空间相关打分。之后才根据人工标注出题并核对答案。测量来自功能磁共振的血氧变化，存储使用软件模拟 NOR。原数据的任务是观看短片后自由口述。[FilmFestival 原始研究与数据](https://pmc.ncbi.nlm.nih.gov/articles/PMC9727629/) · [前一轮五选一结果](FILM_RECALL.md)

180 个窗口能确定到具体场景。在两人讲到同一部片、实际场景不同、全程口述进度相差不超过两个百分点的组合中，共有 206 对候选。按事前规则优先保留进度最接近者，同一窗口最多使用一次，同一组人和同一组候选场景也最多出题一次。最终有 **43 对、86 个窗口、44 个不同场景、16 组两人组合**。两段口述进度差的中位数为 0.31 个百分点，最大 1.78 个百分点。

| 同片场景的作答方式 | 完整命中 | 平局 | 给各组两人相同权重的正确率 |
| --- | ---: | ---: | ---: |
| 存档里的脑活动 | 31/43 | 0 | 73.54% |
| 整段口述的相对进度 | 24/43 | 1 | 56.04% |
| 口述覆盖时长与语速估计 | 23/43 | 1 | 60.42% |
| 全程进度、口述覆盖时长和语速合用 | 22/43 | 1 | 59.17% |
| 事后核对的片内叙述顺序 | 42/43 | 0 | 96.88% |

前三项时间、语速相关对照的参数来自原先四人。脑活动的直接命中比例是 72.09%。不同两人组合出的题数不同，事前主指标先在每组内计分，再平均 16 组，得到 73.54%。在每部片内共同循环移动场景模板编号，9,999 次有 64 次达到或超过实测成绩，加入原映射后的单侧参考概率为 0.0065。逐一去掉某位参与者后，在原配对中保留下来的组合等权成绩为 64.72% 至 79.33%。11 号两次扫描的坐标原点不同，按文件头作坐标变换后每帧 512 个取样位置均在视野内。去掉此人所涉配对后还剩 30 对，等权成绩为 78.94%。这些区间描述本批记录的敏感性。

31 次配对成功也包含“一边证据强、带动另一边”的情况。让两段记录各自单独在两个候选中选择，**两边都选对的是 17/43 对**。本任务提前给出正确的两个候选及同片条件。[完整主结果、各组分母与对照](film-progress-result.json)

## 为什么要检查片内顺序

两个人都讲到整个扫描的 57% 时，其中一人可能刚开始讲某部片，另一人已快讲完了。我们在主结果揭晓后记录了一个补充规则。按每个人提到该片的所有有效窗口计算片内相对位置，把剧情中较晚发生的一幕交给片内讲得较靠后的人。这个规则需要整次口述的片名标注，使用的信息多于只读芯片的接收端。它用来衡量题目中还剩多少顺序线索。[得知主结果后、计算补充对照前记录的规则](https://github.com/yespsam/engram-exo/blob/6e28232baf27ebc19c058ef67a9290e78a54f6f9/docs/FILM_PROGRESS_PROTOCOL.md)

顺序猜对的 42 对中，脑活动答对 30 对。唯一的顺序反例来自 17 号和 19 号回忆《The Boyfriend》。两人当时各讲到全程的 57.35% 和 57.00%，在该片的口述里分别处于 8.93% 和 19.23%。17 号回想的却是资料编号 47 的较晚场景，19 号回想的是编号 44 的较早场景。芯片在这道题上配对正确。要判断它能否可靠辨别这种情形，关键是继续取得足够多预先留出的、剧情先后无法预测答案的样本。[片内顺序对照及交叉计数](film-progress-order.json)

## 补充的跨片配对

在相近进度下改为比较两部不同的片，共得到 82 对。脑活动配对答对 43 对，等权正确率 53.10%，片名重排有 43/120 种达到或超过该成绩。全程进度对照为 52.46%，语速及合并对照均为 52.62%。这个补充任务没有提供清晰的跨片识别证据。

## 核验与复现

独立程序从 NOR 字节重新算出相关分数，从原工作表和口述时间段重新选取窗口与配对，复核两道任务的四种预设方法、全部映射检验以及事后片内顺序的交叉计数。旧四人五选一的汇总 JSON 也已复跑，逐字节一致。

在项目研究环境中另安装 `nibabel==5.3.2`。首次下载约 9.5 GB 的原始数据与标注。若已取得本轮发放的存档压缩包，将其解压到 `build/film-progress`，即可从分数核对或单独读回任意一枚芯片。跨平台重算可能有浮点末位差异，评分入口核对预先公布的分数文件指纹。[固定输入与摘要](../tools/film-progress-sources.json)

```sh
python -m tools.film_progress fetch data/film-progress
mkdir -p build/film-progress
for p in 11 12 13 14 17 19 20; do
  python -m tools.film_progress seal "$p" data/film-progress "build/film-progress/$p.nor"
  python -m tools.film_recall decode "build/film-progress/$p.nor" "build/film-progress/$p-scores.npz"
done
python -m tools.film_progress score data/film-progress build/film-progress > build/film-progress/result.json
python -m tools.film_progress chronology data/film-progress build/film-progress > build/film-progress/order.json
cmp build/film-progress/result.json docs/film-progress-result.json
cmp build/film-progress/order.json docs/film-progress-order.json
```
