# 当提示词和说出口的答案不一致，存档更像哪一对词？

**65 次错答中，脑电有 32 次更像本人说出的词对，33 次更像屏幕提示对应的词对，没有平局。** 这个结果没有通过预定门槛。实验使用另一项公开研究 PAL1 的颅内脑电。词对在学习后被打乱顺序测试，后来首先说出的词由作者标注，能独立核对。[事前规则](https://github.com/yespsam/engram-exo/blob/a0d1958229d96019b12576f32a586e2df3d51347/docs/PAL_REPORT_PROTOCOL.md) · [揭晓前的芯片与全部候选比较指纹](https://github.com/yespsam/engram-exo/blob/95616ee1585ac045bbee684dc934084a7490c765/docs/pal-report-banks.json)

举一个虚构例子。参与者学过「雨伞—河流」和「钥匙—云朵」，看到「雨伞」后先说出「云朵」，本题便以「钥匙—云朵」为本人报告的词对。模型先给本人学过的六对词打分，随后才核对提示所属词对与实际回答所属词对。它无法在同一对的两个词中再作区分。只有首个标注发声在提示后至少一秒、且首词能归到本组一个词对的回答才计分。模型读取提示出现后 0.25–0.75 秒的脑活动。[作者的任务说明](https://raw.githubusercontent.com/OpenNeuroDatasets/ds005059/1be0ba9c8907e6aa0ec5dedb337b9d19063d00e6/README)

## 读回答与读提示的区别

12 人共贡献 270 个打乱顺序的六词对列表，721 次回答满足纳入条件。10 人至少有一次说出其他词对的词。给这 10 人等权，错答时脑活动在两个候选里选中实际报告的比例为 **48.74%**。只按题位、从其他人的错答学习规律，等权为 **49.72%**（原始得分含平局为 35.5/65）。针对脑活动优于 50% 的逐人符号检验为 616/1,024，针对脑活动优于题位为 576/1,024。[逐人成绩、分母及精确检验](pal-report-result.json)

改为直接从六个词对中挑一个，脑活动在 721 次里答对 **106 次（14.70%）**，65 次错答里首选实际说出词所属词对的是 **10 次（15.38%）**。均匀随机六选一的期望为 16.67%。仅按题位学习其他人的回答位置能答对 244/721，说明改变测试顺序后仍有位置线索。直接按屏幕提示找已学搭档会得到 656/721，这 656 次恰是参与者正确说出搭档词的试次。该规则遇到这 65 次错答全部失败。

本轮在同一个人内比较颅内脑电的五个频带功率变化和学习模板。某个词对与另一个词对的模板相近、提示的视觉加工和开口前的言语准备，都可能影响分数。本人之后说出的首词提供可核验的行为目标，现有成绩不足以可靠确定在说出之前会报告哪个词对。

## 核验与复现

12 枚模拟 NOR 均已按字节读回，全部 EDF 合计约 4.73 GB，文件长度和来源 Git Annex 摘要已核对。独立程序按 EDF 二进制记录布局直接读原样点，重新计算功率差、所有六候选的相对次序，用时间窗把发声事件接回提示词，并核对实际首词。两条计算路径的入选标签、全部候选比较指纹、逐人成绩、题位对照和两项符号检验一致。[源文件指纹](../tools/pal-report-sources.json) · [逐人入选范围](pal-report-support.json)

使用项目的研究依赖。重新从 EDF 生成芯片时另安装 `pyedflib==0.1.42`。本轮芯片包附带评分所需的原版 CC0 事件表、采样率 JSON 及数据集署名。解压后可在项目环境中以解压目录内的 data 和 banks 分别作为评分输入，复核两项结果。自主重建存档可用 `score --ledger build/pal-report/local-ledger.json data/pal-report build/pal-report`。

```sh
mkdir -p build/pal-report
python -m tools.pal_report fetch data/pal-report
python -m tools.pal_report enroll data/pal-report > build/pal-report/support.json
cmp docs/pal-report-support.json build/pal-report/support.json
python -m tools.pal_report seal data/pal-report build/pal-report > build/pal-report/local-ledger.json
python -m tools.pal_report score data/pal-report build/pal-report > build/pal-report/result.json
cmp docs/pal-report-result.json build/pal-report/result.json
```

## 得知主结果后的同题位核对规则

为了直接核验测试进度的影响，把 721 次已纳入回答按会话中的列表号、列表中的测试题号分组。在同一格里，一人说出学习顺序前 3 对中的词，另一人说出后 3 对中的词。各半内按 SHA-256（UTF-8 文本 `PAL1/clock/列表号/题号/参与者号`，两个号从 1 计）排序，一对一依次配到人数较少一侧用尽。不复用试次。模型对每个人的答案仍然独立，在已锁定的六个分数中取首选所属半段，并列最高时在并列词对间平分。报告前段、后段各自命中、总分、两人都命中的组数。任何只知道这两个序号、对同一格给同一答案的规则都恰好得 50%。规则在得知 32/65 后、计算同题位结果前记录。这项核对考查所报告词的学习半段，保存主检验不变。

**同题位核对得到 212 组、424 次判断。** 前半段词对辨对 102/212，后半段辨对 99/212，合计 201/424（47.41%）。固定按同一题位作答恰好是 212/424（50%）。两个人都辨对的有 45/212 组。424 次中有 46 次说出的词来自其他词对，因此这项核对也包含许多提示与报告一致的试次。独立程序从原始数据重建了配对及评分。复现命令为 `python -m tools.pal_report matched data/pal-report build/pal-report`。[计算前固定的同题位规则](https://github.com/yespsam/engram-exo/blob/875caf78252143734a62a5a2727157bf2197ba54/docs/PAL_REPORT.md) · [补充核对分母与成绩](pal-report-matched.json)
