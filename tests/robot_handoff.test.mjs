import assert from 'node:assert/strict';
import test from 'node:test';
import {webcrypto} from 'node:crypto';
import {digest, dock, stops} from '../site/robot/room/memory.mjs';
import {plan,readTasks} from '../site/robot/room/relay/plan.mjs';
globalThis.crypto ??= webcrypto;

const seen = (day,item,station)=>({day,item,station,stamp:'d'+day,source:'seen'});
const events = [seen(1,0,2),seen(2,1,2),seen(3,1,3)];

test('follow a location, then the new item, before returning home',()=>{
  const task = plan(events,1,0);
  assert.deepEqual(task.evidence.map(e=>e.item),[0,1,1]);
  assert.deepEqual(task.legs.map(leg=>leg[0]),[dock,stops[2],stops[3]]);
  assert.deepEqual(task.legs.map(leg=>leg.at(-1)),[stops[2],stops[3],dock]);
});

test('missing, hearsay and ambiguous records block all legs, including the first',()=>{
  for (const idx of [0,1,2]) for (const change of [{station:null},{source:'relay'}]) {
    const rows = events.map((e,i)=>i===idx?{...e,...change}:e);
    assert.deepEqual(plan(rows,1,0).legs,[]);
  }
  assert.equal(plan([...events,seen(2,3,2)],1,0).status,'unknown');
  assert.equal(plan([...events,seen(3,1,2)],1,0).status,'unknown');
});

test('the blank control needs its own pin, damaged copies fail closed',async()=>{
  const raw = new Uint8Array(2097152).fill(255);
  const pin = await digest(raw);
  await assert.rejects(readTasks(raw,'other'),/integrity/);
  const tasks = await readTasks(raw,pin);
  assert.equal(tasks.length,8);
  assert.ok(tasks.every(t=>t.status==='unknown' && !t.legs.length));
  raw[4096]^=1;
  await assert.rejects(readTasks(raw,pin),/integrity/);
  await assert.rejects(readTasks(raw,await digest(raw)),/integrity/);
});
