"""Browser replay of the sealed room cases. The reference stays in the test runner."""
import json
from tools.paired_recall_page import ROOT
from tools.simulated_nor_bench import require


def check_room(browser,url):
    folder = ROOT/'site/robot/room/log'
    receipt = json.loads((folder/'receipt.json').read_bytes())
    decisions = list(map(json.loads,(ROOT/'docs/sam-room/decisions.jsonl').read_bytes().splitlines()))
    errors = []
    for width,en in [(390,False),(1280,True)]:
        page = browser.new_page(viewport={'width':width,'height':844},reduced_motion='reduce',
                                is_mobile=not en,has_touch=not en)
        page.set_default_timeout(8000)
        page.on('pageerror',lambda exc: errors.append(str(exc)))
        requests = []
        page.on('request',lambda r:requests.append(r.url))
        page.goto(url+('?lang=en' if en else ''))
        page.click('#roomLink')
        page.wait_for_selector('#play:enabled')
        require(page.get_attribute('html','lang')==('en' if en else 'zh-CN'),'language changed')
        require(page.evaluate('document.body.scrollWidth <= innerWidth'),'overflow')
        page.fill('#seek','18')
        require(page.inner_text('#action')==('Exploration complete' if en else '探索完成'),'explore')
        snap = page.eval_on_selector('#room','el=>el.toDataURL()')
        page.locator('#room').press('ArrowRight')
        require(snap!=page.eval_on_selector('#room','el=>el.toDataURL()'),'rotation failed')
        page.click('#reset')
        for n,(run,rows) in enumerate(zip(receipt['runs'],decisions)):
            if n==5:
                page.click('#b')
                page.wait_for_selector('#restart:enabled')
            page.select_option('#snapshot',run['snapshot'])
            page.wait_for_function("pin=>document.getElementById('hash').textContent.includes(pin)",
                                   arg=run['archive_sha256'])
            for q in rows:
                if not q['item']:
                    page.locator('#days button').nth(q['day']-1).click()
                page.locator('#items button').nth(q['item']).click()
                expected = q['path']
                require(int(page.get_attribute('#seek','max'))==len(expected)-1,'wrong path length')
                if len(expected)>1:
                    page.fill('#seek',str(len(expected)-1))
                x,z = expected[-1]
                require(page.inner_text('#pos').split()==['X',f'{x:.1f}','Z',f'{z:.1f}'] and
                        page.is_disabled('#play')==(len(expected)==1),'wrong destination or movement')
        require(not any('world.json' in r or 'decisions.jsonl' in r for r in requests),'reference leak')
        for target in ['receipt.json','a-4.bin']:
            page.route('**/log/'+target, lambda route:route.fulfill(status=200,body=b'bad'))
            page.goto(url+'room/')
            page.wait_for_function("()=>document.getElementById('message').textContent.includes('失败')")
            require(page.is_disabled('#play') and page.is_hidden('#room')
                    and page.locator('#items button').count()==0,'failed verification exposed actions')
            page.unroute('**/log/'+target)
        page.close()
    page = browser.new_page(reduced_motion='no-preference')
    page.on('pageerror',lambda exc:errors.append(str(exc)))
    page.goto(url+'room/?mode=search')
    page.wait_for_selector('#play:enabled')
    for _ in range(8):
        page.click('#restart')
        page.wait_for_function("Number(document.getElementById('seek').value)>0",timeout=5000)
    page.click('#speed')
    page.wait_for_function("document.getElementById('action').textContent.includes('已到达')",timeout=5000)
    require(page.inner_text('#pos').split()==['X','2.0','Z','6.0'],'wrong arrival')
    page.close()
    require(not errors,str(errors))
