import {readFile} from 'node:fs/promises';
import {webcrypto} from 'node:crypto';
import {report} from '../site/robot/room/century/reader.mjs';
globalThis.crypto ??=webcrypto;
try {
  const reply=await report(new Uint8Array(await readFile('cold.nor')),process.argv[2]);
  process.stdout.write(JSON.stringify(reply)+'\n');
} catch {
  console.error('integrity');
  process.exitCode=1;
}
