"""Refresh the static overview from published study results, without running any experiment."""
import argparse
from html import escape
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PAGE = ROOT / "site/index.html"
REPO = "https://github.com/yespsam/engram-exo"
BATCHES = ("initial", "replication")
GROUPS = {"pass": "通过", "fail": "未通过", "wait": "待设备"}


def data(path):
    return json.loads((DOCS / path).read_bytes())


def capture(pattern, text):
    match = re.search(pattern, text, re.M)
    if not match:
        raise ValueError(f"review overview against changed source: {pattern}")
    return match.group(1)


def fraction(n, d, *, rate=False):
    value = f"{n:,}/{d:,}"
    if rate:
        value += f"（{100*n/d:.2f}%）"
    return value


def values(first, second):
    return f"初测 <strong>{first}</strong>、复验 <strong>{second}</strong>"


def row(title, review, body, doc, result, revision, *, result_label="结果 JSON", extra=None):
    base = f"{REPO}/blob/{revision}/docs/"
    links = [("研究文档", base + doc), (result_label, base + result), ("提交记录", f"{REPO}/commit/{revision}")]
    if extra:
        links.append(extra)
    anchors = "".join(f'<a href="{escape(url)}" aria-label="{escape(title)} · {label}">{label}</a>'
                      for label, url in links)
    return (f'<article class="record"><div class="record-head"><h4>{escape(title)}</h4>'
            f'<span class="review">{escape(review)}</span></div><div><p>{body}</p>'
            f'<div class="evidence">{anchors}</div></div></article>')


def build_board():
    status = (DOCS / "STATUS.md").read_text(encoding="utf-8")
    summary = (DOCS / "SOFTWARE_STAGE_SUMMARY.md").read_text(encoding="utf-8")
    def review(section):
        return capture(r"^## " + re.escape(section) + r" · (.+)$", status)
    def pending(title):
        return capture(r"^\| " + re.escape(title) + r" \| ([^|]+?) \|", status)

    cold_path = "active-send-archive-acceptance.json"
    owners_path = "archive-ownership/score.json"
    bench_path = "simulated-nor-bench-results.json"
    affect_path = "event-affect-binding/score.json"
    joint_path = "joint-handoff/score.json"
    replay_path = "paired-send-replay.json"
    cold, owners, bench, affect, joint, replay = map(data, (cold_path, owners_path, bench_path,
                                                           affect_path, joint_path, replay_path))
    # Change of a registered decision requires editorial review of its explanation.
    if not (owners["passed"] and bench["passed"] and not affect["passed"] and not joint["passed"]
            and not cold["physical_power_cycle_measured"] and not replay["memory_recall_trials"]
            and all(not affect["batches"][b]["passed"] and not joint["batches"][b]["passed"]
                    and owners["batches"][b]["passed"] for b in BATCHES)
            and pending("软件 NOR 冷启动与逐字段一致") == "PASS"):
        raise ValueError("registered conclusions changed; review the overview copy")
    cap = capture(r"运行前登记的 \*\*([\d.]+%)\*\* 上限", summary)
    budget = capture(r"共用全档 \*\*(\d+) 次\*\*复测预算", summary)
    fidelity_cap = capture(r"超过事先登记的 \*\*([\d.]+%)\*\* 端到端上限", summary)
    model = bench["device"].split("-")[0]
    historical = sum(cold["historical"]["packets_by_source"].values())
    own_rates, errors, interference = [], [], []
    for b in BATCHES:
        own = owners["batches"][b]["counts"]["intact"]
        own_rates.append(fraction(own["correct_claim"], own["correct_claim"] + own["own_unknown"]))
        shuffled = affect["batches"][b]["by_condition"]["shuffled"]
        errors.append(fraction(shuffled["event_correct_feeling_wrong"],
                               shuffled["event_correct_feeling_answered"], rate=True))
        paired = joint["batches"][b]["controls"]["shuffled"]
        if paired["changed_claims_at_reallocated_visits"] != paired["claims_changed"]:
            raise ValueError("explanation of joint interference differs from score")
        interference.append(fraction(paired["claims_changed"], paired["claim_questions"]))
    retained = joint["batches"]["initial"]["affect"]["missing"]
    missing = fraction(retained["opposite"], retained["eligible"], rate=True)
    attr_revision = "92bf659eaabead7e0b6c7c0f529ae6063f411cd7"
    cold_revision = "80ce03a9b978b92c008b54a3c8595d69b7859910"
    bench_revision = "4e50173d303f9b6bc8e3437f8964dded97bd15ae"
    groups = {
        "pass": [
            row("软件冷归档恢复", capture(r"四周交付均\*\*([^*]+)\*\*", status),
                f'写进程退出后，新进程从文件 SPI 恢复 <strong>{historical:,}</strong> 个历史包和 '
                f'<strong>{cold["paired_synthetic"]["packets"]:,}</strong> 个合成包，逐字段和整片字节均相符。',
                "ACTIVE_SEND_ARCHIVE.md", cold_path, cold_revision),
            row("归档中的经历认领", review("归档中的记忆归属"),
                "完整归档中自有事件认领数为" + values(*own_rates) +
                "。互换档案后，回答随内容改变。撤去独立来源关联后，具名原主人不可判定。",
                "ARCHIVE_OWNERSHIP_RESULTS.md", owners_path, "5349405b227675d0f46e7d47f2c0fcdfb86f141a"),
            row("模拟断电台架", review("文件 SPI 模拟断电台架"),
                f'<strong>{len(bench["scenarios"])}</strong> 个场景符合预定条件。正常断电后整片相同，'
                "中途断电的残缺镜像被拒读。断电后数据保留是模型设定，不是对真实芯片的测量。",
                "SIMULATED_NOR_BENCH.md", bench_path, bench_revision),
        ],
        "fail": [
            row("事件与感受绑定", review("事件与感受记录的绑定"),
                "打乱配对后，在事件答对且给出感受的访问中，感受相反的比例为" + values(*errors) +
                f"。两批均超过原定 <strong>{cap}</strong> 上限。逐条核对显示，通道已经传错本次访问的感受槽位。",
                "EVENT_AFFECT_BINDING_RESULTS.md", affect_path, "62bbb52ae2a5480a928ef1d411b58ddf4107ab50",
                extra=("错绑归因", f"{REPO}/blob/{attr_revision}/docs/EVENT_AFFECT_BINDING_ATTRIBUTION.md")),
            row("归属与感受联合测试", review("同一份冷归档中的经历认领与感受"),
                "原门槛要求打乱感受后认领逐题不变。发生变化的认领答案为" + values(*interference) +
                f"。感受与事件字段共用 <strong>{budget}</strong> 次复测预算，这些变化都发生在事件字段的复测选择改变之处。"
                f"初测缺失档保留位置的感受相反率为 <strong>{missing}</strong>，超过原定 <strong>{fidelity_cap}</strong> 保真上限。",
                "JOINT_HANDOFF_RESULTS.md", joint_path, "4250e13beea4982d99aa64cdb4767a9cba0156fc"),
        ],
        "wait": [
            row(f"实体 {model} 断电逐字节比对", pending(f"实体 {model} 断电后逐字节比对"),
                "待专用芯片、转接板和 SPI 主机到位，才能断开全部供电并逐字节比对。目前只有软件台架记录。",
                "NOR_BENCH.md", bench_path, bench_revision, result_label="模拟参照 JSON"),
            row("同一人的隔日回忆与实时主动发送", pending("同一人的隔日回忆与实时主动发送"),
                "待同步采集设备及经授权的实采场次。现有 JSON 记录了公开通信数据的回放，尚无同一试次的隔日回忆实采结果。",
                "PAIRED_MEMORY.md", replay_path, "1dc35817d65c927a184d742211b02dc594780feb", result_label="回放参照 JSON"),
        ],
    }
    return "\n".join(f'      <section class="group" data-group="{key}" aria-labelledby="group-{key}">\n'
                     f'        <h3 id="group-{key}">{GROUPS[key]}</h3><div>\n        '
                     + "\n        ".join(rows) + "\n        </div>\n      </section>"
                     for key, rows in groups.items())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the committed static board needs a refresh")
    args = parser.parse_args()
    page = PAGE.read_text(encoding="utf-8")
    start, end = "      <!-- evidence:begin -->", "      <!-- evidence:end -->"
    if page.count(start) != 1 or page.count(end) != 1:
        parser.error("missing or duplicate evidence markers in site/index.html")
    before, rest = page.split(start)
    _, after = rest.split(end)
    rendered = before + start + "\n" + build_board() + "\n" + end + after
    if args.check and rendered != page:
        parser.exit(1, "site/index.html differs from the published sources\n")
    if rendered != page:
        PAGE.write_text(rendered, encoding="utf-8")
