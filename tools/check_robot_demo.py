"""Exercise the static screen against the published, cold-only trace in Chromium."""
import argparse
from functools import partial
import gzip
from http.server import ThreadingHTTPServer
import json
from threading import Thread

from playwright.sync_api import sync_playwright

from tools.paired_recall_page import ROOT, QuietHandler, chrome_binary
from tools.simulated_nor_bench import require, save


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

    page.locator('#trials button').first.click()
    before = position()
    page.click('#flip')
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


def check_sam(browser, url):
    for width, en in [(390,False),(1280,True)]:
        page = browser.new_page(viewport={'width':width,'height':844}, reduced_motion='reduce',
                                is_mobile=not en, has_touch=not en)
        page.goto(url+('?lang=en' if en else '')+'#sam-storage',wait_until='networkidle')
        slider = page.locator('#sam-run')
        box = slider.bounding_box()
        require(box and 0 <= box['y'] <= 844-box['height'] and
                page.evaluate('document.body.scrollWidth <= innerWidth'), 'log controls outside viewport')
        require(page.title().startswith('sam') and page.inner_text('#sam-old')=='100 / 100'
                and page.inner_text('#sam-repair')=='4 / 4', 'wrong identity or log totals')
        slider.fill('102')
        require(page.inner_text('#sam-cmp')=='0 / 0' and
                ('Half the commit' if en else '只写了一半') in page.inner_text('#sam-read'), 'wrong cut')
        page.click('#sam-next')
        require(page.inner_text('#sam-position')=='103 / 108', 'next record unavailable')
        page.click('#sam-prev')
        require(page.inner_text('#sam-position')=='102 / 108', 'previous record unavailable')
        page.route('**/sam/runs.jsonl',lambda route: route.fulfill(status=200,body=b'bad'))
        page.reload(wait_until='networkidle')
        require(page.is_hidden('#sam-data') and page.is_enabled('#play'), 'log and replay were not isolated')
        page.close()


def check_cases(browser, url):
    base = ROOT / 'build/robot-cases'
    evidence = []
    errors = []
    for width, en in [(390, False), (1280, True)]:
        page = browser.new_page(viewport={'width': width, 'height': 844}, reduced_motion='reduce',
                                is_mobile=not en, has_touch=not en)
        page.on('pageerror', lambda e: errors.append(str(e)))
        # Catch even transient left/right commands before a whole-session rejection.
        page.add_init_script("""window.movements = [];
            new MutationObserver(changes => {
              for (const {target} of changes) if (target.id === 'walker') movements.push(target.style.left);
            }).observe(document, {subtree:true, attributes:true, attributeFilter:['style']});""")
        page.goto(url + ('?lang=en' if en else ''))
        page.wait_for_selector('#play:enabled')
        for row in json.loads((base/'audit.json').read_bytes()):
            case = row['case']
            served = ROOT / 'site/robot/cases' / case
            require(gzip.decompress((served/'archive.bin').read_bytes()) == (base/case/'archive.nor').read_bytes()
                    and (served/'seal.json').read_bytes() == (base/case/'seal.json').read_bytes(),
                    'published bank or seal differs')
            page.click('#' + ('interrupt' if case == 'interrupted' else case))
            page.wait_for_url('**/?case=' + case + ('&lang=en' if en else ''))
            page.wait_for_selector('#stage[data-mode=stop]' if case == 'conflict' else '#stage[data-mode=error]')
            require(page.evaluate('document.body.scrollWidth <= innerWidth'), 'layout overflow')
            power = json.loads((served/'power.json').read_bytes())
            require(page.inner_text('#minimum') == '≥ 5 s' and
                    page.inner_text('#elapsed') == f"{power['off_ns']/1e9:.9f} s" and
                    page.inner_text('#cmp').startswith(str(row['cmp_exit']) + ' · ') and
                    page.inner_text('#target') == row['target_sha256'] and
                    page.inner_text('#archive') == row['cold_sha256'], 'wrong receipt')
            require(page.inner_text('#study') == row.get('study_sha256', '—') and
                    page.inner_text('#session') == row.get('session', '—'), 'wrong session metadata')
            items = page.locator('#trials button')

            def position():
                return page.eval_on_selector('#walker', "el => el.style.left || '50%'")

            if case == 'conflict':
                require(items.count() == 12 and page.inner_text('#counter') == '10 / 12',
                        'did not open verified conflict')
                for i, action in enumerate(row['actions']):
                    before = position()
                    items.nth(i).click()
                    require(page.inner_text('#word') == action['word'], 'wrong cue')
                    if 'move' in action:
                        require(position() == {'left': '19%', 'right': '81%'}[action['move']], 'wrong move')
                    else:
                        require(position() == before and page.inner_text('#decision') ==
                                ('Cannot replay' if en else '不能回放'), 'stopped trial gave a direction')
                items.nth(8).click()
                before = position()
                items.nth(9).click()
                require(page.inner_text('#caption') == ('Conflicting readings' if en else '两组读数冲突')
                        and position() == before, 'conflict moved')
            else:
                before = '50%'
                reason = {'interrupted': ('场次已中断', 'Session interrupted'),
                          'torn': ('整片比对不一致', 'Image mismatch')}[case][en]
                require(page.inner_text('#decision') == reason and position() == before and not items.count()
                        and page.evaluate('movements.length === 0')
                        and all(page.is_disabled('#'+i) for i in ('play','story','next','previous','reset','flip')),
                        'invalid bank exposed actions or wrong rejection')
            evidence.append(dict(case=case, language=page.evaluate('document.documentElement.lang'),
                                 width=width, active_trial=page.inner_text('#counter'),
                                 before=before, after=position(), decision=page.inner_text('#decision'),
                                 caption=page.inner_text('#caption'), play_disabled=page.is_disabled('#play'),
                                 trial_buttons=items.count()))
        page.close()
    # Neither a forged duration nor a forged cmp outcome may authorize playback.
    for path, field, value in [('power.json', 'off_ns', 1), ('seal.json', 'cmp_exit', 0)]:
        page = browser.new_page()
        forged = json.loads((ROOT/'site/robot/cases/torn'/path).read_bytes())
        forged[field] = value
        page.route('**/'+path, lambda route: route.fulfill(json=forged))
        page.goto(url + '?case=torn')
        page.wait_for_selector('#stage[data-mode=error]')
        require(page.inner_text('#decision') == '档案校验失败' and page.is_disabled('#play') and
                not page.locator('#trials button').count(), 'tampered receipt accepted')
        page.close()
    require(not errors, str(errors))
    save(base/'browser.json', evidence)


def check_retry(browser, url):
    base = ROOT/'build/robot-single-retry'
    served = ROOT/'site/robot/cases/retry'
    require(gzip.decompress((base/'archive.bin').read_bytes()) == gzip.decompress((served/'archive.bin').read_bytes()),
            'retry cold archive differs')
    errors = []
    for width, en in [(390, False), (1280, True)]:
        page = browser.new_page(viewport={'width': width, 'height': 844}, reduced_motion='reduce',
                                is_mobile=not en, has_touch=not en)
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(url + '?case=conflict' + ('&lang=en' if en else ''))
        page.wait_for_selector('#stage[data-mode=stop]')
        old = page.locator('#trials button').all_inner_texts()
        session, study = (page.inner_text('#'+name) for name in ('session','study'))
        page.click('#retry')
        page.wait_for_selector('#stage[data-mode=left]')
        new = page.locator('#trials button').all_inner_texts()
        require(len(old) == len(new) == 12 and [i for i in range(12) if old[i] != new[i]] == [9]
                and session == page.inner_text('#session') and study == page.inner_text('#study'),
                'retry changed other cues or sessions')
        require(page.inner_text('#counter') == '10 / 12' and page.inner_text('#word') == '书包'
                and page.inner_text('#decision') == ('← Left' if en else '← 左边')
                and page.eval_on_selector('#walker', 'e => e.style.left') == '19%'
                and page.evaluate('document.body.scrollWidth <= innerWidth'), 'bad retry display')
        for i in (10, 11):
            page.locator('#trials button').nth(i).click()
            require(page.get_attribute('#stage','data-mode') == 'stop'
                    and page.eval_on_selector('#walker', 'e => e.style.left') == '19%', 'unexpected motion')
        page.click('#conflict')
        page.wait_for_selector('#stage[data-mode=stop]')
        require(page.locator('#trials button').all_inner_texts() == old, 'parent archive changed')
        page.close()
    require(not errors, str(errors))


def check_days(browser, url):
    base = ROOT/'build/robot-days'
    served = ROOT/'site/robot/cases/days'
    require(gzip.decompress((served/'archive.bin').read_bytes()) == (base/'3/archive.nor').read_bytes(),
            'final published bank differs from the third readback')
    days = json.loads((base/'replay.json').read_bytes())['days']
    errors = []
    for width, en in [(390, False), (1280, True)]:
        page = browser.new_page(viewport={'width': width, 'height': 844}, reduced_motion='reduce',
                                is_mobile=not en, has_touch=not en)
        page.on('pageerror', lambda e: errors.append(str(e)))
        link = url + '?case=days' + ('&lang=en' if en else '')
        page.goto(link)
        page.wait_for_selector('#play:enabled')
        require(page.inner_text('#word') == '台灯' and page.locator('#dates button').count() == 3
                and page.locator('#versions li').count() == 3 and page.evaluate('document.body.scrollWidth <= innerWidth'),
                'wrong initial example, receipts or layout')
        for item in days[0]['trials']:
            word = item['word']
            page.select_option('#cue', word)
            for n, d in enumerate(days):
                expected = next(r for r in d['trials'] if r['word'] == word)
                before = page.eval_on_selector('#walker', 'e => e.style.left')
                page.locator('#dates button').nth(n).click()
                require(page.inner_text('#session') == d['session'] and page.inner_text('#study') == d['study_sha256']
                        and page.inner_text('#word') == word and d['study_date'] in page.inner_text('#selectedDate')
                        and page.inner_text('#dates [aria-pressed=true] time') == d['study_date'],
                        'wrong date, cue or identifiers')
                mode = page.get_attribute('#stage', 'data-mode')
                after = page.eval_on_selector('#walker', 'e => e.style.left')
                require(mode == expected.get('move','stop') and after == {'left':'19%', 'right':'81%'}.get(mode,before),
                        'wrong day-specific action or fallback motion')
        page.select_option('#cue', '相机')
        page.locator('#dates button').nth(1).click()
        page.reload()
        page.wait_for_selector('#stage[data-mode=stop]')
        require(page.inner_text('#word') == '相机' and page.inner_text('#session') == days[1]['session']
                and page.inner_text('#caption') == ('Signal missing' if en else '信号缺失'),
                'lost the exact selection on reload')
        page.click('#flip')
        page.wait_for_selector('#reset:enabled')
        require(page.is_disabled('#cue') and page.locator('#dates button:enabled').count() == 0,
                'flip left cross-day navigation enabled')
        page.click('#reset')
        page.wait_for_selector('#stage[data-mode=stop]')
        for bad in ('&date=2000-02-06', '&word=unknown', '&date=2000-02-05&date=2000-02-09'):
            page.goto(link + bad)
            page.wait_for_selector('#stage[data-mode=error]')
            require(page.is_disabled('#play') and page.locator('#trials button').count() == 0 and
                    page.inner_text('#decision') == ('Date or item not found' if en else '查不到这个日期或物品'),
                    'invalid query fell back to a different day')
        page.close()
    require(not errors, str(errors))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--town', action='store_true')
    mode.add_argument('--handoff', action='store_true')
    mode.add_argument('--room', action='store_true')
    mode.add_argument('--sam', action='store_true')
    mode.add_argument('--cases', action='store_true')
    mode.add_argument('--retry', action='store_true')
    mode.add_argument('--days', action='store_true')
    mode.add_argument('--recovery', action='store_true')
    mode.add_argument('--banks', action='store_true')
    args = parser.parse_args()
    handler = partial(QuietHandler, directory=str(ROOT / 'site'))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as pw:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            browser = pw.chromium.launch(headless=True, executable_path=chrome_binary())
            if args.town:
                from tools.check_sam_town import check_town as run
            elif args.handoff:
                from tools.check_sam_handoff import check_handoff as run
            elif args.room:
                from tools.check_sam_room import check_room as run
            elif args.sam:
                run = check_sam
            elif args.recovery:
                from tools.check_robot_recovery import check_recovery as run
            elif args.banks:
                from tools.check_robot_banks import check_banks as run
            else:
                run = check_days if args.days else check_retry if args.retry else check_cases if args.cases else check
            run(browser, f'http://127.0.0.1:{server.server_port}/robot/')
            browser.close()
        finally:
            server.shutdown()
            thread.join()
    print('Robot UI: town, room history, damaged inputs and both endings verified' if args.town else
          'Robot UI: sealed relay routes and stop controls verified in both languages' if args.handoff else
          'Robot UI: all room queries, rotation and receipt failures verified in both languages' if args.room else
          'Robot UI: sam storage log and direct navigation verified in both languages' if args.sam else
          'Robot UI: recovery, 36 old and 48 restored lookups, failed reads and receipts verified in both languages'
          if args.recovery else 'Robot UI: 48 cross-chip lookups, reload, missing and damaged slots verified in both languages'
          if args.banks else 'Robot UI: 36 date/cue pairs, reload, copy damage and missing lookups verified in both languages'
          if args.days else 'Robot UI: one resend, unchanged neighbors and preserved conflict verified' if args.retry else
          'Robot UI: three cold cases and altered receipts verified' if args.cases else
          'Robot UI: original trials, bit flip, reset and corrupt download verified')
