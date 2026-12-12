// Read the synthetic room ledger only after checking its externally pinned image.
import {digest} from '../memory.mjs';
const check = ok=>{if (!ok) throw Error('integrity')};
const decode = raw=>new TextDecoder('utf-8',{fatal:true}).decode(raw);
const ids = [0,1,2,3];
const iso = day=>new Date(Date.UTC(2001,0,day)).toISOString().slice(0,10);
export const hashJSON = obj=>digest(new TextEncoder().encode(JSON.stringify(obj)));

export async function ledger(raw,pin) {
  check(raw.length===2097152 && await digest(raw)===pin && decode(raw.slice(0,4))==='ASB0');
  const len=new DataView(raw.buffer,raw.byteOffset).getUint32(4,true);
  const meta=raw.slice(256,256+len);
  check(await digest(meta)===Array.from(raw.slice(8,40),x=>x.toString(16).padStart(2,'0')).join(''));
  const m=JSON.parse(decode(meta));
  const start=256+len, split=start+m.waveform_bytes, end=split+m.packets_bytes;
  check(m.schema==='asend.bank.v0' && start<split && split<end && end<=raw.length &&
        raw.subarray(40,256).every(x=>x===255) && raw.subarray(end).every(x=>x===255));
  const wave=raw.subarray(start,split), data=raw.subarray(split,end);
  check(await digest(wave)===m.waveform_sha256 && await digest(data)===m.packets_sha256);
  const text=decode(data);
  check(text.endsWith('\n'));
  const packets=text.slice(0,-1).split('\n').map(x=>JSON.parse(x));
  check(decode(wave.slice(0,4))==='EXO1' && wave[4]===1 && wave[5]===0 &&
    decode(wave.slice(32,64)).replace(/\0+$/,'')==='sam-clock-v1' &&
    wave.length===64+packets.length*4 && wave.subarray(64).every(x=>!x));
  return packets;
}

export function bit(p,n,session,stamp,model) {
  check(p.schema==='asend.v0' && p.subject_id==='sam' && p.source==='synthetic_fixture' &&
    p.trial_id==='p'+n && p.session_id===session && p.timestamp_utc===stamp &&
    p.model_version===model && p.confidence===null && Object.keys(p).length===10);
  if(p.intent_label==='unknown' && p.delivery_status==='unknown')return null;
  check(p.delivery_status==='delivered' && ['yes','no'].includes(p.intent_label));
  return Number(p.intent_label==='yes');
}

export async function history(raw,pin) {
  const packets=await ledger(raw,pin);
  check(packets.length%7===0 && packets.length<=5600);
  const days=[];
  let last='';
  for(let n=0;n<packets.length;n+=7){
    const p=packets[n], stamp=p.timestamp_utc;
    const d=Number(p.session_id.split('-').at(-1));
    check(Number.isInteger(d)&&d>0&&d<=100&&d<=days.length+1&&d>=days.length&&
      stamp>last&&stamp.startsWith(iso(d)+'T09:')&&stamp.endsWith(':00Z'));
    last=stamp;
    if(d>days.length)days.push(ids.map(()=>[null,null,null,null,null]));
    const [a,b,c,e,seen,reward,affect]=packets.slice(n,n+7).map((x,j)=>bit(x,n+j,'room-day-'+d,stamp,'sam-room-v1'));
    check(a!==null&&b!==null&&seen!==null&&(c===null)===(e===null));
    const item=2*a+b, place=c===null?null:2*c+e, record=days[d-1][item];
    if(seen){
      check(record[0]===null&&reward!==null&&/^0[0-3]$/.test(stamp.slice(14,16)));
      record.splice(0,4,stamp,place,affect,reward);
    } else {
      check(record[4]===null&&place!==null&&reward===null&&affect===null&&stamp.slice(14,16)===String(10+item));
      record[4]=place;
    }
  }
  const counts=[0,0,0,0];
  return days.map((records,i)=>{
    records.forEach((r,j)=>{check(r[4]!==null);if(r[3]===1)counts[j]++});
    return [i+1,records,[...counts],ids.filter(j=>counts[j]===Math.max(...counts))];
  });
}

export async function report(raw,pin) {
  const days=await history(raw,pin);
  const query=d=>days[d-1]??[d,ids.map(()=>Array(5).fill(null)),null,[]];
  return [query(days.length),await hashJSON(days),query(days.length+1)];
}
