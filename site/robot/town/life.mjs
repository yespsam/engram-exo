// The browser and the isolated morning process share this policy. No world or score here.
import {bit,ledger,history} from '../room/century/reader.mjs';
export const nodes=[[2,3],[14,3],[2,7],[14,7],[2,11],[14,11],[8,3],[8,11],[8,7]];
export const home=7, square=8;
const ids=[0,1,2,3];
const check=v=>{if(!v)throw Error('integrity')};
export const dateOf=day=>new Date(Date.UTC(2001,3,10+day)).toISOString().slice(0,10);
export const closure=day=>day%7===4?[8,9]:day%7===6?[5,7]:null;
const vectors={N:[0,-1],E:[1,0],S:[0,1],W:[-1,0]};
const street=(x,z)=>x>=2&&x<=14&&z>=3&&z<=11&&([2,8,14].includes(x)||[3,7,11].includes(z));
const same=(a,b)=>a[0]===b[0]&&a[1]===b[1];

export function route(start,finish,blocked){
  const queue=[[nodes[start],'']], used=new Set([String(nodes[start]),String(blocked)]);
  for(const [[x,z],steps] of queue){
    if(same([x,z],nodes[finish]))return steps;
    for(const [dir,[dx,dz]] of Object.entries(vectors)){
      const p=[x+dx,z+dz];
      if(!street(...p)||used.has(String(p)))continue;
      used.add(String(p));
      queue.push([p,steps+dir]);
    }
  }
  throw Error('blocked');
}

export function points(start,steps){
  const path=[nodes[start]];
  for(const step of steps){
    const [x,z]=path.at(-1), [dx,dz]=vectors[step];
    path.push([x+dx,z+dz]);
  }
  return path;
}

function morning(base,days){
  const values=base.slice();
  for(const row of days)values[row.visit]+=row.reward;
  for(const row of days.slice(-4))values[row.visit]-=5;
  const candidates=ids.filter(i=>values[i]===Math.max(...values));
  return [candidates[days.length%candidates.length],values];
}

export function plan(base,days){
  const day=days.length+1;
  if(day===29)return {end:true,day:28,at:home};
  check(day>=1&&day<=28);
  const [visit,values]=morning(base,days);
  const job=days.at(-1)?.direct??null;
  const stops=[home,visit];
  if(job)stops.push(job[0],4+job[1]);
  stops.push(square,home);
  const legs=stops.slice(1).map((stop,i)=>route(stops[i],stop,closure(day)));
  return {day,visit,values,withoutRoom:morning([0,0,0,0],days)[0],job,stops,legs};
}

export function parseTown(rows){
  check(rows.length>0&&rows.length<=28*28&&rows.length%7===0);
  const days=[];
  let last='';
  for(let n=0;n<rows.length;n+=7){
    const stamp=rows[n].timestamp_utc;
    const d=Number(rows[n].session_id.slice(5)), time=stamp.slice(11,16);
    check(Number.isInteger(d)&&d>=1&&d<=28&&stamp>last&&stamp===dateOf(d)+'T'+time+':00Z');
    last=stamp;
    const bits=rows.slice(n,n+7).map((p,i)=>bit(p,n+i,'town-'+d,stamp,'sam-town-v1'));
    check(!bits.slice(0,5).includes(null));
    const item=2*bits[0]+bits[1], resident=2*bits[2]+bits[3], pair=[item,resident];
    const [, , , , seen,reward,affect]=bits;
    if(time==='09:00'){
      check(d===days.length+1&&resident===3&&seen&&reward!==null&&affect!==null);
      days.push({visit:item,reward,affect,delivered:null,direct:null,heard:null});
    }else{
      check(d===days.length&&resident<3&&reward===null&&affect===null);
      const row=days.at(-1);
      if(time==='14:00'&&seen)row.delivered=pair;
      else if(d<28&&time==='17:00'&&seen)row.direct=pair;
      else if(d<28&&time==='17:10'&&!seen)row.heard=pair;
      else throw Error('integrity');
    }
  }
  check(days.every((row,i)=>Boolean(row.heard)===(i<27)));
  return days;
}

export async function openTown(room,roomPin,town,townPin){
  const old=await history(room,roomPin);
  check(old.length===100);
  const days=town?parseTown(await ledger(town,townPin)):[];
  return {old,base:old.at(-1)[2],days};
}
