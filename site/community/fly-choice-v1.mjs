// Public, deterministic choice model. All learning and decisions use integers.
export const model = 'fly-choice/v1';
export const conditions = ['swap', 'empty', 'short'];
export const choices = 32;

function random(seed) {
  let state = seed >>> 0;
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state >>> 16;
  };
}

export function simulate({condition, seed, training}) {
  if (!conditions.includes(condition) || ![8,16,32].includes(training) ||
      !Number.isInteger(seed) || seed < 0 || seed > 0xffffffff) {
    throw new RangeError('Invalid experiment settings');
  }
  const next = random(seed), history = [];
  let own = 0, other = 0, halfway = 0;
  for (let t = 0; t < training; t++) {
    const aFirst = next() < 32768;
    const high = next() < 49152, low = next() < 16384;
    const visits = aFirst ? ['A','B'] : ['B','A'];
    for (const odor of visits) {
      const reward = odor === 'A' ? high : low;
      const otherReward = odor === 'A' ? low : high;
      const sign = odor === 'A' ? 1 : -1;
      own = Math.trunc(own * 15 / 16) + sign * (reward ? 64 : -64);
      other = Math.trunc(other * 15 / 16) + sign * (otherReward ? 64 : -64);
      history.push({odor, reward: Number(reward), otherReward: Number(otherReward)});
    }
    if (t+1 === training/2) halfway = own;
  }
  const alternate = {swap:other, empty:0, short:halfway}[condition];
  const test = [];
  for (let t=0; t<choices; t++) {
    const draw = next();
    const choose = memory => draw < 32768 + memory*28 ? 'A' : 'B';
    test.push({draw, original:choose(own), changed:choose(alternate)});
  }
  const count = column => test.filter(row => row[column] === 'A').length;
  return {model, condition, seed, training, history, weights:{original:own, changed:alternate},
    test, summary:{trials:choices, originalA:count('original'), changedA:count('changed')}};
}

export async function digest(result) {
  const bytes = new TextEncoder().encode(JSON.stringify(result));
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256',bytes));
  return Array.from(hash, b=>b.toString(16).padStart(2,'0')).join('');
}
