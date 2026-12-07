# 拿掉两个候选后，模拟芯片能认出哪一幕？

接收端给每个三秒窗口排出全片 50 幕的顺序。**首选答对 94/2,344 个窗口，进度对照答对 464/2,344 个。** 按人和场景等权，脑活动的首选正确率为 4.23%，高于均匀随机的 2%，低于讲述进度的 15.59%。本轮未通过预设的首选识别门槛。[事前评分规则](https://github.com/yespsam/engram-exo/blob/9ae369a41c06547e87e0059299b43743f7f25dd6/docs/SHERLOCK_SEARCH_PROTOCOL.md) · [评分前的排名指纹](https://github.com/yespsam/engram-exo/blob/87ed1f96c60096922911586be18290db00fb24ad/docs/sherlock-search-predictions.json)

| 排名依据 | 首选命中 | 等权首选 | 前五命中 | 等权前五 |
| --- | ---: | ---: | ---: | ---: |
| 本人脑活动与本人观影模板的相关 | 94/2,344 | 4.23% | 354/2,344 | 16.22% |
| 仅根据相对讲述进度 | 464/2,344 | 15.59% | 1,553/2,344 | 55.35% |
| 均匀随机排列的期望 | | 2% | | 10% |

芯片事先给 16 人的全部 7,337 个窗口独立作答，没有得到场景边界。然后才从人工标注中挑出可核对的窗口。上轮二选一涉及的 25 幕继续充当候选，本轮只给其余场景的真实回忆计分。其中 24 幕有合格窗口。等权指标先在每个人内给各幕相同权重，再给每人相同权重。直接命中数把每个窗口算一次，长时间讲述的场景占比更大。[各人分母和留出范围](sherlock-search-support.json) · [完整结果](sherlock-search-result.json)

保持脑活动排名不变，共同循环错开所有场景编号，50 种编号对应中只有原对应能达到实测的等权首选（1/50）。对照用其余 15 人在相近口述进度时讲了哪一幕，给待测者的窗口排名。16 人中只有 1 人的脑活动等权首选高于进度。针对脑活动优于进度的单侧逐人符号翻转，65,536 种中有 65,528 种差额达到或超过观测值。脑活动含有与本剧场景相关的信息，而此时点能从叙述习惯猜到的内容更多。

本轮复用同一批人的同一集影片与观影模板。二选一和五十选一的题目及分母不同。窗口来自公开的自由口述功能磁共振扫描，彼此相邻的窗口可能相似。结果测量已知影片内的识别，对未经记录的个人经历或记忆移植仍需另外验证。[原始研究数据](https://github.com/Summer-MIND/mind_2018/tree/77e8ee9102837b921883e033b72e246fc5e3c535/tutorials/sherlock_nifti_kit_v2_withdata)

## 主分析揭晓后的补充问题

在知道上述主结果后，固定一个补充规则，检验脑活动能否纠正进度模型的首选。对同一窗口，进度先列出其前五，取这五幕中脑活动排名最高的一幕为最终首选。只使用原排名、原五个候选、原评分窗口和原等权方式，报告进度错且被纠正的次数、进度对却被改错的次数、两个首选不同的次数、合并后的等权首选，并与原进度首选按人作相同的单侧符号翻转。本项属于同一批资料上的探索，保留原主检验结论。

补充试验中，脑活动更换了 1,816 个窗口的进度首选，纠正 285 次，也把 335 次原本正确的答案改错。最终命中 414/2,344 个窗口，比单用进度少 50 个。让每人每幕等权后，结果从 15.59% 到 15.89%，相差 +0.30 个百分点。逐人符号翻转的单侧参考比例为 28,879/65,536（0.441），尚无可靠的增益证据。直接命中与等权指标的方向不同，是因为长时间讲述的场景在直接计数中占比更高。[补充计算前公布的规则](https://github.com/yespsam/engram-exo/blob/826f2915197519aee8f223fc4298ba83cda261bf/docs/SHERLOCK_SEARCH.md) · [补充结果](sherlock-search-rerank.json)

## 更正与复现

独立复算发现，初版进度模型将 10 号的一个、13 号的三个冲突标签窗口计入训练权重的归一化分母。修正了读入 MATLAB 无符号场景号时的类型转换，按事前规则排除这四窗。进度首选从 465/2,344 更正为 464/2,344，等权从 15.61% 更正为 15.59%。脑活动排名、主评分范围和主结论一致。另一套实现以独立的区间匹配、相关距离和按场景累加的进度模型，复核全部 7,337 份脑活动排名、每人的首选与前五成绩、50 种场景错位、补充规则和两项符号检验。

沿用上轮研究依赖、数据和芯片。评分只需要已封存的排名文件及公开标注，也是从本轮压缩包复核时的入口。如需从头生成芯片，见前一轮的下载和封存命令。[三秒存档生成方法](SHERLOCK_DURATION.md)

```sh
mkdir -p build/sherlock-search
python -m tools.sherlock_search enroll data/sherlock-duration > build/sherlock-search/support.json
cmp docs/sherlock-search-support.json build/sherlock-search/support.json
python -m tools.sherlock_search predict build/sherlock-duration build/sherlock-search/rankings.npz > build/sherlock-search/predictions.json
cmp docs/sherlock-search-predictions.json build/sherlock-search/predictions.json
python -m tools.sherlock_search score data/sherlock-duration build/sherlock-search/rankings.npz > build/sherlock-search/result.json
cmp docs/sherlock-search-result.json build/sherlock-search/result.json
python -m tools.sherlock_search rerank data/sherlock-duration build/sherlock-search/rankings.npz > build/sherlock-search/rerank.json
cmp docs/sherlock-search-rerank.json build/sherlock-search/rerank.json
```
