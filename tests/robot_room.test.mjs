import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {webcrypto} from 'node:crypto';
import {openRoom, recall, digest, dock} from '../site/robot/room/memory.mjs';

globalThis.crypto ??= webcrypto;
const file = name => readFileSync(new URL('../'+name,import.meta.url));
const root = 'site/robot/room/log/';
const receipt = JSON.parse(file(root+'receipt.json'));
const lines = file('docs/sam-room/decisions.jsonl').toString().trim().split('\n');

test('every snapshot reproduces the sealed isolated robot output byte for byte', async () => {
  for (const [i,r] of receipt.runs.entries()) {
    const image = gunzipSync(file(root+r.batch+'-'+r.snapshot+'.bin'));
    const room = await openRoom(image,r.archive_sha256);
    const result = [];
    for (let d=1;d<=4;d++) for (let j=0;j<4;j++) result.push(recall(room,d,j));
    assert.equal(JSON.stringify(result),lines[i]);
    assert.equal(await digest(Buffer.from(lines[i]+'\n')),r.decision_sha256);
    for (const offset of [0,4096,image.length-1]) {
      const copy = Buffer.from(image);
      copy[offset] ^= 1;
      await assert.rejects(openRoom(copy,r.archive_sha256),/integrity/);
    }
  }
});

test('a newer relay, another date and a preference cannot supply a missing sighting', async () => {
  for (const r of receipt.runs.filter(r=>r.snapshot==='masked')) {
    const room = await openRoom(gunzipSync(file(root+r.batch+'-masked.bin')),r.archive_sha256);
    for (const i of [0,3]) {
      assert.notEqual(recall(room,3,i).station,null);
      const item = recall(room,4,i);
      assert.equal(item.station,null);
      assert.notEqual(item.heard,null);
      assert.deepEqual(item.path,[dock]);
    }
    assert.equal(recall(room,4,3).source,'relay');
    assert.equal(recall(room,4,2).affect,null);
    assert.ok(recall(room,4,2).path.length>1);
    assert.throws(()=>recall(room,5,1));
  }
});
