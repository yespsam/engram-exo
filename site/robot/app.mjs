import {readArchive, digest, serialize} from './reader.mjs?v=resend';

const $ = id => document.getElementById(id);
const query = new URLSearchParams(location.search);
const en = query.get('lang') === 'en';
const selected = query.get('case') ?? 'original';
// Pin both the pre-write seal and the actual power-controller measurement.
const pins = {
  original: {seal: '9f26b573406db269a9bc6081683721ef8bbdd7165c7448d3f44a495db71dacf3',
    power: 'b2ec1c2716f94b1774013b9b07de261b450f89ec1dbbc2f753b4de95b5fd6106'},
  conflict: {seal: '77bd7f2669c1c3a9694b3c57cb37cea7e5e720f78a04aaa7bc73f7872e5d0d87',
    power: '7f0927769448cf2ab9ba81e15f901a151da61639b4675d439b157604b0e9e773'},
  retry: {seal: 'f909e3849500b442e22a76c6abf1a830029776502cb307057385b0680352d319',
    power: '6460aadf2c1f2e0d535f15e7b4d84da75a0667642236c2db948749a5ddcbdbfd'},
  interrupted: {seal: '64f033c4ac377eb0e6b11182c534c8c2563f41d217dca79fa99f90d88a871ea8',
    power: 'dbaa566b8dfa93e4962535471f09393b4c698f3092b9c93cd0004957d74a0b74'},
  torn: {seal: 'd42c74ecc50f98de1563110c1521929248a7c48e33f72a479161a49fe5bccb4d',
    power: 'bb9db8a21a7eadeaf4530e184b2cbbb75f39b40df005c4286f0a3603039b2b4f'},
};
for (const link of document.querySelectorAll('.cases a')) {
  if (new URL(link.href).searchParams.get('case') === selected) link.setAttribute('aria-current', 'page');
  if (en) link.href += '&lang=en';
}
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
$('language').onclick = () => {
  if (en) query.delete('lang');
  else query.set('lang', 'en');
  location.search = query;
};
const reasons = {
  missing: t('信号缺失','Signal missing'),
  conflict: t('两组读数冲突','Conflicting readings'),
  mismatch: t('交付方向与本人确认不一致','Signal and button choice disagree'),
  unconfirmed: t('本人无法确认','No confirmed choice'),
  interrupted: t('场次已中断','Session interrupted'),
  cmp: t('整片比对不一致','Image mismatch'),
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
    !r.move ? reasons[r.stop] : r.retry_trial
      ? t('重发已交付 · 两次确认一致','Resent · both choices match')
      : t('已交付 · 与本人确认一致','Delivered · matches button choice'),
    pad(n+1) + ' / 12');
  if (r.move) walk(r.move);
  if (playing) timer = setTimeout(() => index < 11 ? trial(index+1) : pause(), 2550);
  controls();
}
function story(step = 0, seconds = seal.minimum_off_ms / 1000) {
  if (blocked) return;
  clearTimeout(timer);
  freeze();
  playing = true;
  index = -1;
  mark(step);
  const notes = [
    t('保存同一份学习文件','Study file saved'),
    t('重新载入同一份学习文件','Same file loaded again'),
    record.retry ? t('首发冲突 · 另发一次并重新确认','Conflict · one new send and confirmation')
      : t('每次发送结束后确认，全部确认后解码','Button choices recorded before decoding'),
    t('波形与包已写入 · 按下限回看模拟断电','Saved · replay of minimum outage'),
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
  $('copyTools').hidden = false;
  $('flip').disabled = false;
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
  $('verify').textContent = reason === 'interrupted' ? t('一致 · 场次中断','Match · interrupted')
    : reason === 'cmp' ? t('不一致 · 拒读','Mismatch · locked') : t('回放已锁定','Replay locked');
  if (!entries.length) {
    $('lock').hidden = false;
    $('summary').textContent = t('无回放动作','No actions');
    $('lockTitle').textContent = text;
    $('lockDetail').textContent = reason === 'interrupted'
      ? t('第 3 题发送时按下 Esc。前两题的按键已保存，整场没有信号包，机器人不回放任何一题。',
          'Esc interrupted the third test. Two button choices were saved. There are no signal packets or replayable trials.')
      : reason === 'cmp'
      ? t('重写冲突场的镜像时，正文写到一半断电。提交页仍为空，整片不一致，未交给机器人。',
          'Power was cut halfway through writing the conflict image. The commit page is blank. The mismatched bank never reached replay.')
      : t('无法核实档案或凭据。','The image or receipt could not be verified.');
  }
  $('faultMessage').textContent = (demo ? t('拦截演示 · ','Stop demo · ') : '') + text + ' · ' + stopText;
  $('reset').disabled = !demo;
}
async function verify() {
  const result = await readArchive(raw, seal.archive_sha256);
  if (await digest(new TextEncoder().encode(serialize(result))) !== seal.replay_sha256) throw Error('integrity');
  return result;
}
$('flip').onclick = async () => {
  blocked = true;
  pause();
  freeze();
  $('reset').disabled = $('flip').disabled = true;
  const copy = raw.slice();
  copy[4096] ^= 1;
  try { await readArchive(copy, seal.archive_sha256); }
  catch { return fail('integrity', true); }
  fail('integrity');
};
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
function identify(info) {
  $('session').textContent = info.session;
  $('study').textContent = info.study_sha256;
  const minutes = info.elapsed_ms / 60000;
  $('interval').textContent = Math.floor(minutes/60) + t(' 小时 ',' h ') + minutes%60 + t(' 分',' min');
}
async function receipt(url, pin) {
  const res = await fetch(url);
  if (!res.ok) throw Error('integrity');
  const bytes = new Uint8Array(await res.arrayBuffer());
  if (await digest(bytes) !== pin) throw Error('integrity');
  return JSON.parse(new TextDecoder().decode(bytes));
}
async function load() {
  if (!Object.hasOwn(pins, selected)) throw Error('integrity');
  const dir = selected === 'original' ? './' : './cases/' + selected + '/';
  $('sealFile').href = dir + 'seal.json';
  $('powerFile').href = dir + 'power.json';
  $('bankFile').href = dir + 'archive.bin';
  $('bankFile').download = selected + '.nor.gz';
  const [target, power, archive] = await Promise.all([
    receipt($('sealFile').href, pins[selected].seal),
    receipt($('powerFile').href, pins[selected].power),
    fetch($('bankFile').href)
  ]);
  seal = target;
  if (!archive.ok || !Number.isSafeInteger(seal.minimum_off_ms) || seal.minimum_off_ms < 5000 ||
      !Number.isSafeInteger(power.off_ns) || power.off_ns < seal.minimum_off_ms * 1e6 ||
      !power.off_transfer_refused || power.power_on_status !== 0 || power.power_on_jedec !== 'EF 40 15' ||
      ![0, 1].includes(seal.cmp_exit) || power.cmp_exit !== seal.cmp_exit) throw Error('integrity');
  raw = new Uint8Array(await new Response(archive.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());
  const actual = await digest(raw);
  const match = actual === seal.archive_sha256;
  if (raw.length !== 2097152 || actual !== power.archive_sha256 || match !== (power.cmp_exit === 0))
    throw Error('integrity');
  $('target').textContent = seal.archive_sha256;
  $('archive').textContent = actual;
  $('minimum').textContent = '≥ ' + seal.minimum_off_ms / 1000 + ' s';
  $('elapsed').textContent = (power.off_ns / 1e9).toFixed(9) + ' s';
  $('cmp').textContent = power.cmp_exit + (match ? t(' · 一致',' · Match') : t(' · 不一致',' · Mismatch'));
  $('cmp').classList.toggle('different', !match);
  $('supply').textContent = match ? t('写进程已退出','Writer exited') : t('正文写入中断','Mid-write cut');
  // Never parse a mismatched bank, even if the download matches its cold-file hash.
  if (!match) return fail('cmp');
  try { record = await verify(); }
  catch (err) {
    if (err.message !== 'interrupted' || !err.info || seal.replay_sha256 !== null) throw err;
    identify(err.info);
    $('choices').textContent = t('已保存 ' + err.saved + ' 次 · 中断', err.saved + ' saved · interrupted');
    return fail('interrupted');
  }
  if ((selected === 'retry') !== Boolean(record.retry)) throw Error('integrity');
  identify(record);
  if (record.retry) {
    const n = record.retry.number;
    $('choices').textContent = t('12 题 · 另发 1 次', '12 tests · 1 resend');
    $('retryDoc').hidden = $('resendNote').hidden = false;
    $('resendNote').textContent = t(
      '第 ' + n + ' 题首发冲突，原包保留。只重发这一题，另 11 题的动作不变。',
      'Trial ' + n + ' conflicted. Its original packet is preserved. Only this trial was resent. The other 11 actions are unchanged.');
  }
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
  const conflict = record.trials.findIndex(r => r.stop === 'conflict');
  if (record.retry) trial(record.retry.number-1);
  else if (conflict !== -1) trial(conflict);
}
load().catch(() => fail('integrity'));
