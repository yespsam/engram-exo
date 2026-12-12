"""Synthetic robot product checks. Generate cold banks without opening any scoring results."""
from array import array
import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from playwright.sync_api import sync_playwright

from engram.active_packet import decode_sidecar
from engram.cartridge import CAPACITY, PAGE, Recording, atomic_write, encode
from engram.paired_packets import paired_sidecar
from source_memory.paired_fixture import synthetic_capture
from tools.active_send import TRAIN
from tools.paired_recall_inputs import load, verify_edges
from tools.paired_recall_interrupt_page import export_pair, start_partial_send
from tools.paired_recall_interruption import FILES, audit_case, partial_capture
from tools.paired_recall_page import (INTERVAL_MS, ROOT, STUDY_EPOCH, begin_recall, chrome_binary,
                                      learn_day, open_day, page_url, run_pages)
from tools.robot_demo import buttons, cold_read, digest, saved_buttons
from tools.simulated_nor_bench import (ERASED, OFF_NS, compare, file_spi, fresh_bank, module,
                                      outcome, require, save, succeeded)

OUTPUT = ROOT / 'build/robot-cases'
DAY = 86_400_000


def p8(path):
    with np.load(path, allow_pickle=False) as cap:
        samples = array('f', cap['uv'][:, cap['channels'].tolist().index('P8')])
        return encode(Recording(0, 'paired-recall:P8', 250, samples, []))


def conflict(folder):
    stamp = '2000-02-02T09:00:00Z'
    run_pages(folder, study_epoch=STUDY_EPOCH + 31*DAY, study_seed=93101, recall_seed=93201)
    manifest, capture = folder/'receiver/manifest.json', folder/'receiver/capture.npz'
    log, key, trace = map(load, (manifest, folder/'private/key.json', folder/'private/page-trace.json'))
    presses = buttons(log, key, trace['study_sha256'], stamp)
    # Inject opposite responses in the *capture*, never in a packet or a replay decision.
    encoded = TRAIN.tolist() + [int(r['report'] == 'right') for r in key['trials']]
    cap = synthetic_capture(log, encoded, missing=[48+11], conflict_trial=48+9, seed=93301)
    first = int(np.flatnonzero(cap['green_left'] | cap['green_right'])[0])
    pad = trace['edges'][0][0]//4 - first
    for name in ('green_left', 'green_right'):
        cap[name] = np.pad(cap[name], (pad, 0))
    cap['uv'] = np.pad(cap['uv'], ((pad, 0), (0, 0)))
    cap['sample'] = np.arange(len(cap['uv']))
    np.savez_compressed(capture, **cap)
    with np.load(capture, allow_pickle=False) as saved:
        optics = verify_edges(log, key, trace, saved)
    pred, packets = folder/'blind.json', folder/'blind.jsonl'
    succeeded(module('source_memory.paired_send', manifest, pred, '--capture', capture,
                     '--packets', packets, '--policy', 'agreement', '--subject-id', 'synthetic',
                     '--timestamp-utc', stamp))
    blind, signals = load(pred), packets.read_bytes()
    require(signals == paired_sidecar(blind, 'synthetic', stamp, 'agreement'), 'blind packets differ')
    row, packet = blind['trials'][9], decode_sidecar(signals)[9]
    require(set(row['readings'].values()) == {'left', 'right'} and row['trial'] == packet['trial_id']
            and packet['delivery_status'] == 'retry' and packet['intent_label'] == 'unknown',
            'the two physical readings did not conflict')
    evidence = dict(origin=log['origin'], session=log['session'], study_sha256=trace['study_sha256'], optics=optics,
                    trial=row['trial'], readings=row['readings'], delivery_status=packet['delivery_status'],
                    signal_packets_sha256=digest(signals))
    return p8(capture), signals + presses, evidence


def interrupted(folder):
    study_path = folder/'private/study.json'
    errors = []
    with page_url() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chrome_binary())
        study, _ = learn_day(browser, url, study_path, errors, epoch=STUDY_EPOCH + 33*DAY, seed=94101)
        day = open_day(browser, url, study['completed_at']+INTERVAL_MS, 94201, errors)
        begin_recall(day, study_path, digest(study_path.read_bytes()))
        before = start_partial_send(day)
        day.keyboard.press('Escape')
        day.evaluate('bench.release()')
        obs = day.evaluate("""() => ({
            outcome: document.querySelector('#outcome').textContent,
            status: JSON.parse(sessionStorage.getItem('exo-paired-send/1/last')).status,
            events: bench.events, edges: bench.edges})""")
        export_pair(day, folder)
        day.reload()
        export_pair(day, folder/'restored')
        save(folder/'observation.json', dict(before=before, **obs,
             restored_outcome=day.locator('#outcome').text_content(), page_errors=errors))
        browser.close()
    partial_capture(folder, 94301)
    files = {name: digest((folder/name).read_bytes()) for name in FILES}
    evidence = audit_case('escape', folder, dict(files=files))
    evidence.update(study_sha256=files['private/study.json'], manifest_sha256=files['manifest.json'])
    presses = saved_buttons(load(folder/'manifest.json'), load(folder/'private/key.json'),
                            files['private/study.json'], '2000-02-04T09:00:00Z',
                            len(evidence['saved_confirmations']))
    return p8(folder/'capture.npz'), presses, evidence


def torn(folder, source):
    raw = source.read_bytes()
    bank = fresh_bank(folder, 'torn')
    succeeded(file_spi('check-blank', None, bank))
    pages = [i for i in range(PAGE, CAPACITY, PAGE) if raw[i:i+PAGE] != ERASED]
    idx = len(pages)//2
    cut = pages[idx]
    end = cut + PAGE//2
    witness = folder/'writer.json'
    write = module('tools.simulated_nor_bench', 'inject-write', source, bank, witness, '--cut-address', cut)
    require(write.returncode == 2 and not write.stdout and b'simulated supply cut' in write.stderr,
            'unexpected writer result')
    proof = load(witness)
    require(proof['programs'] == pages[:idx+1] and proof['page_reads'] == pages[:idx]
            and proof['status_at_cut'] == 3 and proof['cut_address'] == cut, 'wrong interruption point')
    cold = folder/'archive.nor'
    succeeded(file_spi('read', cold, bank))
    power = {k: proof[k] for k in ('off_ns', 'off_transfer_refused', 'power_on_status', 'power_on_jedec')}
    power['cmp_exit'] = compare(source, cold, 1)
    require(raw[cut:end] != ERASED[:PAGE//2] and raw[end:cut+PAGE] != ERASED[:PAGE//2]
            and cold.read_bytes() == ERASED + raw[PAGE:end] + b'\xff'*(CAPACITY-end),
            'expected a torn middle page and erased commit page')
    evidence = dict(origin='synthetic', source='conflict', writer_exit=write.returncode, body_pages=len(pages),
                    earlier_pages_verified=idx, cut_address=cut, programmed_bytes_in_cut_page=PAGE//2,
                    commit_page_erased=True, status_at_cut=proof['status_at_cut'])
    return cold, digest(raw), power, evidence


def probe(raw, pin):
    # No key, page export, or prediction in the reader's working directory.
    with TemporaryDirectory() as tmp:
        atomic_write(Path(tmp)/'archive.nor', raw)
        return subprocess.run(['node', ROOT/'tools/robot_cold_replay.mjs', 'archive.nor', pin],
                              cwd=tmp, capture_output=True)


def record(name, cold, pin, power, evidence):
    raw = cold.read_bytes()
    power['archive_sha256'] = digest(raw)
    require(len(raw) == CAPACITY and power['off_ns'] >= OFF_NS and power['off_transfer_refused']
            and power['power_on_status'] == 0 and power['power_on_jedec'] == 'EF 40 15', 'power check failed')
    match = power['cmp_exit'] == 0
    require(match == (pin == power['archive_sha256']) == (name != 'torn'), 'unexpected cmp or digest')
    seal = dict(archive_sha256=pin, cmp_exit=power['cmp_exit'], minimum_off_ms=OFF_NS//1_000_000,
                replay_sha256=None)
    audit = dict(case=name, **evidence, target_sha256=pin,
                 cold_sha256=power['archive_sha256'], cmp_exit=power['cmp_exit'], sent_to_replay=match)
    if match:
        result = probe(raw, pin)
        audit['reader'] = outcome(result)
        if name == 'conflict':
            replay = succeeded(result).stdout
            require(replay == succeeded(probe(raw, pin)).stdout, 'non-deterministic cold replay')
            trace = json.loads(replay)
            rows = trace['trials']
            require(trace['session'] == audit['session'] and trace['study_sha256'] == audit['study_sha256']
                    and rows[9]['trial'] == audit['trial'] and rows[9]['stop'] == 'conflict'
                    and rows[10]['stop'] == 'unconfirmed' and rows[11]['stop'] == 'missing'
                    and all('move' not in r for r in rows[9:]) and all('move' in r for r in rows[:9]),
                    'conflict replay differs')
            seal['replay_sha256'] = digest(replay)
            audit['actions'] = rows
            atomic_write(OUTPUT/name/'replay.json', replay)
        else:
            require(result.returncode == 1 and not result.stdout and result.stderr.strip() == b'interrupted',
                    'interrupted session yielded a plan')
            audit.update(stop='interrupted', actions=[])
    else:
        # No playback. Negative check in isolation using the original pre-write pin.
        rejection = probe(raw, pin)
        require(rejection.returncode == 1 and not rejection.stdout and rejection.stderr.strip() == b'integrity',
                'damaged bank passed isolated rejection test')
        audit.update(stop='cmp', actions=[], rejection_test=outcome(rejection))
    save(OUTPUT/name/'power.json', power)
    save(OUTPUT/name/'seal.json', seal)
    atomic_write(OUTPUT/name/'archive.bin', gzip.compress(raw, mtime=0))
    atomic_write(OUTPUT/name/'archive.nor', raw)
    print(f"{name}: synthetic, off={power['off_ns']} ns, cmp={power['cmp_exit']}, "
          f"moves={sum('move' in r for r in audit['actions'])}", flush=True)
    return audit


def run():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    audits = []
    with TemporaryDirectory(dir=OUTPUT) as tmp:
        for name, generate in [('conflict', conflict), ('interrupted', interrupted)]:
            folder = Path(tmp)/name
            wave, ledger, evidence = generate(folder)
            evidence.update(waveform_sha256=digest(wave), packets_sha256=digest(ledger))
            audits.append(record(name, *cold_read(folder, wave, ledger), evidence))
        folder = Path(tmp)/'torn'
        folder.mkdir()
        audits.append(record('torn', *torn(folder, Path(tmp)/'conflict/source.nor')))
    save(OUTPUT/'audit.json', audits)


if __name__ == '__main__':
    run()
