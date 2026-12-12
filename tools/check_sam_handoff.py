"""Test the room UI against sealed replies without passing answers to the page."""
import json

from tools.paired_recall_page import ROOT
from tools.simulated_nor_bench import require


def check_handoff(browser, url):
    folder = ROOT/'site/robot/room/relay/log'
    deliveries = json.loads((folder/'receipt.json').read_bytes())['deliveries']
    lines = (ROOT/'docs/sam-handoff/decisions.jsonl').read_bytes().splitlines()
    errors = []
    for width, en in [(390, False), (1280, True)]:
        page = browser.new_page(viewport={'width': width, 'height': 850}, reduced_motion='reduce',
                                is_mobile=not en, has_touch=not en)
        page.set_default_timeout(12000)
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        requests = []
        page.on('request', lambda r: requests.append(r.url))
        page.goto(url+'room/'+('?lang=en' if en else ''))
        page.click('#relay')
        page.wait_for_selector('#play:enabled')
        require(page.get_attribute('html', 'lang') == ('en' if en else 'zh-CN'), 'language changed')
        require(page.evaluate('document.body.scrollWidth <= innerWidth'), 'overflow')
        rows = iter(map(json.loads, lines))
        for d in deliveries:
            if d['mode'] == 'own':
                page.click('#'+d['instance'][0])
                page.click('#slot'+d['instance'][1])
            page.select_option('#archive', d['mode'])
            page.wait_for_function("""pin=>document.getElementById('hash').textContent.includes(pin)
                && document.getElementById('action').textContent.length>0""", arg=d['input_sha256'])
            if d['mode'] == 'flip':
                require(page.is_disabled('#play') and page.is_visible('#message') and
                        page.inner_text('#action') == ('Read rejected' if en else '拒绝读取'), 'bad rejection')
                continue
            for row in next(rows):
                if not row['item']:
                    page.click('#d'+str(row['day']))
                page.locator('#items button').nth(row['item']).click()
                length = sum(len(leg)-1 for leg in row['legs'])
                require(page.inner_text('#progress') == f'0 / {length}', 'wrong path')
                require(page.is_disabled('#play') == (length == 0), 'wrong action')
                labels = page.locator('#clues i').all_text_contents()
                require(labels == ['ABCD'[e['station']] for e in row['evidence']], 'wrong clues')
                step = 0
                for leg in row['legs']:
                    step += len(leg)-1
                    page.fill('#seek', str(step))
                    x, z = leg[-1]
                    require(page.inner_text('#pos').split() == ['X', f'{x:.1f}', 'Z', f'{z:.1f}'], 'wrong stop')
        require(not any(any(s in r for s in ['world.json','decisions.jsonl','score.json']) for r in requests),
                'page requested a reference')
        for target in ['receipt.json', 'i0-4.bin']:
            page.route('**/log/'+target, lambda route: route.fulfill(status=200, body=b'bad'))
            page.goto(url+'room/relay/')
            page.wait_for_function("document.getElementById('action').textContent==='未开放回放'")
            require(page.is_disabled('#play') and page.inner_text('#progress') == '0 / 0', 'fail-open')
            page.unroute('**/log/'+target)
        page.close()
    page = browser.new_page(reduced_motion='no-preference')
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    page.goto(url+'room/relay/')
    page.wait_for_selector('#play:enabled')
    page.click('#speed')
    page.click('#speed')
    page.wait_for_function("document.getElementById('play').textContent==='重播'", timeout=10000)
    require(page.inner_text('#pos').split() == ['X','5.0','Z','7.0'], 'did not return')
    page.close()
    require(not errors, str(errors))
