"""Collect the original and reverse physical transmissions for a single synthetic study."""
from array import array
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import numpy as np

from engram.cartridge import Recording, atomic_write, encode
from engram.paired_packets import paired_sidecar
from source_memory.paired_fixture import synthetic_capture
from source_memory.paired_send import CAL, LEADS, blind_predict, groups
from tools.active_send import TRAIN, save
from tools.paired_recall_inputs import load, pulse_intervals
from tools.paired_recall_page import (ROOT, SIDES, chrome_binary, click, collect_pages,
                                     download, open_day, page_url)
from tools.simulated_nor_bench import require


@dataclass(frozen=True)
class AuditSchedule:
    study_day: date
    study_seed: int
    recall_seed: int
    noise_seed: int
    audit_seed: int
    public: Path
    even_bias: int = 5

    @property
    def epoch(self):
        return int(datetime.combine(self.study_day, time(8), tzinfo=timezone.utc).timestamp())*1000

    @property
    def audit_epoch(self):
        return self.epoch + 86_400_000 + 70*60_000

    def packet_stamp(self, *, reverse):
        recall_day = self.study_day + timedelta(days=1)
        return recall_day.isoformat() + ("T09:30:00Z" if reverse else "T09:00:00Z")


INITIAL = AuditSchedule(date(2000, 1, 7), 78101, 78201, 78301, 78401, ROOT/"docs/paired-reverse-audit")
REPLICATION = AuditSchedule(date(2000, 1, 10), 79101, 79201, 79301, 79401, ROOT/"docs/paired-reverse-replication")
BUDGET = 4
PERIOD = 2600
SIGNALS = ("uv", "green_left", "green_right")
REVERSE = {"left": "right", "right": "left", None: None}


def intention(studied, number):
    # Underlying simulated memory, independent of the recorded confirmation.
    return SIDES.index(studied) ^ int((number-1) % 4 >= 2)


def verify_markers(log, edges, cap):
    batches = groups(cap["green_left"], cap["green_right"])
    require(len(edges) == 22*len(batches) == 22*len(log["trials"]), "optical count differs")
    spans = [[], []]
    for i, (row, (events, end)) in enumerate(zip(log["trials"], batches)):
        block = edges[22*i:22*(i+1)]
        for j in range(11):
            (on, state), (off, dark) = block[2*j:2*j+2]
            require(on % 4 == 0 and off-on == 252 and dark == "00", "optical width differs")
            if j:
                require(on-block[2*j-2][0] == 860, "optical interval differs")
            if j < 10:
                side = row["green_left"][j]
                require(state == ("10" if side else "01") and events[j] == (on//4, side), "wrong flash")
            else:
                require(state == "11" and end == on//4, "wrong optical end")
            for c in (0, 1):
                if state[c] == "1":
                    skew = int(c == 1 and j == 10)
                    spans[c].append((on//4+skew, off//4+skew))
    for name, expected in zip(SIGNALS[1:], spans):
        require(pulse_intervals(cap[name]) == expected, "marker differs from page")


def acquire(folder, row_numbers, bits, *, reverse, noise_seed, even_bias=5, probe=False):
    log = load(folder/"receiver/manifest.json")
    require(log["origin"] == "synthetic" and len(log["trials"]) == len(row_numbers) == len(bits),
            "invalid capture schedule")
    edges = load(folder/"private/page-trace.json")["edges"]
    pad = edges[0][0]//4 - 100
    require(pad >= 0, "capture begins after first flash")
    blocks = {k: [] for k in SIGNALS}
    for row, number, intended in zip(log["trials"], row_numbers, bits):
        test = number-CAL+1
        bias = even_bias if probe or (test > 0 and test % 2 == 0) else 0
        physical = intended ^ int(reverse)
        cap = synthetic_capture(dict(log, trials=[row]), [physical], missing=[0] if test == 12 else [],
                                seed=noise_seed+number, right_bias=bias)
        for name in SIGNALS:
            blocks[name].append(cap[name])
    cap = dict(session=log["session"], origin="synthetic", rate_hz=250, unit="uV", channels=LEADS)
    for name, pieces in blocks.items():
        values = np.concatenate(pieces)
        padding = ((pad, 0), (0, 0)) if values.ndim == 2 else (pad, 0)
        cap[name] = np.pad(values, padding)
    cap["sample"] = np.arange(len(cap["uv"]))
    verify_markers(log, edges, cap)
    np.savez_compressed(folder/"receiver/capture.npz", **cap)
    rec = Recording(0, "paired-recall:P8", 250, array("f", cap["uv"][:, LEADS.index("P8")]), [])
    atomic_write(folder/"blind/waveform.exo", encode(rec))


def collect_original(folder, plan):
    study, locations, words = collect_pages(folder, study_epoch=plan.epoch, study_seed=plan.study_seed,
                                           recall_seed=plan.recall_seed)
    require(study["completed_at"] == plan.epoch+24_000 and len(set(words)) == len(words) == 12, "wrong study day")
    save(folder/"private/prompts.json", words)
    bits = TRAIN.tolist()+[intention(locations[w], i) for i, w in enumerate(words, 1)]
    acquire(folder, range(CAL+12), bits, reverse=False, noise_seed=plan.noise_seed, even_bias=plan.even_bias)


def collect_checks(first, folder, selection, plan):
    from playwright.sync_api import sync_playwright
    study_file = first/"private/study.json"
    study = load(study_file)
    locations = {r["word"]: r["studied"] for r in study["items"]}
    words = load(first/"private/prompts.json")
    original = load(first/"receiver/manifest.json")
    schedule, numbers, bits = [], [], []
    for pick in selection:
        n = pick["number"]
        row = original["trials"][CAL+n-1]
        require(row["trial"] == pick["original_trial"], "selected item differs from roster")
        word = words[n-1]
        schedule.append(dict(word=word, green_left=row["green_left"]))
        numbers.append(CAL+n-1)
        bits.append(intention(locations[word], n))

    errors = []
    with page_url() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=chrome_binary())
        page = open_day(browser, url, plan.audit_epoch, plan.audit_seed, errors)
        page.locator("#restore").set_input_files(study_file)
        page.wait_for_function("!document.getElementById('recall').disabled")
        page.evaluate("([session, rows]) => {bench.watchMarkers(); startReverseAudit(session, rows)}",
                      [original["session"], schedule])
        for i, (pick, item, bit) in enumerate(zip(selection, schedule, bits)):
            require(page.locator("#prompt").text_content() == item["word"] and
                    "原来在左边吗" in page.locator("#guide").text_content(), "wrong reverse prompt")
            page.evaluate("ms => bench.advanceTo(ms)", 800+10400*i)
            click(page, "#actions button")
            require(page.locator("#actions button").all_text_contents() == ["左边","右边","无法确认"],
                    "missing independent confirmation")
            page.evaluate("ms => bench.advanceTo(ms)", 800+10400*i+9700)
            page.locator("#actions button").nth(2 if pick["number"] == 11 else bit).evaluate("el => el.click()")
        require(page.locator("#outcome").text_content() == "本场已完成", "reverse checks did not finish")
        download(page, "#manifest", folder/"receiver/manifest.json")
        download(page, "#key", folder/"private/key.json")
        edges = page.evaluate("bench.edges")
        browser.close()
    require(not errors, "reverse page failed")
    save(folder/"private/page-trace.json", dict(edges=edges))
    log = load(folder/"receiver/manifest.json")
    ids = [r["trial"] for r in log["trials"]]
    require(len(set(ids)) == len(ids) == BUDGET and
            set(ids).isdisjoint(r["trial"] for r in original["trials"]), "audit trial IDs not fresh")
    require([r["green_left"] for r in log["trials"]] == [p["green_left"] for p in schedule],
            "audit changed the physical stimulus sequence")
    save(folder/"links.json", [dict(p, audit_trial=t) for p, t in zip(selection, ids)])
    acquire(folder, numbers, bits, reverse=True, noise_seed=plan.noise_seed)


def calibration_and_checks(first, folder):
    original, audit = (load(p/"receiver/manifest.json") for p in (first, folder))
    with np.load(first/"receiver/capture.npz", allow_pickle=False) as a, np.load(
            folder/"receiver/capture.npz", allow_pickle=False) as b:
        for k in ("session", "origin", "rate_hz", "unit", "channels"):
            require(np.array_equal(a[k], b[k]), "incompatible original and audit acquisition")
        # Keep only the actual original calibration; the audit capture has its own leading dark period.
        cut = len(a["sample"])-12*PERIOD
        require(cut > 0 and len(groups(a["green_left"][:cut], a["green_right"][:cut])) == CAL,
                "wrong boundary for original calibration")
        cap = {k: b[k] for k in b.files if k not in SIGNALS}
        for k in SIGNALS:
            cap[k] = np.concatenate((a[k][:cut], b[k]))
        cap["sample"] = np.arange(len(cap["uv"]))
    save(folder/"receiver/decode-manifest.json", dict(audit, trials=original["trials"][:CAL]+audit["trials"]))
    np.savez_compressed(folder/"receiver/decode-capture.npz", **cap)


def receive_checks(manifest, capture, output, timestamp):
    # Blind process: one calibration and four newly transmitted tests, no placeholders or scoring inputs.
    with np.load(capture, allow_pickle=False) as cap:
        physical = blind_predict(load(manifest), cap, agreement=True, test_count=BUDGET)
    semantic = deepcopy(physical)
    for row in semantic["trials"]:
        row["decoded"] = REVERSE[row["decoded"]]
        for group in ("readings", "controls"):
            row[group] = {k: REVERSE[v] for k, v in row[group].items()}
    save(output/"physical.json", physical)
    save(output/"predictions.json", semantic)
    atomic_write(output/"packets.asend.jsonl", paired_sidecar(semantic, "synthetic", timestamp,
                                                             "agreement", test_count=BUDGET))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "capture", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--timestamp", default=INITIAL.packet_stamp(reverse=True))
    args = parser.parse_args()
    receive_checks(args.manifest, args.capture, args.output, args.timestamp)
