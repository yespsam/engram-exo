"""Drive the unmodified paired-send study and recall pages with one synthetic participant."""
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
from threading import Thread

from tools.active_send import save
from tools.paired_packet_demo import digest
from tools.simulated_nor_bench import require

ROOT = Path(__file__).resolve().parents[1]
STUDY_EPOCH = 946713600000  # 2000-01-01 08:00:00 UTC
INTERVAL_MS = 87_300_000
SIDES = ("left", "right")


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextmanager
def page_url():
    handler = partial(QuietHandler, directory=str(ROOT/"source_memory/ui"))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/paired-send.html"
        finally:
            server.shutdown()
            thread.join()


def open_day(browser, url, epoch, seed, errors):
    context = browser.new_context(accept_downloads=True)
    return load_page(context, url, epoch, seed, errors)


def load_page(context, url, epoch, seed, errors):
    clock = Path(__file__).with_name("paired_recall_clock.js").read_text()
    context.add_init_script(f"({clock})({json.dumps(dict(epoch=epoch, seed=seed))})")
    page = context.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    return page


def click(page, selector):
    page.locator(selector).evaluate("el => el.click()")


def download(page, button, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with page.expect_download() as event:
        click(page, button)
    event.value.save_as(dest)


def chrome_binary():
    executable = os.environ.get("CHROME_BIN") or shutil.which("google-chrome") or shutil.which("chromium")
    mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    return executable or (str(mac) if mac.exists() else None)


def learn_day(browser, url, study_path, errors, *, epoch=STUDY_EPOCH, seed=74101):
    day = open_day(browser, url, epoch, seed, errors)
    click(day, "#learn")
    observed = {}
    for i in range(12):
        words = [day.locator(f"#{side}-item").text_content() for side in SIDES]
        require(sum(bool(w) for w in words) == 1, "expected one visible study word")
        side = int(bool(words[1]))
        observed[words[side]] = SIDES[side]
        day.evaluate("ms => bench.advanceTo(ms)", (i+1)*2000)
        click(day, "#study-next")
    download(day, "#save-study", study_path)
    study = json.loads(study_path.read_bytes())
    require(len(observed) == 12 and list(observed.values()).count("left") == 6
            and observed == {r["word"]: r["studied"] for r in study["items"]}, "study display/export mismatch")
    day.context.close()
    return study, observed


def begin_recall(day, study_path, study_pin):
    day.locator("#restore").set_input_files(study_path)
    day.wait_for_function("!document.getElementById('recall').disabled")
    require(digest(study_path) == study_pin, "study file changed while loading")
    day.evaluate("""() => { const s = document.getElementById('origin');
        s.add(new Option('合成台架','synthetic')); s.value='synthetic'; bench.watchMarkers(); }""")
    click(day, "#recall")


def collect_pages(base, *, study_epoch=STUDY_EPOCH, study_seed=74101, recall_seed=74201):
    from playwright.sync_api import sync_playwright
    study_path, key_path = (base/"private"/name for name in ("study.json", "key.json"))
    manifest_path = base/"receiver/manifest.json"
    errors = []
    with page_url() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=chrome_binary())
        study, observed = learn_day(browser, url, study_path, errors, epoch=study_epoch, seed=study_seed)
        study_pin = digest(study_path)
        day = open_day(browser, url, study["completed_at"]+INTERVAL_MS, recall_seed, errors)
        begin_recall(day, study_path, study_pin)
        calibration, words = [], []
        for i in range(60):
            prompt = day.locator("#prompt").text_content()
            if i < 48:
                require(prompt == ("请发送「是」" if i < 24 else "请发送「否」"), "calibration prompt differs")
                calibration.append(prompt)
            else:
                require(prompt in observed, "unknown test word")
                words.append(prompt)
            day.evaluate("ms => bench.advanceTo(ms)", 800+10400*i)
            require(day.locator("#actions button").all_text_contents() == ["开始发送"], "unexpected send controls")
            click(day, "#actions button")
            if i >= 48:
                require(day.locator("#actions button").all_text_contents() == ["左边","右边","无法确认"],
                        "invalid post-send choices")
                j = i-48
                intended = SIDES.index(observed[prompt]) ^ int(j % 4 >= 2)
                day.evaluate("ms => bench.advanceTo(ms)", 800+10400*i+9700)
                day.locator("#actions button").nth(2 if j == 10 else intended).evaluate("el => el.click()")
        require(day.locator("#outcome").text_content() == "本场已完成", "page did not finish")
        edges = day.evaluate("bench.edges")
        download(day, "#manifest", manifest_path)
        download(day, "#key", key_path)
        browser.close()
    require(not errors, f"browser reported errors: {errors}")
    save(base/"private/page-trace.json", dict(study_sha256=study_pin, calibration=calibration, edges=edges))
    return study, observed, words


def run_pages(base, **schedule):
    study, observed, words = collect_pages(base, **schedule)
    key = json.loads((base/"private/key.json").read_bytes())
    manifest = json.loads((base/"receiver/manifest.json").read_bytes())
    require(study["study_id"] == key["study_id"] and key["studied_at"] == study["completed_at"]
            and key["started_at"]-key["studied_at"] == INTERVAL_MS, "study or next-day interval differs")
    require([r["word"] for r in key["trials"]] == words and set(words) == set(observed), "recall order differs")
    require([r["trial"] for r in manifest["trials"][48:]] == [r["trial"] for r in key["trials"]],
            "blind trials and independent reports disagree")
    for i, row in enumerate(key["trials"]):
        require(row["studied"] == observed[row["word"]] and row["report_ms"] > row["send_end_ms"]
                and row["feedback_ms"] is None, "report timing or studied position differs")
