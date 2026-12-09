# EXO1 工程协议

## 输入流

UTF-8 CSV 表头严格为 `sample,uv,cue`。采样编号从 0 开始逐行递增，每行一个 float32 可表示的有限微伏值。当前可记录一个已标定的 EEG 导联或通道差分。事件栏留空或填 `target`、`standard`，两者指实验给出的刺激类别。输入桥在同一采样时钟上标记事件。丢失或重复的编号会中止此次写入。文件名传 `-` 可以从标准输入接收一段有限流。

```csv
sample,uv,cue
0,1.25,
1,-0.50,target
2,0.75,
```

采样率支持 16–4096 Hz。`--source recorded` 是调用者声明的数据来源，无法单靠波形核实。公开基准另外以文件摘要固定出处。`--label` 是 1–32 字节可打印、无空格的 ASCII 来源和通道标识。

## 二进制布局

所有多字节字段采用小端。64 字节头部之后是连续的 float32 µV 样本，每个事件占 8 字节。容量为 2 MiB 的参考 NOR bank 使用 256 字节页。紧凑的 `.exo` 文件正好在负载末尾结束。完整 `.nor` 文件将空余空间填充为 0xFF。

| 偏移 | 类型 | 含义 |
| ---: | --- | --- |
| 0 | char[4] | EXO1 |
| 4 | uint8 | 版本 1 |
| 5 | uint8 | 0 合成，1 实测记录 |
| 6 | uint16 | 头部长度 64 |
| 8、12、16 | uint32 × 3 | 采样率、样本数、事件数 |
| 20 | uint32 | 负载字节数，等于 4 × 样本数 + 8 × 事件数 |
| 24 | uint32 | 负载的标准 CRC-32，与 Python zlib.crc32 一致 |
| 28 | uint32 | 头部 CRC-32，计算时将本字段置零 |
| 32 | char[32] | 来源和通道标识，尾部以零补齐 |
| 64 | float32[] | 有限 EEG 电位，按采样号排序 |
| 64 + 4 × 样本数 | 事件数组 | uint32 样本编号，uint8 类型，3 字节保留零。类型 1 为目标，2 为普通。编号严格递增 |

CRC 用于发现意外损坏。它不提供加密、身份认证或来源证明。实际神经数据的存储介质需要按参与者授权管理。

单通道波形可与独立 ASEND 包旁路一起归档。ASB0 外层包裹完整 EXO1。若直接提供 EXO1 专用 NOR，应另给旁路和清单，核验器会检查擦除尾部并重算紧凑波形的哈希。[共存格式](EXO2_DRAFT.md) · [核验命令](ACTIVE_SEND_PACKET.md#独立核验命令)

## 体外 SPI 台架

`chip/spi.py` 使用 Linux spidev 发起普通 SPI 事务。驱动针对 JEDEC ID `EF 40 15` 的 W25Q16JV-IQ/JQ，模式 0，1 MHz。它在写前读取全片，遇到不相容的已占用页就退出。依次写入数据页、逐页校验，最后提交头部页并全片比对。相同镜像可以重复提交。若断电造成某页仅部分写入，读取器会拒绝不完整镜像，须在专用台架恢复空片后重试。命令级设备模型已经验证，实体 SPI 台架尚待接入。[厂商数据手册](https://cdn-learn.adafruit.com/assets/assets/000/116/709/original/datasheetQspi.pdf)

`check-blank` 只在全片均为 `0xFF` 时成功。已写入同一镜像的芯片也会报告占用，可用 `read` 和 `cmp` 核对内容。

下面的命令面向已接好且已确认总线号和片选的独立存储模块。写入命令会实际编程所选芯片，参数中的 BUS 和 CS 必须替换为实验台对应编号。

```sh
python3 -m pip install spidev
python3 -m chip.spi check-blank --bus BUS --cs CS
python3 -m chip.spi write build/demo.exo --bus BUS --cs CS
python3 -m chip.spi read build/readback.nor --bus BUS --cs CS
cmp build/demo.nor build/readback.nor
build/exo-robot build/readback.nor
```

## 芯片逻辑和机器人读取端

RTL 模块接收已验证头部中的样本数，在字节地址 64 发起第一笔 32 位读请求。`read_valid && read_ready` 时接收该地址的数据，`sample_valid && sample_ready` 时下游接收一个样本。读端和输出端都可施加背压。`start` 在空闲时脉冲一个周期；`done` 与 `error` 都是单周期输出。该模块定义回放数据通路，SPI 物理层、时钟域和板级约束要在选定 FPGA 后实现。

C 参考载体先校验整片长度、头部、负载、事件、有限电位与擦除尾部，再计算胸灯亮度。每组 floor(采样率 / 4) 个样本的峰峰值线性映射到 0–255，达到 50 µV 饱和。最后一组允许不足一个窗。`--trace` 输出每帧的起始样本序号和亮度，随后输出摘要。输出包含采样时间轴，当前主机程序以离线速度运行。
