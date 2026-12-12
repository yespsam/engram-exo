import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {webcrypto} from 'node:crypto';
import {gunzipSync} from 'node:zlib';
import {digest, lookupDay, planDays, readArchive, serialize} from '../site/robot/reader.mjs';

globalThis.crypto ??= webcrypto;
const file = path => readFileSync(new URL('../' + path, import.meta.url));
const bytes = name => file('site/robot/cases/days/' + name);
const docs = name => file('docs/robot-days/' + name);
const raw = gunzipSync(bytes('archive.bin'));
const seal = JSON.parse(bytes('seal.json')), power = JSON.parse(bytes('power.json'));
const blind = JSON.parse(docs('blind.json'));
const start = 256 + raw.readUInt32LE(4);
const meta = JSON.parse(raw.subarray(256, start));
const wave = raw.subarray(start, start+meta.waveform_bytes);
const ledger = raw.subarray(start+wave.length, start+wave.length+meta.packets_bytes);
const lines = ledger.toString().trimEnd().split('\n');
const packets = () => lines.map(s => JSON.parse(s));

test('one cold bank contains three independently sealed sets of signal, button and P8 data', async () => {
  const archive = await readArchive(raw, seal.archive_sha256);
  assert.equal(await digest(docs('blind.json')), seal.blind_sha256);
  assert.deepEqual(Buffer.from(serialize(archive)), docs('replay.json'));
  assert.equal(await digest(docs('replay.json')), seal.replay_sha256);
  assert.equal(archive.subject, blind.subject);
  assert.equal(archive.days.length, 3);
  assert.equal(lines.length, 72);
  assert.doesNotMatch(ledger.toString(), /"studied"|"key"|"expected"|"report"|"feedback"/);
  for (const [i, d] of archive.days.entries()) {
    const ref = blind.days[i], p = power.versions[i];
    for (const k of ['session','study_date','study_sha256','p8_start','p8_count']) assert.equal(d[k],ref[k]);
    assert.equal(d.study_date,p.through);
    assert.equal(p.archive_sha256,seal.versions[i]);
    assert.equal(p.cmp_exit,0);
    assert.ok(p.off_transfer_refused && seal.minimum_off_ms >= 5000 && p.off_ns >= seal.minimum_off_ms*1e6);
    const part = count => Buffer.from(lines.slice(24*i, 24*i+count).join('\n') + '\n');
    assert.equal(await digest(part(24)),ref.packets_sha256);
    assert.equal(await digest(part(12)),ref.signals_sha256);
    assert.equal(await digest(wave.subarray(64+4*d.p8_start,64+4*(d.p8_start+d.p8_count))),ref.p8_sha256);
  }
});

test('every lookup uses the actual date and word, including stops between two opposing actions', async () => {
  const archive = await readArchive(raw, seal.archive_sha256);
  const actions = word => archive.days.map(d => {
    const {day, index} = lookupDay(archive, d.study_date, word);
    const r = day.trials[index];
    assert.equal(day.study_date, d.study_date);
    assert.equal(r.word,word);
    if (r.stop) assert.ok(!('move' in r));
    return r.stop || r.move;
  });
  for (const r of archive.days[0].trials) actions(r.word);
  assert.deepEqual(actions('相机'), ['left','missing','right']);
  assert.deepEqual(actions('钥匙'), ['left','conflict','left']);
  assert.deepEqual(actions('手表'), ['unconfirmed','right','left']);
  assert.throws(() => lookupDay(archive, '2000-02-06', '相机'), /notFound/);
  assert.throws(() => lookupDay(archive, '2000-02-05', '未出现'), /notFound/);
});

test('mixed identities, duplicated dates, omitted segments and damaged P8 cannot yield a partial plan', async () => {
  for (const corrupt of [
    p => p[24].session_id = p[0].session_id,
    p => p[36].subject_id = 'synthetic-else',
    p => p.slice(24,48).forEach(r => r.session_id=p[0].session_id),
    p => p[24].trial_id = p[36].trial_id = p[0].trial_id,
    p => {
      p.slice(24,48).forEach(r => r.timestamp_utc = p[0].timestamp_utc);
      p.slice(36,48).forEach(r => r.notes=r.notes.replace('949910424000','949737624000')
        .replace('949997724000','949824924000'));
    },
    p => p.slice(36,48).forEach(r => r.notes=r.notes.replace('|156252|156252|','|156251|156252|')),
    p => p[37].notes = p[37].notes.replace('complete','interrupted'),
    p => p.splice(24,24), p => p.splice(48,24), p => p.splice(2,1)
  ]) {
    const rows = packets();
    corrupt(rows);
    await assert.rejects(planDays(rows, wave), /integrity/);
  }
  const altered = Buffer.from(wave);
  altered[altered.length-1] ^= 1;
  await assert.rejects(planDays(packets(), altered), /integrity/);
  const bad = Buffer.from(raw);
  bad[4096] ^= 1;
  await assert.rejects(readArchive(bad, seal.archive_sha256), /integrity/);
  await assert.rejects(readArchive(bad, await digest(bad)), /integrity/);
});
