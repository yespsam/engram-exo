import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {webcrypto} from 'node:crypto';
import {gunzipSync} from 'node:zlib';
import {decide, digest, plan, readArchive, requireComplete, serialize} from '../site/robot/reader.mjs';

globalThis.crypto ??= webcrypto;
const file = path => readFileSync(new URL('../' + path, import.meta.url));
const seal = JSON.parse(file('site/robot/seal.json'));
const bank = gunzipSync(file('site/robot/archive.bin'));
const manifestEnd = 256 + bank.readUInt32LE(4);
const meta = JSON.parse(bank.subarray(256, manifestEnd));
function packets() {
  const start = manifestEnd + meta.waveform_bytes;
  return bank.subarray(start, start + meta.packets_bytes).toString().trimEnd().split('\n').map(s => JSON.parse(s));
}
const delivered = intent_label => ({delivery_status:'delivered', intent_label});
const missing = {delivery_status:'unknown', intent_label:'unknown'};

test('published cold bytes yield the exact reference without study answers or directions for stops', async () => {
  const result = await readArchive(bank, seal.archive_sha256);
  const bytes = Buffer.from(serialize(result));
  assert.deepEqual(bytes, file('docs/robot-demo/replay.json'));
  assert.equal(await digest(bytes), seal.replay_sha256);
  assert.equal(result.source, 'synthetic');
  assert.equal(result.elapsed_ms, 87300000);
  assert.equal(result.trials.length, 12);
  assert.equal(result.trials.filter(x => x.move).length, 5);
  assert.equal(result.trials[10].stop, 'unconfirmed');
  assert.equal(result.trials[11].stop, 'missing');
  for (const r of result.trials) assert.deepEqual(Object.keys(r), ['trial','word',r.stop ? 'stop' : 'move']);
  assert.doesNotMatch(JSON.stringify(packets()), /"studied"|"key"|"expected"|"report"|"feedback"/);
});

test('only agreement with an explicit button press moves the robot', () => {
  for (const side of ['left','right']) {
    assert.deepEqual(decide(delivered(side), delivered(side)), {move: side});
    assert.deepEqual(decide(delivered(side), missing), {stop:'unconfirmed'});
    assert.deepEqual(decide(missing, delivered(side)), {stop:'missing'});
    const retry = JSON.parse(file('docs/paired-packet-retry-fixture.json')).retry_trial;
    assert.notEqual(retry.readings.first, retry.readings.last);
    assert.deepEqual(decide(retry, delivered(side)), {stop:'conflict'});
  }
  assert.deepEqual(decide(delivered('right'), delivered('left')), {stop:'mismatch'});
  assert.throws(() => decide(delivered('yes'), delivered('yes')));
});

test('interruption anywhere in a session prevents the entire plan', () => {
  for (const kind of ['escape','background']) {
    const log = JSON.parse(file('docs/paired-recall-interruption/' + kind + '/manifest.json'));
    assert.throws(() => requireComplete(log.status), /interrupted/);
  }
  const p = packets();
  p[23].notes = p[23].notes.replace('complete','interrupted');
  assert.throws(() => plan(p), /interrupted/);
});

test('reject incomplete, mismatched, duplicate or control-only records', () => {
  for (const alter of [
    p => p.pop(), p => p[0].source = 'prestim_control',
    p => p[0].source = 'eog_control', p => p[12].session_id = 'other',
    p => p[12].trial_id = p[13].trial_id, p => p[0].trial_id = p[12].trial_id = p[1].trial_id,
    p => p[23].notes = p[23].notes.replace('87300000','1'),
    p => p[12].notes = p[12].notes.replace(/[a-f0-9]{64}/,'0'.repeat(64)),
  ]) {
    const p = packets();
    alter(p);
    assert.throws(() => plan(p));
  }
});

test('a flipped bit in any region, truncation or a wrong pre-write hash fails closed', async () => {
  for (const at of [0, 200, 256, 4096, manifestEnd + meta.waveform_bytes + 60, bank.length-1]) {
    const copy = Buffer.from(bank);
    copy[at] ^= 1;
    await assert.rejects(readArchive(copy, seal.archive_sha256), /integrity/);
    await assert.rejects(readArchive(copy, await digest(copy)), /integrity/);
  }
  await assert.rejects(readArchive(bank.subarray(1), seal.archive_sha256));
  await assert.rejects(readArchive(bank, '0'.repeat(64)));
});
