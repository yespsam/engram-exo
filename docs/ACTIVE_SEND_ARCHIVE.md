# 主动发送归档的冻结验收

本轮检验同一份盲预测能否经过出包、写入文件 SPI、结束写入进程和冷启动后，恢复原始字段与字节。只检查包数会漏掉标签互换，只检查镜像内部一致会漏掉整份来源错配。每个场次使用以下固定验收条件。任何一项不符，该场次失败。

| 输入或检查 | 运行前确定的预期 |
| --- | --- |
| 既有 active-send 盲预测 | P02–P18 的 17 份预测，仅输入预测文件。使用第一周的时间参数和同一份合成 EXO1 对照波形。EEG、眼电、刺激前三路各 2,039 包，逐场预测与包摘要须分别吻合第一周公开记录 |
| 既有 paired 盲预测 | 第二周 12 题合成场次，保留未知，配套 EXO1 为该场第一道测试题的 P7。采用第二周一致规则、匿名号和固定逻辑时间；预测与包摘要须吻合第二周公开记录 |
| 正常恢复 | 写进程退出。新进程仅由持久文件读整片，再从该镜像提取成员。独立核验、全片字节、波形、清单、逐包字段、顺序、数量及原始 JSON Lines 字节须全部一致 |
| 故障对照 | 在已校验的镜像副本内，只翻转第一包 UTC 时间秒个位的一位。变化后的时间仍合法。独立核验与提取都须因成员哈希不符退出 2，标准输出为空，损坏副本不得产生提取目录 |
| 本轮冻结范围 | 软件工程。实体 W25Q16JV 断电 cmp 取决于台架到位；本轮沿用已有预测，归档不使用评分键 |

## 复现含重发的合成演示

在仓库根目录、已有 NumPy 和 SciPy 的项目环境中执行以下命令。文件 SPI 使用 POSIX 文件锁，支持 Linux 和 macOS。若已激活研究环境，可省略 `PYTHON=.venv/bin/python`。

```sh
make PYTHON=.venv/bin/python active-send-archive
```

当前演示沿用第二周的 12 题任务，使用审查后新增的合成场次 `…03ad`。第 10 题的后组响应反向，盲读得到先左后右，状态为 `retry`。第 12 题缺信号，状态为 `unknown`。用文件 SPI 写入并冷读后，程序逐题核对包，再启动通用归档程序。演示核对合成摘要中的读数、评分和哈希，归档报告写到 `build/active-send-archive.json`。[含重发的合成摘要](paired-packet-retry-fixture.json)

报告的 `archive_directory` 相对于报告目录，内含全片 `archive.nor`、`waveform.exo`、`packets.asend.jsonl` 和 `archive.manifest.json`。相同输入可重复运行。程序逐项校验后才发布报告。针对同一报告路径处理其他输入时，新报告指向按镜像 SHA-256 命名的目录，旧镜像仍可按原摘要查找。

## 用当前代码复现原场次 `…03ac`

```sh
make PYTHON=.venv/bin/python active-send-archive-frozen
```

此目标从原场次的模拟波形重新生成盲预测，复现 11 次交付、1 次缺信号，并核对第二周原始计分摘要。随后重新归档、冷读并校验整份报告的 SHA-256。结果写入 `build/frozen-03ac/active-send-archive.json`，可与新版场次并存。[原合成摘要](paired-packet-fixture.json) · [冻结归档记录中的 `paired_synthetic`](active-send-archive-acceptance.json)

## 归档自己的盲预测

```sh
python -m tools.active_send_archive data/paired-predictions.json data/waveform.exo \
    --subject-id "$SUBJECT_ID" --timestamp-utc "$PACKET_UTC" --output build/session-archive.json
```

paired 的场次号取自输入，默认采用双读数一致规则；只有十次预测的旧格式须显式指定 `--policy ten`。active-send 的输入带 trials 和三组 predictions，须给出 `--session-id`。传入 `--receipt` 会同时核对预先记录的预测文件哈希和包文件哈希；报告记录该参照文件的 SHA-256。复算既有包时使用当次导出的时间，UTC 时间也是包内容的一部分。

## 复算 17 份历史文件

先按[原主动发送实验](ACTIVE_SEND.md#复核)准备历史盲预测。下列命令沿用第一周的合成波形对照与导出时间。物理传感器波形和评分键都不参与此次重新出包。

```sh
set -e
make active-packet-demo
for n in 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18; do
    subject=P$n
    python -m tools.active_send_archive "data/active-send-audit/$subject/predictions.json" \
        build/active-packet-demo/input/waveform.exo --subject-id "$subject" \
        --session-id "reichert-2020-$subject" --timestamp-utc 2026-12-08T17:37:47Z \
        --receipt docs/active-packet-export.json --output "build/month-freeze/$subject.json"
done
```

运行上述两个合成目标并生成 17 份历史报告后，可用以下脚本复核三组结果。

| 报告 | 脚本核对的内容 | 公开参照 |
| --- | --- | --- |
| 重发样例 `…03ad` | 预测、包、清单和整片镜像的四个 SHA-256 | [重发样例摘要](paired-packet-retry-fixture.json) |
| 原合成场次 `…03ac` | 整份归档报告的全部字段 | [冻结记录的 `paired_synthetic`](active-send-archive-acceptance.json) |
| P02–P18 历史场次 | 每场在冻结记录中列出的全部字段，包括哈希、计数和损坏检查 | [冻结记录的 `historical.by_session`](active-send-archive-acceptance.json) |

```sh
python3 - <<'PY'
import json
from pathlib import Path

def load(path):
    return json.loads(Path(path).read_bytes())

expected = load("docs/active-send-archive-acceptance.json")
if load("build/frozen-03ac/active-send-archive.json") != expected["paired_synthetic"]:
    raise SystemExit("frozen 03ac report differs")
paired = load("build/active-send-archive.json")
fixture = load("docs/paired-packet-retry-fixture.json")
for key in ("predictions_sha256", "packets_sha256", "manifest_sha256", "bank_sha256"):
    fixture_key = "file_bank_sha256" if key == "bank_sha256" else key
    if paired[key] != fixture[fixture_key]:
        raise SystemExit(f"retry 03ad digest differs: {key}")
for session in expected["historical"]["by_session"]:
    subject = session["subject_id"]
    actual = load(f"build/month-freeze/{subject}.json")
    if any(actual[key] != value for key, value in session.items()):
        raise SystemExit(f"historical summary differs: {subject}")
print("Matched both synthetic sessions and all 17 historical sessions")
PY
```

历史包还可与第一周发布的逐场预测和包哈希核对。[第一周逐场摘要](active-packet-export.json)

JSON Lines 的 SHA-256 覆盖原文件全部字节，含最终 LF，写入场次清单的 `packets_sha256`。清单保存 EXO1 的原始字节哈希。ASB0 提交页再保存清单字节哈希。判断原预测能否正确传达本人意图，仍须使用独立行为参照。
