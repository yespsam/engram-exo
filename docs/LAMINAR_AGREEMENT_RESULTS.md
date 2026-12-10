# 真人主动发送时，两组读数一致仍会传错多少？ · 待用户确认

在 Reichert 等人公开的彩色光面主动通信实验中，14 人共有 1,655 道实际记录的留出题。接收器交付了 929 道。其中 145 道与数字奇偶的客观答案相反，交付错误率为 **15.61%**。按作者记录的本人意图核对，错交 146/929（15.72%）。两组读数取自同一题的不重叠刺激，可能共同读错。[运行前协议](LAMINAR_AGREEMENT_PROTOCOL.md) · [原始数据，CC BY 4.0](https://zenodo.org/records/8188857) · [评分 JSON](laminar-agreement/score.json)

## 交付结果

| 评分参照 | 尝试 | 正确交付 | 错误交付 | 请求重发 | 未知 | 缺参照 | 按人等权的交付错误率（95% 描述区间） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 客观奇偶 | 1,655 | 784 | 145 | 602 | 124 | 0 | 16.44%（11.74%–21.58%） |
| 作者的意图字段 | 1,655 | 783 | 146 | 602 | 124 | 0 | 16.45%（11.83%–21.57%） |

两套参照在 19 道题上不同，1,655 道均有两项参照。意图字段来自原研究，原任务包含解码反馈。研究中的已知指令、数字的客观奇偶和参与者在反馈前独立确认的选择有不同含义。按人区间仅纳入有可评分交付的 13 人。602 次请求重发是离线决策；数据中没有相应的第二次发送。

## 同一批题上的对照

| 参照 | 测试题范围 | 分母 | 十次 EEG 命中 | 十次眼电命中 | 十次刺激前 EEG 命中 |
| --- | --- | ---: | ---: | ---: | ---: |
| 客观奇偶 | 全部可解码 | 1,531 | 1,234 | 847 | 731 |
| 客观奇偶 | 仅双读数一致交付 | 929 | 790 | 517 | 446 |
| 作者的意图字段 | 全部可解码 | 1,531 | 1,231 | 850 | 726 |
| 作者的意图字段 | 仅双读数一致交付 | 929 | 791 | 518 | 441 |

同样的 929 道交付题，十次 EEG 作答有 790 道符合客观奇偶，双读数作答有 784 道符合。前后两读数一致筛出了一个子集，在这个子集上未观察到比十次 EEG 更多的正确答案。眼电本身包含可用于判断的信号，对照间的差值不能直接归因为纯脑电贡献。

## 逐人核对

| 人员 | 实际留出题 | 正确 / 错误（客观） | 正确 / 错误（意图） | 请求重发 | 未知 |
| --- | ---: | ---: | ---: | ---: | ---: |
| P01 | 120 | 65 / 8 | 65 / 8 | 47 | 0 |
| P02 | 120 | 90 / 3 | 89 / 4 | 27 | 0 |
| P03 | 120 | 52 / 12 | 52 / 12 | 56 | 0 |
| P04 | 120 | 61 / 12 | 61 / 12 | 47 | 0 |
| P05 | 120 | 70 / 13 | 70 / 13 | 37 | 0 |
| P06 | 120 | 40 / 22 | 40 / 22 | 58 | 0 |
| P07 | 120 | 74 / 9 | 74 / 9 | 37 | 0 |
| P08 | 120 | 72 / 10 | 72 / 10 | 38 | 0 |
| P09 | 120 | 58 / 8 | 56 / 10 | 53 | 1 |
| P10 | 120 | 50 / 21 | 50 / 21 | 48 | 1 |
| P11 | 95 | 43 / 8 | 45 / 6 | 43 | 1 |
| P12 | 120 | 0 / 0 | 0 / 0 | 0 | 120 |
| P13 | 120 | 40 / 15 | 40 / 15 | 64 | 1 |
| P14 | 120 | 69 / 4 | 69 / 4 | 47 | 0 |

原设计是每人 144 题，前 24 题专用于校准。P11 原文件只有 119 题，实际留下 95 道测试题。另外 13 人各有 120 道测试题。14 人校准时的参照在开封后逐项吻合预定指令。P12 第 6 道校准题的刺激边沿不符合每侧五次的规则，因此其后 120 题均保留为未知。另 4 道测试题的刺激数不合规则，原编号为 P09/115、P10/72、P11/90、P13/112。逐人的两路对照和十次 EEG 命中数见评分文件。[输入与校准清单](laminar-agreement/inventory.json) · [逐题盲预测](laminar-agreement/predictions.jsonl) · [开封的两套参照](laminar-agreement/references.jsonl)

## 封存与复算

先公开协议和方法，再独立保存全部预测与参照摘要，最后开封评分。用相同盲输入再次运行，预测和清单逐字节一致；另从公开账本独立计数，逐人和总计均吻合。原始数据和任务由 Christoph Reichert、Stefan Dürschmid、Catherine M. Sweeney-Reed、Hermann Hinrichs 发布。本轮使用该数据派生了预测和统计。原文件的两路刺激触发标记用于取窗，未测双路光敏设备同步。实验仅涉及真实参与者在奇偶判断中主动发送二选一回答，隔日物品回忆的发送仍缺同试次记录。[协议提交](https://github.com/yespsam/engram-exo/commit/a50ad918f868b3a82f465bff3e29d0012548f967) · [方法锁定](https://github.com/yespsam/engram-exo/commit/2b31bd416b64595f0d3a4c7f297a2c3cbf058c28) · [开封前提交](https://github.com/yespsam/engram-exo/commit/68c4c9c5444ed4c85df10abea2cc914164fd91d5)

安装仓库的研究依赖后，在仓库根目录可直接按封存摘要复算。

```sh
d=docs/laminar-agreement
out=build/laminar-agreement
python -m tools.laminar_agreement score "$d" "$d/references.jsonl" "$d/receipt.json" "$out/score.json"
cmp "$d/score.json" "$out/score.json"
```

从波形重放时，将 Zenodo v1.0 的 P01.mat 至 P14.mat 放入同一目录。程序先核对各原文件长度、MD5 与锁定的 SHA-256。接收进程仅打开盲目录，重放时可在打开参照前先比对预测字节。[数据下载](https://zenodo.org/records/8188857) · [14 个文件的摘要](laminar-agreement/sources.json)

```sh
d=docs/laminar-agreement
out=build/laminar-agreement
raw=data/laminar-2023
python -m tools.laminar_agreement project "$raw" "$out/blind"
python -m tools.laminar_agreement receive "$out/blind" "$out/replay"
cmp "$d/predictions.jsonl" "$out/replay/predictions.jsonl"
python -m tools.laminar_agreement reference "$raw" "$out/references.jsonl"
python -m tools.laminar_agreement score "$out/replay" "$out/references.jsonl" "$d/receipt.json" "$out/score.json"
cmp "$d/score.json" "$out/score.json"
```
