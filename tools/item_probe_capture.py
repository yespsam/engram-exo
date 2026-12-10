"""Drive adjacent recall/probe slots on a shared synthetic clock and render their EEG."""
from datetime import date
from pathlib import Path

import numpy as np

from source_memory.paired_fixture import synthetic_capture
from source_memory.paired_send import CAL, LEADS
from tools.active_send import TRAIN, save
from tools.paired_bias_direction import ARMS, check_delta
from tools.paired_packet_demo import digest
from tools.paired_probe_capture import DIRECTIONS, PROMPTS
from tools.paired_recall_inputs import load
from tools.paired_recall_page import (INTERVAL_MS, ROOT, SIDES, begin_recall, chrome_binary, click,
                                     download, learn_day, open_day, page_url)
from tools.reverse_audit_capture import AuditSchedule, PERIOD, SIGNALS, intention, verify_markers
from tools.simulated_nor_bench import require

PUBLIC = ROOT / 'docs/paired-item-probe'
PLAN = AuditSchedule(date(2000, 1, 19), 82101, 82201, 82301, 82401, PUBLIC)
CUES = DIRECTIONS * 3
STUDY, KEY = 'private/study.json', 'private/key.json'


def send(page, slot):
    page.evaluate('ms => bench.advanceTo(ms)', 800+10400*slot)
    require(page.locator('#actions button').all_text_contents() == ['开始发送'], 'unexpected send controls')
    click(page, '#actions button')


def collect(base):
    from playwright.sync_api import sync_playwright
    errors, words, observed, probe_rows = [], [], [], []
    with page_url() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=chrome_binary())
        study, sides = learn_day(browser, url, base/STUDY, errors, epoch=PLAN.epoch, seed=PLAN.study_seed)
        start = study['completed_at'] + INTERVAL_MS
        recall = open_day(browser, url, start, PLAN.recall_seed, errors)
        begin_recall(recall, base/STUDY, digest(base/STUDY))
        session = recall.evaluate('run.session')
        probe = open_day(browser, url, start, PLAN.audit_seed, errors)
        probe.evaluate('bench.watchMarkers()')
        for i in range(CAL):
            require(recall.locator('#prompt').text_content() == ('请发送「是」' if i<24 else '请发送「否」'),
                    'wrong calibration')
            send(recall, i)
        for i, direction in enumerate(CUES):
            word = recall.locator('#prompt').text_content()
            words.append(word)
            slot = CAL+2*i
            send(recall, slot)
            require(recall.locator('#actions button').all_text_contents() == ['左边','右边','无法确认'],
                    'expected report choices after transmission')
            recall.evaluate('ms => bench.advanceTo(ms)', 800+10400*slot+9700)
            bit = intention(sides[word], i+1)
            recall.locator('#actions button').nth(2 if i==10 else bit).evaluate('el => el.click()')
            if i%4 == 0:
                probe.evaluate('([s,d]) => startPhysicalProbes(s,d)', [session, DIRECTIONS])
            cue = PROMPTS.get(probe.locator('#prompt').text_content())
            require(cue == direction, 'wrong probe prompt')
            observed.append(cue)
            send(probe, slot+1)
            if i%4 == 3:
                require(probe.locator('#outcome').text_content() == '本场已完成' and
                        probe.locator('#key').is_hidden(), 'incomplete physical probes')
                path = base/f'page/probes-{i//4}.json'
                download(probe, '#manifest', path)
                group = load(path)
                require(group['session'] == session and group['origin'] == 'synthetic' and
                        group['status'] == 'complete' and len(group['trials']) == 4, 'bad probe group')
                probe_rows.extend(group['trials'])
        require(recall.locator('#outcome').text_content() == '本场已完成', 'incomplete recall')
        download(recall, '#key', base/KEY)
        download(recall, '#manifest', base/'original/manifest.json')
        first_edges = recall.evaluate('bench.edges')
        edges = sorted(first_edges + probe.evaluate('bench.edges'))
        browser.close()
    require(not errors and len(set(words)) == 12, 'page capture failed')
    orig = load(base/'original/manifest.json')
    trials = orig['trials']
    rows = trials[:CAL]+[r for pair in zip(trials[CAL:], probe_rows) for r in pair]
    require(len(rows) == len({r['trial'] for r in rows}) == 72, 'missing or duplicated trial')
    save(base/'probe/manifest.json', dict(orig, trials=trials[:CAL]+probe_rows))
    save(base/'page/timeline.json', dict(session=session, started_at=start, edges=edges))
    save(base/'page/links.json', [dict(number=i, original_trial=a['trial'], probe_trial=b['trial'], physical=d)
         for i,(a,b,d) in enumerate(zip(trials[CAL:],probe_rows,observed),1)])
    # Only the generator knows the simulated intention. It never loads the saved confirmation file.
    bits = list(TRAIN)
    for n,(w,d) in enumerate(zip(words,observed),1):
        bits.extend([intention(sides[w],n), SIDES.index(d)])
    return dict(orig, trials=rows), bits, edges


def captures(base, manifest, bits, edges):
    pad = edges[0][0]//4-100
    require(pad>=0, 'negative leading dark interval')
    buffers = {arm:{k:[] for k in SIGNALS} for arm in ARMS}
    for slot,(row,bit) in enumerate(zip(manifest['trials'],bits)):
        number = (slot-CAL)//2+1 if slot>=CAL else 0
        is_probe = slot>=CAL and (slot-CAL)%2==1
        seed_index = (CAL+12 if is_probe else CAL)+number-1 if number else slot
        for arm, bias in ARMS.items():
            cap = synthetic_capture(dict(manifest,trials=[row]), [bit], seed=PLAN.noise_seed+seed_index,
                                    right_bias=bias if number and number%2==0 else 0,
                                    missing=[0] if number==12 and not is_probe else [])
            for k in SIGNALS:
                buffers[arm][k].append(cap[k])
    for arm,blocks in buffers.items():
        common = dict(session=manifest['session'], origin='synthetic', rate_hz=250, unit='uV', channels=LEADS)
        for phase,slots in [('continuous',range(72)),('original',list(range(CAL))+list(range(48,72,2))),
                            ('probe',list(range(CAL))+list(range(49,72,2)))]:
            raw = dict(common)
            for k in SIGNALS:
                arr = np.concatenate([blocks[k][s] for s in slots])
                raw[k] = np.pad(arr, ((pad,0),(0,0)) if arr.ndim==2 else (pad,0))
            raw['sample'] = np.arange(len(raw['uv']))
            if phase=='continuous':
                verify_markers(manifest, edges, raw)
            path = base/arm/phase/'capture.npz'
            path.parent.mkdir(parents=True,exist_ok=True)
            np.savez_compressed(path, **raw)
    return pad


def verify_interference(base, pad, edges):
    # Evaluate the recorded samples against page edges, independently of injection flags.
    with np.load(base/'neutral/continuous/capture.npz', allow_pickle=False) as ref:
        baseline = ref['uv']
        for arm in ('left','right'):
            with np.load(base/arm/'continuous/capture.npz', allow_pickle=False) as other:
                for key in ref.files:
                    if key!='uv':
                        require(np.array_equal(ref[key],other[key]), 'clock or optical mismatch')
                wave = other['uv']
                require(np.array_equal(baseline[:pad],wave[:pad]), 'different initial background')
                for slot in range(72):
                    start = pad+slot*PERIOD
                    block = slice(start,start+PERIOD)
                    events = [(ms//4-start, int(state=='10')) for ms,state in edges[slot*22:slot*22+20:2]]
                    # Slots 50,51 are recall 2/probe 2; repeat every four slots.
                    on = slot>=50 and (slot-50)%4 in (0,1)
                    check_delta(baseline[block],wave[block],events,ARMS[arm] if on else 0)
