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

test('a follow-up links to the original receipt and changes only the condition',async()=>{
  const records=new Map();
  const api=handler({
    async get(k){return records.get(k)??null;},
    async setJSON(k,v){if(records.has(k))return {modified:false};records.set(k,v);return {modified:true};}
  });
  const endpoint='https://example.test/api/runs';
  const post=(input,space='public')=>api(new Request(endpoint+'?space='+space,{method:'POST',
    headers:{'Content-Type':'application/json'},body:JSON.stringify(input)}));
  async function input(condition,extras={}){
    const r={model,id:Date.now()+'-'+crypto.randomUUID(),participant:'F-1234567890abcdef',
      seed:415,training:16,condition,...extras};
    r.sha256=await digest(simulate(r));
    return r;
  }
  const source=await input('swap');
  const parent=await(await post(source)).json();
  assert.equal(parent.parentId,undefined);
  const second=await input('empty',{parentId:parent.id,participant:'F-1234567890abcdee'});
  const saved=await post(second);
  assert.equal(saved.status,201);
  const child=await saved.json();
  assert.equal(child.parentId,parent.id);
  assert.equal(child.parentSha256,parent.sha256);
  assert.notEqual(child.participant,parent.participant);
  assert.equal((await post(second)).status,200);
  const detached={...second};delete detached.parentId;
  assert.equal((await post(detached)).status,409);
  assert.equal((await post(second,'check')).status,404);
  for(const change of [{seed:42},{training:8},{condition:'swap'}]){
    assert.equal((await post(await input('empty',{parentId:parent.id,...change}))).status,422);
  }
  assert.equal(records.size,2);
});
