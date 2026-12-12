import {createScene} from '../scene.mjs';
import {digest,dock} from '../memory.mjs';
import {readTasks} from './plan.mjs';

const $ = id=>document.getElementById(id);
const params = new URLSearchParams(location.search);
const en = params.get('lang')==='en';
const t = (zh,english)=>en?english:zh;
const names = t(['杯子','台灯','盆栽','书本'],['Cup','Lamp','Plant','Book']);
const colors = ['#38ceff','#ffb454','#74f4a6','#bd9bff'];
const pin = 'a2dbe5c80dee59129321c849893e62384cd0f98b255ed6876ad8891219d19208';
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
if (en) {
  document.documentElement.lang='en';
  document.title='sam · Three-day relay · RE:ME';
  document.querySelectorAll('[data-en]').forEach(el=>el.textContent=el.dataset.en);
  document.querySelectorAll('[data-en-label]').forEach(el=>el.setAttribute('aria-label',el.dataset.enLabel));
  $('home').href='../../../en.html';
  $('back').href='../?lang=en';
  $('lang').textContent='中文';
}
const scene = createScene($('room'));
let batch=params.get('batch')==='r'?'r':'i', slot=params.get('slot')==='1'?1:0;
let day=params.get('day')==='2'?2:1, item=[1,2,3].includes(+params.get('item'))?+params.get('item'):0;
if (['own','swap','masked','flip','empty'].includes(params.get('mode'))) $('archive').value=params.get('mode');
let path=[dock], step=0, first=0, second=0, task, tasks, epoch=0;
let playing=false, frame, last=0, speed=1, trace=true;
const pressed = (el,flag)=>el.setAttribute('aria-pressed',String(flag));
const letter = e=>'ABCD'[e.station];
const end = ()=>path.length-1;

function sync() {
  const p = new URLSearchParams({batch,slot,day,item,mode:$('archive').value});
  if (en) p.set('lang','en');
  history.replaceState(null,'','?'+p);
  if (en) p.delete('lang'); else p.set('lang','en');
  $('lang').href='?'+p;
  for (const id of ['i','r']) pressed($(id),batch===id);
  for (const n of [0,1]) {
    pressed($('slot'+n),slot===n);
    pressed($('d'+(n+1)),day===n+1);
  }
  [...$('items').children].forEach((el,n)=>pressed(el,n===item));
}

function clues() {
  const labels = t(['起点','换成了','新位置'],['Start','Next','Find']);
  $('clues').replaceChildren(...labels.map((label,i)=>{
    const row=document.createElement('li');
    const title=document.createElement('span'), value=document.createElement('strong'), stamp=document.createElement('small');
    title.textContent=t('第 '+(day+i)+' 天','Day '+(day+i))+' · '+label;
    const e=task?.evidence[i];
    value.textContent='—';
    stamp.textContent='—';
    if (e) {
      const tag=document.createElement('i');
      tag.style.setProperty('--item',colors[e.item]);
      tag.textContent=letter(e);
      value.replaceChildren(tag,names[e.item]);
      stamp.textContent=e.stamp.slice(11,16)+' UTC';
    }
    row.append(title,value,stamp);
    return row;
  }));
}

function draw() {
  const at=Math.floor(step), fraction=step-at;
  const [x,z]=path[at], [X,Z]=path[at+1]||path[at];
  const u=x+(X-x)*fraction, v=z+(Z-z)*fraction;
  const items=[null,null,null,null];
  let station=null, active=-1, stage=t('充电座','Dock');
  if (end()) {
    const [a,b,c]=task.evidence;
    items[a.station]=a.item;
    items[c.station]=c.item;
    if (step<first) {
      station=a.station; active=0; stage=t('前往 ','To ')+letter(a);
    } else if (step<second) {
      station=c.station; active=step<first+1?1:2;
      stage=t('前往 ','To ')+letter(c);
    } else if (step<end()) {
      active=2;stage=t('返回充电座','Returning');
    } else stage=t('已回到充电座','Docked');
  }
  [...$('clues').children].forEach((el,i)=>el.classList.toggle('active',i===active));
  scene.draw({x:u,z:v,dx:X-x,dz:Z-z,step,path,trace,walking:playing,restart:true,items,station});
  $('mode').textContent='SAM / '+slot+' · '+stage;
  $('pos').textContent='X '+u.toFixed(1)+'  Z '+v.toFixed(1);
  $('seek').value=step;
  $('progress').textContent=at+' / '+end();
}

function play(flag) {
  cancelAnimationFrame(frame);
  playing=flag && end()>0;
  if (playing) {last=performance.now();frame=requestAnimationFrame(tick)}
  $('play').textContent=playing?t('暂停','Pause'):end() && step===end()?t('重播','Replay'):t('播放','Play');
}
function tick(now) {
  step=Math.min(end(),step+Math.max(0,Math.min(now-last,100))*speed/440);
  last=now;
  if (step===end()) play(false);
  draw();
  if (playing) frame=requestAnimationFrame(tick);
}

function show(title,reason,overlay='') {
  $('message').hidden=!overlay;
  $('message').textContent=overlay;
  $('action').textContent=title;
  $('reason').textContent=reason;
  $('result').dataset.stop=String(Boolean(overlay));
  $('example').hidden=!tasks || $('archive').value!=='masked' || !end();
  $('seek').max=end()||1;
  for (const id of ['play','speed','seek','trace']) $(id).disabled=!end();
  clues();
  play(!reduced.matches);
  draw();
}

function choose() {
  sync();
  if (!tasks) return;
  task=tasks[(day-1)*4+item];
  step=0;
  path=[dock];
  if (task.status==='unknown') {
    const empty=$('archive').value==='empty';
    show(t('未知 · 留在充电座','Unknown · Staying docked'),
      empty?t('空片没有亲见记录。','No sightings on this blank image.'):
        t('缺少可定位的亲见记录，不能用转述或其他日期补齐。','A required sighting or location is missing. No guesses from hearsay or other dates.'),
      empty?t('空档 · 不出发','Blank · No trip'):t('线索不完整 · 不出发','Missing evidence · No trip'));
    return;
  }
  const [a,b,c]=task.legs;
  path=a.concat(b.slice(1),c.slice(1));
  first=a.length-1;
  second=first+b.length-1;
  const [start,middle,finish]=task.evidence;
  const from=letter(start), to=letter(finish);
  show(t('充电座','Dock')+' → '+from+' → '+to+' → '+t('充电座','Dock'),
    t('第二天，'+from+' 站的'+names[start.item]+'换成了'+names[middle.item]+'。再过一天，'+names[middle.item]+'到了 '+to+' 站。',
      'At '+from+', the '+names[middle.item].toLowerCase()+' replaced the '+names[start.item].toLowerCase()+'. A day later, it was at '+to+'.'));
}

async function bytes(url) {
  const response=await fetch(url);
  if (!response.ok) throw Error('fetch');
  return new Uint8Array(await response.arrayBuffer());
}
async function getLog() {
  const raw=await bytes('log/receipt.json');
  if (await digest(raw)!==pin) throw Error('receipt');
  return JSON.parse(new TextDecoder().decode(raw));
}

async function load() {
  const id=++epoch, instance=batch+slot, mode=$('archive').value;
  tasks=task=null;
  step=0;path=[dock];
  sync();
  $('receipt').textContent=$('hash').textContent='';
  show('','',t('正在核对冷读档案…','Checking the cold image…'));
  try {
    const log=await getLog();
    const d=log.deliveries.find(r=>r.instance===instance && r.mode===mode);
    let raw;
    if (d.image==='blank') raw=new Uint8Array(2097152).fill(255);
    else {
      const bin=await bytes('log/'+d.image+'.bin');
      const stream=new Blob([bin]).stream().pipeThrough(new DecompressionStream('gzip'));
      raw=new Uint8Array(await new Response(stream).arrayBuffer());
    }
    if (mode==='flip') raw[4096]^=1;
    if (await digest(raw)!==d.input_sha256) throw Error('input');
    if (id!==epoch) return;
    const run=log.runs.find(r=>r.history+'-'+r.snapshot===d.image);
    $('receipt').textContent=run?d.image+t(' · 原片模拟断电 ',' · Source simulated off ')+
      (run.power.off_ns/1e9).toFixed(9)+' s · cmp '+run.cmp_exit:t('独立受信的擦除片','Separately authorized blank');
    $('hash').textContent='SHA-256 · '+d.input_sha256;
    let rows;
    try { rows=await readTasks(raw,d.pin); }
    catch (err) {
      if (id!==epoch) return;
      if (mode!=='flip' || d.exit===0 || d.stdout_bytes!==0 || err.message!=='integrity') throw err;
      show(t('拒绝读取','Read rejected'),t('副本与受信摘要不符，没有输出任何路线。','The copy fails its trusted digest. No route was emitted.'),
        t('翻位副本 · 校验失败','Bit flip · Integrity failure'));
      return;
    }
    const reply=new TextEncoder().encode(JSON.stringify(rows)+'\n');
    if (d.exit!==0 || await digest(reply)!==d.decision_sha256) throw Error('output');
    if (id!==epoch) return;
    tasks=rows;
    choose();
  } catch {
    if (id!==epoch) return;
    tasks=task=null;step=0;path=[dock];
    show(t('未开放回放','Playback locked'),t('请检查浏览器和网络后重试。','Check the connection and browser, then try again.'),
      t('无法核对档案或回放记录','Could not verify archive or replay'));
  }
}

names.forEach((name,i)=>{
  const el=document.createElement('button'), dot=document.createElement('i');
  dot.style.setProperty('--item',colors[i]);
  el.append(dot,name);
  el.onclick=()=>{item=i;choose()};
  $('items').append(el);
});
for (const id of ['i','r']) $(id).onclick=()=>{batch=id;load()};
for (const n of [0,1]) {
  $('slot'+n).onclick=()=>{slot=n;load()};
  $('d'+(n+1)).onclick=()=>{day=n+1;choose()};
}
$('example').onclick=()=>{
  const row=tasks.find(t=>t.status==='unknown');
  day=row.day;item=row.item;choose();
};
$('archive').onchange=load;
$('play').onclick=()=>{if (step===end()) step=0;play(!playing);draw()};
$('speed').onclick=()=>{speed=speed===4?1:speed*2;$('speed').textContent=speed+'×'};
$('trace').onclick=()=>{trace=!trace;pressed($('trace'),trace);draw()};
$('seek').oninput=()=>{step=+$('seek').value;play(false);draw()};
$('reset').onclick=scene.reset;
$('more').onclick=()=>scene.adjust(1.14);
$('less').onclick=()=>scene.adjust(1/1.14);
$('room').onkeydown=e=>{
  if (['ArrowLeft','ArrowRight'].includes(e.key)) { e.preventDefault(); scene.rotate(e.key==='ArrowLeft'?-.16:.16); }
};
reduced.onchange=()=>{if (reduced.matches) {play(false);draw()}};
const options={batch:['i','r'],slot:['0','1'],item:['0','1','2','3'],day:['1','2'],
  mode:[...$('archive').options].map(el=>el.value)};
if (Object.entries(options).some(([key,values])=>params.has(key) && !values.includes(params.get(key)))) {
  show(t('未找到任务','Task not found'),t('请选择批次和档案后再试。','Select a batch and image to try again.'),
    t('查询无效 · 不出发','Invalid request · No trip'));
} else load();
