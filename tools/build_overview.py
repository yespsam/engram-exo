"""Refresh the static overview from published study results, without running any experiment."""
import argparse
from base64 import b64encode
from html import escape
import json
from pathlib import Path
import re
import struct
import zlib

from tools.overview_language import localized

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PAGE = ROOT / "site/index.html"
REPO = "https://github.com/yespsam/engram-exo"
BATCHES = ("initial", "replication")
GROUPS = {"pass": "通过", "fail": "未通过", "wait": "待设备"}
BENCH_REV = "4e50173d303f9b6bc8e3437f8964dded97bd15ae"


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


def row(title, review, metrics, body, doc, result, revision, *, result_label="结果 JSON", extra=None):
    base = f"{REPO}/blob/{revision}/docs/"
    links = [("研究文档", base + doc), (result_label, base + result), ("提交记录", f"{REPO}/commit/{revision}")]
    if extra:
        links.append(extra)
    anchors = "".join(f'<a href="{escape(url)}" aria-label="{escape(title)} · {label}">{label}</a>'
                      for label, url in links)
    figures = "".join(f'<div><dt>{escape(label)}</dt><dd>{escape(str(value))}</dd></div>'
                      for label, value in metrics)
    return (f'<article class="record"><h4>{escape(title)}</h4><span class="review">{escape(review)}</span>'
            f'<dl class="metrics">{figures}</dl><details><summary>原因与证据</summary><p>{body}</p>'
            f'<div class="evidence">{anchors}</div></details></article>')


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
    groups = {
        "pass": [
            row("软件冷归档恢复", capture(r"四周交付均\*\*([^*]+)\*\*", status),
                [("逐字段恢复的历史包", f"{historical:,}")],
                f'写进程退出后，新进程从文件 SPI 恢复 <strong>{historical:,}</strong> 个历史包和 '
                f'<strong>{cold["paired_synthetic"]["packets"]:,}</strong> 个合成包，逐字段和整片字节均相符。',
                "ACTIVE_SEND_ARCHIVE.md", cold_path, cold_revision),
            row("归档中的经历认领", review("归档中的记忆归属"),
                list(zip(("初测 · 认领 / 自有事件", "复验"), own_rates)),
                "完整归档中自有事件认领数为" + values(*own_rates) +
                "。互换档案后，回答随内容改变。撤去独立来源关联后，具名原主人不可判定。",
                "ARCHIVE_OWNERSHIP_RESULTS.md", owners_path, "5349405b227675d0f46e7d47f2c0fcdfb86f141a"),
            row("模拟断电台架", review("文件 SPI 模拟断电台架"),
                [("符合预定条件的模拟场景", len(bench["scenarios"]))],
                f'<strong>{len(bench["scenarios"])}</strong> 个场景符合预定条件。正常断电后整片相同，'
                "中途断电的残缺镜像被拒读。断电后数据保留是模型设定，不是对真实芯片的测量。",
                "SIMULATED_NOR_BENCH.md", bench_path, BENCH_REV),
        ],
        "fail": [
            row("事件与感受绑定", review("事件与感受记录的绑定"),
                [("初测 · 感受相反", errors[0]), ("原定上限", cap)],
                "打乱配对后，在事件答对且给出感受的访问中，感受相反的比例为" + values(*errors) +
                f"。两批均超过原定 <strong>{cap}</strong> 上限。逐条核对显示，通道已经传错本次访问的感受槽位。",
                "EVENT_AFFECT_BINDING_RESULTS.md", affect_path, "62bbb52ae2a5480a928ef1d411b58ddf4107ab50",
                extra=("错绑归因", f"{REPO}/blob/{attr_revision}/docs/EVENT_AFFECT_BINDING_ATTRIBUTION.md")),
            row("归属与感受联合测试", review("同一份冷归档中的经历认领与感受"),
                list(zip(("初测 · 认领改变", "复验"), interference)),
                "原门槛要求打乱感受后认领逐题不变。发生变化的认领答案为" + values(*interference) +
                f"。感受与事件字段共用 <strong>{budget}</strong> 次复测预算，这些变化都发生在事件字段的复测选择改变之处。"
                f"初测缺失档保留位置的感受相反率为 <strong>{missing}</strong>，超过原定 <strong>{fidelity_cap}</strong> 保真上限。",
                "JOINT_HANDOFF_RESULTS.md", joint_path, "4250e13beea4982d99aa64cdb4767a9cba0156fc"),
        ],
        "wait": [
            row(f"实体 {model} 断电逐字节比对", pending(f"实体 {model} 断电后逐字节比对"),
                [("待实测的整片容量", f'{bench["capacity_bytes"] // (1024 * 1024)} MiB')],
                "待专用芯片、转接板和 SPI 主机到位，才能断开全部供电并逐字节比对。目前只有软件台架记录。",
                "NOR_BENCH.md", bench_path, BENCH_REV, result_label="模拟参照 JSON"),
            row("同一人的隔日回忆与实时主动发送", pending("同一人的隔日回忆与实时主动发送"),
                [("现有回放中的记忆回忆试次", replay["memory_recall_trials"])],
                "待同步采集设备及经授权的实采场次。现有 JSON 记录了公开通信数据的回放，尚无同一试次的隔日回忆实采结果。",
                "PAIRED_MEMORY.md", replay_path, "1dc35817d65c927a184d742211b02dc594780feb", result_label="回放参照 JSON"),
        ],
    }
    return "\n".join(f'      <section class="group" data-group="{key}" aria-labelledby="group-{key}">\n'
                     f'        <h3 id="group-{key}">{GROUPS[key]}</h3><div>\n        '
                     + "\n        ".join(rows) + "\n        </div>\n      </section>"
                     for key, rows in groups.items())


def digest_image(digest):
    """Encode the 256 published SHA bits as a 16×16 monochrome PNG."""
    raw = bytes.fromhex(digest)
    rows = b"".join(b"\0" + raw[i:i+2] for i in range(0, len(raw), 2))

    def chunk(kind, payload):
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload)))

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 1, 0, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + b64encode(png).decode("ascii")


def build_fly_trace():
    # Show a fixed subject by study order, regardless of its outcome.
    root = DOCS / "odor-walk-handoff/initial"
    ledger = DOCS / "odor-heading/initial/blind.jsonl"
    refs = map(json.loads, (root / "references.jsonl").read_text().splitlines())
    token = next(r["token"] for r in refs if (r["pair"], r["target"], r["arm"]) == (0, 0, "own"))
    record = next(r for r in map(json.loads, ledger.read_text().splitlines()) if r["token"] == token)
    strips = []
    for label, key in (("原规则", "baseline"), ("候选规则", "candidate")):
        runs = record[key]
        assert sum(n for _, n in runs) == 900
        high_frames = sum(n for side, n in runs if side == 2)
        segments = "".join(f'<i class="side-{side}" data-frames="{n}" style="flex-grow:{n}"></i>'
                           for side, n in runs)
        strips.append(f'<div class="fly-strip"><span>{label}</span><div class="fly-runs" role="img" '
                      f'aria-label="{label}，高奖励侧占时 {high_frames / 900:.1%}">{segments}</div></div>')
    return f'''<figure class="fly-trace"><figcaption>一只虚拟果蝇的首分钟</figcaption>
        <p>初测第一对 · 气味 A · 自己档。薄荷绿表示靠近高奖励侧，沙色表示靠近低奖励侧。</p>
        {"".join(strips)}
        </figure>'''


def build_fly():
    status = (DOCS / "STATUS.md").read_text(encoding="utf-8")
    section = status.split("## 虚拟果蝇探索方向持续性 · ", 1)[1].split("\n## ", 1)[0]
    review = escape(section.splitlines()[0])
    stage = escape(capture(r"^实验阶段：(.+)$", section))
    note = escape(capture(r"^实验摘要：(.+)$", section))
    score = data("odor-heading/score.json")
    base = f"{REPO}/blob/24bc31050455d6be0dfc51e07973a1772724ff0a/docs"
    if score["adopt"] or any(score["batches"][b]["passed"] for b in BATCHES):
        raise ValueError("review the fly summary against the adoption decision")
    samples = []
    for label, batch in (("初测", "initial"), ("复验", "replication")):
        for variant, key in (("原规则", "baseline"), ("候选", "candidate")):
            samples.append((f"{label} · {variant}", score["batches"][batch][key]))
    samples.append(("真实单蝇参照", score["observed"]))
    rows = "".join(f'<tr><th scope="row">{label}</th><td>{s["occupancy"]:.1%}</td>'
                   f'<td>{s["switches_mean"]:.2f}</td></tr>' for label, s in samples)
    return f'''      <div class="fly-columns">
        <article class="fly-current"><div class="fly-state"><strong>{stage}</strong><span>{review}</span></div>
          <h3>探索方向持续性</h3><p>{note}</p>
          <div class="evidence"><a href="{base}/ODOR_HEADING_RESULTS.md">两批结果 ↗</a>
            <a href="{base}/odor-heading/score.json">评分 JSON ↗</a>
            <a href="{base}/ODOR_HEADING_PROTOCOL.md">运行前协议 ↗</a>
            <a href="{base}/odor-heading/receipts.json">封存回执 ↗</a></div>
        </article>
        <div class="fly-baseline"><table><caption>自己档与真实单蝇 · 首分钟</caption>
          <thead><tr><th scope="col">来源</th><th scope="col">高奖励侧占时</th><th scope="col">平均换边次数</th></tr></thead>
          <tbody>{rows}</tbody></table>
          <div class="evidence"><a href="{base}/ODOR_WALK_HANDOFF_RESULTS.md">冷归档交接 ↗</a>
            <a href="{base}/ODOR_WALK_BOUT_RESULTS.md">逐帧图与实测对照 ↗</a></div>
        </div>
      </div>
      {build_fly_trace()}'''


def build_seed_study():
    batches = data("fly-choice-seeds/score.json")["batches"]
    review = capture(r"^## 公众果蝇模型的跨种子配对实验 · (.+)$", (DOCS / "STATUS.md").read_text())
    base = f"{REPO}/blob/aea9eec8ccbb47b4bbd38ec3301a52da8541b409/docs"
    rows = []
    for key, label in (("positive", "清空组更多"), ("atLeastFive", "其中至少多选 5 次"),
                       ("tied", "两组一样多"), ("negative", "清空组更少")):
        cells = "".join(f"<td>{fraction(batches[b][key], batches[b]['seeds'])}</td>" for b in BATCHES)
        rows.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    return f'''      <section class="community-pair seed-study" id="seed-study" aria-labelledby="seed-study-title">
        <h3 id="seed-study-title">清空记录和换一份记录，哪种更常选 A？</h3>
        <p>项目组在两批新种子上做了同一项模拟。换来的记录比较偏爱 B，清空后选择更接近一半。</p>
        <table><caption>各结果出现的种子数 / 本批全部种子</caption>
          <thead><tr><th scope="col">每个种子比什么</th><th scope="col">第一批</th><th scope="col">第二批</th></tr></thead>
          <tbody>{''.join(rows)}</tbody></table>
        <p>打平的种子里，两份学习记录的偏好也有差别，只是这次测试的每道题都得到了相同选择。</p>
        <div class="community-links"><a href="{base}/FLY_CHOICE_SEEDS_RESULTS.md">两批报告与原始账本 ↗</a>
          <a href="{base}/fly-choice-seeds/score.json">评分 JSON ↗</a><span>{escape(review)}</span></div>
      </section>'''


def build_bench():
    report = data("simulated-nor-bench-results.json")
    cases = {item["scenario"]: item for item in report["scenarios"]}
    original, copy = cases["EXO1-normal"], cases["EXO1-bitflip"]
    if not (original["write"]["exit"] == original["blank_exit"] == original["cmp_exit"] == original["reader"]["exit"] == 0
            and original["target_sha256"] == original["image_sha256"] == copy["target_sha256"]
            and original["off_ns"] == original["power"]["off_ns"] >= 5_000_000_000
            and original["power"]["off_transfer_refused"]
            and original["power"]["power_on_jedec"] == original["jedec"]
            and copy["off_inherited_from"] == original["scenario"] and copy["xor_mask"] in (1, 2, 4, 8, 16, 32, 64, 128)
            and copy["image_sha256"] != original["image_sha256"] and copy["cmp_exit"] != 0
            and copy["reader"]["exit"] != 0 and copy["reader"]["stdout_bytes"] == 0):
        raise ValueError("EXO1 playback no longer matches the published scenarios")
    seconds = f'{original["off_ns"] / 1e9:.6f}'
    base = f"{REPO}/blob/{BENCH_REV}/docs/"

    def lane(kind, title, result):
        return f'''<div class="lane {kind}">
              <h3>{title}</h3>
              <div class="chip-field">
                <div class="package" aria-hidden="true"><div class="die"><b>EXO1</b><i class="memory-array"></i></div></div>
              </div>
              <strong class="verdict">{result}</strong>
            </div>'''

    def fingerprint(title, item, detail):
        digest = item["image_sha256"]
        return f'''<div class="fingerprint"><span>{title}</span>
              <code class="hash"><i aria-hidden="true" style="--digest:url({digest_image(digest)})"></i>{digest}</code>
              <small class="readout">{detail}</small></div>'''

    good = lane("intact", "原始冷读件", "整片比对一致")
    bad = lane("flipped", "翻位副本", "读端拒读 · 无输出")
    cmp = fingerprint("原始冷读件", original, f'cmp = {original["cmp_exit"]}')
    refusal = fingerprint("翻位副本", copy, f'退出 {copy["reader"]["exit"]} / stdout {copy["reader"]["stdout_bytes"]} B')
    return f'''        <section class="bench" aria-labelledby="bench-title" data-stage="3" data-off-ns="{original["off_ns"]}">
          <h3 id="bench-title" class="sr-only">EXO1 断电回放</h3>
          <div class="bench-screen">
            <div class="lanes">{good}{bad}</div>
          </div>
          <ol class="steps" aria-label="模拟台架回放步骤">
            <li>写入镜像</li><li>断电 ≥ {original["off_ns"] // 10**9} s</li><li>重新上电</li><li>整片比对</li>
          </ol>
          <div class="playbar"><span class="stage-text" role="status">冷读完成 · 断电时长</span>
            <span class="clock" aria-label="记录的模拟断电时长">{seconds} s</span>
          </div>
          <div class="play-controls" hidden><button type="button" class="play-toggle">暂停</button><button type="button" class="replay">重播</button></div>
          <details class="bench-details disclosure">
            <summary>校验详情</summary>
            <div class="instrument-id"><span>FILE SPI / {escape(report["device"].split("-")[0])}</span><span>JEDEC {escape(original["jedec"])}</span></div>
            {cmp}{refusal}
            <p class="plot-key">图案为 SHA-256 摘要位图 · 副本翻转字节偏移 {copy["flip_offset"]} 的一位</p>
            <div class="evidence"><a href="{base}SIMULATED_NOR_BENCH.md">台架记录 ↗</a><a href="{base}simulated-nor-bench-results.json">逐场 JSON ↗</a></div>
          </details>
        </section>'''


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the bench or evidence cards need a refresh")
    args = parser.parse_args()
    page = Path(__file__).with_name("overview_template.html").read_text(encoding="utf-8")
    rendered = page
    for name, build in (("bench", build_bench), ("fly", build_fly), ("seed-study", build_seed_study), ("evidence", build_board)):
        start, end = f"<!-- {name}:begin -->\n", f"\n      <!-- {name}:end -->"
        if rendered.count(start) != 1 or rendered.count(end) != 1:
            parser.error(f"missing or duplicate {name} markers in site/index.html")
        before, rest = rendered.split(start)
        _, after = rest.split(end)
        rendered = before + start + build() + end + after
    for en, path in ((False, PAGE), (True, PAGE.with_name("en.html"))):
        version = localized(rendered, en)
        if path.exists() and path.read_text(encoding="utf-8") == version:
            continue
        if args.check:
            parser.exit(1, f"{path.name} differs from the published sources\n")
        path.write_text(version, encoding="utf-8")
