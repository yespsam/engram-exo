# 主动发送包 ASEND v0

接收端把反馈前的单次输出写成一个 UTF-8 JSON 对象。单包可存为 `.asend.json`；账本 `.asend.jsonl` 每行一个对象，以 LF 结束。写入器按键排序、使用紧凑 JSON。对原始文件字节计算 SHA-256，包含最后的换行。解码器遇到未知键、缺必填键、重复 JSON 键或同一账本内重复的（被试、场次、试次、来源）立即报错。

| 字段 | v0 定义 |
| --- | --- |
| schema | 固定 `asend.v0` |
| intent_label、delivery_status | 交付时填 yes、no、left 或 right，状态 delivered。申请重发用 unknown + retry，缺失或无法判读用 unknown + unknown。delivered 表示该来源产生了可用输出，正确性另行评分 |
| confidence | 必填。接收端给出的有限数值 [0,1]，或 null。历史盲预测仅保存二元输出，因此导出 null |
| source | active_send_eeg、eog_control、prestim_control、report_button 或 synthetic_fixture。两个对照各自成包，统计 EEG 交付时只计 active_send_eeg |
| model_version、subject_id、session_id、trial_id | 必填。各为 1–128 个 ASCII 字符，首字符为字母或数字，其余可含 `_.:@+-`。使用匿名被试号和稳定试次号 |
| timestamp_utc | 必填。包生成时间，YYYY-MM-DDTHH:MM:SS[.小数]Z，可带 1–6 位小数。历史回放填导出时间 |
| sample_rate_hz、window_ms | 可省略或填 null。采样率为正有限数。半开时间窗只有 start、end 两个有限数，单位毫秒，start < end |
| controls | 可省略或填 null。对象只允许 eog_control、prestim_control，值为上述五种标签之一 |
| notes | 可省略或填 null。最多 240 个可打印字符，仅写非识别性审计备注。编码和解码都会拒绝评分词、评分字段赋值和直接写明的作答结果，如 `score=1`、`reported_side: left`、`答案是左` |

评分方持有的 studied、key、expected、intention、事后确认与正确性不得进入包或备注。报告按钮须独立标明来源。历史留出预测的归档属于格式转换；既有主动发送结果与已开封 PEERS 结论沿用原报告。

## 与波形共存

EXO1 按原规格存放单通道波形与事件。旁路保存包文件和校验清单，软件归档将这三份字节保存在同一份独立 NOR 镜像中。旧版波形读取器接收抽出的原始 `.exo` 或由它生成的 EXO1 专用 bank。见[EXO1 字段](PROTOCOL.md)与[本轮验收](STATUS.md)。

## 从历史盲预测导出

使用研究环境中的 Python。以下在既有审核目录上运行；预测文件仅含 trials 与 predictions。session_id 使用数据集名和匿名号组成的回放场次标识。三路标签沿用同题的 0＝no、1＝yes，眼电与 EEG 窗为 [120,360) ms，刺激前对照为 [−200,0) ms。未保存逐题置信度。

```sh
for input in data/active-send-audit/P*/predictions.json; do
    subject=$(basename "$(dirname "$input")")
    python -m tools.active_send export "$input" "build/active-packet-export/$subject.asend.jsonl" \
        --subject-id "$subject" --session-id "reichert-2020-$subject" \
        --timestamp-utc 2026-12-08T17:37:47Z || exit 1
done
```

[导出汇总](active-packet-export.json)记录输入与旁路的 SHA-256。可用同一时间参数复现该次导出，逐文件对照。仅归档包的元数据使用该时间。

## 同试次预测与场次清单

`source_memory.paired_send` 带 `--packets` 时默认执行一致规则。传入盲显示清单、同步 NPZ、匿名号和 UTC 包时间，即可获得盲预测 JSON 与每题一个 ASEND 包。四次读数分别使用左右各自最先两次和最后两次呈现。模型版本 `paired-agree4x2-v1` 表示两组一致才交付；`--policy ten` 使用 `paired-ten-v1`。两组冲突标记 retry，缺信号标记 unknown。包内的眼电和刺激前对照均来自十次刺激。合成记录使用 synthetic_fixture，真实主动发送回放使用 active_send_eeg。参照键由评分方单独保管。

```sh
python -m source_memory.paired_send data/session-manifest.json build/predictions.json \
  --capture data/session.npz --packets build/packets.asend.jsonl \
  --subject-id "$SUBJECT_ID" --timestamp-utc "$STAMP"
```

在查看参照前，分别保存预测文件和包文件原始字节的 SHA-256，另交评分方。归档写入命令附 `--created-at "$STAMP"` 时生成 `asend.session.v1` 清单；读回重算清单并与包内被试、场次和模型核对。JSON 清单总含 packets_sha256、session_id、model_version、created_at；包含波形时附加 waveform_sha256。历史回放的独立包清单可省略波形。原 ASB0 提交页布局继续使用，原 `asend.bank.v0` 清单仍可读。

```sh
python -m engram.packet_bank write data/waveform.exo build/packets.asend.jsonl build/session.nor --created-at "$STAMP"
python -m engram.packet_bank read build/session.nor build/session-restored
python -m tools.paired_memory_score build/predictions.json data/key.json \
  --prediction-sha256 "$PREDICTION_SHA256" --packets build/session-restored/packets.asend.jsonl \
  --packets-sha256 "$PACKETS_SHA256" --export-packets build/scored.asend.jsonl
```

评分端先验证两个预存摘要，再核对试次、方向、状态和对照。评分按冷读包中已交付的方向进行；评分输出可附原样校验过的盲包，不含评分键。日常无设备复现使用 `make paired-packet-demo`。该演示的 EXO1 仅保存同一合成场次第一道测试题的 P7 波形，合成时间固定以便重算摘要。第 10 题两组脑电读数分别为左和右，演示会检查冷读包的状态仍为 `retry`、方向仍为 `unknown`。第 12 题缺信号，单独记为 `unknown`。[12 题计分与重发包字段](paired-packet-retry-fixture.json)

复现 17 人真实脑电回放时，从原主动发送数据和盲预测目录运行以下命令。场次使用 recording-regression-Pxx，trial_id 为该人的原试次号。公开汇总记录两个读数及交付决定与封存账本一致的试次数，以及每份包文件的摘要。[公开回放摘要](paired-packet-replay.json) · [17 个场次的包与清单](paired-packet-replay/)

外部复核可直接在仓库根目录运行下列命令。第一条逐文件重算 34 个原始文件的 SHA-256。第二条把每份包的摘要与第二周公布的摘要比较，并重算场次清单及交付计数。

```sh
(cd docs/paired-packet-replay && shasum -a 256 -c SHA256SUMS)
python3 -m unittest discover -s tests -p test_replay_files.py -v
```

```sh
python -m tools.paired_send_replay data/active-send data/active-send-audit build/week2-replay.json \
  --packets-dir build/week2-replay --timestamp-utc 2026-12-09T05:13:06Z
```

## 独立核验命令

`packet-verify` 只读输入。ASB0 共存镜像内置清单，可额外指定外部旁路和清单，按原始字节与内置成员比对。紧凑 EXO1 或 EXO1 专用 NOR 需要同时指定旁路和含波形哈希的清单。对 EXO1 专用 NOR，程序另检查整片长度与擦除尾部，波形 SHA-256 覆盖有效的紧凑 EXO1。单独存放的清单允许 JSON 排版差异，重复键会被拒绝。

```sh
make demo active-packet-demo
d=build/active-packet-demo
python3 -m engram packet-verify "$d/archive.nor"
python3 -m engram packet-verify "$d/input/waveform.exo" --sidecar "$d/input/packets.asend.jsonl" --manifest "$d/input/archive.manifest.json"
python3 -m engram packet-verify build/demo.nor --sidecar "$d/input/packets.asend.jsonl" --manifest "$d/input/archive.manifest.json"
```

成功时 JSON 报告总包数（含 retry 和 unknown）、清单版本及清单、波形、旁路的 SHA-256。损坏或错配时返回非零，标准输出为空。判断存档内部一致后，仍可将返回的摘要与事先封存的外部摘要直接比对。[格式共存与 EXO2 草案](EXO2_DRAFT.md)

## 软件 NOR 布局与读回

ASB0 是外层的 2 MiB 软件 bank，页长 256 字节。第 0 页的前 40 字节依次为 ASCII `ASB0`、小端 uint32 清单长度、清单原始字节的 32 字节 SHA-256，其余填 0xFF。从偏移 256 起依次连续存放 UTF-8 清单、完整紧凑 EXO1 和 JSON Lines 旁路，剩余空间填 0xFF。清单记录两项长度和两个 SHA-256。写入器先编程正文页，最后编程第 0 页，读回比对通过后原子替换镜像文件。容量计算包含清单和提交页。

`make active-packet-demo` 在独立读进程中仅用镜像恢复三个文件并逐字节比对。读端同时校验清单、两个成员、EXO1 内部 CRC、包字段和擦除尾部。任一校验失败均在发布输出目录之前退出。读取相同镜像可重复运行；现有输出目录含不同文件时应选新的目录名。哈希用于检测字节变化，来源认证需另存可信摘要。
