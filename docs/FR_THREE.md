# 合并两次看词的脑电，第三场认词会更准吗？

**在完全相同的第三场考题上，多加一次同词脑电没有提高辨认率。** 59 人共作答 660 次，只用第一场模板答对 **358 次**，合并前两场同词模板后答对 **343 次**。每位参与者等权时，准确率从 **54.31%** 变为 **51.77%**，相差 **−2.54 个百分点**。按人配对重采样的 95% 区间为 **−5.93 至 +0.71 个百分点**。此前已公开选题和判断规则。[评分方案](https://github.com/yespsam/engram-exo/blob/048f21acc1495b05ce7ea9a97b3136c5d141ec3c/docs/FR_THREE_PROTOCOL.md) · [锁定题单](https://github.com/yespsam/engram-exo/blob/333d1c2ee30eeb5a80fdba94632932a32d38fd5a/docs/fr-three-plan.json) · [完整结果](fr-three-result.json)

| 使用的模板和查询 | 答对 / 660 次 | 按人等权准确率 |
| --- | ---: | ---: |
| 第一场模板，第三场看词时查询 | 358 | 54.31% |
| 第二场模板，第三场看词时查询 | 333 | 49.79% |
| 前两场同词模板合并，第三场看词时查询 | 343 | 51.77% |
| 把第二场两词标签对调再合并，第三场看词时查询 | 348 | 53.74% |
| 前两场同词模板合并，第三场词出现前查询 | 330 | 50.78% |

合并后，18 人比只用第一场时答得更好，22 人更差，19 人持平。预设的单侧精确符号检验问的是“是否提高”，p = 0.785。区间也包含零。此次观测不能断定合并会普遍降低成绩。

正确配对后合并的结果比仅用第二场高 1.98 个百分点，仍未达到预定门槛（p = 0.336）；也没有胜过把第二场的两个词故意配反的对照。合并法对 50% 的单侧检验 p = 0.151，对第三场呈现前波形的比较 p = 0.336。现有结果不足以说明两次观测提供了可稳定叠加的词身份信息。

## 哪些记录进入了这次比较

上轮的源目录中，63 人至少有两个同语种词在三场出现。去掉整张重复的词表，以及上轮两种辨词题锁定过的本人列表，本轮 61 人能组成位置和列表先后配平的新题。每人只取第一个合格的三场组合，编号小的两场做模板，最后一场只作查询。每个题组纳入四个互异的词，组成两道二选一词对题，每对分别查询两个词。两个候选在第三场的列表内位置完全相同，以两个模板场任一场的列表先后猜测，每个题组都恰好对一半。

事先锁定的 171 个题组中，6 组因呈现日志与脑电采样时钟不符而排除。剩余 165 组来自 59 人，其中 51 人有三组，4 人有两组，4 人有一组。每道题的所有方法使用相同的查询波形和三场都合格的同一套双极电极，每题 46–196 道。表中命中数按查询累加，百分比先在每人内部求正确率再对人取平均。[质控与特征封存](https://github.com/yespsam/engram-exo/blob/0d665aadb50bff23b94a7df05ec8d6d1484e63be/docs/fr-three-features.json)

## 对项目的意义

这里实际测试的是一个具体操作：取同一个人两次看同一个词时的五频带功率变化，各自中心化、归一化，再等权合并，在第三场的两个已知词中作答。包括错配对照在内的结果说明，目前没有充分依据把这种平均用于更新个人记忆存档。这个实验测量的是可见词辨认；主观回忆、情感和跨载体体验均未在这一轮测量。

下一项有区别力的检查，是先在未用过的列表中遮住词身份，测试脑电能否跨场分辨“词刚出现”和“词出现前”。这与本轮对照问的问题不同：本轮一直让程序猜哪个词，下一项只检验一般呈现反应能否可靠测到。若这一关通过，再比较保留毫秒级时间信息的波形与现用的五频带平均，在独立词表上能否辨认具体内容。

## 核验与复现

独立程序重新从 EDF 字节区间和屏幕日志核对全部 660 个查询。它以电极为单位重建模板，从呈现的词名独立核实两场模板的配对，检查前一轮列表排除、每组位置和两种列表先后平衡。五种方法的相似度与封存值最大相差 5.0 × 10⁻¹³；命中数、逐人均值、胜负平和各项符号检验一致。全流程从缓存重跑，题单、波形特征摘要和评分汇总均通过逐字节核对。原始数据来自同一公开 FR1 项目，此次没有新增人体采集。[固定数据版本](https://github.com/OpenNeuroDatasets/ds004789/tree/d11145061fdd9b8996ce0ccd5ef30690bca560f6)

先按[上轮说明](FR_VISIBLE.md)准备 FR1 数据和 `build/fr-visible-ledger.json`。使用同一研究 Python 环境，波形缓存可以复用。

```sh
python -m tools.fr_three plan data/fr1 build/fr-visible-ledger.json build/fr-three-plan.json > build/fr-three-plan-lock.json
cmp build/fr-three-plan-lock.json docs/fr-three-plan.json
python -m tools.fr_three prepare data/fr1 build/fr-three-plan.json docs/fr-three-plan.json build/fr-eeg-cache build/fr-three-ledger.json > build/fr-three-features.json
cmp build/fr-three-features.json docs/fr-three-features.json
python -m tools.fr_three score build/fr-three-plan.json docs/fr-three-plan.json build/fr-three-ledger.json docs/fr-three-features.json > build/fr-three-result.json
cmp build/fr-three-result.json docs/fr-three-result.json
```
