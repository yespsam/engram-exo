"""Boundary and browser checks for the two published cold-read slots."""
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory

from engram.cartridge import decode, encode
from engram.packet_bank import program_archive, read_archive
from tools.paired_recall_inputs import load
from tools.paired_recall_page import ROOT
from tools.robot_banks_capture import OUT, REF, first_image
from tools.robot_banks_replay import allocate, place, program_blank
from tools.simulated_nor_bench import require

PAIR = ROOT/'site/robot/cases/banks'


def check_boundaries():
    image = first_image()
    wave, ledger, _ = read_archive(image)
    lines = ledger.splitlines(keepends=True)
    prior, tail = decode(wave), decode(wave)
    end = load(ROOT/'docs/robot-days/blind.json')['days'][2]['p8_start']
    prior.samples, tail.samples = prior.samples[:end], tail.samples[end:]
    base = program_archive(encode(prior), b''.join(lines[:-24]))
    args = (base, encode(tail), place(b''.join(lines[-24:]), 1, 0))
    size = load(REF/'audit.json')['fit_control']
    choice, same = allocate(*args, capacity=size['combined'])
    require(not choice['rollover'] and same == image, 'exact fit incorrectly switched banks')
    choice, moved = allocate(*args, capacity=size['combined']-1)
    require(choice['rollover'] and read_archive(moved)[:2] == args[1:], 'one-byte shortfall split a day')
    try:
        allocate(*args, capacity=size['single']-1)
    except ValueError as exc:
        require(str(exc) == 'one day exceeds empty bank', 'unexpected oversized-input error')
    else:
        raise ValueError('oversized single day accepted')
    with TemporaryDirectory() as tmp:
        occupied, target = Path(tmp)/'occupied.spi', Path(tmp)/'target.nor'
        occupied.write_bytes(base)
        target.write_bytes(moved)
        try:
            program_blank(target, occupied)
        except ValueError as exc:
            require('occupied' in str(exc) and occupied.read_bytes() == base, 'occupied chip changed')
        else:
            raise ValueError('occupied chip not rejected')


def check_banks(browser, url):
    require(gzip.decompress((PAIR/'archive.bin').read_bytes()) == gzip.decompress((OUT/'archive.bin').read_bytes()),
            'published chip 2 differs from cold rerun')
    trace = load(REF/'replay.json')
    power = load(PAIR/'power.json')['banks']
    errors = []
    for en, width in [(False,390), (True,1280)]:
        page = browser.new_page(viewport={'width': width, 'height': 844}, is_mobile=not en, has_touch=not en,
                                reduced_motion='reduce')
        page.on('pageerror', lambda e: errors.append(str(e)))
        link = url+'?case=banks'+('&lang=en' if en else '')
        page.goto(link)
        page.wait_for_selector('#stage[data-mode=right]')
        require(page.inner_text('#word') == '雨伞' and page.locator('#dates button').count() == 4 and
                page.evaluate('document.body.scrollWidth <= innerWidth'), 'wrong example or layout')
        for item in trace['days'][0]['trials']:
            word = item['word']
            page.select_option('#cue', word)
            for n in (0, 3, 1, 2):
                day, slot = trace['days'][n], int(n == 3)
                before = page.eval_on_selector('#walker', 'e => e.style.left')
                page.locator('#dates button').nth(n).click()
                expected = next(r for r in day['trials'] if r['word'] == word)
                mode = page.get_attribute('#stage', 'data-mode')
                after = page.eval_on_selector('#walker', 'e => e.style.left')
                require(page.inner_text('#session') == day['session'] and page.inner_text('#word') == word
                        and page.inner_text('#dates button[aria-pressed=true] time') == day['study_date']
                        and page.inner_text('#study') == day['study_sha256']
                        and page.inner_text('#volumes .active b') == f'NOR 0{slot+1}'
                        and page.inner_text('#target') == page.inner_text('#archive') == power[slot]['archive_sha256']
                        and page.inner_text('#elapsed') == f"{power[slot]['off_ns']/1e9:.9f} s",
                        'wrong chip, date or receipt')
                require(mode == expected.get('move','stop') and
                        after == {'left':'19%', 'right':'81%'}.get(mode,before), 'unexpected direction')
        page.locator('#dates button').last.click()
        page.reload()
        page.wait_for_selector('#play:enabled')
        require(page.inner_text('#session') == trace['days'][3]['session'] and page.inner_text('#word') == word,
                'wrong selection after reload')
        for fault in ['detach','flip']:
            page.click('#'+fault)
            page.wait_for_selector('#reset:enabled')
            require(page.is_disabled('#play') and page.is_disabled('#cue') and
                    not page.locator('#dates button:enabled, #trials button:enabled').count(), 'fault exposed actions')
            page.click('#reset')
            page.wait_for_selector('#play:enabled')
        page.click('#days')
        page.wait_for_selector('#play:enabled')
        require(page.locator('#dates button').count() == 3 and
                page.inner_text('#archive') == power[0]['archive_sha256'], 'standalone first chip is broken')
        page.click('#banks')
        page.wait_for_selector('#stage[data-mode=right]')
        for slot in ['days','banks']:
            pattern = '**/cases/'+slot+'/archive.bin'
            page.route(pattern, lambda route: route.fulfill(status=404, body=b''))
            page.goto(link)
            page.wait_for_selector('#stage[data-mode=error]')
            require(page.is_disabled('#play') and not page.locator('#trials button').count(), 'partial bank replay')
            page.unroute(pattern)
        page.close()
    require(not errors, str(errors))


if __name__ == '__main__':
    check_boundaries()
    print('Exact fit, one-byte shortfall, oversized day and occupied target verified')
