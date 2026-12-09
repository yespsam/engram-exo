# 30 天工程验收

本轮检验一个人主动选择的标签经过接收端、存档和冷启动后，能否按原字段恢复，以及读端能否拒绝损坏。研究侧优先主动发送。历史留出 EEG 的按人平衡准确率为 74.55%；本周新增指标是归档一致性。[原任务计分](ACTIVE_SEND.md)

## 第 1 周 · 已完成

2026-12-09 完成软件验收，同日按用户指示启动第 2 周。

| 线 | 本周验收项 | 结果与证据 |
| --- | --- | --- |
| A 主动发送 | 冻结 ASEND v0 编解码、来源与未知值语义 | 通过。缺字段、额外字段、重复键、三种状态、对照中混入答案键均有测试。[协议](ACTIVE_SEND_PACKET.md) · [测试](../tests/test_active_packet.py) |
| A 预测导出 | 仅从历史盲预测生成旁路，与原标签逐题逐来源核对 | 通过。17 个场次、2,039 次尝试，EEG、眼电、刺激前各 2,039 个包。6,117 个标签一致。逐题置信度保留 null。[输入和输出 SHA-256](active-packet-export.json) |
| B 存档 | 保留 EXO1 原字段，和包一起写入同一个软件 NOR | 通过。先写数据页，最后提交头页，校验后原子发布镜像。原 EXO1 与 C 回放演示通过。[实现](../engram/packet_bank.py) · [复现命令](../Makefile) |
| B 冷读 | 退出写入进程，仅从镜像恢复 | 通过。17 份导出各自搭配同一份合成 EXO1 测试波形，在新进程内恢复，17 份账本与输入逐字节相同。合成波形只用于核验存储；历史 EEG 预测仍来自原接收端 |
| B 损坏拒读 | 翻转一位，读取失败且无有效输出 | 通过。8 个位置覆盖头、清单、两项负载和尾部；在命令行损坏包的用例中，标准输出为空、未创建输出目录。[损坏与中断写入测试](../tests/test_packet_bank.py) |
| C 台架 | BOM、接线、空片预检、物理断电和 cmp 步骤 | 操作说明就绪。缺专用 W25Q16JV 与 SPI 主机，实体断电 cmp 未做。EEG 实采也缺设备。[台架说明](NOR_BENCH.md) |

### 复现

```sh
make demo
make active-packet-demo
python -m unittest discover -s tests -v
```

在项目研究环境中，318 项中 316 项直接通过；两项 FlyGym 测试在独立仿真环境补跑并通过，合计 318 项均已实际执行。新包协议与软件 NOR 演示可用 Python 标准库运行。合成演示镜像 SHA-256 为 `ddca2408984ed4412473d6038f31c3864a8e0486a7f5067dcf680267ef1ac046`。

复核历史预测时，先按[导出命令](ACTIVE_SEND_PACKET.md#从历史盲预测导出)生成各场次的旁路，再在仓库根目录运行：

```sh
set -e
for packets in build/active-packet-export/P*.asend.jsonl; do
    session_dir="${packets%.asend.jsonl}"
    mkdir -p "$session_dir"
    python3 -m engram.packet_bank write build/active-packet-demo/input/waveform.exo "$packets" "$session_dir/bank.nor"
    python3 -m engram.packet_bank read "$session_dir/bank.nor" "$session_dir/cold"
    cmp "$packets" "$session_dir/cold/packets.asend.jsonl"
    cmp build/active-packet-demo/input/waveform.exo "$session_dir/cold/waveform.exo"
done
```

## 第 2 周 · 已完成

检验同试次盲预测能否在软件 NOR 冷启动后逐题评分，并把两次读数冲突与缺信号分开。固定验收条件后，分别运行合成场次和已开封公开脑电回放。[运行前的验收条件](https://github.com/yespsam/engram-exo/blob/36b2348c02d4266a3c5e9e2262c3ef82ef016bb3/docs/PAIRED_PACKET_CHECK.md)

| 验收项 | 结果 |
| --- | --- |
| A · 同试次预测、出包、封存、读回后评分 | 通过。合成 12 题对应 12 包，11 次交付、1 次信号缺失。另有 1 次缺本人报告。可评分的 10 题复现预设四格 3、3、2、2。只翻转某题最后一组四次响应的测试触发 retry。[合成摘要](paired-packet-fixture.json) · [信号扰动测试](../tests/test_paired_send.py) |
| A · 既有真实 EEG 回放 | 通过。17 人各 12 题，204/204 题的两组读数和交付决定逐题吻合封存账本，113 次交付、91 次请求重发。十次 EEG、眼电与刺激前三路各复现 204/204。重复运行后 17 份包与清单均逐字节一致。光敏线由历史事件重建；资料中没有实际重发或本任务的真人物品回忆。[回放摘要与逐场哈希](paired-packet-replay.json) |
| B · 场次清单和字节绑定 | 通过。清单包含匿名被试、session_id、model_version、created_at、包哈希及可选波形哈希。带波形的清单随 bank 冷读并核验，旧版镜像仍可读。[格式与命令](ACTIVE_SEND_PACKET.md) |
| C · 无设备文件 SPI | 通过。经模拟的 JEDEC、写使能、分页编程、读回比对，用独立进程打开持久文件。测试涵盖空片、相同镜像重试、占用页拒绝和文件截短。实体断电仍待硬件。[文件台架](NOR_BENCH.md) · [测试](../tests/test_file_spi.py) |

在有 NumPy、SciPy 的项目研究环境中运行 `make paired-packet-demo`；摘要写到 `build/paired-packet-demo/summary.json`。原 `make demo`、`make active-packet-demo` 也已复验。全套 325 项中 323 项在主研究环境通过，另 2 项在 FlyGym 环境通过。评分方在打开键前核对预测摘要、包摘要和逐题决定。此次测量软件归档和既有判断的复现性。真人隔日记忆发送、实体断电及实际重发效果仍待验证。

## 第 3 周 · 软件验收完成，待审查

独立核验器已覆盖 ASB0 共存镜像、紧凑 EXO1 加旁路、EXO1 专用 NOR 加旁路。合成样本来自前两周。包数包括交付、需重发和未知。本周的工程判断是存下的主动意图标签能否被完整取回，以及损坏时读端是否会把错误标签交给下游。[运行前的验收条件与 EXO2 草案](https://github.com/yespsam/engram-exo/blob/adad2a816c49457db62ff3e499eb9400ba8c8e99/docs/EXO2_DRAFT.md)

| 线 | 状态 | 已核验的结果及阻塞项 |
| --- | --- | --- |
| A 主动发送 | 软件绿，实采待设备 | 第二周的 12 个同试次包读回后与已封存摘要相符。实采仍缺 EEG 设备和同一采样时钟的双光敏设备桥；参与者授权和适用的伦理审查须在实采前落实。冻结窗与导联沿用既有方案。[采集字段](PAIRED_MEMORY.md) |
| B 存档与核验 | 绿 | 4 包和 12 包样本分别用三种文件形式核验，6/6 次包数与两个成员的 SHA-256 一致。每份 ASB0 单独翻转 8 个位置的一位，16/16 个损坏副本均返回 2，标准输出为空。另测合法试次号被替换、清单错配与截短镜像，均拒读。[读端测试](../tests/test_packet_verify.py) |
| C NOR 与 SPI | 软件绿，实体待设备 | 模拟传输已覆盖错误芯片、持续忙、占用页、写使能失效、短读、页校验和最终整片比对故障。末页已占用时，驱动在首条写使能命令前停止；正文页校验失败时，提交页仍为擦除态。实体 W25Q16JV、转接板及可用的 SPI 主机尚未就绪，实物断电 cmp 待测。[故障测试](../tests/test_spi_bank.py) · [专用台架步骤](NOR_BENCH.md) |

独立进程从文件 SPI 读回并逐字节核对两份 2 MiB 镜像。第一周样本的 SHA-256 为 `ddca2408984ed4412473d6038f31c3864a8e0486a7f5067dcf680267ef1ac046`，第二周样本为 `f7c7694d157769ea34286d9645f3524a5ee87b94bccb63a489d99bc97d9a409f`。翻转位置依次为 magic、清单长度、清单摘要、提交页保留区、清单、波形、包和擦除尾部。这些是指定位置的故障用例。物品回忆准确率、情感与第一人称体验均未在本周测量。

三项演示在干净的发布源码上通过。全套 341 项测试中 339 项在主研究环境通过，另 2 项在 FlyGym 环境通过。独立核验的复现命令见[主动发送包协议](ACTIVE_SEND_PACKET.md#独立核验命令)。

## 后续里程碑

| 周 | 验收对象 | 状态 |
| --- | --- | --- |
| 2 | 同试次 paired-send 盲预测出包、双读数不一致请求重发、四种预设误差由评分方分别核对 | 软件验收通过 |
| 3 | EXO 共存草案、独立 packet-verify 与伪造 SPI 故障测试 | 软件验收通过 |
| 4 | 冷启动全链路交付、损坏拒读、版本冻结；实物到位后做实体 cmp | 待第 3 周审查 |

本月范围限于主动发送、旁路存档和体外存储。暂停被动情景记忆解码与已开封 PEERS 46 题的调参；该题集的任何后续调整均属探索。EXO1 格式冻结。FPGA 板级、机器人机电、植入和主体连续性实验在本轮范围以外。
