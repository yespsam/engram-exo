// Generate the decision ledger only. Aggregates are produced by a separate scorer.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {simulate,digest} from '../site/community/fly-choice-v1.mjs';

const batch=process.argv[2];
assert.ok(['initial','replication'].includes(batch), 'Choose initial or replication');
const modelFile=new URL('../site/community/fly-choice-v1.mjs',import.meta.url);
const hash=input=>createHash('sha256').update(input).digest();
assert.equal(hash(await readFile(modelFile)).toString('hex'),'93a218e47afd1fd17b2bf546663a9673212a5b878080d635ba9d95203a69a7bf');

const used=new Set([455378677]);
const seeds=[];
for(const name of ['initial','replication']){
  for(let index=0;index<256;index++){
    const seed=hash('engram-exo/fly-choice-seeds/v1/'+name+'/'+index).readUInt32BE(0);
    assert.ok(!used.has(seed),'Seed collision');
    used.add(seed);
    if(name===batch)seeds.push(seed);
  }
}
for(const seed of seeds){
  const run=condition=>simulate({condition,seed,training:16});
  const swap=run('swap'),empty=run('empty');
  assert.deepEqual(swap.history,empty.history);
  assert.equal(swap.weights.original,empty.weights.original);
  swap.test.forEach((row,i)=>{
    assert.equal(row.draw,empty.test[i].draw);
    assert.equal(row.original,empty.test[i].original);
  });
  const choices=(r,k)=>r.test.map(row=>row[k]).join('');
  const record={seed,original:choices(swap,'original'),swap:choices(swap,'changed'),empty:choices(empty,'changed'),
    swapSha256:await digest(swap),emptySha256:await digest(empty)};
  process.stdout.write(JSON.stringify(record)+'\n');
}
