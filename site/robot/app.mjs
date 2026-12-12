import {readPending, recoveryPin} from './recovery.mjs';
import {checkRecoveryPower, phaseLinks, showRecovery} from './recovery-panel.mjs';
import {readBanks} from './banks.mjs';
import {checkPairReceipt, showBanks, highlightBank} from './bank-panel.mjs';
import {readArchive, digest, serialize, lookupDay} from './reader.mjs?v=days';

const $ = id => document.getElementById(id);
const query = new URLSearchParams(location.search);
const en = query.get('lang') === 'en';
const selected = query.get('case') ?? 'original';
const recovery = selected === 'recovery';
const phase = query.get('phase') ?? 'pending';
const pending = recovery && phase === 'pending';
const paired = selected === 'banks' || (recovery && phase === 'restored');
const twoSlots = pending || paired;
let sealBytes;
let pairPower;
// Pin both the pre-write seal and the actual power-controller measurement.
const pins = {
  recovery: {seal: recoveryPin, power: 'cc76c0919f099ae22afa95cd8b2e00de545920677e0e4d0e9dd9d236f18fd975'},
  banks: {seal: '14a2c47bb09837ee9ed56cf103d421269c1c396f6fd4b7fd84e7fbb7019aeec8',
    power: 'e0a27747bd7513b05c542e2188bfe6e1b09e8d0fae2bc81426ecca17a5c5f8f0'},
  days: {seal: 'aacd75ba1e7968e0ed110a12862b45660a15ff94c19cffd01a1306fc3aa04e08',
    power: '78ca1bb2cd8da98399d153ddb4ac4c44f649b161cd19c8861539b3184697400e'},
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
  document.title = 'sam · Robot replay · RE:ME';
  for (const el of document.querySelectorAll('[data-en]')) el.textContent = el.dataset.en;
  for (const el of document.querySelectorAll('[data-en-label]')) el.ariaLabel = el.dataset.enLabel;
  $('language').textContent = '中文';
  $('townLink').href = 'town/?lang=en';
  $('roomLink').href = 'room/?lang=en';
  $('brand').href = $('home').href = '../en.html';
}
$('language').onclick = () => {
  if (en) query.delete('lang');
  else query.set('lang', 'en');
  location.search = query;
};
const reasons = {
  missingBank: t('缺少芯片档案','Missing chip archive'),
  notFound: t('查不到这个日期或物品','Date or item not found'),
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
let archiveDays, raw, seal, record, timer, movement, index = -1, playing = false, blocked = true;
const entries = [];
const notice = pending
  ? t('第一片必须完整，第二片必须与预先登记的断点相符。副本缺片或翻位都会停止回放。',
      'Chip 01 must be complete and chip 02 must match the registered interruption. A missing or altered copy stops replay.')
  : paired ? t('副本测试不会改动原档。两片都通过核验，机器人才会回放。','Copy tests leave both originals intact. Replay requires both verified chips.')
  : $('faultMessage').textContent;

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
  if (archiveDays) {
    $('cue').disabled = blocked || history;
    for (const b of $('dates').children) b.disabled = blocked || history;
  }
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
  if (archiveDays) markDay(r.word);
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
    pending ? t('第二片写入中断 · 按下限回看模拟断电','Mid-write cut · minimum outage')
      : t('波形与包已写入 · 按下限回看模拟断电','Saved · replay of minimum outage'),
    pending ? t('第一片一致 · 第二片未提交','Chip 01 match · chip 02 uncommitted')
      : t('整片逐字节一致，允许开始回放','Whole image identical · replay enabled')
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
function ready(keepPosition = false) {
  blocked = false;
  index = -1;
  pause();
  freeze();
  if (!keepPosition) walker.style.left = '50%';
  mark(4);
  $('faultMessage').textContent = notice;
  $('verify').textContent = pending ? t('只读第一片','Chip 01 only') : paired ? t('两片均一致','Both match') : t('整片比对一致','Byte match');
  $('reset').disabled = true;
  $('copyTools').hidden = false;
  $('detach').disabled = $('flip').disabled = false;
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
      : reason === 'missingBank' ? t('缺少一片，整组停止回放。','Both chips are required. No actions are available.')
      : reason === 'notFound' ? t('不借用其他日期的记录。','No fallback to a different day.')
      : t('无法核实档案或凭据。','The image or receipt could not be verified.');
  }
  $('faultMessage').textContent = (demo ? t('拦截演示 · ','Stop demo · ') : '') + text + ' · ' + stopText;
  $('reset').disabled = !demo;
}
async function verify(input = raw) {
  const result = pending ? await readPending(input, sealBytes)
    : paired ? await readBanks(input, seal.pins) : await readArchive(input, seal.archive_sha256);
  const replayPin = pending ? seal.previous_replay_sha256 : seal.replay_sha256;
  if (await digest(new TextEncoder().encode(serialize(result))) !== replayPin) throw Error('integrity');
  return result;
}
async function copyTest(detach) {
  blocked = true;
  pause();
  freeze();
  $('reset').disabled = $('detach').disabled = $('flip').disabled = true;
  const copy = twoSlots ? raw.map(bytes => bytes.slice()) : raw.slice();
  if (detach) copy.pop();
  else (twoSlots ? copy[1] : copy)[4096] ^= 1;
  try { await verify(copy); }
  catch { return fail(detach ? 'missingBank' : 'integrity', true); }
  fail('integrity');
}
$('flip').onclick = () => copyTest(false);
$('detach').onclick = () => copyTest(true);
$('reset').onclick = async () => {
  $('reset').disabled = true;
  try {
    const restored = await verify();
    if (archiveDays) {
      archiveDays = restored;
      selectDay(record.study_date, $('cue').value);
    } else {
      record = restored;
      ready();
    }
  } catch { fail('integrity'); }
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
  return bytes;
}
async function inflate(response) {
  if (!response.ok) throw Error('missingBank');
  return new Uint8Array(await new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());
}
async function load() {
  if (!Object.hasOwn(pins, selected) || query.getAll('case').length > 1 ||
      (recovery && (!twoSlots || query.getAll('phase').length > 1))) throw Error('integrity');
  const dir = selected === 'original' ? './' : './cases/' + selected + '/';
  $('sealFile').href = dir + 'seal.json';
  $('powerFile').href = dir + 'power.json';
  $('bankFile').href = (recovery && paired ? './cases/banks/' : dir) + 'archive.bin';
  $('bankFile').download = selected + '.nor.gz';
  const [target, measurement, archive] = await Promise.all([
    receipt($('sealFile').href, pins[selected].seal),
    receipt($('powerFile').href, pins[selected].power),
    fetch($('bankFile').href)
  ]);
  sealBytes = target;
  seal = JSON.parse(new TextDecoder().decode(target));
  const log = JSON.parse(new TextDecoder().decode(measurement));
  const power = recovery ? log[phase] : log;
  if (twoSlots) {
    if (recovery) checkRecoveryPower(seal, power, pending);
    else checkPairReceipt(seal, power);
    raw = await Promise.all([fetch($('firstFile').href).then(inflate), inflate(archive)]);
    const result = await verify();
    if (pending ? result.days.length !== 3
        : result.banks[0].study_dates.length !== 3 || result.banks[1].study_dates.length !== 1)
      throw Error('integrity');
    pairPower = power;
    $('minimum').textContent = '≥ ' + seal.minimum_off_ms / 1000 + ' s';
    return mountDays(result, power);
  }
  if (!archive.ok || !Number.isSafeInteger(seal.minimum_off_ms) || seal.minimum_off_ms < 5000 ||
      !Number.isSafeInteger(power.off_ns) || power.off_ns < seal.minimum_off_ms * 1e6 ||
      !power.off_transfer_refused || power.power_on_status !== 0 || power.power_on_jedec !== 'EF 40 15' ||
      ![0, 1].includes(seal.cmp_exit) || power.cmp_exit !== seal.cmp_exit) throw Error('integrity');
  raw = await inflate(archive);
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
  if ((selected === 'retry') !== Boolean(record.retry) || (selected === 'days') !== Boolean(record.days))
    throw Error('integrity');
  if (record.days) return mountDays(record, power);
  displaySession();
}

function displaySession(stay = false) {
  identify(record);
  entries.length = 0;
  $('trials').replaceChildren();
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
  ready(stay);
  if (archiveDays) return;
  const conflict = record.trials.findIndex(r => r.stop === 'conflict');
  if (record.retry) trial(record.retry.number-1);
  else if (conflict !== -1) trial(conflict);
}

function markDay(word) {
  $('cue').value = word;
  archiveDays.days.forEach((day, i) => {
    const b = $('dates').children[i], label = b.querySelector('strong');
    const action = day.trials.find(r => r.word === word);
    b.setAttribute('aria-pressed', String(day === record));
    label.textContent = action.move ? arrow(action.move) : t('停下','Stop');
    label.classList.toggle('hold', Boolean(action.stop));
    b.title = action.stop ? reasons[action.stop] : '';
    if (!twoSlots) $('versions').children[i].classList.toggle('active', day === record);
  });
  if (twoSlots) highlightBank(pending ? 1 : bankFor(archiveDays, record), seal, pairPower, t);
  if (recovery) phaseLinks(word, en);
  query.set('date', record.study_date);
  query.set('word', word);
  history.replaceState(null, '', '?' + query + location.hash);
}

function selectDay(date, word) {
  const match = lookupDay(archiveDays, date, word);
  pause();
  freeze();
  record = match.day;
  displaySession(true);
  $('selectedDate').textContent = archiveDays.subject + ' · ' +
    t('学习 ', 'Study ') + record.study_date + ' · ' + t('回忆 ', 'Recall ') + record.recall_date + ' UTC';
  trial(match.index);
}

function bankFor(result, day) {
  return result.banks.find(bank => bank.study_dates.includes(day.study_date)).slot;
}

function checkVersions(result, power) {
  const days = result.days;
  if (days.length !== 3 || seal.versions.length !== days.length || power.versions.length !== days.length ||
      seal.versions.at(-1) !== result.archive_sha256 || power.versions.at(-1).off_ns !== power.off_ns)
    throw Error('integrity');
  for (const [i, v] of power.versions.entries()) {
    if (v.through !== days[i].study_date || v.archive_sha256 !== seal.versions[i] || v.cmp_exit !== 0 ||
        !Number.isSafeInteger(v.off_ns) || v.off_ns < seal.minimum_off_ms * 1e6 || !v.off_transfer_refused ||
        v.power_on_status !== 0 || v.power_on_jedec !== 'EF 40 15') throw Error('integrity');
  }
}

function mountDays(result, power) {
  const days = result.days;
  if (!twoSlots) checkVersions(result, power);
  // Deterministic example, in the first day's cue order. Never substitute for a bad explicit query.
  const compareWith = paired ? days.slice(-1) : days;
  const example = days[0].trials.find(r => r.move && compareWith.some(d =>
    d.trials.some(other => other.word === r.word && other.move && other.move !== r.move)));
  const word = query.get('word') ?? (recovery ? '雨伞' : example?.word) ?? days[0].trials[0].word;
  const date = query.get('date') ?? (recovery ? days.at(-1) : days[0]).study_date;
  if (query.getAll('date').length > 1 || query.getAll('word').length > 1) throw Error('notFound');
  lookupDay(result, date, word);
  archiveDays = result;
  if (paired && !recovery) showBanks(result, raw[0].byteLength, power, t);
  for (const r of days[0].trials) $('cue').add(new Option(r.word, r.word));
  $('cue').onchange = () => selectDay(record.study_date, $('cue').value);
  days.forEach((day, i) => {
    const b = document.createElement('button'), time = document.createElement('time');
    time.dateTime = time.textContent = day.study_date;
    if (twoSlots) {
      const slot = document.createElement('span');
      slot.textContent = 'NOR 0' + (pending ? 1 : bankFor(result, day));
      b.append(slot);
    }
    b.append(time, document.createElement('strong'));
    b.onclick = () => selectDay(day.study_date, $('cue').value);
    $('dates').append(b);
    if (twoSlots) return;
    const v = power.versions[i];
    const li = document.createElement('li'), value = document.createElement('span');
    value.textContent = (v.off_ns / 1e9).toFixed(9) + ' s · cmp ' + v.cmp_exit;
    li.append(day.study_date, value);
    $('versions').append(li);
  });
  $('receiptTitle').textContent = t('最终整片 · 冷读凭据','Final cold image');
  if (recovery) showRecovery(power, pending, t);
  $('daysDoc').hidden = twoSlots;
  $('dayPanel').hidden = $('history').hidden = false;
  selectDay(date, word);
}

const archiveReady = load().catch(err => fail(['notFound','missingBank'].includes(err.message) ? err.message : 'integrity'));
const panelReady = import('./sam-panel.mjs?v=sam2').then(panel => panel.mount()).catch(() => {
  $('sam-status').textContent = t('断电记录核验失败，暂不显示统计。','Storage log verification failed. Results are hidden.');
});

// The cold read and the log both add content after the browser first resolves the fragment.
if (location.hash === '#sam-storage') {
  let align = true;
  const cancel = () => { align = false; };
  const events = ['pointerdown', 'wheel', 'keydown'];
  for (const event of events) window.addEventListener(event, cancel, {once:true, passive:true});
  Promise.all([archiveReady, panelReady, document.fonts.ready]).then(() => {
    for (const event of events) window.removeEventListener(event, cancel);
    if (align && location.hash === '#sam-storage') $('sam-storage').scrollIntoView();
  });
}
