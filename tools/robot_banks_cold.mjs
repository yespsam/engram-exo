import {readFile} from 'node:fs/promises';
import {webcrypto} from 'node:crypto';
import {readBanks} from '../site/robot/banks.mjs';
import {serialize} from '../site/robot/reader.mjs';

globalThis.crypto ??= webcrypto;
try {
  const pins = process.argv.slice(2);
  const images = await Promise.all(['1.nor', '2.nor'].map(path => readFile(path)));
  process.stdout.write(serialize(await readBanks(images, pins)));
} catch (err) {
  console.error(err.code === 'ENOENT' ? 'missing' : 'integrity');
  process.exitCode = 1;
}
