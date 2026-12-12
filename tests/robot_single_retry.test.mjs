import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {webcrypto} from 'node:crypto';
import {gunzipSync} from 'node:zlib';
import {digest, planRetry, readArchive, serialize} from '../site/robot/reader.mjs';

globalThis.crypto ??= webcrypto;
const file = path => readFileSync(new URL('../' + path, import.meta.url));
const ref = name => file('docs/robot-single-retry/' + name);
function image(name) {
  const base = 'site/robot/cases/' + name + '/';
  const raw = gunzipSync(file(base + 'archive.bin'));
  const start = 256 + raw.readUInt32LE(4);
  const meta = JSON.parse(raw.subarray(256, start));
  const split = start + meta.waveform_bytes;
  return {raw, samples:raw.subarray(start+64, split), ledger:raw.subarray(split, split+meta.packets_bytes),
    seal:JSON.parse(file(base + 'seal.json')), power:JSON.parse(file(base + 'power.json'))};
}
const old = image('conflict'), fresh = image('retry');
const count = fresh.samples.length / 4;
const packets = () => fresh.ledger.toString().trimEnd().split('\n').map(line => JSON.parse(line));

test('new cold bank keeps all parent packets and samples, appends the sealed signal and button', async () => {
  const receipt = JSON.parse(ref('blind/receipt.json'));
  assert.equal(await digest(ref('blind/receipt.json')), fresh.seal.blind_receipt_sha256);
  assert.equal(await digest(old.raw), fresh.seal.parent_sha256);
  assert.equal(receipt.parent_sha256, fresh.seal.parent_sha256);
  assert.equal(await digest(fresh.raw), fresh.power.archive_sha256);
  assert.equal(fresh.power.cmp_exit, 0);
  assert.equal(fresh.seal.cmp_exit, 0);
  assert.ok(fresh.seal.minimum_off_ms >= 5000 && fresh.power.off_ns >= fresh.seal.minimum_off_ms*1e6);
  assert.ok(fresh.power.off_transfer_refused);
  assert.deepEqual(fresh.samples.subarray(0, old.samples.length), old.samples);
  assert.equal(receipt.p8_start_sample, old.samples.length / 4);
  assert.equal(receipt.p8_samples, count - receipt.p8_start_sample);
  const prefix = Buffer.concat([old.ledger, ref('blind/signal.jsonl')]);
  assert.deepEqual(fresh.ledger.subarray(0, prefix.length), prefix);
  assert.equal(await digest(fresh.ledger.subarray(prefix.length)), receipt.button_sha256);
  assert.equal(packets().length, 26);
  assert.doesNotMatch(fresh.ledger.toString(), /"studied"|"key"|"expected"|"report"|"feedback"/);
});

test('one real conflict changes once, never as a thirteenth action', async () => {
  const before = await readArchive(old.raw, old.seal.archive_sha256);
  const after = await readArchive(fresh.raw, fresh.seal.archive_sha256);
  assert.equal(after.trials.length, 12);
  for (let i=0; i<12; i++) if (i !== 9) assert.deepEqual(before.trials[i], after.trials[i]);
  assert.equal(before.trials[9].stop, 'conflict');
  assert.equal(after.trials[9].trial, before.trials[9].trial);
  assert.equal(after.trials[9].retry_trial, packets()[24].trial_id);
  assert.equal(after.trials[9].move, 'left');
  assert.deepEqual(Buffer.from(serialize(after)), ref('replay.json'));
  assert.equal(await digest(ref('replay.json')), fresh.seal.replay_sha256);
  const copy = Buffer.from(fresh.raw);
  copy[4096] ^= 1;
  await assert.rejects(readArchive(copy, fresh.seal.archive_sha256), /integrity/);
});

test('a second conflict, signal loss, either missing button or either disagreement cannot move', () => {
  for (const [index, status, label, stop] of [
    [24,'retry','unknown','conflict'], [24,'unknown','unknown','missing'],
    [21,'unknown','unknown','unconfirmed'], [25,'unknown','unknown','unconfirmed'],
    [21,'delivered','right','mismatch'], [25,'delivered','right','mismatch'],
    [24,'delivered','right','mismatch']
  ]) {
    const p = packets();
    Object.assign(p[index], {delivery_status:status, intent_label:label});
    const result = planRetry(p, count).trials[9];
    assert.equal(result.stop, stop);
    assert.ok(!('move' in result));
  }
});

test('reject cross-session, displaced, stale, control-only or duplicate children and bad sample boundaries', () => {
  for (const corrupt of [
    p => p[24].session_id = p[25].session_id = 'other',
    p => p[24].trial_id = p[25].trial_id = p[0].trial_id,
    p => p[25].trial_id = p[1].trial_id,
    p => p[25].notes = p[25].notes.replace(p[9].trial_id, p[1].trial_id),
    p => p[25].notes = p[25].notes.replace('|10|', '|9|'),
    p => p[25].notes = p[25].notes.replace('书包','邮票'),
    p => p[25].notes = p[25].notes.replace(/[a-f0-9]{64}/,'0'.repeat(64)),
    p => p[25].notes = p[25].notes.replace('complete','interrupted'),
    p => p[24].timestamp_utc = p[25].timestamp_utc = p[0].timestamp_utc,
    p => p[24].source = 'eog_control',
    p => p[25].notes = p[25].notes.replace('156252','156251'),
    p => Object.assign(p[9], {delivery_status:'delivered',intent_label:'left'}),
    p => p.push(...p.slice(24)), p => p.pop()
  ]) {
    const p = packets();
    corrupt(p);
    assert.throws(() => planRetry(p, count), /integrity/);
  }
});
