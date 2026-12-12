import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {webcrypto} from 'node:crypto';
import {gunzipSync} from 'node:zlib';
import {digest, lookupDay, readArchive, serialize} from '../site/robot/reader.mjs';
import {joinBanks, readBanks} from '../site/robot/banks.mjs';
import {checkPairReceipt} from '../site/robot/bank-panel.mjs';

globalThis.crypto ??= webcrypto;
const file = path => readFileSync(new URL('../' + path, import.meta.url));
const read = path => JSON.parse(file(path));
const dir = 'site/robot/cases/banks/';
const seal = read(dir + 'seal.json'), power = read(dir + 'power.json');
const images = ['days','banks'].map(name => gunzipSync(file('site/robot/cases/' + name + '/archive.bin')));
const audit = read('docs/robot-banks/audit.json');

test('the first chip is the original three-day snapshot; the second stores the whole additional day', async () => {
  checkPairReceipt(seal, power);
  const result = await readBanks(images, seal.pins);
  assert.deepEqual(Buffer.from(serialize(result)), file('docs/robot-banks/replay.json'));
  assert.equal(await digest(Buffer.from(serialize(result))), seal.replay_sha256);
  assert.equal(await digest(file('docs/robot-banks/blind.json')), seal.blind_sha256);
  const old = read('docs/robot-days/replay.json');
  assert.equal(seal.pins[0],old.archive_sha256);
  assert.deepEqual(result.days.slice(0,3),old.days);
  assert.deepEqual(result.banks.map(b => b.study_dates.length), [3,1]);
  const d = read('docs/robot-banks/blind.json').day;
  assert.equal(result.days[3].session,d.session);
  assert.equal(result.days[3].p8_start,0);
  const b = images[1], start = 256 + b.readUInt32LE(4);
  const meta = JSON.parse(b.subarray(256,start));
  assert.equal(meta.waveform_sha256,d.waveform_sha256);
  assert.equal(meta.packets_sha256,d.packets_sha256);
  assert.equal(audit.fit_control.rollover,false);
  assert.equal(audit.allocation.rollover,true);
  assert.equal(audit.allocation.remaining,images[0].length-result.banks[0].used_bytes);
  assert.ok(audit.allocation.combined > images[0].length && result.banks[1].used_bytes <= images[1].length);
});

test('48 exact lookups, including opposite directions and missing days without fallback', async () => {
  const result = await readBanks(images, seal.pins);
  for (const d of result.days) for (const item of d.trials) {
    const {day,index} = lookupDay(result,d.study_date,item.word);
    assert.equal(day.trials[index],item);
    if (item.stop) assert.ok(!('move' in item));
  }
  const actions = word => result.days.map(d => d.trials.find(t => t.word === word))
    .map(t => t.move || t.stop);
  assert.deepEqual(actions('雨伞'), ['right','right','right','left']);
  assert.deepEqual(actions('钥匙'), ['left','conflict','left','unconfirmed']);
  assert.deepEqual(actions('书包'), ['missing','right','missing','missing']);
  assert.throws(() => lookupDay(result,'2000-02-10','雨伞'),/notFound/);
});

test('a missing, swapped, duplicated or damaged bank rejects the entire set in either slot', async () => {
  const [a,b] = images;
  for (const bad of [[a],[b],[a,null],[null,b],[a,a],[b,b],[b,a],[a,b,b]]) {
    await assert.rejects(readBanks(bad,seal.pins),/integrity/);
  }
  for (const i of [0,1]) {
    const copy = images.map(img => Buffer.from(img));
    copy[i][4096] ^= 1;
    await assert.rejects(readBanks(copy, seal.pins), /integrity/);
    for (const edit of [v=>v.off_ns=4999999999,v=>v.cmp_exit=1,v=>v.slot=0,v=>v.off_transfer_refused=false]) {
      const bad = structuredClone(power);
      edit(bad.banks[i]);
      assert.throws(() => checkPairReceipt(seal,bad), /integrity/);
    }
  }
  assert.equal(Object.keys(audit.rejected).length,7);
  for (const r of Object.values(audit.rejected)) assert.ok(r.exit===1 && r.stdout_bytes===0);
});

test('internally valid chips still require the same participant and distinct ordered sessions', async () => {
  const [a,b] = await Promise.all(images.map((bytes,i) => readArchive(bytes,seal.pins[i])));
  for (const change of [
    (part,d) => part.subject = 'synthetic-other',
    (part,d) => d.session = a.days[0].session,
    (part,d) => d.study_date = a.days[0].study_date,
    (part,d) => d.study_date = a.days[2].recall_date,
    (part,d) => d.study_sha256 = a.days[2].study_sha256,
    (part,d) => d.trials[0].trial = a.days[1].trials[2].trial
  ]) {
    const other = structuredClone(b);
    change(other,other.days[0]);
    assert.throws(() => joinBanks([a,other]), /integrity/);
  }
});
