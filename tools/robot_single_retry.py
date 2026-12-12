"""One synthetic follow-up, triggered only by the pinned, cold conflict bank."""
import argparse
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from playwright.sync_api import sync_playwright

from engram.active_packet import decode_sidecar, encode_sidecar
from engram.cartridge import atomic_write, decode, encode
from engram.packet_bank import read_archive
from engram.paired_packets import paired_sidecar
from source_memory.paired_send import CAL, blind_predict
from tools.paired_recall_inputs import load
from tools.paired_recall_page import (ROOT, STUDY_EPOCH, begin_recall, chrome_binary, click,
                                     download, open_day, page_url)
from tools.reverse_audit_capture import acquire, calibration_and_checks, intention
from tools.robot_archive_cases import DAY, conflict, probe
from tools.robot_demo import cold_read, digest
from tools.simulated_nor_bench import OFF_NS, module, require, save, succeeded

PARENT = ROOT/'site/robot/cases/conflict'
PIN = '8d2b90bd94dbf87cffb4f36335dd92c27827da8e3ec551d4023688db7149713b'
SEAL = '77bd7f2669c1c3a9694b3c57cb37cea7e5e720f78a04aaa7bc73f7872e5d0d87'
POWER = '7f0927769448cf2ab9ba81e15f901a151da61639b4675d439b157604b0e9e773'
OUT = ROOT/'build/robot-single-retry'
REF = ROOT/'docs/robot-single-retry'
START = STUDY_EPOCH + 32*DAY + 70*60_000
STAMP = '2000-02-02T09:11:00Z'


def original():
    require(digest((PARENT/'seal.json').read_bytes()) == SEAL and
            digest((PARENT/'power.json').read_bytes()) == POWER, 'wrong parent receipts')
    seal, power = load(PARENT/'seal.json'), load(PARENT/'power.json')
    raw = gzip.decompress((PARENT/'archive.bin').read_bytes())
    require(digest(raw) == PIN == seal['archive_sha256'] == power['archive_sha256']
            and seal['cmp_exit'] == power['cmp_exit'] == 0 and power['off_transfer_refused']
            and power['off_ns'] >= seal['minimum_off_ms']*1_000_000 >= OFF_NS, 'wrong parent bank')
    wave, packets, _ = read_archive(raw)
    rows = decode_sidecar(packets)
    require(len(rows) == 24 and [i for i, r in enumerate(rows) if r['delivery_status'] == 'retry'] == [9]
            and rows[21]['delivery_status'] == 'delivered' and rows[21]['trial_id'] == rows[9]['trial_id']
            and rows[21]['notes'].startswith('ui1|complete|10|书包|'), 'not eligible for one resend')
    record = succeeded(probe(raw, PIN)).stdout
    require(digest(record) == seal['replay_sha256'], 'parent replay differs')
    return wave, packets, rows[9], rows[21]['notes'].split('|')[4], record


def send_once(first, folder, parent, study_sha):
    study = first/'private/study.json'
    word = '书包'
    item = next(r for r in load(study)['items'] if r['word'] == word)
    bit = intention(item['studied'], 10)
    errors = []
    with page_url() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chrome_binary())
        day = open_day(browser, url, START, 93401, errors)
        begin_recall(day, study, study_sha)
        # Bench scheduling only. Keep the real page's new UUID, pattern, send and button handlers.
        day.evaluate("""([session, word]) => {
            const item = run.rows.find(r => r.word === word);
            if (run.origin !== 'synthetic' || !item || index !== 0 || busy) throw Error('bad schedule');
            run.session = session;
            run.rows = [...run.rows.slice(0, calibrationCount()), item];
            index = calibrationCount();
            checkpoint(); rest();
        }""", [parent['session_id'], word])
        require(day.locator('#prompt').text_content() == word and
                '原来在右边吗' in day.locator('#guide').text_content(), 'wrong cue or mapping')
        day.evaluate('bench.advanceTo(800)')
        click(day, '#actions button')
        require(day.locator('#actions button').all_text_contents() == ['左边','右边','无法确认'],
                'confirmation not offered')
        day.evaluate('bench.advanceTo(10500)')
        day.locator('#actions button').nth(bit).evaluate('el => el.click()')
        download(day, '#manifest', folder/'private/export.json')
        download(day, '#key', folder/'private/key.json')
        edges = day.evaluate('bench.edges')
        browser.close()
    export = load(folder/'private/export.json')
    key = load(folder/'private/key.json')
    require(not errors and export['session'] == key['session'] == parent['session_id']
            and export['status'] == key['status'] == 'complete' and key['started_at'] == START
            and key['study_id'] == load(study)['study_id'] and key['origin'] == export['origin'] == 'synthetic'
            and len(key['trials']) == 1 and len(edges) == 22 and len(export['trials']) == CAL+1,
            'wrong session or number of sends')
    row = key['trials'][0]
    original_ids = {r['trial'] for r in load(first/'receiver/manifest.json')['trials']}
    require(row['word'] == word and row['trial'] == export['trials'][-1]['trial']
            and row['trial'] not in original_ids and row['send_end_ms'] == edges[-2][0]
            and row['report_ms'] > edges[-1][0]+4 and row['feedback_ms'] is None, 'invalid new confirmation')
    # Discard every unsent page placeholder; only the original measured calibration enters decoding.
    save(folder/'receiver/manifest.json', dict(export, trials=export['trials'][-1:]))
    save(folder/'private/page-trace.json', dict(edges=edges))
    acquire(folder, [CAL+9], [bit], reverse=False, noise_seed=93501, even_bias=0)
    calibration_and_checks(first, folder)
    return row


def receive(folder):
    # Separate process with only the blind manifest and capture staged in this directory.
    with np.load(folder/'capture.npz', allow_pickle=False) as cap:
        result = blind_predict(load(folder/'manifest.json'), cap, agreement=True, test_count=1)
    save(folder/'prediction.json', result)
    atomic_write(folder/'signal.jsonl', paired_sidecar(result, 'synthetic', STAMP, 'agreement', test_count=1))


def prepare():
    wave, packets, parent, study_sha, _ = original()
    with TemporaryDirectory(dir=OUT) as tmp:
        first, folder = Path(tmp)/'parent', Path(tmp)/'retry'
        recreated, ledger, info = conflict(first)
        require(recreated == wave and ledger == packets and study_sha == info['study_sha256']
                and info['trial'] == parent['trial_id'], 'reconstructed input differs')
        row = send_once(first, folder, parent, study_sha)
        isolated = Path(tmp)/'blind'
        isolated.mkdir()
        for name in ('manifest.json', 'capture.npz'):
            (folder/'receiver'/('decode-'+name)).rename(isolated/name)
        succeeded(module('tools.robot_single_retry', 'receive', isolated))
        signal = (isolated/'signal.jsonl').read_bytes()
        addition = (folder/'blind/waveform.exo').read_bytes()
        start, count = len(decode(wave).samples), len(decode(addition).samples)
        notes = f"retry1|complete|10|{row['word']}|{study_sha}|{parent['trial_id']}|{start}|{count}"
        button = encode_sidecar([dict(schema='asend.v0', source='report_button',
                model_version='paired-button-v1', subject_id='synthetic', session_id=parent['session_id'],
                trial_id=row['trial'], timestamp_utc=STAMP, confidence=None, intent_label=row['report'] or 'unknown',
                delivery_status='delivered' if row['report'] else 'unknown', notes=notes)])
        dest = OUT/'blind'
        atomic_write(OUT/'button.jsonl', button)
        atomic_write(OUT/'additional.exo', addition)
        atomic_write(dest/'prediction.json', (isolated/'prediction.json').read_bytes())
        atomic_write(dest/'signal.jsonl', signal)
        save(dest/'receipt.json', dict(origin='synthetic', parent_sha256=PIN, study_sha256=study_sha,
             parent_trial=parent['trial_id'], new_trial=row['trial'], calibration_reused=CAL, sends=1,
             send_end_ms=row['send_end_ms'], report_ms=row['report_ms'], feedback_ms=row['feedback_ms'],
             p8_start_sample=start, p8_samples=count, additional_exo_sha256=digest(addition),
             prediction_sha256=digest((dest/'prediction.json').read_bytes()), signal_sha256=digest(signal),
             button_sha256=digest(button)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'receive'])
    parser.add_argument('folder', nargs='?', type=Path)
    args = parser.parse_args()
    if args.action == 'receive':
        receive(args.folder)
    else:
        OUT.mkdir(parents=True, exist_ok=True)
        prepare()
