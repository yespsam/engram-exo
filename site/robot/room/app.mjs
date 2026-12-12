import {openRoom, recall, digest, dock, route} from './memory.mjs';
import {createScene} from './scene.mjs';

const $ = id=>document.getElementById(id);
const params=new URLSearchParams(location.search), en=params.get('lang')==='en';
const t=(zh,english)=>en?english:zh;
const names=t(['杯子','台灯','盆栽','书本'],['Cup','Lamp','Plant','Book']);
const colors=['#38ceff','#ffb454','#74f4a6','#bd9bff'];
const indices=[0,1,2,3], pin='382ce5a9f8f938fdd58512a7c31da1590a475e370c3a5fbdf4aca35d967117bc';
const dayName=d=>t('第 '+d+' 天','Day '+d);
const letter=n=>Number.isInteger(n)?'ABCD'[n]:'—';
const feel=n=>n===null?t('感受未知','Affect unknown'):n?t('愉快','Pleasant'):t('不愉快','Unpleasant');
if(en){
  document.documentElement.lang='en';document.title='sam · Virtual room · RE:ME';
  document.querySelectorAll('[data-en]').forEach(el=>el.textContent=el.dataset.en);
  document.querySelectorAll('[data-en-label]').forEach(el=>el.setAttribute('aria-label',el.dataset.enLabel));
  $('town').href='../town/?lang=en';$('relay').href='relay/?lang=en';$('home').href='../../en.html';$('robot').href='../?lang=en';$('lang').textContent='中文';
}
const scene=createScene($('room'));
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
let batch=params.get('batch')==='b'?'b':'a',restart=params.get('mode')==='search';
let day=[1,2,3,4].includes(+params.get('day'))?+params.get('day'):4;
let item=indices.includes(+params.get('item'))?+params.get('item'):0;
if(['1','2','3','4','masked'].includes(params.get('archive'))) $('snapshot').value=params.get('archive');
let room, selectedVisit=null, ticket=0, playing=false, trace=true, step=0, speed=1, frame, last=0, path, items, visits, answer;
const pressed=(el,yes)=>el.setAttribute('aria-pressed',String(yes));

function syncURL(){
  const p=new URLSearchParams({batch,archive:$('snapshot').value,day,mode:restart?'search':'explore',item});
  if(en)p.set('lang','en');
  history.replaceState(null,'','?'+p);
  if(en)p.delete('lang');else p.set('lang','en');
  $('lang').href='?'+p;
}
function setPlay(value){
  playing=value;
  cancelAnimationFrame(frame);
  if(value){selectedVisit=null;last=performance.now();frame=requestAnimationFrame(tick)}
  $('play').textContent=value?t('暂停','Pause'):path?.length>1&&step>=path.length-1?t('重播','Replay'):t('播放','Play');
}
function tick(now){
  if(!playing)return;
  // A cached archive may finish loading after the timestamp of the next animation frame.
  step=Math.min(path.length-1,step+Math.max(0,Math.min(now-last,100))*speed/470);
  last=now;
  if(step>=path.length-1)setPlay(false);
  draw();
  if(playing)frame=requestAnimationFrame(tick);
}
function draw(){
  if(!room||!path)return;
  const idx=Math.floor(step),[X,Z]=path[idx], [U,V]=path[idx+1]||path[idx];
  const f=step-idx,x=X+(U-X)*f,z=Z+(V-Z)*f;
  const next=restart?null:visits.find(v=>v.end>step);
  const arrived=step>=path.length-1;
  scene.draw({x,z,dx:U-X,dz:V-Z,step,path,trace,walking:playing,restart,items,
    station:restart?answer.station:selectedVisit?.station??next?.station??visits.at(-1)?.station});
  $('pos').textContent='X '+x.toFixed(1)+'   Z '+z.toFixed(1);
  $('progress').textContent=idx+' / '+(path.length-1);
  $('seek').value=step;
  if(!restart){
    const count=visits.filter(v=>v.end<=step).length;
    $('action').textContent=selectedVisit?names[selectedVisit.item]+t(' · 亲见 ',' · Seen at ')+letter(selectedVisit.station):arrived?t('探索完成','Exploration complete'):t('前往 ','Heading to ')+letter(next.station);
    $('explain').textContent=t('已观察 '+count+' 件物品。选择物品可以跳到当时的位置。',count+' objects observed. Choose an item to jump to its visit.');
    [...$('items').children].forEach((el,n)=>pressed(el,visits[n]===(selectedVisit||next||visits.at(-1))));
  }else if(answer.station!==null){
    $('action').textContent=names[item]+' · '+(arrived?t('已到达 ','Arrived at '):t('前往 ','Heading to '))+letter(answer.station);
  }
}
function showRoom(){
  const view=$('room').parentElement;
  if(view.getBoundingClientRect().top < -12) view.scrollIntoView({block:'start'});
}
function timeline(){
  $('record').textContent=names[item]+t(' · 事件记录',' · Events');
  $('cards').replaceChildren();
  for(let d=1;d<=4;d++){
    const q=recall(room,d,item);
    const b=document.createElement('button');
    const stamp=document.createElement('span'), place=document.createElement('strong'), affect=document.createElement('small');
    stamp.textContent='03 / 0'+d+'   '+(q.stamp?.slice(11,16)??'—');
    place.textContent=q.station!==null?t('亲见 ','Seen at ')+letter(q.station):
      q.source==='relay'?t('只有转述','Relay only'):q.source==='seen'?t('地点缺失','Place missing'):t('尚未记录','Not recorded');
    affect.textContent=q.affect===null?feel(null):t('合成感受 · ','Affect · ')+feel(q.affect);
    b.append(stamp,place,affect);pressed(b,d===day);
    b.onclick=()=>{day=d;restart=true;showRoom();load()};
    $('cards').append(b);
  }
  const q=recall(room,day,item);
  $('preference').textContent=q.counts?
    t('截至当天的偏好 · ','Preference so far · ')+q.favorites.map(i=>names[i]).join(' / ')+
    t('　累计奖励 ','　Rewards ')+names.map((name,i)=>name+' '+q.counts[i]).join(' · '):
    t('这一天还没有存入当前档案。','The archive does not cover this day yet.');
}
function describe(){
  const a=answer;
  $('prompt').textContent=restart?t('想找什么','What to find'):t('探索顺序','Visit order');
  $('mode').textContent=(restart?'COLD READ':'EXPLORE')+' / 0'+day;
  $('go').textContent=restart?t('回看当天探索','Review exploration'):t('重启后寻找','Restart and search')+' · '+names[item];
  $('go').disabled=restart&&($('snapshot').value==='masked'||day>room.through);
  $('explore').disabled=$('go').disabled;
  $('items').replaceChildren();
  for (const n of restart?indices:visits.map(v=>v.item)){
    const b=document.createElement('button'), icon=document.createElement('i'), label=document.createElement('small');
    icon.style.setProperty('--item',colors[n]);
    label.textContent=restart?'':letter(items.indexOf(n));
    b.append(icon,names[n],label);pressed(b,n===item);
    b.onclick=()=>{
      item=n;showRoom();
      if(restart){plan(true);return}
      selectedVisit=visits.find(v=>v.item===n);step=selectedVisit.end;
      setPlay(false);draw();
      $('go').textContent=t('重启后寻找','Restart and search')+' · '+names[n];
      syncURL();timeline();
    };
    $('items').append(b);
  }
  const stopped=restart&&a.station===null;
  $('explain').parentElement.dataset.stop=String(stopped);
  if(restart){
    if(stopped){
      $('action').textContent=t('留在充电座','Stay at the dock');
      $('explain').textContent=a.source==='relay'?t('只有转述，不能确定位置。','Only a relay. Location unknown.'):
        a.source==='seen'?t('亲见地点缺失，不借用其他日期。','Place missing. No fallback to another day.'):
        t('档案还没有这一天。','Day not in this archive.');
    }else{
      $('explain').textContent=t('亲见 ','Seen at ')+letter(a.station)+t('，转述 ',' · Relay ')+letter(a.heard)+
        (a.affect===null?t('。','. '):t('。合成感受 · ','. Affect · '))+feel(a.affect);
    }
  }
  $('play').disabled=$('seek').disabled=$('speed').disabled=stopped;
  $('seek').max=path.length-1;
  timeline();syncURL();
}
function plan(auto){
  setPlay(false);
  if(day>room.through||$('snapshot').value==='masked')restart=true;
  pressed($('restart'),restart);pressed($('explore'),!restart);
  [...$('days').children].forEach((b,i)=>pressed(b,i+1===day));
  selectedVisit=null;step=0;items=indices.map(()=>null);
  answer=recall(room,day,item);
  path=[dock];visits=[];
  const sightings=room.events.filter(e=>e.day===day&&e.source==='seen');
  for(const e of sightings) {
    if(e.station!==null)items[e.station]=e.item;
    if(!restart) {
      path.push(...route(path.at(-1),e.station,false).slice(1));
      visits.push({...e,end:path.length-1});
    }
  }
  if(restart)path=answer.path;
  describe();draw();
  setPlay(auto && !reduced.matches && path.length>1);
}
async function load(auto=true){
  const id=++ticket,slug=$('snapshot').value,group=batch;
  setPlay(false);room=null;path=null;
  $('room').style.visibility='hidden';
  pressed($('a'),group==='a');pressed($('b'),group==='b');
  $('message').hidden=false;$('message').textContent=t('核验冷读件…','Checking archive…');
  for (const key of ['play','go','seek','explore','restart','speed']) $(key).disabled=true;
  for (const key of ['action','explain','preference','receipt','hash','progress','pos','record']) $(key).textContent='—';
  $('items').replaceChildren();$('cards').replaceChildren();$('download').hidden=true;
  try{
    const res=await fetch('log/receipt.json');
    const bytes=new Uint8Array(await res.arrayBuffer());
    if(!res.ok||await digest(bytes)!==pin)throw Error();
    const r=JSON.parse(new TextDecoder().decode(bytes)).runs.find(r=>r.batch===group&&r.snapshot===slug);
    if(r.cmp_exit!==0||r.power.off_ns<5e9||!r.power.off_transfer_refused||r.power.power_on_jedec!=='EF 40 15'||r.power.power_on_status!==0)throw Error();
    const url='log/'+group+'-'+slug+'.bin', comp=await fetch(url);
    if(!comp.ok)throw Error();
    const raw=new Uint8Array(await new Response(comp.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());
    const loaded=await openRoom(raw,r.archive_sha256);
    if(id!==ticket)return;
    room=loaded;
    $('message').hidden=true;$('room').style.visibility='';
    $('restart').disabled=false;
    $('receipt').textContent=group.toUpperCase()+' / '+slug+' · '+(r.power.off_ns/1e9).toFixed(9)+' s · cmp '+r.cmp_exit;
    $('hash').textContent='SHA-256   '+r.archive_sha256;
    $('download').href=url;$('download').hidden=false;
    plan(auto);
  }catch{
    if(id!==ticket)return;
    room=null;path=null;setPlay(false);
    $('room').style.visibility='hidden';$('message').hidden=false;
    $('message').textContent=t('档案核验失败 · 停止回放','Archive verification failed · Playback blocked');
  }
}
for(let d=1;d<=4;d++){
  const b=document.createElement('button');
  b.textContent=dayName(d);b.onclick=()=>{day=d;showRoom();if(room)plan(true);else load()};
  $('days').append(b);
}
$('snapshot').onchange=()=>{showRoom();day=$('snapshot').value==='masked'?4:+$('snapshot').value;restart=true;load()};
for(const id of ['a','b'])$(id).onclick=()=>{batch=id;load()};
$('restart').onclick=()=>{restart=true;load()};
$('explore').onclick=()=>{restart=false;load()};
$('go').onclick=()=>{restart=!restart;showRoom();load()};
$('play').onclick=()=>{if(step>=path.length-1)step=0;setPlay(!playing);draw()};
$('seek').oninput=()=>{selectedVisit=null;step=+$('seek').value;setPlay(false);draw()};
$('trace').onclick=()=>{trace=!trace;pressed($('trace'),trace);draw()};
$('speed').onclick=()=>{speed=speed===1?2:speed===2?4:1;$('speed').textContent=speed+'×'};
$('more').onclick=()=>scene.adjust(1.15);$('less').onclick=()=>scene.adjust(1/1.15);
$('reset').onclick=scene.reset;
$('room').onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();scene.rotate(e.key==='ArrowLeft'?-.18:.18)}};
document.addEventListener('visibilitychange',()=>{if(document.hidden)setPlay(false)});
load();
