"""Four instructed physical transmissions, decoded with the existing blind agreement receiver."""
import argparse
from pathlib import Path

import numpy as np

from engram.cartridge import atomic_write
from engram.paired_packets import paired_sidecar, readout
from source_memory.paired_send import CAL, blind_predict
from tools.active_send import save
from tools.paired_recall_inputs import load
from tools.paired_recall_page import SIDES, chrome_binary, click, download, open_day, page_url
from tools.reverse_audit_capture import acquire
from tools.simulated_nor_bench import require


DIRECTIONS = ("left", "right", "right", "left")
PROMPTS = {"请发送物理左": "left", "请发送物理右": "right"}


def collect(folder, session, plan):
    from playwright.sync_api import sync_playwright
    errors, observed = [], []
    with page_url() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=chrome_binary())
        page = open_day(browser, url, plan.audit_epoch, plan.audit_seed, errors)
        page.evaluate("([session, sides]) => { bench.watchMarkers(); startPhysicalProbes(session, sides); }",
                      [session, DIRECTIONS])
        for i, expected in enumerate(DIRECTIONS):
            prompt = page.locator("#prompt").text_content()
            require(PROMPTS.get(prompt) == expected, "wrong physical direction on screen")
            observed.append(PROMPTS[prompt])
            page.evaluate("ms => bench.advanceTo(ms)", 800 + 10400*i)
            require(page.locator("#actions button").all_text_contents() == ["开始发送"], "unexpected probe action")
            click(page, "#actions button")
        require(page.locator("#outcome").text_content() == "本场已完成" and page.locator("#key").is_hidden(),
                "probe transmission did not finish independently of recall confirmation")
        download(page, "#manifest", folder/"receiver/manifest.json")
        edges = page.evaluate("bench.edges")
        browser.close()
    require(not errors, "probe page failed")
    save(folder/"private/page-trace.json", dict(edges=edges))
    rows = load(folder/"receiver/manifest.json")["trials"]
    instructions = [dict(trial=r["trial"], physical=side) for r,side in zip(rows, observed)]
    save(folder/"instructions.json", instructions)
    acquire(folder, range(CAL+12, CAL+16), [SIDES.index(s) for s in observed],
            reverse=False, noise_seed=plan.noise_seed, even_bias=plan.even_bias, probe=True)


def classify(instructions, predictions, packets):
    trials = [r["trial"] for r in instructions]
    require([r["physical"] for r in instructions] == list(DIRECTIONS) and len(set(trials)) == 4,
            "wrong known-direction probe roster")
    require(trials == [r["trial"] for r in predictions["trials"]] == [p["trial_id"] for p in packets],
            "probe IDs or order differ")
    rows = []
    for cue, signal, pkt in zip(instructions, predictions["trials"], packets):
        label, status = readout(signal, "agreement")
        require((pkt["intent_label"], pkt["delivery_status"]) == (label, status), "probe packet disagrees with readings")
        rows.append(dict(**cue, readings=signal["readings"], decoded=label, status=status))
    labels = {r["decoded"] for r in rows}
    if any(r["status"] != "delivered" for r in rows):
        verdict = "indeterminate"
    elif len(labels) == 1:
        verdict = "unilateral_" + rows[0]["decoded"]
    else:
        verdict = "not_unilateral"
    return dict(verdict=verdict, probes=rows)


def decode(manifest, capture, output, stamp):
    with np.load(capture, allow_pickle=False) as samples:
        predictions = blind_predict(load(manifest), samples, agreement=True, test_count=4)
    ledger = paired_sidecar(predictions, "synthetic", stamp, "agreement", test_count=4)
    atomic_write(output/"packets.asend.jsonl", ledger)
    save(output/"predictions.json", predictions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("stamp")
    args = parser.parse_args()
    decode(args.manifest, args.capture, args.output, args.stamp)
