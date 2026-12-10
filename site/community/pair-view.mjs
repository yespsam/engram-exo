import {conditions,simulate} from './fly-choice-v1.mjs';
import {compareChoices} from './compare.mjs';

export function mountPairing({t,names,address,verified,publish}) {
  const byId=id=>document.getElementById(id);
  const condition=byId('pair-condition'), preview=byId('pair-preview'), save=byId('pair-save');
  const report=byId('pair-report'), status=byId('pair-status'), share=byId('pair-share');
  let source=null, draft=null, locked=false, revision=0;

  function comparisonLink(first,second) {
    const url=new URL(address(first));
    url.searchParams.set('with',second);url.hash='pairing';
    return url.href;
  }

  function setLocked(value) {
    locked=value;
    for(const item of [condition,preview,save]) item.disabled=value;
  }

  function selectSource(record) {
    ++revision;source=record;draft=null;
    byId('pair-tools').hidden=!record;
    byId('pair-empty').hidden=Boolean(record);
    report.hidden=true;status.textContent='';
    if(!record)return;
    const {data}=record;
    byId('pair-settings').textContent=t(
      '沿用当前记录：'+names[data.condition]+'，每种气味练 '+data.training+' 次，种子 '+data.seed+'。',
      'Starting record: '+names[data.condition]+', '+data.training+' rounds per odor, seed '+data.seed+'.');
    condition.replaceChildren(...conditions.filter(key=>key!==data.condition).map(key=>new Option(names[key],key)));
  }

  function show(first,second,saved) {
    const result=compareChoices(first.data,second.data);
    for(const [side,record] of [['first',first],['second',second]]){
      const {data}=record, counts=data.summary;
      byId('pair-'+side+'-name').textContent=names[data.condition];
      byId('pair-'+side+'-count').textContent=t('选 A ','Chose A ')+counts.changedA+' / '+counts.trials;
      byId('pair-'+side+'-meta').textContent=t('原组也做了同样的题，选 A ','Unchanged group chose A ')+counts.originalA+' / '+counts.trials+
        t('。训练次数 ',' · Training ')+data.training+t('，种子 ',' · Seed ')+data.seed;
      const link=byId('pair-'+side+'-link');
      link.hidden=!record.id;
      if(record.id)link.href=address(record.id);
    }
    let text;
    if(result.kind==='paired'){
      const difference=result.net>0?'+'+result.net:String(result.net);
      text=t('逐题比较两种改动：第一种选 A、第二种选 B 的有 '+result.aToB+' 次，反过来的有 '+result.bToA+
        ' 次。第二种选 A 的净变化是 '+difference+' 次。两组从相同的训练记录出发，每一题用的随机数也相同。',
        'Comparing the alternatives trial by trial, '+result.aToB+' choices went from A to B and '+result.bToA+
        ' from B to A. Net change in choices of A: '+difference+'. Both started from the same training history and had the same test draws.');
    }else if(result.kind==='repeat'){
      text=t('种子、训练次数和改动都相同。这两份记录复现了同一组模拟选择。',
        'The seed, training length and change match. These records reproduce the same simulated choices.');
    }else{
      text=t('两份记录的种子或训练次数不同。上面分别列出结果；它们之间的差距不能单独归因于改动。',
        'The seed or training length differs. The totals are shown separately; the gap cannot be attributed to the change alone.');
    }
    byId('pair-outcome').textContent=text;
    report.hidden=false;save.hidden=saved;share.hidden=false;
    if(saved){
      share.href=comparisonLink(first.id,second.id);
      share.textContent=t('这组对照的永久链接','Permanent comparison link');
    }else{
      const url=new URL(address(first.id));
      url.searchParams.set('try',second.data.condition);url.hash='pairing';
      share.href=url.href;
      share.textContent=t('分享本机预览','Share this preview');
    }
    status.textContent=saved?t('两份公开记录均已复算。','Both public records were reproduced.'):
      t('这是本机预览。保存会公开你的匿名参与编号、每次选择和来源记录。','Local preview. Publishing shares your participant code, each choice and the source record.');
  }

  async function openSaved(record,otherId) {
    const turn=++revision;
    status.textContent=t('正在读取并复算对照…','Loading and reproducing the comparison…');
    try{
      if(!otherId || otherId===record.id)throw Error('same record');
      const other=await verified(otherId);
      if(turn!==revision)return;
      if(!source || record.id!==source.id)return;
      if(record.parentId===other.id && record.parentSha256!==other.sha256)throw Error('parent digest');
      if(other.parentId===record.id && other.parentSha256!==record.sha256)throw Error('parent digest');
      const parentFirst=record.parentId===other.id;
      show(parentFirst?other:record,parentFirst?record:other,true);
    }catch{
      if(turn===revision){report.hidden=true;status.textContent=t('无法核对这两份独立记录。','Could not verify two distinct records.');}
    }
  }

  function clearPreview() {++revision;draft=null;report.hidden=true;status.textContent='';}
  condition.addEventListener('change',clearPreview);
  function previewCondition(key) {
    if(!source || locked || !conditions.includes(key) || key===source.data.condition)return;
    ++revision;condition.value=key;
    const {seed,training}=source.data;
    draft={seed,training,condition:key};
    show(source,{data:simulate(draft)},false);
  }
  preview.addEventListener('click',()=>previewCondition(condition.value));
  save.addEventListener('click',()=>{
    if(draft && source && !locked)publish(draft,source.id);
  });
  return {selectSource,setLocked,openSaved,comparisonLink,previewCondition};
}
