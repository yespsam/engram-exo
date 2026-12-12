import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {webcrypto} from 'node:crypto';
import {gunzipSync} from 'node:zlib';
import {digest, lookupDay, serialize} from '../site/robot/reader.mjs';
import {readBanks} from '../site/robot/banks.mjs';
import {readPending, recoveryPin} from '../site/robot/recovery.mjs';
import {checkRecoveryPower} from '../site/robot/recovery-panel.mjs';

globalThis.crypto ??= webcrypto;
const file = path => readFileSync(new URL('../' + path, import.meta.url));
const dir = 'site/robot/cases/';
const receipt = file(dir + 'recovery/seal.json'), seal = JSON.parse(receipt);
const power = JSON.parse(file(dir + 'recovery/power.json'));
const [first, partial, second] = ['days','recovery','banks'].map(name => gunzipSync(file(dir + name + '/archive.bin')));

test('the scheduled cut leaves an erased commit page and exactly half the middle body page', async () => {
  assert.equal(await digest(receipt), recoveryPin);
  const pages = [];
  for (let i=256; i<second.length; i+=256) {
    if (second.subarray(i,i+256).some(x => x !== 255)) pages.push(i);
  }
  assert.equal(seal.cut_address, pages[Math.floor(pages.length/2)]);
  const expected = Buffer.alloc(second.length,255);
  second.copy(expected,256,256,seal.cut_address + 128);
  assert.ok(partial.equals(expected));
  assert.equal(await digest(partial), seal.pending_sha256);
  assert.equal(seal.programmed_in_page,128);
});

test('the pending reader recovers only three days and the strict reader requires both complete chips', async () => {
  const original = await readPending([first, partial], receipt);
  assert.deepEqual(Buffer.from(serialize(original)), file('docs/robot-days/replay.json'));
  for (const r of original.days[0].trials)
    assert.throws(() => lookupDay(original, '2000-02-11', r.word), /notFound/);
  await assert.rejects(readBanks([first, partial], seal.pins), /integrity/);
  const full = await readBanks([first, second], seal.pins);
  assert.deepEqual(Buffer.from(serialize(full)), file('docs/robot-banks/replay.json'));
  assert.deepEqual(full.days.slice(0,3), original.days);
});

test('a missing, altered, blank, displaced or committed chip cannot authorize partial recovery', async () => {
  for (const pair of [[first], [first, null], [partial,first], [first, first], [first,second],
                       [first,Buffer.alloc(partial.length,255)], [first,partial,second]]) {
    await assert.rejects(readPending(pair,receipt),/integrity/);
  }
  for (const i of [0,1]) for (const offset of [0, 4096, seal.cut_address+128, partial.length-1]) {
    const pair = [Buffer.from(first), Buffer.from(partial)];
    pair[i][offset] ^= 1;
    await assert.rejects(readPending(pair,receipt),/integrity/);
  }
  for (const other of [file(dir + 'banks/seal.json'), receipt.subarray(1),
                       Buffer.from(serialize({...seal, state:'committed'}))]) {
    await assert.rejects(readPending([first,partial],other),/integrity/);
  }
});

test('power receipts are phase specific and both chips must meet the measured outage minimum', () => {
  for (const [phase, pending] of [[power.pending, true],[power.restored, false]]) {
    checkRecoveryPower(seal,phase,pending);
    assert.throws(() => checkRecoveryPower(seal,phase,!pending),/integrity/);
    for (const i of [0,1]) {
      for (const patch of [{off_ns:4999999999},{off_transfer_refused:false},{power_on_status:1},
                           {power_on_jedec:'other'},{archive_sha256:''},{cmp_exit:2}]) {
        const bad = structuredClone(phase);
        Object.assign(bad.banks[i],patch);
        assert.throws(() => checkRecoveryPower(seal,bad,pending),/integrity/);
      }
    }
  }
});
