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

const cases = JSON.parse(file('docs/robot-cases/audit.json'));
function loadCase(name) {
  const dir = 'site/robot/cases/' + name + '/';
  return {
    raw: gunzipSync(file(dir + 'archive.bin')),
    target: JSON.parse(file(dir + 'seal.json')),
    measured: JSON.parse(file(dir + 'power.json')),
    row: cases.find(r => r.case === name),
  };
}
function members(raw) {
  const offset = 256 + raw.readUInt32LE(4);
  const meta = JSON.parse(raw.subarray(256, offset));
  const packets = raw.subarray(offset + meta.waveform_bytes, offset + meta.waveform_bytes + meta.packets_bytes);
  return packets.toString().trimEnd().split('\n').map(line => JSON.parse(line));
}

test('power measurements, pre-write pins and full cold images agree with the run log', async () => {
  assert.deepEqual(file('site/robot/power.json'), file('docs/robot-demo/power.json'));
  for (const name of ['conflict', 'interrupted', 'torn']) {
    const {raw, target, measured, row} = loadCase(name);
    assert.equal(raw.length, 2097152);
    assert.equal(target.minimum_off_ms, 5000);
    assert.ok(measured.off_ns >= target.minimum_off_ms * 1e6);
    assert.equal(measured.off_transfer_refused, true);
    assert.equal(measured.power_on_status, 0);
    assert.equal(measured.power_on_jedec, 'EF 40 15');
    assert.equal(await digest(raw), row.cold_sha256);
    assert.equal(measured.archive_sha256, row.cold_sha256);
    assert.equal(target.archive_sha256, row.target_sha256);
    assert.equal(measured.cmp_exit, row.cmp_exit);
    assert.equal(target.cmp_exit, row.cmp_exit);
    assert.equal(row.cmp_exit, name === 'torn' ? 1 : 0);
    assert.equal(row.sent_to_replay, name !== 'torn');
    if (name !== 'torn') {
      assert.doesNotMatch(JSON.stringify(members(raw)), /"studied"|"key"|"expected"|"report"|"feedback"/);
    }
  }
});

test('test 10 has a stored retry and a real button, but no direction on screen', async () => {
  const {raw, target, row} = loadCase('conflict');
  const rows = members(raw);
  assert.equal(rows.length, 24);
  assert.deepEqual(row.readings, {first:'left', last:'right'});
  assert.equal(rows[9].trial_id, row.trial);
  assert.equal(rows[9].delivery_status, 'retry');
  assert.equal(rows[9].intent_label, 'unknown');
  assert.equal(rows[21].delivery_status, 'delivered');
  const result = await readArchive(raw, target.archive_sha256);
  assert.equal(await digest(Buffer.from(serialize(result))), target.replay_sha256);
  assert.deepEqual(result.trials, row.actions);
  assert.deepEqual(result.trials[9], {trial:row.trial, word:rows[21].notes.split('|')[3], stop:'conflict'});
});

test('interrupted cold bank has only confirmed buttons, never a partial plan', async () => {
  const {raw, target, row} = loadCase('interrupted');
  const records = members(raw);
  assert.equal(records.length, 2);
  assert.deepEqual(records.map(r => r.trial_id), row.saved_confirmations);
  assert.ok(records.every(r => r.source === 'report_button' && r.notes.startsWith('ui1|interrupted|')));
  await assert.rejects(readArchive(raw, target.archive_sha256), e =>
    e.message === 'interrupted' && e.info.session === row.session && !e.info.trials && e.saved === 2);
  assert.deepEqual(row.actions, []);
  assert.equal(row.reader.stdout_bytes, 0);
  records[1].notes = records[1].notes.replace('interrupted', 'complete');
  assert.throws(() => plan(records), /integrity/);
});

test('the middle-page cut leaves a verified prefix, erased header and no replay with either pin', async () => {
  const source = loadCase('conflict');
  const {raw, target, row} = loadCase('torn');
  assert.equal(target.archive_sha256, source.target.archive_sha256);
  const end = row.cut_address + row.programmed_bytes_in_cut_page;
  assert.equal(end % 256, 128);
  assert.equal(row.earlier_pages_verified, Math.floor(row.body_pages/2));
  assert.deepEqual(raw.subarray(256, end), source.raw.subarray(256, end));
  assert.ok(raw.subarray(0,256).every(b => b === 255) && raw.subarray(end).every(b => b === 255));
  for (const pin of [target.archive_sha256, row.cold_sha256]) {
    await assert.rejects(readArchive(raw, pin), /integrity/);
  }
  assert.deepEqual(row.actions, []);
  assert.equal(row.rejection_test.stdout_bytes, 0);
});
