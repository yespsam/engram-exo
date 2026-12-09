# 30 天工程核验记录 · 待用户确认

30 天清单的软件基线冻结于 `80ce03a`，之后有审查补充改动。冻结提交正文列出了当时的代码、参照文件和核验记录的 SHA-256。下表的 PASS 记录当时通过的软件检查。四周交付均**待用户确认**，设备项另列。[冻结提交](https://github.com/yespsam/engram-exo/commit/80ce03a9b978b92c008b54a3c8595d69b7859910)

## 冻结版本的软件检查

| 验收项 | 结论 | 计数或证据 |
| --- | --- | --- |
| 主动发送预测成为版本化 ASEND 包 | PASS | 第一周 17 个历史场次共 2,039 题，每题主脑电、眼电和刺激前三路分别出包；第四周重新出包与已发表摘要吻合。[逐场参照](active-packet-export.json) |
| 同试次交付、重发、未知与盲评分 | PASS | 第二周合成 12 题中 10 题可完整评分，预设四格为 3、3、2、2。17 人 204 题的历史双读数回放逐题复现 113 次交付与 91 次请求重发。[合成计分](paired-packet-fixture.json) · [回放计数](paired-packet-replay.json) · [17 份包及对应清单](paired-packet-replay/) |
| EXO1 波形与包、清单共存 | PASS | 第三周两份样本各验证三种存放形式，成员哈希全部一致；16 个指定位翻转副本均拒读。[格式与第三周验收条件](EXO2_DRAFT.md) |
| 软件 NOR 冷启动与逐字段一致 | PASS | 第四周从既有盲预测重建 17 份历史存档及 1 份合成存档。写进程退出后恢复 6,117 个历史包和 12 个合成包；逐字段、逐文件字节、整片镜像均匹配。历史包中每路各 2,039 个，17 份历史存档所附波形均为合成存储对照。[逐场冻结结果](active-send-archive-acceptance.json) |
| 损坏一个字节时拒绝交付 | PASS | 第四周每份镜像翻转一个包时间字段的一位，18/18 份副本在核验和提取两条路径都返回 2，标准输出为空，未产生恢复目录。[拒读记录与复现](ACTIVE_SEND_ARCHIVE.md) |
| 一条命令、全套测试及版本冻结 | PASS | 冻结时的默认演示在干净检出中复现相同的合成报告。当前代码用 `make active-send-archive-frozen` 复现该报告。EXO1、文件 SPI、同试次、来源记忆与光敏演示及已有 RTL 仿真均通过。[归档入口](../tools/active_send_archive.py) · [Makefile](../Makefile) |
| 实体 W25Q16JV 断电后逐字节比对 | 待设备 | 实体 cmp 未做。缺已接好的专用芯片、转接板及 SPI 主机。[实物步骤](NOR_BENCH.md) |
| 同一人的隔日回忆与实时主动发送 | 待设备及实采条件 | 尚缺 EEG 采集、同一时钟双光敏设备桥及经授权的实采场次。[同试次采集协议](PAIRED_MEMORY.md) |

本轮验证的是已生成标签能否保真存储、在错误时能否阻止输出。74.55% 是旧主动发送任务中按人计算的平衡准确率。自传记忆保留、情感和第一人称体验连续性仍缺直接测量。[原主动发送计分](ACTIVE_SEND.md)

## 审查补充记录

当前版本共 **409 项测试**。主研究环境通过 407 项，另 2 项在 FlyGym 环境通过。其中 6 项覆盖下游读包。第二周公开回放包和清单仍逐场核对哈希。[回放测试](../tests/test_replay_files.py)

`make active-send-archive` 使用新增的合成场次 `…03ad`。第 10 题的两组模拟信号分别读为左和右。经文件 SPI 写入、冷读和盲评分，这题仍记录为 `retry`，方向为 `unknown`。12 题中有 10 题交付、1 题请求重发、1 题缺信号，9 题可完整评分。原场次 `…03ac` 由 `make active-send-archive-frozen` 复现，并与冻结时的报告逐字节核对。[含冲突的场次摘要](paired-packet-retry-fixture.json) · [复现命令](ACTIVE_SEND_ARCHIVE.md)

## 下游读包

**状态：待用户确认。** 在已安装研究依赖的环境中运行 `make downstream-demo`。它恢复两个场次，分别启动独立读端，再各验证一份单字节损坏副本。逐题动作、计数和拒读结果写入 `build/downstream-results.json`。GitHub Actions 同时保存名为 `downstream-results` 的结果文件。[读端](../engram/downstream.py) · [验收程序](../tools/downstream_demo.py) · [单元测试](../tests/test_downstream.py)

| 冷读场次 | 动作 | 请求重发 | 缺失 |
| --- | ---: | ---: | ---: |
| 重发样例 `…03ad` | 10 | 1 | 1 |
| 冻结原场次 `…03ac` | 11 | 0 | 1 |

单独运行 `python3 -m engram.downstream <恢复目录>` 可在标准输出查看 JSON。加 `--output <目录外的文件>` 可同时保存。读端核验 `archive.nor` 的提交页、清单、波形、包和擦除区，并将 `packets.asend.jsonl` 与 `archive.manifest.json` 逐字节比对镜像内成员。读端不读取或比对恢复目录中单独的 `waveform.exo`，波形完整性检查覆盖 `archive.nor` 内嵌的 EXO1 波形。上述检查全部通过后才输出。`…03ad` 第 10 题的状态为 `retry`，事件没有 `action` 字段。缺失题同样没有动作字段。

主结果只计 `active_send_eeg` 和 `synthetic_fixture`。独立的 `eog_control`、`prestim_control` 和 `report_button` 包各自计数。包内附带的对照读数不产生动作。读端只使用上述三份文件，输出不含评分键。

两个损坏副本均在最后一包的时间戳翻转一位。两次读端退出码均为 `2`，标准输出均为 0 字节，均未生成下游结果文件。本实验验证软件恢复的意图标签能按协议驱动下游动作。记忆转移仍未经验证。

## 模拟重发 · 待用户确认

`make retry-simulation` 从 `…03ad` 冷读归档开始。第 10 题首次读到左、右，产生重发请求。保持模拟发送者的原意图，另采样一段合成波形。三个独立分支中，清晰信号只产生一次向右动作，再次冲突和缺样均无动作。每个分支都重新打开 SQLite 动作账本，并用新进程重读同一份重发归档。三次重复投递的新增动作数均为零。[预先公布的方案](RETRY_SIMULATION.md) · [单题封存提交](https://github.com/yespsam/engram-exo/commit/2ded39380f1690d24727b7027d3d24cfbabd4201) · [单题计分](retry-simulation/pilot-score.json)

独立批次共 200 道合成题。发送端生成新信号，接收端只用原场次的 48 题校准数据和当次波形判读。两个阶段均先公布逐题决定、参照和哈希，再运行评分。[200 题封存提交](https://github.com/yespsam/engram-exo/commit/117b50d43fb08a9599783aef00f5192b3ffd4b42) · [逐题决定、意图参照及哈希](retry-simulation/batch/)

| 策略 | 传对 | 传错 | 未交付 | 发送次数 |
| --- | ---: | ---: | ---: | ---: |
| 仅首发 | 121 | 5 | 74 | 200 |
| 请求后最多重发一次 | 157 | 7 | 36 | 272 |

72 道请求重发的题中，第二次传对 36 道、传错 2 道，31 道仍冲突、3 道缺样。另有 2 道首发便缺样，按方案直接停止。每 100 道原题多发 36 次，多传对 18 道、多传错 1 道。这些数字来自固定幅度和独立噪声的模拟波形。真人重发效果仍需新采集的数据。[批次计分](retry-simulation/batch-score.json)

本地结果为 `build/retry-simulation/pilot-score.json` 和 `build/retry-simulation/batch-score.json`。只复核公开账本时可运行 `python3 -m tools.retry_score batch docs/retry-simulation/batch docs/retry-simulation/batch/receipt.json build/retry-rescore.json`。每次发送的信号摘要覆盖八路后部电极的 float32 样本和两路刺激标记。每份归档另附该批第一条发送的 P8 波形用于存储核验。[模拟与封存](../tools/retry_simulation.py) · [评分](../tools/retry_score.py)

## 等预算复测与经历交接 · 待用户确认

`make budget-handoff` 复现四种信号条件及 32 段合成经历。持续同侧偏向时，冲突优先与随机复测各发送 320 次，分别传错 96/240 和 84/240 题。基准条件下，新实例仅凭冷读归档完整复现旧回忆 13/32 段，完整符合环境事实 11/32 段。持续偏右时分别为 4/32 和 6/32。运行前方案、两次独立封存、逐题哈希及评分已公开。[结果与原始账本](BUDGET_HANDOFF_RESULTS.md)

## 反向编码复测 · 待用户确认

`make recode-simulation` 复现两批各 480 道原题的配对实验。持续偏向时，C 相对 A 分别少错交 67 / 70 题，多传对 28 / 23 题。基准条件下两批各少传对 44 题。预设条件允许进入整段经历比较。[结果、限制与复现](RECODE_RESULTS.md)

## 64 段经历的配对冷读 · 待用户确认

`make recode-episodes` 在两批全新经历中比较固定预算的 A 与 C。每批 64 段。持续偏向时，三字段完整复现旧回忆的数量分别从 8 增至 15、从 9 增至 16。基准条件分别从 21 降至 14、从 23 降至 18。两批均未达到基准完整恢复数不下降的条件。默认继续采用 A，下一轮检验同预算的偏向探针。[对照表、缺失字段与复现命令](RECODE_EPISODES_RESULTS.md)

## 同预算方向探针 · 待用户确认

`make probe-episodes` 在两批各 512 段新经历上复现同预算的三组对照。每场用八次已知方向探针决定是否切换，初测与复验分别识别对 4/8 和 5/8 个偏向场次。与原方案相比，偏向下多完整恢复 16、11 段，基准下少完整恢复 13、17 段。两批均未过预定门槛，默认保留冲突优先复测。[三组结果、失败原因与复现](PROBE_EPISODES_RESULTS.md)

## 按需探针与内容偏斜对照 · 待用户确认

`make screen-probe` 复现每批四种条件、每条件八场的盲测。均衡正常场和内容偏右的正常场均跳过探针。内容偏左时，两批各 7/8 场支付探针成本，虽均未误切换，完整恢复数仍分别少 13 和 10 段。持续物理偏向时，两批各正确识别 7/8 场，分别多完整恢复 8/512、18/512 段，低于每批多 32 段的标准，继续保留原方案。[结果、预算和复现](SCREEN_PROBE_RESULTS.md)

## 首发双编码与整段恢复 · 待用户确认

`make -j2 codebook` 复现两批各六种条件的档案交接。在三个正常条件下，双表筛查均未购买探针。通道持续偏向、内容均衡时，分别多忠实取回 35/512、15/512 段；通道正常、内容偏左时，分别少取回 48/512、29/512 段。两批都未满足整段恢复条件，继续保留冲突优先原方案。[四组对照、读数翻转与复现](CODEBOOK_RESULTS.md)

## 物理左右阈值校准 · 待用户确认

`make -j2 receiver-offset` 复现独立拟合、两批方向核验和六条件冷读。左右正确交付率差分别从 21.48、12.50 降到 4.30、5.08 个百分点。正常偏右内容在原编码表校准后分别多完整取回 64、69 段，偏左内容却分别少 46、35 段。两批均未通过主要的整段恢复门槛，继续使用原接收器。[阈值封存、分侧结果与复现](RECEIVER_OFFSET_RESULTS.md)

## 优先补齐只缺一项的经历 · 待用户确认

`make -j2 single-gap` 以每场 192 次首发、64 次复测比较两种分配方式。正常通道两批分别多恢复 35、34 段完整正确经历，同时增加 14、19 段齐全错答。持续偏向通道多恢复 30、25 段，齐全错答增加 58、51 段。两批均未通过运行前锁定的错答门槛，默认保留冲突优先。[逐条件结果、账本与复现](SINGLE_GAP_RESULTS.md)

## 已交付字段的把握度 · 待用户确认

`make -j2 delivery-confidence` 复现已知方向校准及两批盲测。正常均衡内容下，低把握与其余交付的错率差分别为 19.77、14.27 个百分点，持续偏向时为 37.34、39.25 个百分点。两批在两种通道均通过预定筛选门槛，进入固定预算复测策略的对照试验阶段。当前读端和复测分配继续使用原规则。[逐字段计数与复现](DELIVERY_CONFIDENCE_RESULTS.md)

## 预留 8 次复核低把握交付 · 待用户确认

`make -j2 low-confidence-retest` 复现两批软件通道的预编码三字段经历传输测试，研究范围不含采集或复制人的记忆。与冲突优先 A 相比，B8 在正常通道初测、复验分别净避免 25、28 段齐全错答，同时净损失 48、42 段完整正确经历。持续偏向时分别净避免 27、21 段错答，均净损失 5 段完整正确经历。四个比较均未达到预定的双重条件，保留 A。[逐段得失、两批封存与复现](LOW_CONFIDENCE_RETEST_RESULTS.md)

## 第 1 周 · 待用户确认

2026-12-09 完成软件检查，同日按用户指示启动第 2 周。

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

## 第 2 周 · 待用户确认

检验同试次盲预测能否在软件 NOR 冷启动后逐题评分，并把两次读数冲突与缺信号分开。固定验收条件后，分别运行合成场次和已开封公开脑电回放。[运行前的验收条件](https://github.com/yespsam/engram-exo/blob/36b2348c02d4266a3c5e9e2262c3ef82ef016bb3/docs/PAIRED_PACKET_CHECK.md)

| 验收项 | 结果 |
| --- | --- |
| A · 同试次预测、出包、封存、读回后评分 | 通过。合成 12 题对应 12 包，11 次交付、1 次信号缺失。另有 1 次缺本人报告。可评分的 10 题复现预设四格 3、3、2、2。只翻转某题最后一组四次响应的测试触发 retry。[合成摘要](paired-packet-fixture.json) · [信号扰动测试](../tests/test_paired_send.py) |
| A · 既有真实 EEG 回放 | 通过。17 人各 12 题，204/204 题的两组读数和交付决定逐题吻合封存账本，113 次交付、91 次请求重发。十次 EEG、眼电与刺激前三路各复现 204/204。重复运行后 17 份包与清单均逐字节一致。光敏线由历史事件重建；资料中没有实际重发或本任务的真人物品回忆。[回放摘要与逐场哈希](paired-packet-replay.json) |
| B · 场次清单和字节绑定 | 通过。清单包含匿名被试、session_id、model_version、created_at、包哈希及可选波形哈希。带波形的清单随 bank 冷读并核验，旧版镜像仍可读。[格式与命令](ACTIVE_SEND_PACKET.md) |
| C · 无设备文件 SPI | 通过。经模拟的 JEDEC、写使能、分页编程、读回比对，用独立进程打开持久文件。测试涵盖空片、相同镜像重试、占用页拒绝和文件截短。实体断电仍待硬件。[文件台架](NOR_BENCH.md) · [测试](../tests/test_file_spi.py) |

冻结版本运行 `make paired-packet-demo` 的摘要保存在[第二周合成记录](paired-packet-fixture.json)。原 `make demo`、`make active-packet-demo` 也已复验。全套 325 项中 323 项在主研究环境通过，另 2 项在 FlyGym 环境通过。评分方在打开键前核对预测摘要、包摘要和逐题决定。此次测量软件归档和既有判断的复现性。真人隔日记忆发送、实体断电及实际重发效果仍待验证。

## 第 3 周 · 待用户确认

独立核验器已覆盖 ASB0 共存镜像、紧凑 EXO1 加旁路、EXO1 专用 NOR 加旁路。合成样本来自前两周。包数包括交付、需重发和未知。本周的工程判断是存下的主动意图标签能否被完整取回，以及损坏时读端是否会把错误标签交给下游。[运行前的验收条件与 EXO2 草案](https://github.com/yespsam/engram-exo/blob/adad2a816c49457db62ff3e499eb9400ba8c8e99/docs/EXO2_DRAFT.md)

| 线 | 状态 | 已核验的结果及阻塞项 |
| --- | --- | --- |
| A 主动发送 | 软件绿，实采待设备 | 第二周的 12 个同试次包读回后与已封存摘要相符。实采仍缺 EEG 设备和同一采样时钟的双光敏设备桥；参与者授权和适用的伦理审查须在实采前落实。冻结窗与导联沿用既有方案。[采集字段](PAIRED_MEMORY.md) |
| B 存档与核验 | 绿 | 4 包和 12 包样本分别用三种文件形式核验，6/6 次包数与两个成员的 SHA-256 一致。每份 ASB0 单独翻转 8 个位置的一位，16/16 个损坏副本均返回 2，标准输出为空。另测合法试次号被替换、清单错配与截短镜像，均拒读。[读端测试](../tests/test_packet_verify.py) |
| C NOR 与 SPI | 软件绿，实体待设备 | 模拟传输已覆盖错误芯片、持续忙、占用页、写使能失效、短读、页校验和最终整片比对故障。末页已占用时，驱动在首条写使能命令前停止；正文页校验失败时，提交页仍为擦除态。实体 W25Q16JV、转接板及可用的 SPI 主机尚未就绪，实物断电 cmp 待测。[故障测试](../tests/test_spi_bank.py) · [专用台架步骤](NOR_BENCH.md) |

独立进程从文件 SPI 读回并逐字节核对两份 2 MiB 镜像。第一周样本的 SHA-256 为 `ddca2408984ed4412473d6038f31c3864a8e0486a7f5067dcf680267ef1ac046`，第二周样本为 `f7c7694d157769ea34286d9645f3524a5ee87b94bccb63a489d99bc97d9a409f`。翻转位置依次为 magic、清单长度、清单摘要、提交页保留区、清单、波形、包和擦除尾部。这些是指定位置的故障用例。物品回忆准确率、情感与第一人称体验均未在本周测量。

三项演示在干净的发布源码上通过。全套 341 项测试中 339 项在主研究环境通过，另 2 项在 FlyGym 环境通过。独立核验的复现命令见[主动发送包协议](ACTIVE_SEND_PACKET.md#独立核验命令)。

## 第 4 周 · 软件版本冻结，待用户确认

通用入口接受原 active-send 三路预测或 paired 盲预测，不读取评分键。包生成后先比对既有预测和包摘要，经文件 SPI 写入、进程退出、新进程读全片，再交给独立读端核验和提取。完整性检查全部通过后才发布报告，报告指向含波形、旁路、清单和镜像的归档目录。

```sh
make PYTHON=.venv/bin/python active-send-archive
```

冻结版本的合成报告写入 `build/active-send-archive.json`。当前代码复现同一报告时写入 `build/frozen-03ac/active-send-archive.json`。该版本的报告 SHA-256 为 `bd75dccf8f6be062f922346d50e7c1889ae89d9054733a8d6fe1a169a56f90b8`。单独的原始预测核对还验证了全部 2,039 题的试次号、三路来源与二元标签。四周工程清单在本次软件冻结处结束。[复现历史场次和核对报告](ACTIVE_SEND_ARCHIVE.md)

## 里程碑归档

| 周 | 验收对象 | 状态 |
| --- | --- | --- |
| 2 | 同试次 paired-send 盲预测出包、双读数不一致请求重发、四种预设误差由评分方分别核对 | 软件检查通过，待用户确认 |
| 3 | EXO 共存草案、独立 packet-verify 与伪造 SPI 故障测试 | 软件检查通过，待用户确认 |
| 4 | 冷启动全链路交付、损坏拒读、版本冻结；实物到位后做实体 cmp | 待用户确认，实体 cmp 待设备 |

本月范围限于主动发送、旁路存档和体外存储。暂停被动情景记忆解码与已开封 PEERS 46 题的调参；该题集的任何后续调整均属探索。EXO1 格式冻结。FPGA 板级、机器人机电、植入和主体连续性实验在本轮范围以外。
