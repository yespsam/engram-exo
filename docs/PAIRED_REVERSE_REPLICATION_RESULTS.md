# 反向编码抽查的独立复验 · 待用户确认

复验抽查了 4 个原交付，保留 2 个，撤回 2 个。第 2 题的原交付与合成参与者的确认相反，第 4 题的原交付与确认一致。初测、复验均检出至少一条与确认相反的交付。初测的「误撤 0 条」没有重现。[初测逐题结果](paired-reverse-audit/results.json) · [复验逐题结果](paired-reverse-replication/results.json)

## 同一流程，两份独立学习记录

原 paired-send 页于模拟时间 2000-01-10 08:00 UTC 重新呈现 12 个物品词，左右各 6 个。新学习文件保存后 24 小时 15 分，页面重新载入它，完成前 24 次「是」、后 24 次「否」的校准，以及每题呈现十次的 12 个测试。每次发送结束后才记录本人确认，页面不显示解码结果。250 Hz 的 EEG 和两路光敏均为合成。两场的学习文件摘要、study_id 与回忆场次号分别不同。复验使用运行前登记的新种子，原接收器和抽查预算沿用初测设定。[协议与种子](PAIRED_REVERSE_REPLICATION_PROTOCOL.md) · [初测学习与采集摘要](paired-reverse-audit/original/receipt.json) · [复验学习与采集摘要](paired-reverse-replication/original/receipt.json)

原包和盲预测封存后，只将本场盲清单与包账本提供给选题程序。按原题号升序取前 4 个已交付题。名单封存后，同一学习文件在原页面生成 4 个新试次号，交换物理左右映射，保留同题的背景噪声、刺激顺序与物理干扰方向。抽查包和逐题决定封存后才打开本人确认。原包按原字节保留。[协议提交](https://github.com/yespsam/engram-exo/commit/9f96081f43d3cd39397e8b75c3355cb782ecb709) · [实现锁定](https://github.com/yespsam/engram-exo/commit/c677605f9e5ad5ab58ebf69fc1992730bb1ef928) · [原包封存](https://github.com/yespsam/engram-exo/commit/93edb2c763eb2d404b26c237f1ba910f23e9bf6f) · [名单锁定](https://github.com/yespsam/engram-exo/commit/4cbd63a3435fd6f6179a370659d3ebe7d1aa7853) · [抽查与决定封存](https://github.com/yespsam/engram-exo/commit/35c96c18a82adc699d6aa232969302312c848e18)

## 两场分账

「记对」按学习位置与本人确认比较，「传对」按十次整体读数与本人确认比较。默认一致规则另按两组读数决定是否交付。[初测评分](paired-reverse-audit/results.json) · [复验评分](paired-reverse-replication/results.json)

| 指标 | 初测 | 独立复验 |
| --- | ---: | ---: |
| 十次整体读数，记对传对 | 5 | 4 |
| 记对传错 | 1 | 2 |
| 记错，传出本人确认的方向 | 2 | 4 |
| 记错，传出学习位置 | 2 | 0 |
| 可配对 / 测试数 | 10 / 12 | 10 / 12 |
| 缺本人确认 / 缺有效信号 | 1 / 1 | 1 / 1 |
| 原包 delivered / retry / unknown | 11 / 0 / 1 | 11 / 0 / 1 |
| 原交付与确认相反 / 有方向确认的原交付 | 3 / 10 | 2 / 10 |
| 撤回 / 实际抽查 | 2 / 4 | 2 / 4 |
| 撤回中，原交付与本人确认相反 / 一致 / 缺确认 | 2 / 0 / 0 | 1 / 1 / 0 |
| 抽查后 delivered / retry / unknown | 9 / 0 / 3 | 9 / 0 / 3 |

## 复验中撤回了哪两题

| 原题号 | 原交付 | 抽查物理读数 | 抽查语义 | 开封后见到的原本人确认 | 决定 |
| ---: | --- | --- | --- | --- | --- |
| 1 | 右 | 左、左 | 右 | 右 | 保留右 |
| 2 | 右 | 右、右 | 左 | 左 | 撤回，改为未知 |
| 3 | 左 | 右、右 | 左 | 左 | 保留左 |
| 4 | 右 | 右、右 | 左 | 右 | 撤回，改为未知 |

第 2、4 题都有固定物理右偏。它们在两次发送中都读成物理右，经反向表还原后，都出现原交付右、抽查语义左。仅凭这对读数可以发现方向不一致，无法判定哪一次符合本人确认。第 10 题也交付右、本人确认左，排在固定的四题名额之外，仍计作交付。两场使用同样的植入条件和固定选题顺序，计数只描述这两场软件流程。参与者、回忆和脑电均为 synthetic。[物理读数](paired-reverse-replication/audit/physical.json) · [开封前决定](paired-reverse-replication/audit/decisions.json) · [开封后逐题对照](paired-reverse-replication/results.json)

## 冷读与重放

ASB0 依次写入 12 个原包、4 个抽查包及对应 P8 段（156,252 和 10,652 个采样点）。文件 SPI 模拟断电 5.005040792 秒，断电期间总线拒答。新进程重新上电后整片 `cmp` 退出码为 0。冷读包、波形和清单与写入前逐字节一致，拆出的两段包账本与 P8 也分别与封存文件一致。断电保留是软件模型设定。[冷读、分段摘要和实测时长](paired-reverse-replication/results.json)

安装研究依赖、Playwright 和 Chromium 后，在仓库根目录运行 `make PYTHON=python paired-reverse-replication`。输出在 `build/paired-reverse-replication/`。重放逐项比对两次封存、名单、判定、评分与冷读文件，断电时长逐次检查至少 5 秒。
