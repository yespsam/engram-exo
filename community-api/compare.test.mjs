import {test} from 'node:test';
import assert from 'node:assert/strict';
import {simulate} from '../site/community/fly-choice-v1.mjs';
import {compareChoices} from '../site/community/compare.mjs';

const base={seed:455378677,training:16,condition:'swap'};
test('aligned comparisons count the changed choices; repeats do not add a condition',()=>{
  const first=simulate(base),second=simulate({...base,condition:'empty'});
  const pair=compareChoices(first,second);
  assert.equal(pair.kind,'paired');
  assert.equal(pair.net,second.summary.changedA-first.summary.changedA);
  assert.equal(pair.aToB+pair.bToA,first.test.filter((r,i)=>r.changed!==second.test[i].changed).length);
  assert.equal(compareChoices(first,simulate(base)).kind,'repeat');
  assert.equal(compareChoices(second,first).net,-pair.net);
});
test('changes in draws or training length cannot produce paired trial comparisons',()=>{
  const first=simulate(base);
  for(const change of [{seed:0},{training:32}]){
    assert.deepEqual(compareChoices(first,simulate({...base,...change,condition:'empty'})),{kind:'different-settings'});
  }
  const altered=simulate({...base,condition:'short'});altered.test[1].draw++;
  assert.throws(()=>compareChoices(first,altered),/Unpaired/);
});
