import {readFile} from 'node:fs/promises';
import {webcrypto} from 'node:crypto';
import {openRoom,recall} from '../site/robot/room/memory.mjs';

globalThis.crypto ??= webcrypto;
try {
  const room = await openRoom(new Uint8Array(await readFile('cold.nor')),process.argv[2]);
  const rows = [];
  for (let day=1;day<=4;day++) for (let i=0;i<4;i++) rows.push(recall(room,day,i));
  process.stdout.write(JSON.stringify(rows)+'\n');
} catch {
  console.error('integrity');
  process.exitCode = 1;
}
