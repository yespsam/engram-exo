# 真人拼写中退格后的第一次重输 · 待用户确认

Study P 让参与者在空白窗口抄写固定句子，选错后用退格纠正。此次纳入全部 19 份非预测拼写测试文件，共 1,381 次历史在线选择。按公开的运行前规则，**同一位置第一次重输的纠正率不可估计**。开封后按选中编号回放，能找到同一位置退格、重输的具体轨迹，其中既有纠正，也有再次选错。[原研究图 1B 与方法](https://pmc.ncbi.nlm.nih.gov/articles/PMC3029027/) · [运行前方案](BIGP3_BACKSPACE_PROTOCOL.md) · [原定汇总](bigp3-backspace/score.json)

## 原定核验为何没有分母

两种地址分别来自选中编号和矩阵行列。1,381 次中，有 1,363 次两种地址读出的键不同，另 18 次两者都没有有效键。所有反馈期均有显示开关开启的样点，均无非零的反馈覆盖值。开关本身无法核实屏幕显示了哪个字符。预定规则要求至少两名其他参与者用同一种地址从空白还原论文图中的整句，并观察到终止命令 Sleep，才能在地址冲突时采用该字段。两种地址通过该核验的人数均为 0。[逐次键、样点和显示开关](bigp3-backspace/runs.jsonl) · [原定汇总](bigp3-backspace/score.json)

末次选择有 18 份缺选中编号，另 1 份 P_14 有 Sleep，但此前遇到未建模的 Alt，无法无歧义回放整句。按原规则，19 份都从第一题起无法消解地址歧义，可计重发分母为 0。这里不能写成“无人纠错”或“纠正率 0%”。[各文件停止原因及两种地址的回放](bigp3-backspace/post-open.json)

## 开封后能定位到哪些重输

单用 SelectedTarget 对照论文目标句，在 6 份文件中能从空白逐键还原全部 57 个字符，含空格与句号。这 6 份都缺最后一次选择的编号；按行列回放，具备相同全句证据的有 0 份。下表只描述按选中编号还原的轨迹。每人每个目标位置最多记一次首错，必须实际退格恢复原前缀，紧接的选择才计入第一次重输。遇到不明命令就停止追踪。[开封后逐人逐位置记录](bigp3-backspace/post-open.json)

| 观察范围 | 有可观察重输的人数 | 各位置首次输错 | 观察到退格后的下一次选择 | 该次纠正 | 该次仍错 | 停止前未见退回 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 19 份文件各自可定位的前缀 | 11 | 27 | 26 | 24 | 2 | 1 |
| 其中，全文与论文吻合但缺终止编号的 6 份 | 3 | 5 | 5 | 5 | 0 | 0 |

- **一次纠正。** P_01 的目标句第 14 位是单词 `your` 的第二个字母。第 16、17、18 次选择依次为句号、退格、O。按编号回放，退格恰好恢复到 `please wash y`，下一次选择补上了目标字母。
- **一次没有纠正。** P_04 的第 37 位应为空格。第 43、44、45 次选择依次为 D、退格、Y，第一次重输仍然错。另一次未纠正发生在 P_15。P_02 第 48 位首错后遇到 Home，停止前未能确认退回该位置。[案例及试次编号](bigp3-backspace/post-open.json)

24/26 只描述一种地址解释下、仍能追踪的前缀。整句可还原的子集也经过筛选。参与者所见屏幕与实际文本窗口没有独立逐键日志，以上两个分母都不能替代预定主结果。本研究涉及按指令抄写；对隔日回忆传输、此前 602 次离线重发请求的真实结局或第一人称身份均没有测量。

## 复核与数据来源

19 份 EDF 逐份通过发布方 SHA-256。pyEDFlib 在首份长数据记录的文件头报错后，提取前另行锁定了按 EDF+C 单记录布局读状态的兼容修补。用 edfio 0.4.6 独立重读全部文件，复核全部 1,381 次的刺激边界、反馈取样区间、选中编号、行列、覆盖值及显示样点计数。运行顺序和逐次账本可核对。[锁定名单与算法](https://github.com/yespsam/engram-exo/commit/dcb984cdc81e89c922b32c128299eb974bbbe167) · [长记录读取修补](https://github.com/yespsam/engram-exo/commit/6fa47bd483f97da6ff5c5a39dfe720fce6bed928) · [开封前封存](https://github.com/yespsam/engram-exo/commit/a9b6b34470b59060452287b5ce44e88355c96513) · [回执](bigp3-backspace/receipt.json)

从仓库根目录可仅用 Python 3 对封存账本重新评分，分别核对两种结果。

```sh
d=docs/bigp3-backspace
out=build/bigp3-backspace
mkdir -p "$out"
python3 -m tools.bigp3_backspace score "$d" "$out/score.json"
python3 -m tools.bigp3_backspace_audit "$d" "$out/post-open.json"
cmp "$d/score.json" "$out/score.json"
cmp "$d/post-open.json" "$out/post-open.json"
```

从原始 EDF 复核时，按来源清单的相对路径从 PhysioNet 的 bigP3BCI 1.0.0 下载，保留文件名放在同一目录。提取使用 NumPy，本次版本 2.0.2。

```sh
python3 -m tools.bigp3_backspace extract data/study-p "$out/replay"
cmp "$d/runs.jsonl" "$out/replay/runs.jsonl"
cmp "$d/receipt.json" "$out/replay/receipt.json"
```

数据由 Boyla Mainsah、Chance Fleeting、Thomas Balmat、Eric Sellers 和 Leslie Collins 发布。Study P 原研究为 Ryan 等人。本项目提取在线选择、还原文本并汇总；源数据与派生数据适用 CC BY 4.0。[数据与文件目录](https://physionet.org/content/bigp3bci/1.0.0/) · [19 份文件发布方摘要](bigp3-backspace/sources.json) · [原实验论文](https://doi.org/10.1080/10447318.2011.535754) · [许可](https://creativecommons.org/licenses/by/4.0/)
