import {readFile} from 'node:fs/promises';
import {webcrypto} from 'node:crypto';
import {openTown,plan} from '../site/robot/town/life.mjs';
globalThis.crypto??=webcrypto;
const read=async name=>new Uint8Array(await readFile(name));
try{
  const [roomPin,townPin]=process.argv.slice(2);
  const {base,days}=await openTown(await read('room.nor'),roomPin,townPin?await read('town.nor'):null,townPin);
  process.stdout.write(JSON.stringify(plan(base,days))+'\n');
}catch{
  console.error('integrity');
  process.exitCode=1;
}
