# 另一天使用新学习记录的独立复测 · 待用户确认

本场通过预先登记的软件检查。同一合成参与者在原 paired-send 页重新学习 12 个物品词，左、右各 6 个。模拟学习结束于 2000-01-04 08:00:24 UTC，次日 08:15:24 UTC 载入新学习文件开始回忆，间隔 24 小时 15 分。收集阶段使用仅含锁定代码与首场身份参照的独立目录，首场学习文件、预测、权重和评分表均未作为本场输入。[协议](PAIRED_RECALL_RETEST_PROTOCOL.md) · [评分与时间戳](paired-recall-retest/results.json)

## 两次学习记录

| 场次 | study_id | 学习文件 SHA-256 |
| --- | --- | --- |
| 首场 | `0102853d-a396-4bc5-bbc2-b850fc4de8b6` | `a992ddebe9e4e81ad158be0a9d59c40b411136b81895d59fb1c705e9e13495b9` |
| 复测 | `a0bb28e5-d3e5-42f0-8bef-61c76718875e` | `71be30754c5b503ea15539e837daec62fbd02863d5852666bac7b800a6cc8019` |

两场回忆的场次号也分别生成。封存后按上述摘要找到两份本地学习文件，逐词比较：12 个词的呈现次序位置全部改变，其中 6 个词换了学习侧。学习文件和逐题评分键留在本地。[两场身份与摘要](paired-recall-retest/receipt.json) · [首场独立回执](simulated-paired-recall/receipt.json)

## 主动发送与盲评分

页面依次完成 24 次「是」、24 次「否」校准和 12 道测试。每题十次呈现，合成 EEG 与两路光敏共用 250 Hz 采样轴。600 次呈现及 60 个双灯结束标记与页面升降沿逐一吻合。所有本人确认均在发送结束后、解码反馈前记录，第 11 题选「无法确认」。接收端仅取得本场盲清单和采集文件。主 EEG、眼电、刺激前脑电的逐题输出及包先封存，再用本场私下键评分。[盲清单](paired-recall-retest/manifest.json) · [封存预测](paired-recall-retest/predictions.json) · [三路摘要与光敏核对](paired-recall-retest/receipt.json)

| 逐题核对 | 题数 |
| --- | ---: |
| 记对，传出本人报告的方向 | 3 |
| 记对，传为相反方向 | 3 |
| 记错，传出本人报告的方向 | 2 |
| 记错，传成学习时的位置 | 2 |
| 缺本人方向报告 | 1 |
| 缺有效测试信号 | 1 |

四格与两项缺失均符合运行前的逐题植入。相同的 10 个完整试次中，与本人报告一致的输出分别为主 EEG 5 题、眼电 7 题、刺激前脑电 5 题。全部 12 题均出包，其中 11 包交付、1 包未知。缺本人报告的试次有有效包，仅在完整配对评分中排除。[逐题结果与对照](paired-recall-retest/results.json) · [盲包](paired-recall-retest/packets.asend.jsonl)

## 冷读与复现

本场的 12 个包和全场 P8 波形写入 ASB0。文件 SPI 模型断电实测 5.000063333 秒，期间总线拒答；上电后由新进程读整片，cmp 退出码为 0。packet-verify 对冷读包、波形及清单的摘要核验通过，导出成员均与写入前逐字节一致，冷读包复评分一致。断电后数据保留是软件模型设定。[冷读哈希与整片比对](paired-recall-retest/results.json)

在已安装研究依赖、Playwright 和 Chromium 的环境中运行 `make PYTHON=python simulated-paired-recall-retest`。在全新目录重放可覆盖 `RETEST_BENCH`；回执逐字节相同，评分逐项相同，每次实际断电时长独立核验至少五秒。

参与者、回忆内容和 EEG 均为 synthetic。本轮检验新学习记录与独立噪声下的端到端软件流程。两场都沿用已登记的错误脚本，其命中比例不能估计真人的一般传输能力。[协议提交](https://github.com/yespsam/engram-exo/commit/1b8c0ec00ef5137813bcf7176dbad4a03c6c18c0) · [实现锁定](https://github.com/yespsam/engram-exo/commit/64bb85a348cbe38efa4eac7205864f3607b083e1) · [开封前封存提交](https://github.com/yespsam/engram-exo/commit/0594f2b368bebd7a8dd65a9eb0ec2101cb322b32)
