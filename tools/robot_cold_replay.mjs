import {readFile} from 'node:fs/promises';
import {webcrypto} from 'node:crypto';
import {readArchive, serialize} from '../site/robot/reader.mjs';

globalThis.crypto ??= webcrypto;
try {
  const [path, pin] = process.argv.slice(2);
  const result = await readArchive(new Uint8Array(await readFile(path)), pin);
  process.stdout.write(serialize(result));
} catch (error) {
  console.error(error.message === 'interrupted' ? 'interrupted' : 'integrity');
  process.exitCode = 1;
}
