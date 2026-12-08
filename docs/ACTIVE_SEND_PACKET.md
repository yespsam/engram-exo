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
| notes | 可省略或填 null。最多 240 个可打印字符，仅写非识别性审计备注 |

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

## 软件 NOR 布局与读回

ASB0 是外层的 2 MiB 软件 bank，页长 256 字节。第 0 页的前 40 字节依次为 ASCII `ASB0`、小端 uint32 清单长度、清单原始字节的 32 字节 SHA-256，其余填 0xFF。从偏移 256 起依次连续存放 UTF-8 清单、完整紧凑 EXO1 和 JSON Lines 旁路，剩余空间填 0xFF。清单记录两项长度和两个 SHA-256。写入器先编程正文页，最后编程第 0 页，读回比对通过后原子替换镜像文件。容量计算包含清单和提交页。

`make active-packet-demo` 在独立读进程中仅用镜像恢复三个文件并逐字节比对。读端同时校验清单、两个成员、EXO1 内部 CRC、包字段和擦除尾部。任一校验失败均在发布输出目录之前退出。读取相同镜像可重复运行；现有输出目录含不同文件时应选新的目录名。哈希用于检测字节变化，来源认证需另存可信摘要。
