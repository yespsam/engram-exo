import {model,simulate,digest} from './fly-choice-v1.mjs';
import {mountPairing} from './pair-view.mjs';
import {modelHash} from './model-hash.mjs';

const en=document.documentElement.lang==='en';
const t=(zh,english)=>en?english:zh;
const qs=new URLSearchParams(location.search);
const check=qs.get('space')==='check';
const endpoint='https://engram-exo-ledger.netlify.app/api/runs';
const form=document.querySelector('#run-form'), submit=form.querySelector('[type="submit"]');
const msg=document.querySelector('#run-feedback'), details=document.querySelector('#run-details');
const list=document.querySelector('#public-list'), load=document.querySelector('#load-runs');
const link=document.querySelector('#record-link'), listMessage=document.querySelector('#list-message');
const names={swap:t('换一份学习记录','Swap memories'),empty:t('清空学习记录','Erase memory'),short:t('只学一半','Half the training')};
const pendingPrefix='engram:unsent:'+ (check?'check:':'public:');
let current, pending, cursor=null, listing=false, submitting=false;
const pairing=mountPairing({t,names,address,verified,publish:saveRun});
function getLocal(key){try{return localStorage.getItem(key);}catch{return null;}}
function putLocal(key,value){try{localStorage.setItem(key,value);}catch{/* in-memory submission remains available */}}
function removeLocal(key){try{localStorage.removeItem(key);}catch{/* storage can be unavailable */}}
function getPending(){
  try {
    for(const key of Object.keys(localStorage).filter(k=>k.startsWith(pendingPrefix))){
      try { const r=JSON.parse(getLocal(key)); if(r?.model===model && r.id && r.sha256) return r; } catch {}
    }
  } catch {}
  return null;
}
function participant(){
  const key='engram:public-lab:alias', prior=getLocal(key);
  if(prior && /^F-[a-f0-9]{16}$/.test(prior))return prior;
  const id='F-'+Array.from(crypto.getRandomValues(new Uint8Array(8)),v=>v.toString(16).padStart(2,'0')).join('');
  putLocal(key,id); return id;
}
function newSeed(){form.elements.seed.value=crypto.getRandomValues(new Uint32Array(1))[0];}
function address(id){
  const u=new URL(location.href);u.search='';u.searchParams.set('run',id);
  if(check)u.searchParams.set('space','check');
  u.hash='community';return u.href;
}
document.querySelector('.language-switch').addEventListener('click',event=>{
  const u=new URL(event.currentTarget.href);u.search=location.search;u.hash=location.hash;event.currentTarget.href=u.href;
});
async function request(query={}, input=null){
  const url=new URL(endpoint);
  if(check)url.searchParams.set('space','check');
  for(const [k,v] of Object.entries(query))if(v)url.searchParams.set(k,v);
  const res=await fetch(url,{method:input?'POST':'GET',credentials:'omit',signal:AbortSignal.timeout(20000),
    headers:input?{'Content-Type':'application/json'}:{},body:input?JSON.stringify(input):undefined});
  if(!res.ok)throw Error(String(res.status));
  return res.json();
}
function display(record,saved){
  current=record;
  const {data}=record;
  for(const [key,col] of [['own','original'],['alt','changed']]){
    document.querySelector('#'+key+'-count').textContent=data.summary[col+'A']+' / '+data.summary.trials;
    const dots=document.querySelector('#'+key+'-dots');
    dots.replaceChildren(...data.test.map((r,i)=>{
      const el=document.createElement('i');el.className=r[col]==='A'?'odor-a':'';
      el.title=(i+1)+' · '+r[col];return el;
    }));
  }
  details.textContent=[names[data.condition],t('每种气味训练 ','Training per odor: ')+data.training,
    t('种子 ','Seed ')+data.seed, t('参与编号 ','Participant ')+record.participant,
    saved?t('记录编号 ','Run ID ')+record.id:'', saved?record.savedAt:'',model,'SHA-256 '+record.sha256].filter(Boolean).join(' · ');
  document.querySelector('#result-empty').hidden=true;document.querySelector('#run-result').hidden=false;
  link.hidden=!saved;if(saved)link.href=address(record.id);
  document.querySelector('#start-pair').hidden=!saved;
  pairing.selectSource(saved?record:null);
  updateComparisonLinks();
}
async function verified(id){
  const record=await request({id});
  if(record.space!==(check?'checks':'public') || record.model!==model || record.modelSha256!==modelHash || record.id!==id)throw Error('version');
  if(await digest(simulate(record.data))!==record.sha256 || await digest(record.data)!==record.sha256)throw Error('digest');
  return record;
}
function busy(value){
  for(const el of form.querySelectorAll('input,select,#new-seed'))el.disabled=value||Boolean(pending);
  submit.disabled=value;
  pairing.setLocked(value||Boolean(pending));
  submit.textContent=value?t('正在复算并保存…','Checking and saving…'):pending?t('重试保存这次实验','Retry saving this run'):t('运行并公开保存','Run and publish');
}
form.addEventListener('submit',event=>{
  event.preventDefault();
  saveRun({condition:form.elements.condition.value,seed:form.elements.seed.valueAsNumber,training:Number(form.elements.training.value)});
});

async function saveRun(settings,parentId){
  if(submitting)return;
  submitting=true;busy(true);
  try{
    if(!pending){
      const data=simulate(settings);
      pending={model,...settings,participant:participant(),id:Date.now()+'-'+crypto.randomUUID(),sha256:await digest(data)};
      if(parentId)pending.parentId=parentId;
      putLocal(pendingPrefix+pending.id,JSON.stringify(pending));
    }
    display({...pending,data:simulate(pending)},false);
    msg.textContent=t('正在送到项目数据库…','Sending to the project database…');
    const saved=await request({},pending);
    if(saved.id!==pending.id || saved.sha256!==pending.sha256 || saved.parentId!==pending.parentId ||
       saved.modelSha256!==modelHash || await digest(saved.data)!==saved.sha256)throw Error('receipt');
    removeLocal(pendingPrefix+pending.id);pending=null;
    display(saved,true);
    form.elements.condition.value=saved.data.condition;
    form.elements.seed.value=saved.data.seed;
    form.elements.training.value=saved.data.training;
    msg.textContent=t('已入库。可以复制永久记录的链接给别人。','Saved. Share the permanent record link with anyone.');
    if(saved.parentId)await pairing.openSaved(saved,saved.parentId);
    await showList(true);
  } catch {
    msg.textContent=t('尚未确认入库。请重试保存；同一次实验会沿用原编号。','Save not confirmed. Retry to use the same record ID.');
    if(parentId)msg.scrollIntoView({block:'center'});
  } finally {submitting=false;busy(false);}
}
document.querySelector('#new-seed').addEventListener('click',newSeed);
document.querySelector('#export-run').addEventListener('click',()=>{
  if(!current)return;
  const url=URL.createObjectURL(new Blob([JSON.stringify(current,null,2)+'\n'],{type:'application/json'}));
  const a=document.createElement('a');a.href=url;a.download=current.id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
});
function updateComparisonLinks(){
  for(const item of list.querySelectorAll('.compare-to')){
    const source=current && !link.hidden ? current.id : null;
    item.hidden=item.dataset.id===source;
    if(source){
      item.href=pairing.comparisonLink(source,item.dataset.id);
      item.textContent=t('与当前记录比较','Compare with current run');
    }else{
      const url=new URL(address(item.dataset.id));
      url.hash='pairing';item.href=url.href;
      item.textContent=t('接着这份做','Try a follow-up');
    }
  }
}
async function showList(reset){
  if(listing)return;
  listing=true;load.disabled=true;
  try{
    const page=await request({before:reset?null:cursor});
    if(reset)list.replaceChildren();
    for(const r of page.records){
      const li=document.createElement('li'),a=document.createElement('a');
      a.href=address(r.id);a.textContent=[names[r.condition],r.participant,r.savedAt.slice(0,10),
        'A '+r.summary.originalA+' → '+r.summary.changedA+' / '+r.summary.trials].join(' · ');
      const compare=document.createElement('a');
      compare.className='compare-to';compare.dataset.id=r.id;
      li.append(a,compare);list.append(li);
    }
    updateComparisonLinks();
    cursor=page.next;
    listMessage.textContent=list.children.length?'':t('还没有公开提交。你可以留下第一份。','No public submissions yet. You can add the first.');
    load.textContent=cursor?t('更多记录','More records'):t('刷新记录','Refresh records');
  }catch{listMessage.textContent=t('暂时读不到数据库，可以再试一次。','The database is unavailable. Try again.');}
  finally{listing=false;load.disabled=false;}
}
load.addEventListener('click',()=>showList(!cursor));
newSeed();
pending=getPending();
if(pending){
  form.elements.condition.value=pending.condition;form.elements.seed.value=pending.seed;form.elements.training.value=pending.training;
  display({...pending,data:simulate(pending)},false);busy(false);
  msg.textContent=t('上一次提交尚待确认，可用原编号重试。','A previous save is unconfirmed. Retry with its original ID.');
}
if(qs.has('run')){
  try{
    const record=await verified(qs.get('run'));display(record,true);
    msg.textContent=t('已从数据库取回记录，本机复算一致。','Loaded from the database and reproduced in this browser.');
    if(!pending){form.elements.condition.value=record.data.condition;form.elements.seed.value=record.data.seed;form.elements.training.value=record.data.training;}
    if(qs.has('with'))await pairing.openSaved(record,qs.get('with'));
    else if(qs.has('try'))pairing.previewCondition(qs.get('try'));
    else if(record.parentId)await pairing.openSaved(record,record.parentId);
  } catch {msg.textContent=t('记录不存在，或复算没有成功。','Record unavailable or reproduction failed.');}
}
const observer=new IntersectionObserver(([entry])=>{if(entry.isIntersecting){observer.disconnect();showList(true);}});
observer.observe(document.querySelector('#public-runs'));
