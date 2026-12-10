import {getStore} from '@netlify/blobs';
import {model, simulate, digest} from '../../site/community/fly-choice-v1.mjs';
import {modelHash} from '../../site/community/model-hash.mjs';

const site = 'https://yespsam.github.io';
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const keyFormat = /^\d{13}-[0-9a-f-]{36}$/;
const participant = /^F-[0-9a-f]{16}$/;
const headers = {'Access-Control-Allow-Origin':site, 'Access-Control-Allow-Methods':'GET, POST, OPTIONS',
  'Access-Control-Allow-Headers':'Content-Type', 'Cache-Control':'no-store', 'Vary':'Origin'};
const json = (value, status=200) => Response.json(value, {status,headers});
const sameRun = (a,b) => a.participant===b.participant && a.sha256===b.sha256 &&
  (a.parentId ?? null)===(b.parentId ?? null);

export function handler(store) {
  return async req => {
    const url = new URL(req.url);
    const space = url.searchParams.get('space') === 'check' ? 'checks/' : 'public/';
    const origin = req.headers.get('Origin');
    if (origin && origin !== site) return json({error:'origin'},403);
    if (req.method==='OPTIONS') return new Response(null,{status:204,headers});
    if (req.method==='GET') {
      if (url.searchParams.has('id')) {
        const id = url.searchParams.get('id');
        if (!keyFormat.test(id)) return json({error:'id'},400);
        const record = await store.get(space+id,{type:'json'});
        return record ? json(record) : json({error:'missing'},404);
      }
      const before=url.searchParams.get('before');
      if(before!==null && !keyFormat.test(before)) return json({error:'cursor'},400);
      const {blobs}=await store.list({prefix:space});
      const ids=blobs.map(b=>b.key.slice(space.length)).sort().reverse().filter(k=>!before||k<before);
      const page=ids.slice(0,12);
      const records=await Promise.all(page.map(async id=>{
        const value=await store.get(space+id,{type:'json'});
        const {data,...receipt}=value;
        return {...receipt,condition:data.condition,training:data.training,seed:data.seed,summary:data.summary};
      }));
      return json({records,next:ids.length>page.length?page.at(-1):null});
    }
    if(req.method!=='POST') return json({error:'method'},405);
    if(!req.headers.get('content-type')?.startsWith('application/json')) return json({error:'json'},415);
    if(Number(req.headers.get('content-length')||0)>2048) return json({error:'size'},413);
    const raw=await req.text();
    if(raw.length>2048) return json({error:'size'},413);
    let input;
    try {input=JSON.parse(raw);} catch {return json({error:'json'},400);}
    if(!input || !keyFormat.test(input.id) || !uuid.test(input.id.slice(14)) ||
       !participant.test(input.participant) || input.model!==model || !/^[a-f0-9]{64}$/.test(input.sha256))
      return json({error:'input'},400);
    let data;
    try {data=simulate(input);} catch {return json({error:'settings'},400);}
    const hash=await digest(data);
    if(hash!==input.sha256) return json({error:'replay-mismatch'},422);
    const record={id:input.id,participant:input.participant,space:space.slice(0,-1),
      savedAt:new Date().toISOString(),model,modelSha256:modelHash,sha256:hash,data};
    // A lost response or two simultaneous retries must keep the original receipt.
    if ('parentId' in input) {
      if (typeof input.parentId!=='string' || !keyFormat.test(input.parentId) || input.parentId===input.id)
        return json({error:'parent-id'},400);
      record.parentId=input.parentId;
    }
    const key=space+record.id;
    const existing=await store.get(key,{type:'json'});
    if(existing) return sameRun(existing,record)?json(existing):json({error:'id-conflict'},409);
    if(Math.abs(Date.now()-Number(record.id.slice(0,13)))>7*86400000) return json({error:'timestamp'},400);
    if(record.parentId) {
      const parent=await store.get(space+record.parentId,{type:'json'});
      if(!parent) return json({error:'parent-missing'},404);
      if(parent.model!==model || parent.modelSha256!==modelHash ||
         parent.data.seed!==data.seed || parent.data.training!==data.training || parent.data.condition===data.condition)
        return json({error:'unmatched-parent'},422);
      record.parentSha256=parent.sha256;
    }
    const {modified}=await store.setJSON(key,record,{onlyIfNew:true});
    if(modified) return json(record,201);
    const prior=await store.get(key,{type:'json'});
    return prior&&sameRun(prior,record)?json(prior):json({error:'id-conflict'},409);
  };
}

export default async req => {
  try {return await handler(getStore({name:'community-fly-v1',consistency:'strong'}))(req);}
  catch {return json({error:'storage-unavailable'},503);}
};
export const config = {path:'/api/runs', rateLimit:{windowLimit:100,windowSize:60,aggregateBy:['ip','domain'],action:'rate_limit'}};
