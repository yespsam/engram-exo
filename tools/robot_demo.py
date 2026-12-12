"""Produce a synthetic button + agreement bank, then replay only the cold bytes."""
from array import array
from hashlib import sha256
import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from chip import spi
from engram.active_packet import decode_sidecar, encode_sidecar
from engram.cartridge import Recording, atomic_write, encode
from engram.packet_bank import manifest_bytes, read_archive
from engram.paired_packets import paired_sidecar
from tools.paired_recall_inputs import build_capture, capture_digests, load
from tools.paired_recall_page import ROOT, run_pages
from tools.simulated_nor_bench import (OFF_NS, compare, disconnect, file_spi, fresh_bank,
                                      module, require, restore, save, succeeded)

STAMP = '2000-01-02T09:00:00Z'
REFERENCE = ROOT / 'docs/simulated-paired-recall/receipt.json'
PIN = '21aad06fe1ae9d4afba983668d62bf53eb97e0e9a804f038cf9a9fa6fb8abdbe'
OUTPUT = ROOT / 'build/robot-demo'


def digest(data):
    return sha256(data).hexdigest()


def buttons(log, page, study_sha, stamp=STAMP):
    """Project only pre-feedback button presses and public cue identifiers at export."""
    require(log['status'] == page['status'] == 'complete', 'incomplete or interrupted session')
    return saved_buttons(log, page, study_sha, stamp, 12)


def saved_buttons(log, page, study_sha, stamp, count):
    """Only already confirmed rows, never a placeholder for an interrupted attempt."""
    require(log['session'] == page['session'] and log['origin'] == page['origin'] == 'synthetic',
            'wrong session or origin')
    interval = page['started_at'] - page['studied_at']
    require(interval >= 86_400_000 and log['status'] == page['status'] ==
            ('complete' if count == 12 else 'interrupted'), 'invalid interval or status')
    require(0 < count <= 12 and len(log['trials']) == 60 and len(page['trials']) == 12
            and all(r['report_ms'] is None for r in page['trials'][count:]), 'wrong saved prefix')
    out = []
    for i, (row, prompt) in enumerate(zip(page['trials'][:count], log['trials'][48:]), 1):
        require(row['trial'] == prompt['trial'] and row['report'] in ('left', 'right', None)
                and row['report_ms'] > row['send_end_ms'] and row['feedback_ms'] is None,
                'missing or mistimed button choice')
        out.append(dict(schema='asend.v0', source='report_button', model_version='paired-button-v1',
                        subject_id='synthetic', session_id=page['session'], trial_id=row['trial'],
                        timestamp_utc=stamp, confidence=None, intent_label=row['report'] or 'unknown',
                        delivery_status='delivered' if row['report'] else 'unknown',
                        notes=f"ui1|{page['status']}|{i}|{row['word']}|{study_sha}|{interval}"))
    return encode_sidecar(out)


def capture_session(folder):
    # The existing browser fixture checks the study split, prompts and button timing.
    require(digest(REFERENCE.read_bytes()) == PIN, 'unexpected original bench receipt')
    ref = load(REFERENCE)
    run_pages(folder)
    manifest = folder / 'receiver/manifest.json'
    for name in ('private/study.json', 'private/key.json', 'private/page-trace.json', 'receiver/manifest.json'):
        require(digest((folder / name).read_bytes()) == ref['files'][name], 'unexpected page export')
    presses = buttons(load(manifest), load(folder / 'private/key.json'), ref['files']['private/study.json'])
    require(build_capture(folder) == ref['optics'], 'optical trace differs')
    capture = folder / 'receiver/capture.npz'
    require(capture_digests(capture) == ref['capture_arrays'], 'capture differs')
    # Start the blind receiver only after all twelve choices. It never receives a button file.
    pred, packets = folder / 'blind.json', folder / 'blind.jsonl'
    succeeded(module('source_memory.paired_send', manifest, pred, '--capture', capture,
                     '--packets', packets, '--policy', 'agreement', '--subject-id', 'synthetic',
                     '--timestamp-utc', STAMP))
    blind = load(pred)
    ten = paired_sidecar(blind, 'synthetic', STAMP, 'ten')
    require(digest(ten) == ref['files']['blind/packets.asend.jsonl'], 'ten-flash reference differs')
    ledger = packets.read_bytes()
    require(ledger == paired_sidecar(blind, 'synthetic', STAMP, 'agreement'), 'agreement packets differ')
    with np.load(capture, allow_pickle=False) as cap:
        channel = cap['channels'].tolist().index('P8')
        wave = encode(Recording(0, 'paired-recall:P8', 250, array('f', cap['uv'][:, channel]), []))
    require(digest(wave) == ref['files']['blind/waveform.exo'], 'P8 differs')
    return wave, ledger + presses


def cold_read(folder, wave, ledger):
    # Different ASEND sources have different model identifiers. Use the existing bank.v0 manifest.
    wave_path, packets = folder / 'waveform.exo', folder / 'packets.asend.jsonl'
    atomic_write(wave_path, wave)
    atomic_write(packets, ledger)
    image, cold = folder / 'source.nor', folder / 'archive.nor'
    bank = fresh_bank(folder, 'replay')
    succeeded(module('engram.packet_bank', 'write', wave_path, packets, image))
    pin = digest(image.read_bytes())
    succeeded(file_spi('check-blank', None, bank))
    succeeded(file_spi('write', image, bank))  # subprocess has exited
    with spi.file_chip(bank, True) as model:
        require(model.transfer([0x05, 0])[1] == 0, 'file SPI still busy')
        power = restore(model, disconnect(model))
    require(power['off_ns'] >= OFF_NS and power['off_transfer_refused'], 'power interval failed')
    succeeded(file_spi('read', cold, bank))  # new process
    power['cmp_exit'] = compare(image, cold, 0)
    raw = cold.read_bytes()
    require(digest(raw) == pin and read_archive(raw) == (wave, ledger, manifest_bytes(wave, ledger)),
            'archive differs from pre-write members')
    return cold, pin, power


def run():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=OUTPUT) as work:
        folder = Path(work)
        wave, ledger = capture_session(folder)
        require(len(decode_sidecar(ledger)) == 24, 'incomplete export')
        cold, pin, power = cold_read(folder, wave, ledger)
        # Only the readback and its pre-write digest cross this process boundary.
        command = ['node', ROOT / 'tools/robot_cold_replay.mjs']
        with TemporaryDirectory() as isolated:
            isolated = Path(isolated)
            copy = isolated / 'archive.nor'
            atomic_write(copy, cold.read_bytes())

            def reader():
                return subprocess.run([*command, copy.name, pin], cwd=isolated, capture_output=True)

            record = succeeded(reader()).stdout
            require(record == succeeded(reader()).stdout, 'replay is not deterministic')
            broken = bytearray(copy.read_bytes())
            broken[4096] ^= 1
            atomic_write(copy, broken)
            failure = reader()
            require(failure.returncode and not failure.stdout and b'integrity' in failure.stderr,
                    'one-bit copy did not fail closed')
        save(OUTPUT / 'power.json', dict(**power, archive_sha256=pin, flip_exit=failure.returncode,
                                         flip_stdout_bytes=len(failure.stdout)))
        atomic_write(OUTPUT / 'archive.nor', cold.read_bytes())
        atomic_write(OUTPUT / 'archive.bin', gzip.compress(cold.read_bytes(), mtime=0))
        save(OUTPUT / 'seal.json', dict(archive_sha256=pin, cmp_exit=power['cmp_exit'],
                                       minimum_off_ms=OFF_NS//1_000_000, replay_sha256=digest(record)))
        atomic_write(OUTPUT / 'replay.json', record)
        print(f"synthetic · cmp=0 · {power['off_ns']/1e9:.3f}s off · {OUTPUT/'replay.json'}")


if __name__ == '__main__':
    run()
