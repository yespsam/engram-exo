// This module runs unchanged in the browser and in the isolated cold reader.
const decoder = new TextDecoder('utf-8', {fatal: true});
const sides = ['left', 'right'];
const ensure = ok => { if (!ok) throw new Error('integrity'); };
const hex = data => Array.from(data, x => x.toString(16).padStart(2, '0')).join('');
export const digest = async bytes => hex(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)));
export const serialize = data => JSON.stringify(data, null, 2) + '\n';

function validateLabel(p) {
  ensure(p.delivery_status === 'delivered' ? sides.includes(p.intent_label)
    : ['retry', 'unknown'].includes(p.delivery_status) && p.intent_label === 'unknown');
}

// A stopped row has no side, even when a conflicting packet contains a valid direction.
export function decide(packet, button) {
  validateLabel(packet);
  validateLabel(button);
  if (packet.delivery_status === 'retry') return {stop: 'conflict'};
  if (packet.delivery_status === 'unknown') return {stop: 'missing'};
  if (button.delivery_status !== 'delivered') return {stop: 'unconfirmed'};
  if (button.intent_label !== packet.intent_label) return {stop: 'mismatch'};
  return {move: packet.intent_label};
}

export function requireComplete(status) {
  if (status === 'interrupted') throw new Error('interrupted');
  ensure(status === 'complete');
}

export function plan(packets) {
  return planSession(packets, 'synthetic');
}

function planSession(packets, subject) {
  // An interrupted export contains only saved buttons. Never synthesize EEG rows.
  const partial = packets.length > 0 && packets.length < 12 && packets.every(p => p.source === 'report_button');
  ensure(partial || packets.length === 24);
  const session = packets[0].session_id;
  const ids = new Set(), words = new Set(), trials = [];
  let study, elapsed;
  const buttons = partial ? packets : packets.slice(12);
  for (const [i, b] of buttons.entries()) {
    const p = packets[i];
    if (!partial) ensure(p.source === 'synthetic_fixture' && p.model_version === 'paired-agree4x2-v1');
    ensure(b.source === 'report_button' && b.model_version === 'paired-button-v1');
    ensure(p.trial_id && p.trial_id === b.trial_id && !ids.has(p.trial_id));
    for (const row of [p, b]) {
      ensure(row.schema === 'asend.v0' && session && row.session_id === session &&
             row.subject_id === subject && row.timestamp_utc === packets[0].timestamp_utc);
    }
    const fields = b.notes.split('|');
    const [version, status, seq, word, hash, ms] = fields;
    if (partial) {
      validateLabel(b);
      ensure(status === 'interrupted' && b.delivery_status === 'delivered');
    } else requireComplete(status);
    ensure(fields.length === 6 && version === 'ui1' && seq === String(i+1));
    ensure(/^[\u3400-\u9fff]{1,12}$/.test(word) && !words.has(word));
    ensure(/^[a-f0-9]{64}$/.test(hash) && Number.isSafeInteger(+ms) && +ms >= 86400000);
    if (!i) { study = hash; elapsed = +ms; }
    ensure(study === hash && elapsed === +ms);
    ids.add(p.trial_id);
    words.add(word);
    if (!partial) trials.push({trial: p.trial_id, word, ...decide(p, b)});
  }
  const info = {source: 'synthetic', session, study_sha256: study, elapsed_ms: elapsed};
  if (partial) throw Object.assign(new Error('interrupted'), {info, saved: buttons.length});
  return {...info, trials};
}

// Exactly one follow-up pair, attached to the only conflicted trial in this archive.
// The original 24 packets and their trial IDs stay intact.
export function planRetry(packets, samples) {
  ensure(packets.length === 26);
  const original = plan(packets.slice(0, 24));
  const [signal, button] = packets.slice(24);
  const fields = button.notes.split('|');
  const [tag, state, seq, word, study, parent, offset, count] = fields;
  ensure(fields.length === 8 && tag === 'retry1' && state === 'complete');
  ensure(/^[1-9]\d*$/.test(offset) && /^[1-9]\d*$/.test(count) && +offset + +count === samples);
  const i = original.trials.findIndex(t => t.trial === parent);
  const prior = original.trials[i];
  ensure(i >= 0 && seq === String(i+1) && word === prior.word && study === original.study_sha256);
  ensure(prior.stop === 'conflict' && original.trials.filter(t => t.stop === 'conflict').length === 1);
  ensure(signal.source === 'synthetic_fixture' && signal.model_version === 'paired-agree4x2-v1');
  ensure(button.source === 'report_button' && button.model_version === 'paired-button-v1');
  ensure(signal.trial_id && signal.trial_id === button.trial_id &&
         !original.trials.some(t => t.trial === signal.trial_id));
  for (const p of [signal, button]) {
    ensure(p.schema === 'asend.v0' && p.subject_id === 'synthetic' && p.session_id === original.session);
    ensure(p.timestamp_utc === signal.timestamp_utc && Date.parse(p.timestamp_utc) > Date.parse(packets[i].timestamp_utc));
  }
  const recent = decide(signal, button);
  const action = recent.stop ? recent : decide(signal, packets[12+i]);
  original.trials[i] = {trial:parent, word, retry_trial:signal.trial_id, ...action};
  return {...original, retry: {number:i+1, previous:prior.stop, offset:+offset, samples:+count}};
}

// One day occupies 12 signal rows followed by the day's 12 confirmations.
// The day and waveform range are repeated on each confirmation, never inferred from word order.
const participant = 'synthetic-rm01';
const utcDay = ms => new Date(ms).toISOString().slice(0, 10);
export async function planDays(rows, wave) {
  ensure([24, 48, 72].includes(rows.length));
  const view = new DataView(wave.buffer, wave.byteOffset, wave.byteLength);
  ensure(view.getUint16(6, true) === 64 && view.getUint32(8, true) === 250 &&
         view.getUint32(16, true) === 0 && 64 + view.getUint32(12, true)*4 === wave.length);
  const days = [], ids = new Set();
  let offset = 0;
  for (let n = 0; n < rows.length/24; n++) {
    const segment = rows.slice(n*24, (n+1)*24);
    const suffix = segment[12].notes.split('|').slice(6);
    ensure(suffix.length === 6 && suffix.slice(0,5).every(s => /^(0|[1-9]\d*)$/.test(s) && Number.isSafeInteger(+s)));
    const [studied, recalled, number, start, count] = suffix.slice(0,5).map(Number);
    ensure(number === n+1 && start === offset && count > 0 && recalled-studied === 87300000);
    const exportTime = Date.parse(segment[0].timestamp_utc);
    ensure(exportTime > recalled && utcDay(exportTime) === utcDay(recalled));
    ensure(!n || (days[n-1].recall_date < utcDay(studied)));
    offset += count;
    ensure(64 + offset*4 <= wave.length &&
           await digest(wave.subarray(64+start*4, 64+offset*4)) === suffix[5]);
    const pairs = segment.map((row, i) => {
      if (i < 12) return row;
      const f = row.notes.split('|');
      ensure(f[0] === 'day1' && f[1] === 'complete' && f.length === 12 && +f[5] === recalled-studied &&
             suffix.every((value, k) => f[6+k] === value));
      // Reuse the original session validator and action rules on a view of the buttons.
      return {...row, notes:['ui1', ...f.slice(1, 6)].join('|')};
    });
    const day = planSession(pairs, participant);
    ensure(!days.some(d => d.session === day.session || d.study_sha256 === day.study_sha256));
    for (const row of day.trials) {
      ensure(!ids.has(row.trial) && (!n || days[0].trials.some(t => t.word === row.word)));
      ids.add(row.trial);
    }
    days.push({study_date:utcDay(studied), recall_date:utcDay(recalled), p8_start:start, p8_count:count, ...day});
  }
  ensure(64 + offset*4 === wave.length);
  return {source:'synthetic', subject:participant, days};
}

export function lookupDay(archive, date, word) {
  const day = archive.days.find(d => d.study_date === date);
  const index = day?.trials.findIndex(t => t.word === word);
  if (!day || index < 0) throw Error('notFound');
  return {day, index};
}

export async function readArchive(bytes, pin) {
  ensure(bytes.length === 2097152 && await digest(bytes) === pin);
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const start = 256 + view.getUint32(4, true);
  // Compare the binary magic before decoding text. An erased commit page starts with FF.
  ensure(view.getUint32(0, false) === 0x41534230 && start < bytes.length); // ASB0
  const manifest = bytes.slice(256, start);
  ensure(await digest(manifest) === hex(bytes.slice(8, 40)));
  const meta = JSON.parse(decoder.decode(manifest));
  ensure(meta.schema === 'asend.bank.v0' && bytes.slice(40, 256).every(b => b === 255));
  const split = start + meta.waveform_bytes, end = split + meta.packets_bytes;
  ensure(start < split && split < end && end <= bytes.length && bytes.subarray(end).every(b => b === 255));
  const wave = bytes.subarray(start, split), packets = bytes.subarray(split, end);
  ensure(decoder.decode(wave.slice(0, 4)) === 'EXO1' && wave[4] === 1 && wave[5] === 0);
  ensure(await digest(wave) === meta.waveform_sha256 && await digest(packets) === meta.packets_sha256);
  const rows = decoder.decode(packets);
  ensure(rows.endsWith('\n'));
  const parsed = rows.slice(0, -1).split('\n').map(line => JSON.parse(line));
  if (parsed[0]?.subject_id === participant || parsed.length >= 48)
    return {archive_sha256: pin, ...await planDays(parsed, wave)};
  if (parsed.length !== 26) return {archive_sha256: pin, ...plan(parsed)};
  const header = new DataView(wave.buffer, wave.byteOffset, wave.byteLength);
  const samples = header.getUint32(12, true);
  ensure(header.getUint16(6, true) === 64 && header.getUint32(8, true) === 250 &&
         header.getUint32(16, true) === 0 && 64 + samples * 4 === wave.length);
  return {archive_sha256: pin, ...planRetry(parsed, samples)};
}
