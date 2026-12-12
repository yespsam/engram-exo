"""Read the sealed one-cue output, append it to a new image, and check the cold-only robot."""
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from engram.active_packet import decode_sidecar
from engram.cartridge import atomic_write, decode, encode
from engram.packet_bank import read_archive
from engram.paired_packets import paired_sidecar
from tools.paired_recall_inputs import load
from tools.robot_archive_cases import probe
from tools.robot_demo import cold_read, digest
from tools.robot_single_retry import OUT, PIN, REF, STAMP, original
from tools.simulated_nor_bench import OFF_NS, require, save, succeeded

RECEIPT = '9cd86782659c4221e341fe89797ad9d08263b702d2a1f53e640a49a57f7b039b'


def run():
    base, packets, parent, study_sha, prior = original()
    folder = REF/'blind'
    require(digest((folder/'receipt.json').read_bytes()) == RECEIPT, 'blind receipt differs')
    for name in ('receipt.json', 'prediction.json', 'signal.jsonl'):
        require((OUT/'blind'/name).read_bytes() == (folder/name).read_bytes(), 'blind replay differs')
    receipt = load(folder/'receipt.json')
    fresh = (OUT/'additional.exo').read_bytes()
    signal = (folder/'signal.jsonl').read_bytes()
    button = (OUT/'button.jsonl').read_bytes()
    for field, data in [('prediction', (folder/'prediction.json').read_bytes()), ('signal', signal),
                        ('button', button), ('additional_exo', fresh)]:
        require(digest(data) == receipt[field+'_sha256'], field+' hash differs')
    require(receipt['parent_sha256'] == PIN and receipt['parent_trial'] == parent['trial_id']
            and receipt['study_sha256'] == study_sha and receipt['sends'] == 1, 'bad parent link')
    require(signal == paired_sidecar(load(folder/'prediction.json'), 'synthetic', STAMP, 'agreement',
                                     test_count=1), 'two-readout delivery differs')
    new_rows = decode_sidecar(signal + button)
    require(len(new_rows) == 2 and all(r['trial_id'] == receipt['new_trial'] for r in new_rows),
            'wrong child identity')
    wave, tail = decode(base), decode(fresh)
    require(wave.rate == tail.rate == 250 and wave.label == tail.label == 'paired-recall:P8'
            and len(wave.samples) == receipt['p8_start_sample'] and len(tail.samples) == receipt['p8_samples'],
            'invalid P8 segments')
    wave.samples.extend(tail.samples)
    combined = encode(wave)
    require(combined[64:] == base[64:]+fresh[64:], 'P8 bytes differ')
    with TemporaryDirectory(dir=OUT) as tmp:
        cold, pin, power = cold_read(Path(tmp), combined, packets + signal + button)
        raw = cold.read_bytes()
        require(power['cmp_exit'] == 0 and power['off_ns'] >= OFF_NS and power['off_transfer_refused']
                and digest(raw) == pin and read_archive(raw)[:2] == (combined, packets+signal+button),
                'cold image did not pass')
    result = succeeded(probe(raw, pin)).stdout
    require(result == succeeded(probe(raw, pin)).stdout, 'non-deterministic replay')
    previous = json.loads(prior)['trials']
    record = json.loads(result)
    current = record['trials']
    require(len(current) == 12 and [i+1 for i, pair in enumerate(zip(previous, current)) if pair[0] != pair[1]] == [10]
            and current[9]['trial'] == parent['trial_id'] and current[9]['retry_trial'] == receipt['new_trial']
            and record['retry']['offset'] == receipt['p8_start_sample']
            and record['retry']['samples'] == receipt['p8_samples'], 'wrong replay link or other trial changed')
    evidence = [decode_sidecar(packets)[21], *new_rows]
    allowed = (all(r['delivery_status'] == 'delivered' for r in evidence)
               and len({r['intent_label'] for r in evidence}) == 1)
    require((current[9].get('move') == evidence[0]['intent_label'] and 'stop' not in current[9]) if allowed
            else ('move' not in current[9] and 'stop' in current[9]), 'incorrect action')
    save(OUT/'seal.json', dict(archive_sha256=pin, parent_sha256=PIN, blind_receipt_sha256=RECEIPT,
                               cmp_exit=power['cmp_exit'], minimum_off_ms=OFF_NS//1_000_000,
                               replay_sha256=digest(result)))
    save(OUT/'power.json', dict(**power, archive_sha256=pin))
    atomic_write(OUT/'archive.bin', gzip.compress(raw, mtime=0))
    atomic_write(OUT/'replay.json', result)
    print('synthetic', power, current[9], '11 other trials unchanged')


if __name__ == '__main__':
    run()
