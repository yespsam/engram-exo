# 隔日复测采集的一致读数与条件重发 · 待用户确认

**第 10 题的两组读数都是右，封存原包为 `delivered/right`。预期的冲突没有出现，重发次数为 0。** 开封后核对本次发送的评分键，合成参与者确认的是左。这一题出现了两组读数一致、交付方向仍与本人确认相反的情况。[盲预测](paired-recall-agreement/predictions.json) · [原包](paired-recall-agreement/packets.asend.jsonl) · [开封评分](paired-recall-agreement/results.json)

## 试次与输入

按[运行前协议](PAIRED_RECALL_AGREEMENT_PROTOCOL.md)读取新学习日原页面已经采集的同一场记录，study_id 为 `a0bb28e5-d3e5-42f0-8bef-61c76718875e`。先比对复测学习文件与盲清单的字节摘要、NPZ 内全部数组摘要及全场 P8 波形摘要。输入目录只放经核对的这四份文件。接收进程只取盲清单与 NPZ，使用原校准和默认一致规则，先封存盲预测和全部原包，再按试次号打开第 10 题。评分键只在评分阶段读取。[复测原回执](paired-recall-retest/receipt.json) · [本轮盲封存回执](paired-recall-agreement/receipt.json)

[双读数演示](ACTIVE_SEND_PACKET.md)中的第 10 题来自另一份采集。其生成器在指定试次上反转每侧最后两次响应，产生了左、右冲突。本场已封存的复测采集使用普通合成响应；本轮直接读取其既有数组。因此，演示的 retry 预期要由本场实测的两组读数检验。[演示采集生成器](../source_memory/paired_fixture.py) · [隔日台架的采集调用](../tools/paired_recall_inputs.py)

## 三项结果

| 对象 | 分母与结果 |
| --- | --- |
| 原十次整体读数 | 12 题中 10 题配对完整。记对传对 3、记对传错 3、记错传对 2、记错传成学习位置 2。缺本人报告 1，缺信号 1。开封后按新盲输出中的十次读数重算，与复测已登记的四格相符。 |
| 一致规则的原发送 | 12 个原包中 11 个 delivered、0 个 retry、1 个 unknown。第 10 题试次号为 `d587e256-f9ec-40e3-8db3-32cbdce9e4d3`。 |
| 第 10 题重发 | 原包未请求重发。页面新增发送 0 次，无重发包，重发后交付记为不适用。本场没有产生单题重发路径的实测结果。 |

十次整体读数按本人报告与有效信号共同计分；一致规则的状态统计覆盖全部原包。两种分母分别保留。[逐项评分](paired-recall-agreement/results.json)

## 断电冷读与重放

ASB0 收入本场实际产生的 12 个一致规则原包及封存的 P8 波形。文件 SPI 模型断电 5.004680375 秒，断电期间总线拒答，新进程上电读整片，cmp 退出码为 0。packet-verify 验证冷读包和波形的 SHA-256，导出的包、波形及清单均与写入前逐字节一致。一致规则状态计数使用冷读包复算。[冷读时长与各成员摘要](paired-recall-agreement/results.json)

有本场复测构建目录时，运行 `make PYTHON=python paired-recall-agreement`。如从干净检出开始，先按[复测报告](PAIRED_RECALL_RETEST_RESULTS.md)安装研究依赖和 Chromium，运行 `make PYTHON=python simulated-paired-recall-retest` 复现对应输入。只有匹配原复测摘要的采集才能进入本轮。运行前协议、盲封存和开封评分可按提交顺序核查。[协议提交](https://github.com/yespsam/engram-exo/commit/bebbd0cbca608d1e0f7aaa93073b38a176a09839) · [盲接收与条件检查代码](https://github.com/yespsam/engram-exo/commit/ed7270d7d3a2486b5aeda412fc8fd1ac76dfebd3) · [开封前提交](https://github.com/yespsam/engram-exo/commit/3624e96a17382d1139e09f256c60c4f96c1a4d58)

参与者、回忆内容与脑电均为 synthetic。上述结果只描述已封存软件场次的读数、条件分支和冷读完整性。真人回忆与传输能力仍待实采。
