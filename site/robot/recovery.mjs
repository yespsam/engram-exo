// Exact, pre-authorized bench interruption. Never use this as a fallback in readBanks.
import {digest, readArchive} from './reader.mjs?v=days';

export const recoveryPin = '7a5f694cd49acd090352b39f15a7bcc5e3242a0f238a0cc60622218b85e47e21';

export async function readPending(images, receiptBytes) {
  if (await digest(receiptBytes) !== recoveryPin) throw Error('integrity');
  const seal = JSON.parse(new TextDecoder().decode(receiptBytes));
  const [old, partial] = images;
  if (images.length !== 2 || old?.length !== 2097152 || partial?.length !== 2097152 ||
      seal.state !== 'appending' || seal.pending_slot !== 2 ||
      seal.committed_slots.length !== 1 || seal.committed_slots[0] !== 1 ||
      !partial.subarray(0, 256).every(b => b === 255) ||
      await digest(partial) !== seal.pending_sha256) throw Error('integrity');
  // The unfinished slot never enters the ASB0 decoder.
  return readArchive(old, seal.pins[0]);
}
