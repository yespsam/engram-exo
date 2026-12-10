# 真人拼写纠错，哪些步骤能从公开记录中核对？ · 待用户确认

BCI-FIT 的参与者照抄给定词语。在线系统输出错误时，任务要求先选择退格，再次尝试原位置的字母。我们核对了公开版本的全部 283 个抄写场次，找到 **97 处目标字母变为退格、随后又变回同一字母**。这些变化分布在 78 场、4 人。**第一次实际重发的纠正率无法估计**。公开事件记录没有给出每次决策实际打出的字符，也没有给出决策前后的文本位置。原始资料来自 Peters 等人的 BCI-FIT，v1.0.1，CC0。[作者的任务说明](https://github.com/OpenNeuroDatasets/ds007720/blob/c380fbd437b80306e16f7ce4f7c89818924db152/README) · [数据发布页](https://doi.org/10.18112/openneuro.ds007720.v1.0.1) · [运行前方案](BCIFIT_RETRY_PROTOCOL.md)

| 布局 | 参与者 | 抄写场次 | 有该变化的场次 | 目标字母 → 退格 → 同一字母 |
| --- | ---: | ---: | ---: | ---: |
| 矩阵闪烁 | 5 | 238 | 68 | 84 |
| 快速串行呈现 | 4 | 45 | 10 | 13 |
| 合计，人员去重 | 5 | 283 | 78 | 97 |

例如 P1 第 2 次访问的矩阵第 7 场，采样点 5,334、24,742、32,659 依次出现标作目标的 S、退格、S。中间同一目标可以闪烁多次，计算时折叠连续相同目标。最后一次 S 表明程序又把 S 列为应注意的目标；日志没有记录随后屏幕文本中打出的是哪个字符。无法确认两次 S 对应同一词内位置，也无法从这条序列确定重发成败。[原事件表](https://github.com/OpenNeuroDatasets/ds007720/blob/c380fbd437b80306e16f7ce4f7c89818924db152/sub-P1/ses-2/eeg/sub-P1_ses-2_task-MatrixCopyPhrase_run-7_events.tsv) · [各场采样位置和输入摘要](bcifit-retry/runs.jsonl)

## 为什么没有重发分母

1. 逐场核对事件表和 BrainVision 标记文件。将标记文件的采样编号换算为从零开始后，245,756 行事件的采样点、刺激代码和重复次数均匹配，两边各自多出的记录均为零。事件表记录展示字符和目标标记，全批有 5,620 次可明确配对的目标闪烁。独立读取事件表并重新分段，283 场的候选位置逐场吻合。[核查汇总](bcifit-retry/score.json)
2. 另有 1,425 个采样点记录了其他事件，分布在 22 场。其中预览 837 个，空格按键 295 个，回车按键 293 个。这些事件不指定系统最终选中了哪个字符。按预定规则在这些点中断候选序列，97 只统计实际可见且连续的目标变化。BrainVision 标记未提供独立的反馈或字符输出。283 份 EEG 说明中，任务文字指向通用的 README；场次索引记录文件名和采集时间。[数据目录](https://github.com/OpenNeuroDatasets/ds007720/tree/c380fbd437b80306e16f7ce4f7c89818924db152) · [封存回执](bcifit-retry/receipt.json)
3. 首次错输数量、同一位置确实重发的数量、首次重发成功或仍错的数量均不可判定。因而分子和分母均缺，不能记作零成功。上一轮 602 次请求重发来自另一项是非回答实验，不能用这里的字符变化为它们补结果。[上一轮真人主动发送](LAMINAR_AGREEMENT_RESULTS.md)

## 下一份公开记录应核对什么

BciPy v2.0.0 的场次结构定义了目标字母、选中字符、当前文本、决策后的文本。若能取得同一次公开抄写的在线决策日志，再配上目标词和决策顺序，就可定位错误发生时的字符位置，核对退格实际删除了什么、在该位置重新发送时系统最终打出了什么。此次固定版本的文件目录没有这样的逐决策日志。后续筛选其他公开集，首先核对这些字段。Nagel 与 Spüler 的公开 QWERTZ 实验也要求纠错；发布说明列出了分试次 EEG 和各键刺激码，本轮未将其计为有在线选中字符的场次。[BciPy 场次字段](https://github.com/CAMBI-tech/BciPy/blob/v2.0.0/bcipy/task/data.py) · [QWERTZ 数据字典](https://doi.org/10.6084/m9.figshare.7611275.v1)

这轮测的是公开事件标记能支持哪一级的真人主动通信核对。它没有测量隔日回忆的传输准确率，也没有给前一轮新增实验判定。

## 复算

只用项目仓库即可从封存账本复算。先核对账本、协议和代码摘要，再汇总；结果须与登记文件逐字节一致。

```sh
python3 -m tools.bcifit_retry summarize docs/bcifit-retry build/bcifit-retry/score.json
cmp docs/bcifit-retry/score.json build/bcifit-retry/score.json
```

要从源重建，取固定提交的 OpenNeuro 快照和两种抄写任务的 BrainVision 头文件、标记文件。下面的命令需要 DataLad 和 git-annex，仅获取这些小文件的内容。工具从固定 Git 对象读源表，从 annex 键校验对应文件的长度和 SHA-256。[协议提交](https://github.com/yespsam/engram-exo/commit/14a514577b0b3781b0553e8cff019dbe93bf7b00) · [代码锁定](https://github.com/yespsam/engram-exo/commit/624b6b72699390774db7fc384fbdf9ee68f40f08) · [汇总前的逐场账本](https://github.com/yespsam/engram-exo/commit/ad625316ec6437adc44be56c31ddd5dba9c9ae8c)

```sh
datalad clone https://github.com/OpenNeuroDatasets/ds007720.git data/ds007720
(cd data/ds007720 && git checkout c380fbd437b80306e16f7ce4f7c89818924db152 &&
 git ls-files -z -- '*CopyPhrase*_eeg.vhdr' '*CopyPhrase*_eeg.vmrk' | xargs -0 -n 40 datalad get --)
python3 -m tools.bcifit_retry extract data/ds007720 data/ds007720 build/bcifit-retry/replay
cmp docs/bcifit-retry/runs.jsonl build/bcifit-retry/replay/runs.jsonl
cmp docs/bcifit-retry/receipt.json build/bcifit-retry/replay/receipt.json
```
