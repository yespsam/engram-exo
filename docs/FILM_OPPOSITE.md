# 两个人倒过来讲同两幕，芯片还能认出他们在回忆什么吗？

**这次没有通过。** 在 12 人、6 部短片的公开功能磁共振记录中，用脑活动给两幕分配正确顺序，56 次答对 24 次（42.86%）。预先平衡了顺叙和倒叙，一律按影片顺序答能得到 28/56。28 组中，两位讲述者都分配正确的有 4 组。[事前锁定的题表与方法](https://github.com/yespsam/engram-exo/blob/2cdcc959cec7ba70d661684f61aa5a671b2dd9a3/docs/FILM_OPPOSITE_PROTOCOL.md) · [揭晓前公开的 18 枚模拟芯片指纹](https://github.com/yespsam/engram-exo/blob/41d375ecfb6fdfb4e32a9e9cc5a4ac4be29b7da0/docs/film-opposite-banks.json)

## 芯片答的是什么题

例如，影片中先发生 A，再发生 B。有两位参与者在扫描仪里自由讲述，一位先讲 A 再讲 B，另一位先讲 B 再讲 A。接收端事先得到两个候选，为每位参与者单独判断哪段脑活动对应 A、哪段对应 B。根据人工标注选出了 28 组这样的自然反例，共用到 112 个互不重复的三秒窗口。每段窗口按 4.5 秒血氧延迟取样。接收端从模拟 NOR 取回脑活动特征，和本人观看相应场景时记录的模板比较。[原研究资料](https://github.com/OpenNeuroDatasets/ds004042/tree/5fd7a56500b6d89a54d005d6fe0216006c2a87f1) · [锁定的每一道题](film-opposite-questions.json)

| 讲述顺序 | 正确分配 | 单猜影片顺序 |
| --- | ---: | ---: |
| 顺叙 | 13/28（46.43%） | 28/28 |
| 倒叙 | 11/28（39.29%） | 0/28 |
| 合计 | 24/56（42.86%） | 28/56（50%） |

两位讲述者都答对 4 组，只答对一人 16 组，两人都答错 8 组。若要求四个窗口各自独立从两个场景里作选择，四个都选对的只有 1/28 组。对每部片共同循环移动模板标签，9,999 次中有 8,532 次达到或超过实际成绩，单侧参考概率为 0.8533。逐一去掉某人的全部题目，余下题目的总正确率介于 37.5% 和 46.0%。[逐题、逐片结果及所有分母](film-opposite-result.json)

这次通过的只是数据链路的核验，18 枚模拟芯片都能按指纹原样读回。脑活动识别没有达到预定门槛。上一轮在另一种题型中答对 31/43，其中 42/43 本来就能靠叙述顺序解决。两轮用了不同的窗口长度和题目，分数差距不能单独归因于叙述顺序或窗口长度。本轮 14/28 组来自同一部片，28 组共涉及 25 对独特的场景组合。结果适用于这些材料、这套同人模板及二选一规则。开放式回忆、记忆写入另一载体后的行为和第一人称连续性各自还需要单独的证据。[上一轮 43 道题](FILM_PROGRESS.md)

## 核验与复现

独立程序根据原始表格中的秒数重新对齐，复核 151 个候选组合及最多可选的 28 组。从 NOR 字节逐项重算空间 Pearson 相关，复核每道题、顺倒叙分项、逐人删除结果及 9,999 次模板映射。全部 32 个输入扫描的大小和 MD5 与原数据集的 Git Annex 记录相符，另固定了 SHA-256。11 号两次扫描的原点差异经坐标校正后，每帧 512 个采样位置都在视野内。[扫描文件摘要](../tools/film-opposite-scans.json) · [标注摘要](../tools/film-opposite-labels.json)

使用项目的研究依赖及 `nibabel==5.3.2`。如已有本轮芯片压缩包，解压到 `build/film-opposite`，直接运行最后两行即可用公开指纹核对成绩。从原始数据重建时，32 个扫描文件合计约 21.12 GB。不同数值库会使重建存档的浮点末位发生变化，新生成存档可用 `score --ledger build/film-opposite/local-ledger.json build/film-opposite` 单独核验，并对照逐题答案。

```sh
mkdir -p build/film-opposite
python -m tools.film_opposite fetch-labels data/film-opposite
python -m tools.film_opposite enroll data/film-opposite > build/film-opposite/questions.json
cmp docs/film-opposite-questions.json build/film-opposite/questions.json
python -m tools.film_opposite fetch-scans data/film-opposite
python -m tools.film_opposite seal data/film-opposite build/film-opposite > build/film-opposite/local-ledger.json
python -m tools.film_opposite score build/film-opposite > build/film-opposite/result.json
cmp docs/film-opposite-result.json build/film-opposite/result.json
```

## 把原来的窗口延长到九秒

为判断现有资料能否测量窗口长度的影响，固定原 28 组及每段的三秒起点。只有原窗和随后两个连续的三秒窗均能由全部六个采样格唯一标到原来的同一场景，才可延长为九秒。分别统计可延长的窗口数、两个窗口都可延长的讲述者判断数，以及四个窗口都可延长的整组数。只在完整组内平均三个已封存的脑活动向量，再计算原二选一分配，和这些组原来的三秒分配作描述性对照。不得移窗、换题或单取较好方向。这项补充核对在得知 24/56 后制定，保留上述主结果与门槛。

**能在原位延长的有 61/112 段。** 两幕都足够长的讲述者判断有 18/56 次，四段都够长、仍能保持顺倒叙平衡的只剩 3/28 组。在完全相同的这三组上，三秒窗答对 2/6 次，九秒窗答对 3/6 次。延长后多答对一次，样本太少，无法确定更长的窗口是否改善识别。独立复算确认了窗口支持数和这六次分配。用 `python -m tools.film_opposite duration data/film-opposite build/film-opposite` 可复查。[计算补充结果前已记录的规则](https://github.com/yespsam/engram-exo/blob/a3a12f0ad61c38344667eb8899cd93b44c19063d/docs/FILM_OPPOSITE.md) · [九秒窗口逐题结果](film-opposite-duration.json)
