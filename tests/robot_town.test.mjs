import test from 'node:test';
import assert from 'node:assert/strict';
import {route,points,plan,closure} from '../site/robot/town/life.mjs';
const base=[1,2,1,2];
const start={visit:1,reward:1,direct:null,heard:[1,0]};
test('ties, recent visits and hearsay-only days',()=>{
  const first=plan(base,[]);
  assert.equal(first.visit,1);
  assert.equal(first.job,null);
  const next=plan(base,[start]);
  assert.equal(next.visit,3);
  assert.equal(next.job,null);
  assert.deepEqual(next.stops,[7,3,8,7]);
});
test('only yesterday’s direct request is picked up, then return home',()=>{
  const p=plan(base,[{...start,direct:[2,2]}]);
  assert.deepEqual(p.stops,[7,3,2,6,8,7]);
  assert.equal(plan(base,[{...start,direct:[2,2]},start]).job,null);
  assert.deepEqual(plan(base,Array(28).fill(start)),{end:true,day:28,at:7});
});
test('walk around the closed street instead of crossing the barrier',()=>{
  const stop=closure(4), path=points(8,route(8,7,stop));
  assert.equal(route(8,7,null).length,4);
  assert.equal(path.length-1,16);
  assert(!path.some(p=>String(p)===String(stop)));
  assert.equal(route(0,0,null),'');
});
