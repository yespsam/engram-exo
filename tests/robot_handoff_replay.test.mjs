import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {webcrypto} from 'node:crypto';
import {digest} from '../site/robot/room/memory.mjs';
import {readTasks} from '../site/robot/room/relay/plan.mjs';
globalThis.crypto ??= webcrypto;

test('the browser planner reproduces the blind replies from every delivery',async()=>{
  const file = name=>readFileSync(new URL('../'+name,import.meta.url));
  const log = 'site/robot/room/relay/log/';
  const {deliveries} = JSON.parse(file(log+'receipt.json'));
  let replies = '';
  for (const d of deliveries) {
    const raw = d.image==='blank'?Buffer.alloc(2097152,255):gunzipSync(file(log+d.image+'.bin'));
    if (d.mode==='flip') raw[4096]^=1;
    assert.equal(await digest(raw),d.input_sha256);
    if (d.mode==='flip') {
      await assert.rejects(readTasks(raw,d.pin),/integrity/);
      assert.equal(d.stdout_bytes,0);
    } else {
      const line = JSON.stringify(await readTasks(raw,d.pin))+'\n';
      assert.equal(await digest(Buffer.from(line)),d.decision_sha256);
      replies += line;
    }
  }
  assert.equal(replies,file('docs/sam-handoff/decisions.jsonl').toString());
});
