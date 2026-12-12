"""Check both phases in the published bilingual screen, without serving any experiment files."""
import gzip
from tools.paired_recall_inputs import load
from tools.paired_recall_page import ROOT
from tools.simulated_nor_bench import require


def check_recovery(browser, url):
    out = ROOT/'build/robot-recovery'
    public = ROOT/'site/robot/cases/recovery'
    require(gzip.decompress((out/'archive.bin').read_bytes()) ==
            gzip.decompress((public/'archive.bin').read_bytes()), 'published cut differs from rerun')
    log = load(public/'power.json')
    errors = []
    for en, width in [(False,390), (True,1280)]:
        page = browser.new_page(viewport={'width':width,'height':844}, is_mobile=not en, has_touch=not en,
                                reduced_motion='reduce')
        page.on('pageerror', lambda e: errors.append(str(e)))
        requests = []
        page.on('request', lambda r: requests.append(r.url))
        link = url+'?case=recovery'+('&lang=en' if en else '')
        page.goto(link)
        for phase in ('pending', 'restored'):
            pending = phase == 'pending'
            trace = load(out/(phase+'.json'))
            page.wait_for_selector('#play:enabled')
            dates = page.locator('#dates button')
            require(dates.count() == len(trace['days']) and
                    page.locator('#dates .unavailable').count() == int(pending) and
                    page.evaluate('document.body.scrollWidth <= innerWidth'), 'wrong visible days or overflow')
            if pending:
                require(not any('/banks/archive.bin' in r for r in requests), 'complete day leaked into pending')
                require(page.inner_text('#word') == '雨伞' and page.get_attribute('#stage','data-mode') == 'right',
                        'expected old-day choice')
            else:
                require(page.inner_text('#word') == '钥匙' and page.get_attribute('#stage','data-mode') == 'stop',
                        'fourth day borrowed another choice')
            for i, day in enumerate(trace['days']):
                dates.nth(i).click()
                v = log[phase]['banks'][int(i == 3)]
                require(page.inner_text('#session') == day['session'] and
                        page.inner_text('#archive') == v['archive_sha256'] and
                        page.inner_text('#elapsed') == f"{v['off_ns']/1e9:.9f} s", 'wrong cold receipt')
                for trial in day['trials']:
                    before = page.eval_on_selector('#walker','e => e.style.left')
                    page.select_option('#cue', trial['word'])
                    mode = trial.get('move','stop')
                    after = page.eval_on_selector('#walker','e => e.style.left')
                    require(page.inner_text('#word') == trial['word'] and
                            page.get_attribute('#stage','data-mode') == mode and
                            after == {'left':'19%', 'right':'81%'}.get(mode,before), 'wrong action')
            for btn in ('#detach','#flip'):
                page.click(btn)
                page.wait_for_selector('#stage[data-mode=error]')
                require(page.is_disabled('#cue') and page.is_disabled('#play') and
                        page.locator('#dates button:enabled').count() == 0, 'copy damage allowed playback')
                page.click('#reset')
                page.wait_for_selector('#play:enabled')
            if pending:
                page.select_option('#cue', '钥匙')
                page.click('#afterWrite')
                page.wait_for_selector('#afterWrite[aria-current=step]')
        # Even the exact recorded partial cannot downgrade a committed pair.
        page.route('**/cases/banks/archive.bin', lambda route: route.fulfill(
            status=200, body=(public/'archive.bin').read_bytes()))
        page.goto(link+'&phase=restored')
        page.wait_for_selector('#stage[data-mode=error]')
        require(page.is_disabled('#play') and page.locator('#dates button').count() == 0, 'silent downgrade')
        page.unroute('**/cases/banks/archive.bin')
        for bad in ('&date=2000-02-11', '&phase=other', '&phase=restored&phase=pending'):
            page.goto(link + bad)
            page.wait_for_selector('#stage[data-mode=error]')
            require(page.is_disabled('#play') and page.locator('#trials button').count() == 0, 'silent fallback')
        for path in ('seal.json', 'power.json', 'archive.bin'):
            pattern = '**/cases/recovery/' + path
            page.route(pattern, lambda route: route.fulfill(status=200,body=b'bad'))
            page.goto(link)
            page.wait_for_selector('#stage[data-mode=error]')
            require(page.is_disabled('#play'), 'damaged download accepted')
            page.unroute(pattern)
        page.close()
    require(not errors, str(errors))
