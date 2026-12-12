import {readFileSync} from 'node:fs';
import {webcrypto} from 'node:crypto';
import {gunzipSync} from 'node:zlib';
import test from 'node:test';
import assert from 'node:assert/strict';
import {digest} from '../site/robot/room/memory.mjs';
import {openTown,plan} from '../site/robot/town/life.mjs';
globalThis.crypto??=webcrypto;
const file=name=>readFileSync(new URL('../'+name,import.meta.url));
const log='site/robot/town/log/';
test('the cold diary alone recovers the finite season with no lookup of stored paths',async()=>{
  const receipt=file(log+'receipt.json');
  assert.equal(await digest(receipt),'caf8ebcc0415693a23b8b3b63c56d462e740608133a7936618c20fec2bad4d77');
  for(const b of ['a','b']){
    const seal=JSON.parse(receipt).batches[b];
    const home=gunzipSync(file('site/robot/room/century/log/'+b+'.bin'));
    const town=gunzipSync(file(log+b+'.bin'));
    const {base,days}=await openTown(home,seal.room,town,seal.final);
    assert.equal(days.length,28);
    const lines=Array.from({length:29},(_,i)=>JSON.stringify(plan(base,days.slice(0,i)))+'\n');
    assert.equal(lines.join(''),file('docs/sam-town/'+b+'-decisions.jsonl').toString());
    assert.equal(await digest(Buffer.from(lines.join(''))),seal.hashes['decisions.jsonl']);
    for(const raw of [home,town]){
      raw[4096]^=1;
      await assert.rejects(openTown(home,seal.room,town,seal.final),/integrity/);
      raw[4096]^=1;
    }
    const opposite=JSON.parse(receipt).batches[b==='a'?'b':'a'];
    await assert.rejects(openTown(home,opposite.room,town,seal.final),/integrity/);
  }
});
