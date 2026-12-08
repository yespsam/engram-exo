# 30 天工程验收

本轮检验一个人主动选择的标签经过接收端、存档和冷启动后，能否按原字段恢复，以及读端能否拒绝损坏。研究侧优先主动发送。历史留出 EEG 的按人平衡准确率为 74.55%；本周新增指标是归档一致性。[原任务计分](ACTIVE_SEND.md)

## 第 1 周 · 已完成，待审查

2026-12-09 完成软件验收。第 2 周在本周审查后启动。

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

## 后续里程碑

| 周 | 验收对象 | 状态 |
| --- | --- | --- |
| 2 | 同试次 paired-send 盲预测出包、双读数不一致请求重发、四种预设误差由评分方分别核对 | 待第 1 周审查 |
| 3 | EXO 共存草案、独立 packet-verify 与伪造 SPI 故障测试 | 待前序验收 |
| 4 | 冷启动全链路交付、损坏拒读、版本冻结；实物到位后做实体 cmp | 待前序验收 |

本月范围限于主动发送、旁路存档和体外存储。暂停被动情景记忆解码与已开封 PEERS 46 题的调参；该题集的任何后续调整均属探索。EXO1 格式冻结。FPGA 板级、机器人机电、植入和主体连续性实验在本轮范围以外。
