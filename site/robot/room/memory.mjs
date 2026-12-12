// This module is shared by the isolated Node reader and the room page.
// No generator, seed, stored route, scene reference or score is available here.
export const dock = [5,7], stands = [[1,2],[9,2],[1,6],[9,6]];
export const stops = [[2,2],[8,2],[2,6],[8,6]];
const check = ok => { if (!ok) throw Error('integrity'); };
const hex = bytes => Array.from(bytes,n=>n.toString(16).padStart(2,'0')).join('');
export const digest = async bytes => hex(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)));
const decode = bytes => new TextDecoder('utf-8',{fatal:true}).decode(bytes);
const four = [0,1,2,3];

export function route(from, station, restarted=true) {
  const blocked = [...stands,[5,3],[5,4],[5,5]];
  if (restarted) blocked.push([3,5],[7,5]);
  const visited = new Set([...blocked,from].map(String));
  const todo = [[from]];
  for (const path of todo) {
    const [x,z] = path.at(-1);
    if (String([x,z]) === String(stops[station])) return path;
    for (const p of [[x,z-1],[x+1,z],[x,z+1],[x-1,z]]) {
      if (p[0]<0 || p[0]>10 || p[1]<0 || p[1]>8 || visited.has(String(p))) continue;
      visited.add(String(p));
      todo.push([...path,p]);
    }
  }
  throw Error('no route');
}

export async function openRoom(raw, pin) {
  check(raw.byteLength===2097152 && await digest(raw)===pin);
  const v = new DataView(raw.buffer,raw.byteOffset,raw.byteLength);
  const start = 256+v.getUint32(4,true);
  check(decode(raw.subarray(0,4))==='ASB0' && start<raw.length && raw.subarray(40,256).every(n=>n===255));
  const bytes = raw.subarray(256,start);
  check(await digest(bytes)===hex(raw.subarray(8,40)));
  const m = JSON.parse(decode(bytes)), split = start+m.waveform_bytes, end = split+m.packets_bytes;
  check(m.schema==='asend.bank.v0' && Number.isSafeInteger(split) && Number.isSafeInteger(end) &&
        start<split && split<end && end<=raw.length && raw.subarray(end).every(n=>n===255));
  const wave = raw.subarray(start,split), ledger = raw.subarray(split,end);
  check(await digest(wave)===m.waveform_sha256 && await digest(ledger)===m.packets_sha256);
  check(decode(wave.subarray(0,4))==='EXO1' && wave[4]===1 && wave[5]===0 &&
        decode(wave.subarray(32,64)).replace(/\0+$/,'')==='sam-clock-v1');
  const text = decode(ledger);
  check(text.endsWith('\n'));
  const rows = text.slice(0,-1).split('\n').map(s=>JSON.parse(s));
  check(rows.length%7===0 && rows.length<=224 && wave.length===64+4*rows.length && wave.subarray(64).every(n=>!n));
  const events = [], seen = new Set();
  let last = '';
  for (let i=0; i<rows.length; i+=7) {
    const stamp = rows[i].timestamp_utc;
    check(/^2000-03-0[1-4]T[0-9:]{8}Z$/.test(stamp) && stamp>last);
    last = stamp;
    const day = Number(stamp.slice(8,10));
    const bits = rows.slice(i,i+7).map((r,k)=>{
      check(r.schema==='asend.v0' && r.model_version==='sam-room-v1' && r.subject_id==='sam' &&
            r.source==='synthetic_fixture' && r.session_id==='room-day-'+day && r.timestamp_utc===stamp &&
            r.trial_id==='p'+(i+k) && r.confidence===null && Object.keys(r).length===10);
      if (r.delivery_status==='unknown' && r.intent_label==='unknown') return null;
      check(r.delivery_status==='delivered' && ['yes','no'].includes(r.intent_label));
      return Number(r.intent_label==='yes');
    });
    const [a,b,u,w,s,reward,affect] = bits;
    check(a!==null && b!==null && s!==null && (u===null)===(w===null));
    const item = 2*a+b, station = u===null ? null : 2*u+w;
    const source = s ? 'seen' : 'relay';
    const key = [day,item,source].join('/');
    check(!seen.has(key)); seen.add(key);
    if (s) check(reward!==null);
    else check(reward===null && affect===null && station!==null);
    events.push({day,item,station,source,reward,affect,stamp});
  }
  const through = events.at(-1).day;
  for (let d=1;d<=through;d++) for (const i of four) check(seen.has([d,i,'relay'].join('/')));
  return {through,events};
}

export function recall(room,day,item) {
  check(Number.isInteger(day) && day>=1 && day<=4 && four.includes(item));
  const today = room.events.filter(e=>e.day===day && e.item===item);
  const sight = today.find(e=>e.source==='seen');
  const relay = today.find(e=>e.source==='relay');
  const station = sight?.station ?? null;
  const counts = four.map(i=>room.events.filter(e=>e.day<=day && e.source==='seen' && e.item===i && e.reward===1).length);
  const favorites = day>room.through ? [] : four.filter(i=>counts[i]===Math.max(...counts));
  return {day,item,station,source:sight?'seen':relay?'relay':'unknown',stamp:sight?.stamp ?? null,
    affect:sight?.affect ?? null, heard:relay?.station ?? null, counts:day>room.through ? null : counts,
    favorites, path:station===null ? [dock] : route(dock,station)};
}
