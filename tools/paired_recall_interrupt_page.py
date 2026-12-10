"""Collect two interrupted exports from the real paired-send page in isolated Chromium profiles."""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen

from tools.active_send import save
from tools.paired_packet_demo import digest
from tools.paired_recall_page import (INTERVAL_MS, begin_recall, chrome_binary, click, download,
                                     learn_day, load_page, page_url)
from tools.simulated_nor_bench import require

SEEDS = {"escape": 75101, "background": 75201}


def wait_for(read):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        value = read()
        if value:
            return value
        time.sleep(.05)
    raise RuntimeError("Timed out waiting for Chromium")


@contextmanager
def chromium(binary):
    # A persistent default context survives disconnecting Playwright's focus emulation.
    with TemporaryDirectory() as profile:
        port_file = Path(profile)/"DevToolsActivePort"
        cmd = [binary, "--headless=new", "--disable-dev-shm-usage", "--remote-debugging-address=127.0.0.1",
               "--remote-debugging-port=0", "--user-data-dir="+profile, "--no-first-run",
               "--no-default-browser-check", "about:blank"]
        with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
            try:
                port = wait_for(lambda: port_file.read_text().splitlines() if port_file.is_file() else None)
                yield "http://127.0.0.1:"+port[0]
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()


def chrome_request(endpoint, route):
    with urlopen(endpoint+route, timeout=5) as reply:
        return reply.read()


def target_id(page):
    session = page.context.new_cdp_session(page)
    try:
        return session.send("Target.getTargetInfo")["targetInfo"]["targetId"]
    finally:
        session.detach()


def switch_away(pw, browser, endpoint, day, other):
    target, spare = target_id(day), target_id(other)
    browser.close()  # disconnect from externally launched Chrome; keep both real tabs alive

    def activate(tab):
        require(chrome_request(endpoint, "/json/activate/"+tab) == b"Target activated", "tab activation failed")

    def title_is(title):
        tabs = json.loads(chrome_request(endpoint, "/json/list"))
        return any(t["id"] == target and t["title"] == title for t in tabs)

    activate(spare)
    wait_for(lambda: title_is("audit-hidden"))
    activate(target)
    wait_for(lambda: title_is("audit-returned"))
    browser = pw.chromium.connect_over_cdp(endpoint)
    day, = [p for p in browser.contexts[0].pages if target_id(p) == target]
    return browser, day


def start_partial_send(day):
    for i in range(50):
        if i < 48:
            require(day.locator("#prompt").text_content() == ("请发送「是」" if i < 24 else "请发送「否」"),
                    "unexpected calibration prompt")
        day.evaluate("ms => bench.advanceTo(ms)", 800+10400*i)
        click(day, "#actions button")
        if i >= 48:
            day.evaluate("ms => bench.advanceTo(ms)", 800+10400*i+9700)
            day.locator("#actions button").nth(i-48).evaluate("el => el.click()")
    day.evaluate("""() => {
        bench.advanceTo(520800);
        const timer = window.setTimeout;
        window.setTimeout = (fn, ms, ...args) => {
            if (ms === 250 && document.querySelector('#markers i.lit')) {
                window.setTimeout = timer;
                bench.release = () => timer(fn, ms, ...args);
                return;
            }
            return timer(fn, ms, ...args);
        };
        bench.events = [];
        document.addEventListener('keydown', e => {
            if (e.key === 'Escape') bench.events.push([e.key, e.isTrusted, document.hidden]);
        });
        document.addEventListener('visibilitychange', e => {
            bench.events.push([e.type, e.isTrusted, document.hidden]);
            document.title = document.hidden ? 'audit-hidden' : 'audit-returned';
        });
    }""")
    click(day, "#actions button")
    return day.evaluate("""() => {
        if (!bench.release) throw Error('first flash was not held');
        bench.advanceTo(performance.now()+128);
        return {progress: document.querySelector('#progress').textContent, hidden: document.hidden,
                buttons: document.querySelectorAll('#actions button').length,
                lit: document.querySelectorAll('#markers i.lit').length, time_ms: performance.now(),
                status: JSON.parse(sessionStorage.getItem('exo-paired-send/1/last')).status};
    }""")


def export_pair(day, folder):
    download(day, "#manifest", folder/"manifest.json")
    download(day, "#key", folder/"private/key.json")


def record(base, case, pw, url, endpoint):
    browser = pw.chromium.connect_over_cdp(endpoint)
    errors = []
    study_path = base/"private/study.json"
    study, _ = learn_day(browser, url, study_path, errors)
    day = load_page(browser.contexts[0], url, study["completed_at"]+INTERVAL_MS, SEEDS[case], errors)
    if case == "background":
        with day.expect_popup() as opened:
            day.evaluate("window.open('about:blank','_blank'); undefined")
        spare = opened.value
        day.bring_to_front()
    begin_recall(day, study_path, digest(study_path))
    before = start_partial_send(day)
    if case == "escape":
        day.keyboard.press("Escape")
    else:
        browser, day = switch_away(pw, browser, endpoint, day, spare)
        day.on("pageerror", lambda e: errors.append(str(e)))
    day.evaluate("bench.release()")
    observation = day.evaluate("""() => ({
        outcome: document.querySelector('#outcome').textContent,
        status: JSON.parse(sessionStorage.getItem('exo-paired-send/1/last')).status,
        events: bench.events, edges: bench.edges})""")
    export_pair(day, base)
    day.reload()
    export_pair(day, base/"restored")
    save(base/"observation.json", dict(before=before, **observation,
         restored_outcome=day.locator("#outcome").text_content(), page_errors=errors))
    browser.close()


def run_pages(base):
    from playwright.sync_api import sync_playwright
    with page_url() as url, sync_playwright() as pw:
        binary = chrome_binary() or pw.chromium.executable_path
        for case in SEEDS:
            with chromium(binary) as endpoint:
                record(base/case, case, pw, url, endpoint)
