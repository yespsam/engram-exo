# W25Q16JV 体外断电台架

第三周已完成软件 NOR 冷读、独立包核验及模拟 SPI 故障检查，结果待用户确认。下列实物步骤供专用台架到位后执行。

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

1. 在台架 Python 环境安装 `spidev`。确认所接设备的 `/dev/spidevBUS.CS`，把实际数字赋给环境变量 `BUS`、`CS`。先用只读命令检查全部 2,097,152 字节。首次写入应选专用已擦除片；出现占用页时保留片内数据，换用已确认的空片。

   ```sh
   set -e
   python3 -m pip install spidev
   python3 -m chip.spi check-blank --bus "$BUS" --cs "$CS"
   python3 -m chip.spi write build/demo.exo --bus "$BUS" --cs "$CS"
   ```

   `check-blank` 只检查整片是否全为 `0xFF`。**已经写入完全相同镜像的芯片也会被判为占用**，命令以非零状态退出。要复核已经写过的片，使用下一步的 `read` 和 `cmp`。直接执行 `write` 时，驱动核对 JEDEC，跳过与目标相同的页；待改写的已占用页会导致写入失败。驱动逐页读回，最后提交第 0 页并比对整片。[驱动](../chip/spi.py)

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

## 带包镜像的实体步骤（待执行）

此流程使用另一片专用已擦除的 W25Q16JV。分别记录镜像哈希、JEDEC 型号、总线号和片选号。以下 `BUS`、`CS` 取自实际接线对应的 `/dev/spidev<BUS>.<CS>`。保留写前输入和清单，作为读回后的独立参照。

1. 生成软件样本，用独立命令检查样本及其外部清单，通过后预检实物并写入。

   ```sh
   set -e
   : "${BUS:?set BUS for the dedicated chip}" "${CS:?set CS for the dedicated chip}"
   make active-packet-demo
   d=build/active-packet-demo
   python3 -m engram packet-verify "$d/archive.nor" --sidecar "$d/input/packets.asend.jsonl" --manifest "$d/input/archive.manifest.json"
   python3 -m chip.spi check-blank --bus "$BUS" --cs "$CS"
   python3 -m chip.spi write "$d/archive.nor" --bus "$BUS" --cs "$CS"
   ```

2. 按前节步骤断开全部供电至少 5 秒，记录实测时长，重新上电。核对 BUS、CS，读取整片。保存 cmp 的退出码和核验器的 JSON。预期包数为 4，波形和包的哈希分别与外部清单一致。

   ```sh
   set -e
   d=build/active-packet-demo
   python3 -m chip.spi read build/packet-bench-cold.nor --bus "$BUS" --cs "$CS"
   cmp "$d/archive.nor" build/packet-bench-cold.nor
   python3 -m engram packet-verify build/packet-bench-cold.nor --sidecar "$d/input/packets.asend.jsonl" --manifest "$d/input/archive.manifest.json"
   ```

3. 在读回文件的副本翻转包内一位。此样本中试次号从 1 变为 0 后 JSON 仍可解析。核验器应返回 2，诊断进入标准错误，标准输出为零字节。

   ```sh
   set -e
   python3 - <<'PY'
   from pathlib import Path
   image = bytearray(Path("build/packet-bench-cold.nor").read_bytes())
   offset = image.index(b'"trial_id":"1"') + len(b'"trial_id":"')
   image[offset] ^= 1
   Path("build/packet-bench-flip.nor").write_bytes(image)
   PY
   rc=0
   python3 -m engram packet-verify build/packet-bench-flip.nor >build/packet-bench-flip.out || rc=$?
   test "$rc" -eq 2
   test ! -s build/packet-bench-flip.out
   ```

在无设备机器上运行 `python3 -m unittest discover -s tests -p test_spi_bank.py -v`。命令级测试注入错误 JEDEC、一直忙、写使能失效、占用页、短读、页校验错误及最终整片比对错误。第 0 页是提交页，正文未写完且未核验时应保持擦除态。最终整片比对发生在提交页写入后，失败时驱动仍须报错。[SPI 故障测试](../tests/test_spi_bank.py)
