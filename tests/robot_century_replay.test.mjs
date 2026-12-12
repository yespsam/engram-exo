import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {webcrypto} from 'node:crypto';
import {gunzipSync} from 'node:zlib';
import {digest} from '../site/robot/room/memory.mjs';
import {history,hashJSON} from '../site/robot/room/century/reader.mjs';

globalThis.crypto??=webcrypto;
const file=path=>readFileSync(new URL('../'+path,import.meta.url));
const root='site/robot/room/century/log/';

test('both hundred-day cold archives reproduce every daily decision and prior history hash',async()=>{
  const log=file(root+'receipt.json');
  assert.equal(await digest(log),'1d0e0ec3dd8ca540604d5e2bb8784216fbca2278be0f2170d73d57fa6ee896bd');
  const {batches}=JSON.parse(log);
  for(const batch of ['a','b']){
    const raw=gunzipSync(file(root+batch+'.bin'));
    const pin=batches[batch].final;
    const days=await history(raw,pin);
    assert.equal(days.length,100);
    const replies=file('docs/sam-century/'+batch+'-decisions.jsonl');
    assert.equal(await digest(replies),batches[batch].hashes['decisions.jsonl']);
    const rows=replies.toString().trimEnd().split('\n').map(s=>JSON.parse(s));
    assert.equal(rows.length,100);
    for(const [i,[today,hash,future]] of rows.entries()){
      assert.deepEqual(days[i],today);
      assert.equal(await hashJSON(days.slice(0,i+1)),hash);
      assert.deepEqual(future,[i+2,Array(4).fill(Array(5).fill(null)),null,[]]);
    }
    raw[4096]^=1;
    await assert.rejects(history(raw,pin),/integrity/);
  }
});
