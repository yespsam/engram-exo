import {readFile} from 'node:fs/promises';
import {webcrypto} from 'node:crypto';
import {readTasks} from '../site/robot/room/relay/plan.mjs';

globalThis.crypto ??= webcrypto;
try {
  const raw = new Uint8Array(await readFile('cold.nor'));
  const tasks = await readTasks(raw,process.argv[2]);
  process.stdout.write(JSON.stringify(tasks)+'\n');
} catch {
  console.error('integrity');
  process.exitCode = 1;
}
