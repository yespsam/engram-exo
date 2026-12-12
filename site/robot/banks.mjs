// Common cold-only reader for the browser and the isolated Node process.
import {digest, readArchive} from './reader.mjs?v=days';

const ensure = ok => { if (!ok) throw Error('integrity'); };

export function joinBanks(parts) {
  ensure(parts.length === 2 && parts[0].archive_sha256 !== parts[1].archive_sha256);
  const days = [], banks = [];
  const trialIds = new Set();
  for (const [i, part] of parts.entries()) {
    ensure(part.source === 'synthetic' && part.subject === 'synthetic-rm01' && part.days?.length);
    for (const day of part.days) {
      ensure(!days.length || day.study_date > days.at(-1).recall_date);
      ensure(!days.some(d => d.session === day.session || d.study_sha256 === day.study_sha256));
      for (const row of day.trials) {
        ensure(!trialIds.has(row.trial));
        ensure(!days.length || days[0].trials.some(t => t.word === row.word));
        trialIds.add(row.trial);
      }
      days.push(day);
    }
    banks.push({slot:i+1, archive_sha256:part.archive_sha256, used_bytes:part.used_bytes,
                study_dates:part.days.map(d => d.study_date)});
  }
  return {source:'synthetic', subject:parts[0].subject, banks, days};
}

export async function readBanks(images, pins) {
  ensure(images.length === 2 && pins.length === 2 && pins[0] !== pins[1]);
  // Verify both ordered whole-chip pins before opening either packet stream.
  for (const [i, raw] of images.entries()) {
    ensure(raw?.length === 2097152 && await digest(raw) === pins[i]);
  }
  const parts = await Promise.all(images.map(async (raw, i) => {
    const result = await readArchive(raw, pins[i]);
    const start = 256 + new DataView(raw.buffer, raw.byteOffset, raw.byteLength).getUint32(4, true);
    const meta = JSON.parse(new TextDecoder().decode(raw.subarray(256, start)));
    return {...result, used_bytes:start + meta.waveform_bytes + meta.packets_bytes};
  }));
  return joinBanks(parts);
}
