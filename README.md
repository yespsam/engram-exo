# ENGRAM//EXO

一个探索「脑电 → 记忆表征 → 非易失存储 → 机器人载体」的长期研究项目。

如果一个人回想昨天的一件事，头皮脑电里有多少信息能让另一台机器区分他正在回想什么？如果能区分，什么表示值得写进芯片，换一个载体后又能恢复什么？这些问题决定了项目的实验顺序。个人意识能否在机器人中延续，仍是开放问题。

## 公开人体记忆盲测

用 20 人的公开脑电训练，在另外 10 人的 843 次作答上区分“记得细节”和“只是眼熟”。按人平均的平衡准确率为 **56.18%**，95% 区间为 49.50%–63.09%。同批数据的 3,000 段原始波形经无损压缩节省 17.79% 空间，解压后逐字节校验通过。[实验、眼动对照与复现步骤](docs/RECOGNITION.md)

进一步同时留出 10 名参与者和 50 件物品，头皮脑电在 426 次作答上的平衡准确率为 **57.98%**。同时重采样人和物品的 95% 区间为 45.94%–68.95%，单路眼电对照为 57.62%。[换人、换物品后的复验](docs/UNSEEN_OBJECTS.md)

在同样的 426 次作答上，眼电加头皮脑电比只用眼电的平衡准确率低 1.06 个百分点，配对差值的 95% 区间为 −15.12 至 +12.70 个百分点。本轮尚未观察到稳定增益。[眼电与头皮脑电的配对比较](docs/OCULAR_INCREMENT.md)

## 来源记忆实验

运行 `make source-task`，打开 [本机实验页](http://127.0.0.1:8742/)，可以体验「物品最初出现在哪个房间」的两场任务。无设备可选择行为演练。有同步采集设备时可导入 EEG 与屏幕光敏信号，将作答前的 EEG 窗送入独立的盲测程序。运行 `make source-demo` 可用合成波形验证从存储到评分的链路。该任务尚未取得真实人体 EEG 判别结果。[实验和复现步骤](docs/SOURCE_MEMORY.md)

在同一服务中打开[光敏同步校准台](http://127.0.0.1:8742/?bench=optical)，可以分别检查回想词、作答选项与角落标记之间的时差。`make optical-demo` 可用已知偏差验证分析程序。实体显示时序待双探头测量。[校准方法与公开脑电时间偏移实验](docs/OPTICAL.md)

## 第一台实验台

目前可以把一段带时间标记的 EEG 取样写成芯片镜像，由独立的 C 程序逐点读回。实验台已使用公开人体 EEG 验证。机器人端目前在软件中运行，胸灯的亮度跟随脑电波形的峰峰值。脑电采集前端、实体存储器和机器人实机联调仍待进行。

| 层次 | 当前实现 | 已验证到哪里 |
| --- | --- | --- |
| 信号输入 | 文件或标准输入接收连续采样序号、微伏值和刺激标记。另有公开 EEGLAB/BIDS 数据适配器 | 导入了同一名参与者的两次人体 EEG 记录 |
| 信号分析 | 提取事件相关电位，第一轮标定，第二轮独立评估 | 区分两类听觉刺激的反应，平衡准确率 **66.38%** |
| 芯片存储 | 自定义 EXO1 格式、2 MiB NOR 模型、独立 SPI 驱动、SystemVerilog 样本回放模块 | 页写入和读回经软件模型验证，RTL 经时序仿真验证 |
| 机器人载体 | C99 读取器校验整片镜像，再将波形映射成虚拟胸灯帧 | 两次真实记录均完成全量回放 |

**关于记忆。** 这次实验预先知道每个声音出现的时间与类型，测试数据来自同一个人。目标音还伴随按键，响应中可能同时含有注意、听觉和动作成分。66.38% 只描述这个听觉任务。它不能估算从脑电读取自传记忆的成功率。下一项记忆实验要问「在提示相同、动作尚未开始时，能否区分一个人记得的两种已知情境？」。[数据及实验说明](https://openneuro.org/datasets/ds003061/versions/1.1.2) · [记忆实验设计](docs/RESEARCH.md)

## 五分钟跑通

需要 Python 3.9+、Make 和支持 C99 的编译器。核心演示不联网，无需模型或专用硬件。在仓库根目录执行：

```sh
make demo
make test
```

`make demo` 生成一段明确标记为合成的 EEG，生成 EXO1 文件、模拟逐页写入、编译机器人读取器并完成回放。典型输出为 6,400 个采样点、48 个事件、200 帧虚拟胸灯输出。加上 `--trace` 可以读取每一帧的起始采样序号和亮度：

```sh
build/exo-robot build/demo.nor --trace
```

若已安装 Icarus Verilog，可运行 `make rtl`，验证地址递增、暂停时的数据稳定性、长度边界和完成信号。

## 重现公开人体脑电实验

公开基准采用 Arnaud Delorme 的听觉 oddball 数据集，固定为受试者 sub-001 的 run-1、run-2。此适配器使用 NumPy 和 SciPy。下列命令会下载约 126 MB 的公开文件并校验其 SHA-256：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r tools/research-requirements.txt
.venv/bin/python -m tools.oddball --fetch
build/exo-robot build/oddball/run-2.nor
```

请先通过 `make demo` 编译读取器。生成的原始数据缓存在 `data/`，镜像和报告在 `build/oddball/`。仓库提供本次实测的汇总结果与输入校验值。[结果 JSON](docs/oddball-result.json) · [复现实验说明](docs/RESEARCH.md)

## 接入采集设备和存储芯片

`capture` 接收有序的单通道数据流。设备桥负责把硬件采样时钟、微伏标定和刺激事件对齐，进程结束输入后提交镜像。完整格式、SPI 台架和机器人端接口见[工程协议](docs/PROTOCOL.md)。

```sh
python3 -m engram capture samples.csv build/session.exo --rate 256 --label bench:Pz --source recorded
python3 -m engram inspect build/session.exo
python3 -m engram program build/session.exo build/session.nor
build/exo-robot build/session.nor
```

存储格式、信号处理、芯片读写逻辑、RTL 和机器人读取器均在本仓库实现。公开验证数据来自独立研究团队，基础编译器、科学计算库和参考 NOR 芯片沿用现有工具与器件。长期里程碑见[研究路线](docs/RESEARCH.md)。项目代码以 [MIT 协议](LICENSE) 开源。
