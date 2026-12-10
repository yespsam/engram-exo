# 独立复测审查补记 · 待用户确认

## CI 记录

| 提交 | 中断台架重放 | 整条 Software checks |
| --- | --- | --- |
| 87e255b | 启动独立 Chromium 超时 | [失败](https://github.com/yespsam/engram-exo/actions/runs/48496096337/job/148978652294) |
| 9f964a8 | 加入该 Chromium 的 AppArmor 配置后，重放和 cmp 通过 | [成功](https://github.com/yespsam/engram-exo/actions/runs/48496502342) |
| 64bb85a | 重放和 cmp 通过 | [成功](https://github.com/yespsam/engram-exo/actions/runs/48496725119) |
| 81f22d5 | 中断 cmp、新学习复测 compare 均通过 | [最终成功，10 个作业全部通过](https://github.com/yespsam/engram-exo/actions/runs/48497065883) |

## 两个学习日的逐词对照

表内是原页面呈现的合成物品词。序号从 1 起，left、right 对应学习时的左、右侧。按各场序号重排并用页面原格式序列化，可以从这张表重建两份学习文件的原始字节，分别核对封存摘要。12 个词的呈现序号都变了，其中 6 个换了侧。[原报告](PAIRED_RECALL_RETEST_RESULTS.md) · [两场学习摘要](paired-recall-retest/receipt.json)

| 物品词 | 首场序号 | 首场学习侧 | 复测序号 | 复测学习侧 |
| --- | ---: | --- | ---: | --- |
| 剪刀 | 1 | right | 6 | left |
| 台灯 | 2 | right | 3 | right |
| 茶壶 | 3 | right | 10 | left |
| 收音机 | 4 | right | 12 | right |
| 书包 | 5 | right | 7 | left |
| 钥匙 | 6 | left | 2 | right |
| 相机 | 7 | left | 1 | left |
| 邮票 | 8 | left | 5 | right |
| 手表 | 9 | left | 8 | left |
| 杯子 | 10 | right | 11 | right |
| 雨伞 | 11 | left | 4 | right |
| 铅笔 | 12 | left | 9 | left |

从仓库根目录运行以下命令。只需 Python 标准库和公开文档。

```sh
python3 - <<'PY'
from pathlib import Path
import hashlib
import json

root = Path("docs")
lines = (root / "PAIRED_RECALL_RETEST_REVIEW.md").read_text().splitlines()
rows = []
for line in lines:
    cells = [s.strip() for s in line.strip("|").split("|")]
    if line.startswith("|") and len(cells) == 5 and cells[1].isdigit():
        word, a, old_side, b, new_side = cells
        rows.append((word, int(a), old_side, int(b), new_side))
identities = json.loads((root / "paired-recall-retest/receipt.json").read_bytes())["studies"]
assert len(rows) == len({row[0] for row in rows}) == 12
for name, col in (("initial", 1), ("retest", 3)):
    identity = identities[name]
    ordered = sorted(rows, key=lambda r: r[col])
    assert [r[col] for r in ordered] == list(range(1, 13))
    items = [dict(word=r[0], studied=r[col+1]) for r in ordered]
    study = dict(protocol="exo-paired-send/1/study", study_id=identity["study_id"],
                 items=items, completed_at=identity["completed_at"])
    raw = json.dumps(study, ensure_ascii=False, indent=2).encode("utf-8")
    pin = hashlib.sha256(raw).hexdigest()
    assert pin == identity["study_sha256"]
    print(name, pin)
print("换序", sum(r[1] != r[3] for r in rows), "换侧", sum(r[2] != r[4] for r in rows))
PY
```
