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
             row.subject_id === 'synthetic' && row.timestamp_utc === packets[0].timestamp_utc);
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
  return {archive_sha256: pin, ...plan(rows.slice(0, -1).split('\n').map(line => JSON.parse(line)))};
}
