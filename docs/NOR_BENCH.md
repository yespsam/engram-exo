# W25Q16JV 体外断电台架

第 1 周已完成软件 NOR 冷读和损坏拒读。实体台架尚缺硬件。下列实物步骤供设备到位后执行。

## 软件预飞

```sh
make demo
make active-packet-demo
python3 -m unittest discover -s tests -p test_packet_bank.py -v
```

前两条分别产生 EXO1 专用 `build/demo.nor` 和包含波形、包及清单的 `build/active-packet-demo/archive.nor`。归档演示的写、读是两个独立进程。读端唯一输入是 2 MiB 镜像，退出成功后对三个恢复文件逐一执行 cmp。损坏测试覆盖提交页、清单、波形、包和擦除尾部。另在包内翻转一位，通过命令行核对非零退出、标准输出为空且未创建恢复目录。[归档测试](../tests/test_packet_bank.py)

## 文件 SPI（第 2 周）

在 POSIX 主机上，可用专用文件模拟一个 2 MiB 芯片。首次写入创建擦除态，已有文件保留其内容。驱动检查 JEDEC、写使能锁存、占用页、逐页读回和整片比对。文件锁串行化写操作，模拟器在进程退出前同步文件。一次正常退出后的冷读只验证软件持久化。

```sh
make active-packet-demo
python3 -m chip.spi write build/active-packet-demo/archive.nor --file-bank build/active-demo.spi
python3 -m chip.spi read build/active-demo-read.nor --file-bank build/active-demo.spi
cmp build/active-packet-demo/archive.nor build/active-demo-read.nor
```

## 物料和接线

| 物料 | 最低要求 |
| --- | --- |
| 主机 | 支持 Linux spidev 的树莓派或其他 3.3 V SPI 主机 |
| 存储 | 专用已擦除的 W25Q16JV-IQ/JQ，2 MiB，JEDEC EF 40 15 |
| 模块与线材 | 适合所选封装的 3.3 V 模块或转接板，短线、共地，按该板原理图处理辅助引脚和去耦 |

断电接线。主机 CS、SCLK、MOSI、MISO 分别接模块 /CS、CLK、DI（IO0）、DO（IO1），3V3 接 VCC，GND 接 GND。核对模块标识、引脚方向、电源与逻辑电平。驱动使用标准 SPI mode 0，1 MHz。[Winbond W25Q16JV 数据手册，第 3–4 节](https://cdn-learn.adafruit.com/assets/assets/000/116/709/original/datasheetQspi.pdf) · [JEDEC 型号表](https://www.winbond-electronics.com/pdf-c9/w25q16jvssiq.pdf#page=20)

## 实体基线与断电比对

当前 `chip.spi write` 接收紧凑的 EXO1 或已通过解析与校验的 ASB0 镜像。以下步骤验证整片的 EXO1 基线，两个格式的实体写入和断电读回均待实测。

1. 在台架 Python 环境安装 `spidev`。确认所接设备的 `/dev/spidevBUS.CS`，把实际数字赋给环境变量 `BUS`、`CS`。先读取整片做空白预检，再运行写入。

   ```sh
   set -e
   python3 -m pip install spidev
   python3 -m chip.spi read build/preflight.nor --bus "$BUS" --cs "$CS"
   python3 -c 'from pathlib import Path; from engram.cartridge import CAPACITY; import sys; sys.exit(0 if Path("build/preflight.nor").read_bytes() == bytes([255])*CAPACITY else "use an erased dedicated chip")'
   python3 -m chip.spi write build/demo.exo --bus "$BUS" --cs "$CS"
   ```

   驱动先核对 JEDEC；若待改写的页已有数据则拒绝。重复提交完全相同的镜像是幂等操作。驱动逐页读回，最后提交第 0 页并比对整片。[驱动](../chip/spi.py)

2. 正常关闭台架主机，再断开模块所有供电（含可能经信号线供电的主机连接）至少 5 秒。恢复接线和供电，启动主机，核对 BUS 和 CS，运行：

   ```sh
   python3 -m chip.spi read build/readback.nor --bus "$BUS" --cs "$CS"
   cmp build/demo.nor build/readback.nor
   build/exo-robot build/readback.nor
   ```

3. 对读回文件的独立副本做损坏试验。以下命令将 EXO1 负载第一个字节翻转一位，读取器应非零退出，追踪输出应为空。实体台架的验收记录需分别保存型号、JEDEC、断电时长、cmp 退出码和拒读结果。

   ```sh
   python3 -c 'from pathlib import Path; b=bytearray(Path("build/readback.nor").read_bytes()); b[64]^=1; Path("build/readback-damaged.nor").write_bytes(b)'
   if build/exo-robot build/readback-damaged.nor --trace > build/damaged-trace.txt; then exit 1; fi
   test ! -s build/damaged-trace.txt
   ```
