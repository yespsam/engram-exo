# Study Q 错选后是否再次提示原位置？ · 待用户确认

**所查 108 段都依次提示 DRIVING。文件内 648 次相邻提示全部换了字符。第一次重发的纠正率无法估计。** 这覆盖 36 名参与者、三个颜色条件，每人每条件取在线测试的首个文件。每段各有 7 次决策，每一题的目标都由实际闪烁模式独立核对。两个 I 分别在第 3 和第 5 位，中间有 V。最后一个字符之后的行为超出所选文件的观察范围。[原研究](https://pmc.ncbi.nlm.nih.gov/articles/PMC5657600/) · [源文件清单](bigp3-prompt/sources.json) · [逐次状态](bigp3-prompt/runs.jsonl)

## 原定核对结果

错误反馈要逐项核对目标编号、在线选中编号、矩阵行列、显示开关和任何反馈覆盖值。以下是按原规则可以判定多少题。其中“未判定”包含显示关闭或选中编号与行列矛盾，类别有重叠。

| 条件 | 文件 | 决策 | 选中编号与行列不符 | 显示标记未开启 | 实际反馈字符未判定 |
| --- | ---: | ---: | ---: | ---: | ---: |
| ColorIntensification | 36 | 252 | 252 | 112 | 252 |
| Grey-to-Color | 36 | 252 | 252 | 140 | 252 |
| Grey-to-White | 36 | 252 | 252 | 126 | 252 |
| 合计 | 108 | 756 | 756 | 378 | 756 |

原规则下，756 次反馈字符均未通过一致性检查，实际错显数量和由错显触发的重发成功率均不可判定。评分 JSON 中的错显计数 0 是可判定错显的条数，旁边的未判定数为 756。样本中没有显示开启且有非零覆盖值的试次。记录里的 EDF 注释只有“Begin recording”。[预定口径](BIGP3_PROMPT_PROTOCOL.md) · [原规则汇总](bigp3-prompt/score.json)

原目录中 Q_30 的两个条件共用 SE001 访问号。只看文件名发现并列后，在打开信号数值前登记保留两者。因此有 107 个不同的人员与访问号组合、108 份人员与条件记录。每个完整 EDF 均通过发布方 SHA-256，所有预定文件均纳入；跨文件配对数为零。[目录复核提交](https://github.com/yespsam/engram-exo/commit/4c19448de1e39da91c8464a10d61ea7701fc82cc) · [封存回执](bigp3-prompt/receipt.json)

## 开封后定位差异

在 9 行 8 列的键盘上，按从 1 开始的行列把格子换算成编号，公式是 `(行 − 1) × 8 + 列`。**756 次换算均比 SelectedTarget 大 1。** 这说明冲突的方向固定。记录本身没有独立的屏幕输出可以判明哪一项才是实际显示的字符，不能据此把原规则改成通过。

为判断提示是否会停留，我们另外直接描述编号字段。全部 756 次中，SelectedTarget 有 120 次与 CurrentTarget 不同。仅看显示标记开启的 378 次，有 60 次编号不符。其中 **52 次紧接着提示了另一个字符，8 次位于文件末尾，0 次在同文件紧接着再次提示原字符**。例如 Q_06 的 SE003 灰白条件中，目标是 V，选中编号为 31，行列地址换算为 32；下一题提示 I。这个例子能核对下一题是什么，不能替代对屏幕反馈字符的独立核验。[开封后诊断](bigp3-prompt/post-open.json) · [示例原文件目录](https://physionet.org/content/bigp3bci/1.0.0/bigP3BCI-data/StudyQ/Q_06/SE003/Test/Grey-to-White/)

独立核对目标时，在刺激开始的样点逐个比对每个格子是否亮起与 StimulusType 的目标标记。每次决策只有一个格子的闪烁序列完全匹配。756 次均与提取的目标一致。这项核对验证目标提示，未验证反馈显示。原论文用理论书写速率估算纠错成本，本轮只查实际记录的后续提示。此前是非实验的 602 次离线请求仍没有对应的实际第二次发送。[诊断程序](../tools/bigp3_prompt_audit.py) · [此前的主动发送结果](LAMINAR_AGREEMENT_RESULTS.md)

## 证据和复算

逐次状态先封存，再汇总。从原始 EDF 重新提取后，账本、回执、原定汇总和诊断均逐字节一致。另直接按 EDF 字节布局读取状态，独立复核了全部试次的提示、选中编号、行列和显示样点数。诊断程序在发现两个地址冲突后编写，诊断单独输出。本轮涉及真人按提示拼写字符；隔日回忆、实时重发干预和第一人称体验没有在本轮测量。[运行前方案](https://github.com/yespsam/engram-exo/commit/ac1077adee515775a2524373992374aee0f97343) · [名单与代码锁定](https://github.com/yespsam/engram-exo/commit/f6aa0598b8b8ccb082cbdfe0081d4b4e54e383bb) · [开封前账本](https://github.com/yespsam/engram-exo/commit/8e05b89828f0a2aa8f2184f6c1b53b5281b38797)

仅复算原规则汇总需要 Python 3。仓库根目录运行以下命令。

```sh
d=docs/bigp3-prompt
out=build/bigp3-prompt
python3 -m tools.bigp3_prompt summarize "$d" "$out/score.json"
cmp "$d/score.json" "$out/score.json"
```

从原 EDF 重放时，使用 NumPy 2.0.2、pyEDFlib 0.1.42。依照 sources.json 的 PhysioNet 相对路径下载并按原文件名保存在同一目录。例如下列命令使用公开对象存储。

```sh
python3 - <<'PY'
from pathlib import Path
from urllib.request import urlopen
from urllib.parse import quote
import hashlib, json
cache = Path('data/bigp3-q')
cache.mkdir(parents=True, exist_ok=True)
pins = json.loads(Path('docs/bigp3-prompt/sources.json').read_bytes())
for source, pin in pins.items():
    path = cache / Path(source).name
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == pin['sha256']:
        continue
    url = 'https://s3.amazonaws.com/physionet-open/bigp3bci/1.0.0/' + quote(source)
    with urlopen(url, timeout=90) as response:
        raw = response.read()
    if hashlib.sha256(raw).hexdigest() != pin['sha256']:
        raise ValueError(source)
    path.write_bytes(raw)
PY
d=docs/bigp3-prompt
out=build/bigp3-prompt
python3 -m tools.bigp3_prompt extract data/bigp3-q "$out/replay"
cmp "$d/runs.jsonl" "$out/replay/runs.jsonl"
cmp "$d/receipt.json" "$out/replay/receipt.json"
python3 -m tools.bigp3_prompt_audit "$d" data/bigp3-q "$out/post-open.json"
cmp "$d/post-open.json" "$out/post-open.json"
```

数据由 Boyla Mainsah、Chance Fleeting、Thomas Balmat、Eric Sellers 和 Leslie Collins 发布，bigP3BCI v1.0.0，PhysioNet，2025。Study Q 原研究为 Ryan 等人（2017）。本项目提取了在线状态并生成逐次账本与统计，源数据及派生数据使用 CC BY 4.0。关于 PhysioNet 平台见 Pollard 等（2026）。[数据与引用](https://doi.org/10.13026/0byy-ry86) · [原实验论文](https://pubmed.ncbi.nlm.nih.gov/28863361/) · [许可](https://creativecommons.org/licenses/by/4.0/) · [PhysioNet 平台](https://doi.org/10.1038/s44360-026-00096-z)
