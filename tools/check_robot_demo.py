"""Exercise the static screen against the published, cold-only trace in Chromium."""
from functools import partial
import gzip
from http.server import ThreadingHTTPServer
import json
from threading import Thread

from playwright.sync_api import sync_playwright

from tools.paired_recall_page import ROOT, QuietHandler, chrome_binary
from tools.simulated_nor_bench import require


def check(browser, url):
    raw = (ROOT / 'site/robot/archive.bin').read_bytes()
    require(gzip.decompress(raw) == (ROOT / 'build/robot-demo/archive.nor').read_bytes(),
            'published archive differs from cold read')
    trace = json.loads((ROOT / 'build/robot-demo/replay.json').read_bytes())
    page = browser.new_page(viewport={'width': 390, 'height': 844}, reduced_motion='reduce')
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(url)
    page.wait_for_selector('#play:enabled')
    require(page.evaluate('document.body.scrollWidth <= innerWidth'), 'mobile overflow')
    require(page.inner_text('#archive') == trace['archive_sha256'] and
            page.inner_text('#study') == trace['study_sha256'] and
            page.inner_text('#session') == trace['session'], 'wrong receipt displayed')

    def position():
        return page.eval_on_selector('#walker', 'el => el.style.left')

    for i, row in enumerate(trace['trials']):
        before = position()
        page.locator('#trials button').nth(i).click()
        require(page.inner_text('#word') == row['word'], 'wrong item displayed')
        if 'move' in row:
            side = row['move']
            require(position() == {'left': '19%', 'right': '81%'}[side] and
                    {'left': '左边', 'right': '右边'}[side] in page.inner_text('#decision'), 'wrong motion')
        else:
            require(position() == before and page.inner_text('#decision') == '不能回放', 'stop moved')

    for case in ('flip', 'conflict', 'interrupt'):
        page.locator('#trials button').first.click()
        before = position()
        page.click('#' + case)
        page.wait_for_selector('#reset:enabled')
        require(position() == before and page.is_disabled('#play') and
                page.inner_text('#word') == '不能回放', 'fault did not lock replay')
        page.click('#reset')
        page.wait_for_selector('#play:enabled')
    # Change an actual byte of the served cold image before the first trial.
    broken = bytearray(gzip.decompress(raw))
    broken[4096] ^= 1
    page.route('**/archive.bin', lambda route: route.fulfill(body=gzip.compress(broken)))
    page.reload()
    page.wait_for_selector('#stage[data-mode=error]')
    require(page.is_disabled('#play') and not page.locator('#trials button').count()
            and page.inner_text('#word') == '不能回放' and not errors, 'bad bank exposed actions')
    page.close()


if __name__ == '__main__':
    handler = partial(QuietHandler, directory=str(ROOT / 'site'))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as pw:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            browser = pw.chromium.launch(headless=True, executable_path=chrome_binary())
            check(browser, f'http://127.0.0.1:{server.server_port}/robot/')
            browser.close()
        finally:
            server.shutdown()
            thread.join()
    print('Robot UI: 12 trials, three stop controls and a corrupt download verified')
