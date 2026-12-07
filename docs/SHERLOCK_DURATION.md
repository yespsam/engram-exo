# 同一段回忆，取三秒还是九秒更容易认出场景？

**这批题里，九秒没有优于三秒。** 从 16 人自由讲述《神探夏洛克》的功能磁共振记录中，预先选出 29 组自然顺叙与倒叙。对完全相同的 58 次场景分配，中心三秒答对 **39 次（67.24%）**，覆盖同一中心的九秒答对 **32 次（55.17%）**。这两种判断均直接从预先封存的模拟 NOR 字节计算。[评分前锁定的方案](https://github.com/yespsam/engram-exo/blob/7eff0a8826546be6652d897e206941f4110a923f/docs/SHERLOCK_DURATION_PROTOCOL.md) · [评分前公布的 16 枚芯片指纹](https://github.com/yespsam/engram-exo/blob/4ae44d1aae525356bb06eeb50ebd27b27981d457/docs/sherlock-duration-banks.json)

| 参加者讲述两幕的顺序 | 中心三秒 | 同中心九秒 | 一律猜影片顺序 |
| --- | ---: | ---: | ---: |
| 顺叙 | 18/29 | 14/29 | 29/29 |
| 倒叙 | 21/29 | 18/29 | 0/29 |
| 合计 | 39/58 | 32/58 | 29/58 |

上轮只能比较 3 组。本轮换用另一项公开研究，根据人工标注优先挑出四段都有完整九秒的题目。两个人都讲到同样两幕，一人顺讲，另一人倒讲。每道个人分配都提前给出两个候选，接收端取本人回忆时的脑活动，与本人观看这两幕时的模板作比较。短窗在九秒正中央，能保持取样中心和题目难度一致。所有 116 段九秒记录互不重复。研究资料已经校正血氧延迟，提供者说明 5 号的观影扫描末尾缺失，所以在 17 人中保留 16 人。[原研究](https://pubmed.ncbi.nlm.nih.gov/27918531/) · [提供者的数据与对齐说明](https://github.com/Summer-MIND/mind_2018/tree/77e8ee9102837b921883e033b72e246fc5e3c535/tutorials/sherlock_nifti_kit_v2_withdata) · [每组的场景及窗口](sherlock-duration-questions.json)

## 延长取样改动了哪些答案

延长到九秒后，4 次由错变对，11 次由对变错，43 次相同。净少答对 7 次，相差 −12.07 个百分点。以参与者为单位翻转每人两种时长的得分差，65,536 种符号分配中有 64,000 种不低于实测差额。针对事先指定的「九秒优于三秒」，单侧参考比例为 0.9766，未通过时长改进判据。这个检验的方向在看成绩前已固定，不能反过来证明三秒普遍优于九秒。[逐题的 116 个判断与检验结果](sherlock-duration-result.json)

九秒本身也未通过预定的场景识别判据。倒叙答对 18/29，顺叙只答对 14/29。共同循环移动 50 个场景的模板标签，九秒有 13/50 种映射能达到实测得分或更高（0.26）。三秒在两个方向都超过一半，只有 2/50 种映射达到或超过实际得分（0.04）。三秒结果是这批材料中值得复验的内容线索。全部记录来自一集剧，作者已标注场景起止，参与者正在说话，证据范围限于给定候选的配对。本轮采用后内侧皮层，前轮 FilmFestival 使用其他空间取样、影片和人，两轮分数不宜直接作为算法改进幅度。

## 存档、核验与复现

每枚模拟芯片保留 481 个共同有效的脑区取样位置、50 个本人观影模板，以及该人每个完整三秒格的脑活动。16 枚共存入 7,337 格。所有入选片段均在扫描范围内，且六个采样内没有相邻重复帧。另一套计算从来源 MATLAB 文件重建标注区段和题表、逐字节核对已存数组，并直接对原始的两或六个采样取平均后算空间相关。两套计算的全部逐题判断、50 种模板平移结果计数和 65,536 种参与者符号检验计数均一致。

使用项目的研究依赖。固定输入共 33 个文件，约 81.5 MB。已有本轮芯片 ZIP 时可直接解压到 `build/sherlock-duration`，运行最后两行复核。重新生成的存档也可用 `score build/sherlock-duration --ledger build/sherlock-duration/local-ledger.json` 和公开结果比较。[输入指纹](../tools/sherlock-duration-sources.json) · [实验程序](../tools/sherlock_duration.py)

```sh
mkdir -p build/sherlock-duration
python -m tools.sherlock_duration fetch data/sherlock-duration
python -m tools.sherlock_duration enroll data/sherlock-duration > build/sherlock-duration/questions.json
cmp docs/sherlock-duration-questions.json build/sherlock-duration/questions.json
python -m tools.sherlock_duration seal data/sherlock-duration build/sherlock-duration > build/sherlock-duration/local-ledger.json
python -m tools.sherlock_duration score build/sherlock-duration > build/sherlock-duration/result.json
cmp docs/sherlock-duration-result.json build/sherlock-duration/result.json
```
