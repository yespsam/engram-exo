"""Exercise the two complete town replays. Test references never enter the web page."""
import json

from tools.paired_recall_page import ROOT
from tools.simulated_nor_bench import require


def check_town(browser,url):
    errors = []
    requested = []
    for width,en in [(390,False),(1360,True)]:
        page = browser.new_page(viewport={'width':width,'height':930},reduced_motion='reduce',
                                is_mobile=not en,has_touch=not en)
        page.set_default_timeout(15000)
        page.on('pageerror',lambda exc:errors.append(str(exc)))
        # The launcher loads its own (unrelated) storage-test score before navigation.
        page.goto(url+('?lang=en' if en else ''),wait_until='networkidle')
        page.on('request',lambda r:requested.append(r.url))
        page.click('#townLink')
        page.wait_for_selector('#play:visible')
        require(page.get_attribute('html','lang')==('en' if en else 'zh-CN'),'wrong language')
        require(page.evaluate('document.body.scrollWidth<=innerWidth'),'horizontal overflow')
        shot = page.eval_on_selector('#map','e=>e.toDataURL()')
        page.locator('#map').press('ArrowLeft')
        require(page.eval_on_selector('#map','e=>e.toDataURL()')!=shot,'rotation failed')
        page.click('#reset')
        for batch in 'ab':
            page.click('#'+batch)
            page.wait_for_selector('#play:visible')
            lines = (ROOT/f'docs/sam-town/{batch}-decisions.jsonl').read_bytes().splitlines()
            require(len(lines)==29,'bad reference')
            for i,line in enumerate(lines[:-1]):
                plan = json.loads(line)
                page.locator('#calendar button').nth(i).click()
                require(page.locator('#story button').count()==len(plan['stops']),'stop count')
                require(page.inner_text('#clock').startswith(f'{i+1:02d} / 28'),'wrong date')
                scores = list(map(int,page.locator('#stats b').all_text_contents()))
                require(scores==plan['values'],'morning changed')
                require(page.eval_on_selector('#stats','el=>[...el.children].findIndex(x=>x.classList.contains("choice"))')
                        ==plan['visit'],'wrong morning destination')
                page.locator('#story button').last.click()
                require(page.inner_text('#clock').endswith('20:00'),'did not reach home')
            require(page.inner_text('#lit')=='23 / 23' and page.is_visible('#close') and
                    page.is_disabled('#next'),'not closed')
            page.click('#ending')
            page.fill('#seek','0')
            require(page.inner_text('#lit')=='22 / 23','future delivery leaked')
            page.click('#ending')
        page.click('#past summary')
        for d in (13,17,19,100):
            page.click(f'[data-d="{d}"]')
            require(str(d) in page.inner_text('#oldDay'),'history did not move')
            text = page.inner_text('#records')
            cue = {13:('没有亲见','No sighting'),17:('位置未知','Location unknown'),
                   19:('感受未知','Affect unknown'),100:('台灯','Lamp')}[d][en]
            require(cue in text,'incorrect room field')
        page.click('#proof summary')
        page.locator('#swaps button').first.click()
        page.wait_for_selector('#play:visible')
        require(page.inner_text('#clock').startswith('08 /') and page.get_attribute('#a','aria-pressed')=='true',
                'wrong swapped day')
        require(not any(any(k in r for k in ['world.json','decisions.jsonl','score.json']) for r in requested),
                'reference requested by browser')
        for target in ['town/log/receipt.json','room/century/log/a.bin','town/log/a.bin']:
            page.route('**/'+target,lambda route:route.fulfill(status=200,body=b'bad'))
            page.goto(url+'town/')
            page.wait_for_function("document.getElementById('loading').textContent.includes('停用')")
            require(page.is_hidden('#session') and page.is_hidden('#map'),'fail-open')
            page.unroute('**/'+target)
        page.close()
    page = browser.new_page(reduced_motion='no-preference')
    page.on('pageerror',lambda exc:errors.append(str(exc)))
    page.goto(url+'town/?day=27')
    page.wait_for_selector('#play:visible')
    for _ in range(3):
        page.click('#speed')
    page.wait_for_function("document.getElementById('clock').textContent.startsWith('28 /')",timeout=12000)
    page.wait_for_selector('#close:visible',timeout=12000)
    require(page.inner_text('#state').endswith('本季结束') and page.inner_text('#play')=='重播','played past end')
    page.close()
    require(not errors,str(errors))
