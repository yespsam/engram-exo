import {readArchive, decide, digest, serialize, requireComplete} from './reader.mjs';

const $ = id => document.getElementById(id);
const en = new URLSearchParams(location.search).get('lang') === 'en';
const t = (cn, english) => en ? english : cn;
const pad = n => String(n).padStart(2, '0');
const stage = $('stage'), walker = $('walker'), steps = [...document.querySelectorAll('.flow li')];
const reduce = matchMedia('(prefers-reduced-motion: reduce)');
if (en) {
  document.documentElement.lang = 'en';
  document.title = 'Robot replay · RE:ME';
  for (const el of document.querySelectorAll('[data-en]')) el.textContent = el.dataset.en;
  for (const el of document.querySelectorAll('[data-en-label]')) el.ariaLabel = el.dataset.enLabel;
  $('language').textContent = '中文';
  $('brand').href = $('home').href = '../en.html';
}
$('language').onclick = () => location.search = en ? '' : '?lang=en';
const reasons = {
  missing: t('信号缺失','Signal missing'),
  conflict: t('两组读数冲突','Conflicting readings'),
  mismatch: t('交付方向与本人确认不一致','Signal and button choice disagree'),
  unconfirmed: t('本人无法确认','No confirmed choice'),
  interrupted: t('场次已中断','Session interrupted'),
  integrity: t('档案校验失败','Archive verification failed'),
};
const stopText = t('不能回放','Cannot replay');
const arrow = side => side === 'left' ? t('← 左边','← Left') : t('右边 →','Right →');
let raw, seal, record, timer, movement, index = -1, playing = false, blocked = true;
const entries = [];
const notice = $('faultMessage').textContent;

function show(mode, title, decision, caption, counter) {
  stage.dataset.mode = mode;
  $('word').textContent = title;
  $('decision').textContent = decision;
  $('caption').textContent = caption;
  $('counter').textContent = counter;
}
function mark(step) {
  steps.forEach((el,i) => el.classList.toggle('current', i === step));
}
function controls() {
  const history = stage.dataset.mode === 'story' || stage.dataset.mode === 'off';
  $('previous').disabled = blocked || index < 1;
  $('next').disabled = blocked || history || index === 11;
  $('play').disabled = blocked;
  $('story').disabled = blocked;
  $('playIcon').textContent = playing ? 'Ⅱ' : '▶';
  $('playText').textContent = playing ? t('暂停','Pause') : index === 11 ? t('重新回放','Replay') :
    index < 0 ? t('开始回放','Play') : t('继续回放','Continue');
  for (const [i,el] of entries.entries()) {
    el.disabled = blocked || history;
    el.setAttribute('aria-current', String(!blocked && i === index));
  }
}
function pause() {
  clearTimeout(timer);
  playing = false;
  controls();
}
function freeze() {
  if (!movement) return;
  const left = parseFloat(getComputedStyle(walker).left) / stage.clientWidth * 100;
  movement.cancel();
  movement = null;
  walker.style.left = left + '%';
  walker.classList.remove('walking');
}
function walk(side) {
  const start = getComputedStyle(walker).left;
  const end = side === 'left' ? '19%' : '81%';
  const same = walker.style.left === end;
  walker.style.left = end;
  if (reduce.matches) return;
  walker.classList.add('walking');
  const anim = walker.animate(same ? [{translate:'0 0'},{translate:'0 -8px'},{translate:'0 0'}]
    : [{left:start},{left:end}], {duration:same ? 370 : 980, easing:'ease-in-out'});
  movement = anim;
  anim.onfinish = () => {
    if (anim === movement) { movement = null; walker.classList.remove('walking'); }
  };
}
function trial(n) {
  if (blocked || !record?.trials[n]) return;
  clearTimeout(timer);
  freeze();
  mark(4);
  index = n;
  const r = record.trials[n];
  show(r.move || 'stop', r.word, r.move ? arrow(r.move) : stopText,
    r.move ? t('已交付 · 与本人确认一致','Delivered · matches button choice') : reasons[r.stop],
    pad(n+1) + ' / 12');
  if (r.move) walk(r.move);
  if (playing) timer = setTimeout(() => index < 11 ? trial(index+1) : pause(), 2550);
  controls();
}
function story(step = 0, seconds = 5) {
  if (blocked) return;
  clearTimeout(timer);
  freeze();
  playing = true;
  index = -1;
  mark(step);
  const notes = [
    t('保存同一份学习文件','Study file saved'),
    t('重新载入同一份学习文件','Same file loaded again'),
    t('每次发送结束后确认，全部确认后解码','Button choices recorded before decoding'),
    t('波形与包已写入 · 文件 SPI 断电过程回放','Waveform and packets saved · file SPI simulation'),
    t('整片逐字节一致，允许开始回放','Whole image identical · replay enabled')
  ];
  show(step === 3 ? 'off' : 'story', steps[step].querySelector('b').textContent,
    step === 3 ? seconds + ' s' : steps[step].querySelector('small').textContent, notes[step], pad(step+1)+' / 05');
  controls();
  const off = step === 3;
  timer = setTimeout(() => {
    if (off && seconds > 1) story(3, seconds-1);
    else if (step === 4) trial(0);
    else story(step+1);
  }, off ? 1000 : 1900);
}
function ready() {
  blocked = false;
  index = -1;
  pause();
  freeze();
  walker.style.left = '50%';
  mark(4);
  $('faultMessage').textContent = notice;
  $('verify').textContent = t('整片比对一致','Byte match');
  $('reset').disabled = true;
  for (const id of ['flip','interrupt','conflict']) $(id).disabled = false;
  show('idle',t('就绪','Ready'),t('冷读完成','Cold read complete'),t('点击开始，或选择清单里的物品词','Press play or select a cue'), '00 / 12');
  controls();
}
function fail(reason, demo = false) {
  blocked = true;
  pause();
  freeze();
  mark(-1);
  const text = reasons[reason] || reasons.integrity;
  show('error',stopText,text,t('保持原位 · 无动作','Holding position · no movement'),'— / —');
  $('verify').textContent = t('回放已锁定','Replay locked');
  $('faultMessage').textContent = (demo ? t('拦截演示 · ','Stop demo · ') : '') + text + ' · ' + stopText;
  $('reset').disabled = !demo;
}
async function verify() {
  const result = await readArchive(raw, seal.archive_sha256);
  if (await digest(new TextEncoder().encode(serialize(result))) !== seal.replay_sha256) throw Error('integrity');
  return result;
}
async function fault(id) {
  blocked = true;
  pause();
  freeze();
  $('reset').disabled = true;
  for (const key of ['flip','interrupt','conflict']) $(key).disabled = true;
  try {
    if (id === 'flip') {
      const copy = raw.slice();
      copy[4096] ^= 1;
      await readArchive(copy, seal.archive_sha256);
    } else if (id === 'interrupt') {
      requireComplete('interrupted');
    } else {
      const packet = {delivery_status:'retry', intent_label:'unknown'};
      const result = decide(packet, {delivery_status:'unknown', intent_label:'unknown'});
      if (result.stop === 'conflict') return fail('conflict', true);
    }
    fail('integrity');
  } catch (err) { fail(err.message, true); }
}
for (const id of ['flip','interrupt','conflict']) $(id).onclick = () => fault(id);
$('reset').onclick = async () => {
  $('reset').disabled = true;
  try { record = await verify(); ready(); } catch { fail('integrity'); }
};
$('story').onclick = () => story();
$('previous').onclick = () => { pause(); trial(index-1); };
$('next').onclick = () => { pause(); trial(index+1); };
$('play').onclick = () => {
  if (playing) {
    pause();
    if (index < 0) ready();
  } else {
    playing = true;
    trial((index+1)%12);
  }
};
document.addEventListener('visibilitychange', () => { if (document.hidden && playing) pause(); });
async function load() {
  const [receipt, archive] = await Promise.all([fetch('./seal.json'), fetch('./archive.bin')]);
  if (!receipt.ok || !archive.ok) throw Error('integrity');
  const bytes = new Uint8Array(await receipt.arrayBuffer());
  if (await digest(bytes) !== '9f26b573406db269a9bc6081683721ef8bbdd7165c7448d3f44a495db71dacf3') throw Error('integrity');
  seal = JSON.parse(new TextDecoder().decode(bytes));
  if (seal.cmp_exit !== 0 || seal.minimum_off_ms < 5000) throw Error('integrity');
  raw = new Uint8Array(await new Response(archive.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());
  record = await verify();
  $('session').textContent = record.session;
  $('archive').textContent = record.archive_sha256;
  $('study').textContent = record.study_sha256;
  const minutes = record.elapsed_ms / 60000;
  $('interval').textContent = Math.floor(minutes/60) + t(' 小时 ',' h ') + minutes%60 + t(' 分',' min');
  const moves = record.trials.filter(r => r.move).length;
  $('summary').textContent = t(moves+' 题回放 · '+(12-moves)+' 题停下',moves+' move · '+(12-moves)+' stop');
  record.trials.forEach((r,i) => {
    const b = document.createElement('button');
    b.className = r.move ? 'move' : 'hold';
    const n = document.createElement('small'), action = document.createElement('em');
    n.textContent = pad(i+1);
    action.textContent = r.move ? arrow(r.move) : t('停下','Stop');
    if (r.stop) b.title = reasons[r.stop];
    b.append(n,r.word,action);
    b.onclick = () => { pause(); trial(i); };
    entries.push(b);
    $('trials').append(b);
  });
  ready();
}
load().catch(() => fail('integrity'));
