import {digest} from '../room/memory.mjs';
import {createHarbor,palette} from './harbor.mjs';
import {openTown,plan,points,closure,dateOf} from './life.mjs';

const pin='caf8ebcc0415693a23b8b3b63c56d462e740608133a7936618c20fec2bad4d77';
const $=id=>document.getElementById(id);
const params=new URLSearchParams(location.search), section=location.hash;
const en=params.get('lang')==='en';
const t=(zh,english)=>en?english:zh;
const places=t(['咖啡馆','灯塔','温室','图书馆','米拉家','阿洛家','诺瓦家','家','钟楼广场'],
  ['Café','Lighthouse','Greenhouse','Library','Mira’s','Arlo’s','Nova’s','Home','Clock plaza']);
const items=t(['杯子','台灯','盆栽','书本'],['Cup','Lamp','Plant','Book']);
const friends=t(['米拉','阿洛','诺瓦'],['Mira','Arlo','Nova']);
const motion=matchMedia('(prefers-reduced-motion: reduce)');
const pressed=(el,value)=>el.setAttribute('aria-pressed',String(value));
const pad=x=>String(x).padStart(2,'0');
const time=m=>pad(Math.floor(m/60))+':'+pad(Math.floor(m%60));
const set=(id,value)=>$(id).textContent=value;
const check=x=>{if(!x)throw Error('archive')};
const pair=([item,person])=>friends[person]+' · '+items[item];
const elem=(tag,value)=>{const el=document.createElement(tag);el.textContent=value;return el};
const clockStart=420, clockEnd=1200;
if(en){
  document.documentElement.lang='en';document.title='sam · Tidehaven · RE:ME';
  document.querySelectorAll('[data-en]').forEach(el=>el.textContent=el.dataset.en);
  document.querySelectorAll('[data-en-label]').forEach(el=>el.setAttribute('aria-label',el.dataset.enLabel));
  $('home').href='../../en.html';$('back').href='../room/?lang=en';set('lang','中文');
}
let batch=params.get('batch')==='b'?'b':'a',day=Number(params.get('day')||1);
let minutes=params.get('end')==='1'?clockEnd:clockStart;
let active, journey, entries, path, count, total, table, plans, epoch=0, stage=-1;
let running=false, speed=1, trace=true, labels=true, frame, previous, lit=-1;
const harbor=createHarbor($('map'),inspect);
const setPlaying=flag=>{
  cancelAnimationFrame(frame);
  running=flag;
  if(running){previous=performance.now();frame=requestAnimationFrame(tick)}
  set('play',running?t('暂停','Pause'):minutes>=clockEnd?t('重播','Replay'):t('播放','Play'));
};
function tick(now){
  minutes=Math.min(clockEnd,minutes+Math.max(0,Math.min(100,now-previous))*.044*speed);
  previous=now;
  if(minutes===clockEnd){
    if(day<28 && $('auto').checked){select(day+1,clockStart,true);return}
    setPlaying(false);sync();
  }
  draw();
  if(running)frame=requestAnimationFrame(tick);
}
function sync(){
  const p=new URLSearchParams({batch,day});
  if(minutes===clockEnd)p.set('end',1);
  if(en)p.set('lang','en');
  history.replaceState(null,'','?'+p);
  if(en)p.delete('lang');else p.set('lang','en');
  $('lang').href='?'+p;
}

function inspect(i){
  setPlaying(false);
  const visits=journey.stops.map((v,j)=>v===i?time(entries[j].at):'').filter(Boolean);
  const note=i<4?items[i]:i<7?friends[i-4]:i===7?t('充电座','Dock'):t('傍晚接单','Evening meetup');
  set('detail',places[i]+' · '+note+' · '+(visits.join(' / ')||t('今天没去','No visit today'))+'  ×');
  $('detail').hidden=false;draw();
}

function itinerary(){
  const j=journey, row=table.days[day-1], pickup=j.job;
  const events=[[clockStart,t('从家出发','Leave home')],[540,t('先去 · ','Visit · ')+places[j.visit]]];
  if(pickup){
    events.push([690,t('取件 · ','Pick up · ')+items[pickup[0]]],
      [840,t('送到','Deliver to ')+friends[pickup[1]]+t('家','')]);
  }
  const atPlaza=day===28?t('广场亮灯 · 告别','Farewell lights'):row.direct?
    t('接单 · ','Request · ')+pair(row.direct):t('只听到转述 · 不接单','Hearsay · No order');
  events.push([1020,atPlaza],[clockEnd,day===28?t('四周结束 · 回到家','Season ends at home'):t('回家存档','Home · Save')]);
  path=[points(7,'')[0]];
  entries=events.map(([at,text],i)=>{
    if(i)path.push(...points(j.stops[i-1],j.legs[i-1]).slice(1));
    return {at,text,step:path.length-1,node:j.stops[i]};
  });
  $('story').replaceChildren(...entries.map(e=>{
    const button=elem('button',''), dot=elem('i',''), stamp=elem('span',time(e.at));
    dot.style.setProperty('--dot',palette[e.node]);
    stamp.className='stamp';
    button.append(stamp,dot,e.text);
    button.onclick=()=>jump(e.at);
    return button;
  }));
}
function summary(){
  const j=journey;
  set('week',t('第 '+Math.ceil(day/7)+' 周','WEEK '+Math.ceil(day/7))+' / 4');
  set('day',t('第 '+day+' 天','Day '+day));
  set('date',dateOf(day));
  $('prev').disabled=day===1;$('next').disabled=day===28;
  [...$('calendar').children].forEach((el,i)=>pressed(el,day===i+1));
  set('road',closure(day)?t('施工绕行','Road closure'):day%7===0?t('周末换片','New carrier'):t('道路畅通','Open streets'));
  set('headline',t('第一站为什么去'+places[j.visit]+'？','Why start at the '+places[j.visit].toLowerCase()+'?'));
  set('badge',t('去掉房间计数 → ','Without room counts → ')+places[j.withoutRoom]);
  const prior=table.days[day-2];
  const job=j.job?t('昨天亲自接到委托，今天要给'+friends[j.job[1]]+'送'+items[j.job[0]]+'。','Yesterday’s request is for '+friends[j.job[1]]+' · '+items[j.job[0]]+'.'):
    prior?t('昨天只听说「'+pair(prior.heard)+'」，今天不取件、不送件。','Only a rumor yesterday ('+pair(prior.heard)+'). No pickup or delivery today.'):
      t('今天刚搬来，还没接到委托。','It’s moving day. No errands yet.');
  set('why',t('房间累计奖励加上镇里早晨获得的奖励，最近四天里每选过一次就减 5 分。平分时按日号轮换。','Room rewards + morning rewards − 5 per morning visit in the last four days. Ties rotate by day.')+' '+job);
  const earlier=table.days.slice(0,day-1);
  $('stats').replaceChildren(...j.values.map((value,i)=>{
    const box=elem('div',''), title=elem('div',''), score=elem('b',value);
    const gained=earlier.reduce((n,row)=>n+(row.visit===i?row.reward:0),0);
    const cost=earlier.slice(-4).filter(row=>row.visit===i).length*5;
    box.className=i===j.visit?'choice':'';
    title.className='section';score.style.color=palette[i];
    title.append(places[i],score);
    box.append(title,elem('small',items[i]+' · '+table.base[i]+' + '+gained+' − '+cost));
    return box;
  }));
}
function select(d,at=clockStart,go=false){
  day=d;minutes=at;journey=plans[d-1];stage=lit=-1;
  count=table.days.slice(0,d-1).filter(row=>row.delivered).length;
  $('detail').hidden=true;
  itinerary();summary();sync();setPlaying(go&&at<clockEnd);draw();
}
function jump(at){
  minutes=at;
  $('detail').hidden=true;
  setPlaying(false);
  sync();draw();
}

function note(idx,moving,finished){
  const row=table.days[day-1], job=journey.job;
  set('chapter',time(entries[idx].at));
  let text;
  if(finished)text=t(total+' 盏灯都亮了。sam 回到了家，四周的生活到这里结束。','All '+total+' lights are on. sam is home. The four weeks are over.');
  else if(!idx)text=day===1?t('搬来第一天。带着房间里的记录，先去'+places[row.visit]+'看看。','Moving day. First stop from the room history · '+places[row.visit]+'.'):
    t('早安。sam 从昨天的存档里找到了今天的安排。','Good morning. sam checks yesterday’s archive to plan the day.');
  else if(moving)text=t('正在去'+places[active]+'的路上。'+(closure(day)?'今天有一段路在维修。':''),'On the way to '+places[active]+'.'+(closure(day)?' One street is closed today.':''));
  else if(idx===1)text=t(places[row.visit]+'这一站的记录是「'+(row.affect?'愉快':'不愉快')+'」，奖励 +'+row.reward+'。','At the '+places[row.visit].toLowerCase()+' · '+(row.affect?'pleasant':'unpleasant')+' record · reward +'+row.reward+'.');
  else if(idx===entries.length-1)text=day%7===0?t('回到家。换上新的软件存储片，今晚的档案已核对。','Home. This week’s archive was checked on a new software carrier.'):t('回到家。今天的经历已经存好。','Home. Today’s diary is saved.');
  else if(active===8)text=day===28?t('广场的灯亮起来了。今天不再接新委托。','The plaza lights are on. There are no new requests.'):row.direct?
    t(friends[row.direct[1]]+'当面请 sam 明天带来'+items[row.direct[0]]+'。',friends[row.direct[1]]+' asked for a '+items[row.direct[0]].toLowerCase()+' tomorrow.'):
    t('今天只有一条转述，没有当面委托。明天不送件。','Only a rumor today. There will be no delivery tomorrow.');
  else if(idx===2)text=t('取到了'+items[job[0]]+'，接下来送给'+friends[job[1]]+'。','Picked up the '+items[job[0]].toLowerCase()+' for '+friends[job[1]]+'.');
  else text=t(friends[job[1]]+'收到了'+items[job[0]]+'，港边又亮起了一盏灯。',friends[job[1]]+' received the '+items[job[0]].toLowerCase()+'. Another harbor light comes on.');
  set('note',text);
}

function draw(){
  if(!journey)return;
  let idx=0;
  while(idx+1<entries.length && minutes>=entries[idx+1].at)idx++;
  const a=entries[idx], b=entries[idx+1];
  const wait=a.at===clockStart?10:29;
  const ratio=b?Math.max(0,Math.min(1,(minutes-a.at-wait)/(b.at-a.at-wait))):0;
  const moving=b&&ratio>0&&b.step!==a.step;
  const step=moving?Math.min(b.step,a.step+ratio*(b.step-a.step)):a.step;
  const current=idx+Number(Boolean(moving));
  const delivered=count+Number(Boolean(journey.job)&&minutes>=840);
  const finished=day===28&&minutes>=clockEnd;
  active=entries[current].node;
  if(stage!==current){
    [...$('story').children].forEach((button,i)=>pressed(button,i===current));
    stage=current;
  }
  note(idx,moving,finished);
  if(lit!==delivered){
    set('lit',delivered+' / '+total);
    [...$('lights').children].forEach((light,i)=>light.classList.toggle('on',i<delivered));
    lit=delivered;
  }
  set('state',finished?t('已回家 · 本季结束','Home · Season complete'):
    (moving?t('前往 ','To '):'')+places[active]);
  set('clock',pad(day)+' / 28  ·  '+time(minutes));
  $('seek').value=(minutes-clockStart)*1000/(clockEnd-clockStart);
  $('close').hidden=!finished;
  if(finished){
    const diff=plans.slice(0,28).filter(p=>p.visit!==p.withoutRoom).length;
    set('close',t('四周结束。sam 已回家，完成 '+total+' 件委托。若只去掉房间计数，有 '+diff+' 个早晨会换个去处。本季不会再产生新任务。',
      'Season complete. sam is home after '+total+' deliveries. Removing just the room counts would change '+diff+' morning stops. No new errands remain.'));
  }
  harbor.draw({minutes,path,step,trace,active,names:places,labels,blocked:closure(day),walking:running&&moving,
    delivery:Boolean(journey.job)&&minutes>=690&&minutes<840,lamps:delivered,finished});
}

function past(){
  if(!table)return;
  const [d,records,values,best]=table.old[Number($('history').value)-1];
  set('oldDay',t('第 '+d+' 天','Day '+d));
  $('records').replaceChildren(...records.map(([stamp,station,affect,reward,heard],i)=>{
    const div=elem('div',''), h=elem('strong',items[i]+' · '+values[i]);
    h.style.color=palette[i];
    const direct=station===null?t('位置未知','Location unknown'):'ABCD'[station];
    const observed=stamp?t('亲见 ','Seen ')+stamp.slice(11,16)+' · '+direct:t('没有亲见','No sighting');
    const mood=affect===null?t('感受未知','Affect unknown'):affect?t('愉快','Pleasant'):t('不愉快','Unpleasant');
    div.append(h,elem('p',observed),elem('p',t('转述 ','Heard ')+'ABCD'[heard]+' · '+mood),
      elem('small',t('当日奖励 ','Daily reward ')+(reward??'—')));
    return div;
  }));
  set('pastNote',t('当日累计奖励最高 · ','Highest cumulative reward · ')+best.map(i=>items[i]).join(' / ')+
    (d%10===0?t(' · 已换载体',' · Carrier changed'):''));
}
async function bytes(url){
  const r=await fetch(url);check(r.ok);return new Uint8Array(await r.arrayBuffer());
}
async function image(url){
  const stream=new Blob([await bytes(url)]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}
async function load(b){
  const ticket=++epoch;
  batch=b;setPlaying(false);
  table=journey=null;
  $('session').hidden=true;$('loading').hidden=false;
  set('loading',t('正在核对房间、小镇档案和每天的路线…','Checking both archives and daily routes…'));
  for(const key of ['a','b'])pressed($(key),key===batch);
  try{
    check(Number.isInteger(day)&&day>=1&&day<=28);
    const receipt=await bytes('log/receipt.json');
    check(await digest(receipt)===pin);
    const meta=JSON.parse(new TextDecoder().decode(receipt)).batches;
    const seal=meta[b];
    const [raw,life]=await Promise.all([image('../room/century/log/'+b+'.bin'),image('log/'+b+'.bin')]);
    const data=await openTown(raw,seal.room,life,seal.final);
    check(data.days.length===28);
    const rows=Array.from({length:29},(_,i)=>plan(data.base,data.days.slice(0,i)));
    const replies=rows.map(p=>JSON.stringify(p)+'\n').join('');
    check(await digest(new TextEncoder().encode(replies))===seal.hashes['decisions.jsonl']);
    const other=meta[b==='a'?'b':'a'];
    for(const [i,d] of [7,14,21].entries()){
      const line=new TextEncoder().encode(JSON.stringify(rows[d])+'\n');
      check(other.swaps[i][0]===seal.room && await digest(line)===other.swaps[i][2]);
    }
    if(ticket!==epoch)return;
    table=data;plans=rows;
    total=data.days.filter(row=>row.delivered).length;
    $('lights').replaceChildren(...Array.from({length:total},()=>elem('i','')));
    $('hashes').replaceChildren(...[[t('房间','Room'),seal.room],[t('小镇','Town'),seal.final],
      [t('盲答','Decisions'),seal.hashes['decisions.jsonl']]].map(([key,value])=>elem('code',key+' SHA-256 · '+value)));
    $('loading').hidden=true;$('session').hidden=false;
    past();
    select(day,minutes===clockEnd?clockEnd:clockStart,!motion.matches);
    if(section==='#past'||section==='#proof')$(section.slice(1)).open=true;
  }catch{
    if(ticket!==epoch)return;
    $('loading').hidden=false;$('session').hidden=true;
    set('loading',t('无法核对档案或日期，回放已停用。','Could not verify the archives or date. Playback locked.'));
  }
}

for(const d of [8,15,22]){
  const button=elem('button',t('换档看第 '+d+' 天','Swap · Day '+d));
  button.onclick=async()=>{day=d;minutes=clockStart;await load(batch==='a'?'b':'a');$('map').scrollIntoView({block:'center'})};
  $('swaps').append(button);
}
for(let i=1;i<=28;i++){
  const el=elem('button',i);
  el.onclick=()=>select(i,clockStart,!motion.matches);
  $('calendar').append(el);
}
$('prev').onclick=()=>select(day-1,clockStart,!motion.matches);
$('next').onclick=()=>select(day+1,clockStart,!motion.matches);
$('ending').onclick=()=>select(28,clockEnd,false);
$('play').onclick=()=>{
  $('detail').hidden=true;
  if(minutes===clockEnd){minutes=clockStart;sync()}
  setPlaying(!running);draw();
};
$('speed').onclick=()=>{speed=speed===8?1:speed*2;set('speed',speed+'×')};
$('seek').oninput=()=>jump(clockStart+Number($('seek').value)/1000*(clockEnd-clockStart));
$('trace').onclick=()=>{trace=!trace;pressed($('trace'),trace);draw()};
$('labels').onclick=()=>{labels=!labels;pressed($('labels'),labels);draw()};
$('zoomIn').onclick=()=>harbor.zoom(1.15);
$('zoomOut').onclick=()=>harbor.zoom(1/1.15);
$('reset').onclick=harbor.reset;
$('detail').onclick=()=>{$('detail').hidden=true};
$('map').onkeydown=e=>{
  if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();harbor.rotate(e.key==='ArrowLeft'?-.13:.13)}
};
for(const anchor of document.querySelectorAll('nav a[href^="#"]'))anchor.onclick=()=>{ $(anchor.hash.slice(1)).open=true };
for(const b of ['a','b'])$(b).onclick=()=>load(b);
$('history').oninput=past;
document.querySelectorAll('[data-d]').forEach(btn=>btn.onclick=()=>{$('history').value=btn.dataset.d;past()});
motion.onchange=()=>{if(motion.matches){setPlaying(false);draw()}};
load(batch);
