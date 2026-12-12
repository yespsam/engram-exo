import {webcrypto} from 'node:crypto';
import assert from 'node:assert/strict';
import test from 'node:test';
import {report,bit} from '../site/robot/room/century/reader.mjs';
import {digest} from '../site/robot/room/memory.mjs';
globalThis.crypto??=webcrypto;

test('do not trust a blank or unpinned cartridge',async()=>{
  const blank=new Uint8Array(2097152).fill(255);
  await assert.rejects(report(blank,await digest(blank)));
  await assert.rejects(report(blank,'wrong'));
});
test('check source, date, synthetic origin and trial number before parsing a bit',()=>{
  const p={schema:'asend.v0',subject_id:'sam',trial_id:'p7',model_version:'m',session_id:'s',
    source:'synthetic_fixture',timestamp_utc:'t',confidence:null,intent_label:'yes',delivery_status:'delivered'};
  const read=obj=>bit(obj,7,'s','t','m');
  assert.equal(read(p),1);
  for(const k of ['timestamp_utc','session_id','trial_id','model_version','source','subject_id','delivery_status']){
    assert.throws(()=>read({...p,[k]:'other'}));
  }
  assert.equal(read({...p,intent_label:'unknown',delivery_status:'unknown'}),null);
});
