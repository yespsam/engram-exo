import assert from 'node:assert/strict';
import {test} from 'node:test';
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {handler} from './functions/runs.mjs';
import {simulate,digest,model} from '../site/community/fly-choice-v1.mjs';
import {modelHash} from '../site/community/model-hash.mjs';

test('the published source hash identifies the browser and server model',async()=>{
  const bytes=await readFile(new URL('../site/community/fly-choice-v1.mjs',import.meta.url));
  assert.equal(createHash('sha256').update(bytes).digest('hex'),modelHash);
});
test('submission is reproducible, idempotent and scoped to its ledger',async()=>{
  const records=new Map();
  const api=handler({
    async get(k){return records.get(k)??null;},
    async setJSON(k,v){if(records.has(k))return {modified:false};records.set(k,v);return {modified:true};},
    async list({prefix}){return {blobs:[...records.keys()].filter(k=>k.startsWith(prefix)).map(key=>({key}))};}
  });
  const url='https://example.test/api/runs';
  const post=(input,space='public')=>api(new Request(url+'?space='+space,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(input)}));
  for(const condition of ['swap','empty','short']){
    const settings={condition,seed:123,training:16}, data=simulate(settings);
    assert.equal(data.test.length,32);
    const sha256=await digest(data);
    const input={...settings,model,id:Date.now()+'-'+crypto.randomUUID(),participant:'F-1234567890abcdef',sha256};
    const results=await Promise.all([post(input,'check'),post(input,'check')]);
    assert.deepEqual(results.map(r=>r.status).sort(),[200,201]);
    const saved=await results[0].json();
    assert.deepEqual(saved.data,data);
    assert.equal((await post({...input,sha256:'0'.repeat(64)},'check')).status,422);
    assert.equal((await post({...input,participant:'F-0234567890abcdef'},'check')).status,409);
    assert.equal((await api(new Request(url+'?id='+input.id))).status,404);
  }
  assert.deepEqual((await (await api(new Request(url))).json()).records,[]);
  assert.equal((await (await api(new Request(url+'?space=check'))).json()).records.length,3);
});
