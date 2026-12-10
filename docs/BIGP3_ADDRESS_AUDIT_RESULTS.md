# 真人拼写的按键编号能否得到外部核对 · 待用户确认

原论文的整场统计支持用 `SelectedTarget` 解释 Study P 的拼写输出。在三个按规定只需 58 次选择的公开场次中，按选中编号还原的 **171/171 个文本字符**与原论文的目标句相符，按记录行列直接取键为 **0/171**。三份记录都缺最后的 Sleep 编号。经此核对，可以更有把握地解释哪个字段表示选中的字符；具体某一次重输是否进入记事本仍缺窗口端的独立记录。[论文图 1 与表 1、2](https://pmc.ncbi.nlm.nih.gov/articles/PMC3029027/) · [逐场核对结果](bigp3-address-audit/score.json)

## 行列差异出在哪里

用 8 列键盘的原始编号和行列整数计算。19 份文件合计 1,381 次选择，其中 18 次缺地址；其余 1,363 次中，按一基编号正确换算为行列的有 0 次。全部 1,363 次都精确符合“先将编号加一，再换成一基行列”，包括 226 次行末编号。两次甚至落到矩阵外。例如编号 16 所在格是 P，记录行列却指向下一行的 Q。[封存的逐次整数](bigp3-backspace/runs.jsonl) · [公式核对](bigp3-address-audit/score.json)

BCI2000 在 2009 年 8 月的发布记录中明确记载修复过 P3SpellerTask 的选中行、列计算。公告没有给出修复前公式。可查的 2014 年源码快照把条目文本和一基编号设在同一个目标对象上，分类后将该对象编号写入 SelectedTarget，另行换算行列。程序选中目标对象时取其条目文本；配置输出连接后，发送的 UDP 消息携带这段文本。这个路径解释了行列偏移和文本正确为何可以同时出现。[历史修复公告](https://www.neurotechcenter.org/bci2000/schalk-lab/bci2000-v20-august-2009-build) · [对象和编号](https://github.com/kaysoky/NeuralSystemsBCI2000/blob/ae267c07ab15dae20191d5ff39ab75399bd0a54a/src/core/Application/P3Speller/P3SpellerTask.cpp#L1070-L1073) · [行列换算与文本输出](https://github.com/kaysoky/NeuralSystemsBCI2000/blob/ae267c07ab15dae20191d5ff39ab75399bd0a54a/src/core/Application/P3Speller/P3SpellerTask.cpp#L600-L638) · [选中时交给拼写器的文本](https://github.com/kaysoky/NeuralSystemsBCI2000/blob/ae267c07ab15dae20191d5ff39ab75399bd0a54a/src/shared/modules/application/speller/Speller.cpp#L168-L171) · [官方输出格式](https://www.bci2000.org/mediawiki/index.php/User_Reference:P3SpellerTask#P3SpellerOutput)

Study P 使用棋盘式刺激。原论文描述非预测条件把按键输入空白记事本；具体提到 BCIKeyboard 的段落讲的是有 WordQ2 的预测条件。PhysioNet 的发布清单在 Study P 下列出 228 个 EDF，没有可按该场次关联的应用构建号、分发配置、UDP 命令日志或记事本逐键日志。此次重读的 19 份非预测 EDF 设备字段均为 X，每份的唯一注释均为“Begin recording”。图 1B 展示预测条件的界面，不能用来逐题验证非预测条件。实际使用的代码版本和输入窗口的逐次内容仍未核实。[原研究方法](https://pmc.ncbi.nlm.nih.gov/articles/PMC3029027/) · [发布方目录及文件说明](https://physionet.org/content/bigp3bci/1.0.0/) · [发布方清单](https://physionet.org/files/bigp3bci/1.0.0/SHA256SUMS.txt)

## 原论文给了哪些独立约束

原论文表 2 给出非预测条件每场用时和每分钟选择数，表 1 给出同场正确率。合并两表后，对每个两位小数都保留舍入误差，仅按选择次数查找所有候选行。原论文有 24 行，发布了 19 份非预测场次。本次没有按人员编号配对。19 份中 18 份至少有一个文献候选；118 次选择的场次没有候选。58、64、68、72 次都有多个候选；68 次的候选错误数有 5 和 6 两种。[原始正确率](https://pmc.ncbi.nlm.nih.gov/articles/PMC3029027/#T1) · [原始用时和速度](https://pmc.ncbi.nlm.nih.gov/articles/PMC3029027/#T2) · [全部候选情况](bigp3-address-audit/score.json)

58 次恰够输入 57 个文本字符并选择一次 Sleep。按公开统计的精度，所有与 58 次相容的三条文献记录都是整场零错。三个同长度的 EDF 各自用选中编号读对全部 57 个可见文本键，行列各自读对 0 个。171 个位置是三个场次重复抄写同一句的 57 个位置。这个比较只要求同长度候选给出一致约束；不能将论文的零错结论当作缺失的最后一次实测按键，也不能据此识别参与者。[可复算的逐场结果](bigp3-address-audit/score.json)

在上一轮按编号可以回放整句的六份文件中，假设偏离目标后下一步意在退格，缺失末键按可能正确或错误处理。六份得到的整场错误数区间都包含文献候选值。以有实际纠错的三份为例：

| 记录 | 选择次数 | 回放允许的整场错误数 | 文献允许的整场错误数 |
| --- | ---: | ---: | ---: |
| P_16 | 60 | 1–2 | 1 |
| P_17 | 62 | 2–3 | 2 |
| P_01 | 64 | 3–4 | 3 |

用时和正确率能约束整场总数，无法指明哪一次退格后发生了纠正，也无法还原参与者每次的主观意图。因此，上轮 11 人的 26 个可追踪位置中，24 次纠正、2 次仍错继续作为开封后的描述。按原定方案，正式纠正率仍不可估计。这些数据来自真人照抄固定句子的主动拼写任务，适用范围限于该任务。[前轮协议及判定](BIGP3_BACKSPACE_RESULTS.md) · [六份区间](bigp3-address-audit/score.json)

## 复算

新报告只读取上一轮封存的事件账本、开封后分析及论文原表。程序先核对两个文件的 SHA-256 和论文三列的规范化摘要。下列命令在仓库根目录使用 Python 3；本次从 PMC 重新下载后，输出与入库 JSON 逐字节相同。[本次开封后方案](BIGP3_ADDRESS_AUDIT_PLAN.md) · [计算口径锁定](https://github.com/yespsam/engram-exo/commit/a378da9f26541f157db123b87f4aa98424ff8a39)

```sh
mkdir -p build/bigp3-address-audit
curl -fsSL https://pmc.ncbi.nlm.nih.gov/articles/PMC3029027/ -o build/bigp3-address-audit/article.html
python3 -m tools.bigp3_address_audit build/bigp3-address-audit/article.html build/bigp3-address-audit/score.json
cmp docs/bigp3-address-audit/score.json build/bigp3-address-audit/score.json
```

研究数据来自 Mainsah、Fleeting、Balmat、Sellers 与 Collins 发布的 bigP3BCI 1.0.0。源数据及其派生数据遵循 CC BY 4.0。论文为 Ryan 等人发表的预测与非预测拼写比较。[数据与许可](https://doi.org/10.13026/0byy-ry86) · [原文](https://doi.org/10.1080/10447318.2011.535754)
