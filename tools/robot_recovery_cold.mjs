import {readFile} from 'node:fs/promises';
import {webcrypto} from 'node:crypto';
import {readPending} from '../site/robot/recovery.mjs';
import {lookupDay, serialize} from '../site/robot/reader.mjs';

globalThis.crypto ??= webcrypto;
try {
  const [first, second, seal] = await Promise.all(['1.nor', '2.nor', 'seal.json'].map(f => readFile(f)));
  const result = await readPending([first, second], seal);
  const args = process.argv.slice(2);
  if (args.length) lookupDay(result, ...args);
  process.stdout.write(serialize(result));
} catch (err) {
  console.error(err.code === 'ENOENT' ? 'missing' : err.message === 'notFound' ? 'notFound' : 'integrity');
  process.exitCode = 1;
}
