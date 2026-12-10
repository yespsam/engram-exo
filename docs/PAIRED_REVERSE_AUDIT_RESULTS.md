# 新学习日的反向编码抽查 · 待用户确认

在 4 次预先安排的抽查中，第 2、4 题被改记为未知。两题的原交付都与本人确认相反；原本一致却遭撤回的有 0 题。全场有方向确认的 10 个原交付中，3 个与本人确认相反。第 8 题未入选，仍交付了相反方向。参与者、回忆、脑电和物理干扰均为 synthetic，这些计数描述本场软件行为。[逐题开封结果](paired-reverse-audit/results.json)

## 新学习与盲选

原 paired-send 页于模拟时间 2000-01-07 08:00 UTC 开始学习，12 个词左右各 6 个。新学习文件于 08:00:24 保存，study_id 为 `4074cb8c-0434-481c-9b1c-093ed3e42705`。次日 08:15:24 在新上下文载入该文件，相隔 24 小时 15 分。参与者先完成 48 次校准，再完成 12 题原发送。两阶段的每题均呈现十次，250 Hz 采样的两路光敏与页面升降沿一致。所有语义确认都在结束标记熄灭后完成，页面无解码反馈。[原场盲清单](paired-reverse-audit/original/manifest.json) · [原采集、学习文件及私下键的封存摘要](paired-reverse-audit/original/receipt.json)

预先固定按原题号升序取前 4 个 delivered。原 12 个包封存后，选题在仅放盲清单和原包的输入目录中执行，另核对公开回执。名单为 1、2、3、4，锁定后才启动反向发送。抽查页面重新载入同一学习文件，使用同一场次号和 4 个新试次号；已保存的原校准段用于解码。抽查时询问物品是否在左侧，将物理读数按反向表还原为语义侧。抽查包和最终保留／撤回决定都在打开本人确认之前封存。[固定名单](paired-reverse-audit/selection.json) · [新旧试次号](paired-reverse-audit/audit/links.json) · [开封前决定](paired-reverse-audit/audit/decisions.json)

## 原发送与抽查

| 原发送的统计口径 | 结果 |
| --- | --- |
| 十次整体读数四格 | 10 题配对完整。记对传对 5、记对传错 1、记错传对 2、记错传成学习位置 2。 |
| 十次读数缺失 | 缺本人方向报告 1 题，缺有效信号 1 题。 |
| 默认一致规则 | 12 个原包中 delivered 11、retry 0、unknown 1。11 个交付中有 10 个可与本人确认比较。 |

| 原题号 | 原交付 | 抽查两组物理读数 | 按反向表还原 | 原本人确认 | 最终处理 |
| ---: | --- | --- | --- | --- | --- |
| 1 | 右 | 左、左 | 右 | 右 | 保留右 |
| 2 | 右 | 右、右 | 左 | 左 | 改为未知 |
| 3 | 右 | 左、左 | 右 | 右 | 保留右 |
| 4 | 右 | 右、右 | 左 | 左 | 改为未知 |

四个抽查包都交付了语义方向。撤回的 2 题中，原交付与原确认相反 2、相同 0、缺原确认 0。其余 8 题沿用原状态。最终 12 题中 9 个保留交付、3 个未知。两次发送的记录仍各自保留。[抽查物理读数](paired-reverse-audit/audit/physical.json) · [抽查语义包](paired-reverse-audit/audit/packets.asend.jsonl) · [含本人确认的逐题对照](paired-reverse-audit/results.json)

物理右偏在偶数测试题固定为幅度 5，正常注意响应幅度为 3。原发送与抽查使用同一题的背景噪声和刺激顺序。开封后逐采样核对两段波形。两段波形的平均值扣除背景后，固定偏向仍在原物理方向。两段波形的半差对应交换编码的注意响应。第 2、4 题两次都产生物理右读数，换算语义后方向相反，规则据此撤回。抽查只覆盖优先序中的四题，两次噪声由设计配对，不能由此估计真人检错率。[运行前设定](PAIRED_REVERSE_AUDIT_PROTOCOL.md) · [逐题物理条件与评分](paired-reverse-audit/results.json)

## ASB0 冷读与复现

ASB0 共存档 16 个包。账本前缀是封存的 12 个原包，后缀是 4 个抽查包。P8 成员含 156,252 个原采样点，随后追加 10,652 个新采样点。校准只存一次。文件 SPI 模型断电 5.004931875 秒，断电期间总线拒答，新进程上电后整片 cmp 退出码 0。packet-verify 及逐字节核对均通过，冷读拆出的两个账本和两个 P8 段也分别还原到各自封存文件。断电保留是软件模型设定。[整片、清单、包及两段波形的摘要](paired-reverse-audit/results.json)

在已安装研究依赖、Playwright 和 Chromium 的环境中，由仓库根目录运行 `make PYTHON=python paired-reverse-audit`。结果与冷读镜像分别写在 `build/paired-reverse-audit/results.json` 和 `build/paired-reverse-audit/cold.nor`。重放先核对两次盲封存、选题与逐题判定，再比较归档和评分；每次实测断电时间分别核验至少 5 秒。[协议提交](https://github.com/yespsam/engram-exo/commit/522cfff0e26495774ac80404c9ae235ae8287200) · [实现锁定](https://github.com/yespsam/engram-exo/commit/ce18be97db36ffdd02346d43e176bbe148f76722) · [原包封存](https://github.com/yespsam/engram-exo/commit/b3ae1891bf50e07bd4feb4d3418e41912a0e70ea) · [名单锁定](https://github.com/yespsam/engram-exo/commit/992efed5b189e6dfedd60e6e3c4f0bd14734a362) · [抽查封存](https://github.com/yespsam/engram-exo/commit/218309da6daba3437c9fe010c1151c839418d600)
