"use strict";

const PROTOCOL = "exo-human-recall/1";
const STORAGE = PROTOCOL + "/session";
const TOTAL = 12;
const CUE_MS = 4000;
const LETTERS = ["A", "B", "C", "D"];
const DIRECTIONS = ["左", "右"];
const LEVELS = [25, 50, 75, 100];
const $ = id => document.getElementById(id);
let session, trial, trialStart, timer, phase;

function draw(n) {
  const limit = 256 - 256 % n;
  let value;
  do { value = crypto.getRandomValues(new Uint8Array(1))[0]; } while (value >= limit);
  return value % n;
}

function store() {
  try { sessionStorage.setItem(STORAGE, JSON.stringify(session)); }
  catch { $("storageNote").hidden = false; }
}

function completed(kind) {
  return session.attempts.filter(row => row.kind === kind && row.status === "complete");
}

function correctPair(row) {
  return row.query.map(letter => row.sides[LETTERS.indexOf(letter)]);
}

function hit(row) {
  return correctPair(row).every((side, i) => side === row.report[i]);
}

function describe(pair) {
  return pair.map(side => DIRECTIONS[side]).join(" · ");
}

function summary() {
  const rows = completed("formal");
  return {
    formal_trials: rows.length,
    exact_hits: rows.filter(hit).length,
    distractor_hits: rows.filter(r => r.parity === (r.addends[0] + r.addends[1]) % 2).length,
    by_confidence: LEVELS.map(percent => {
      const bin = rows.filter(r => r.confidence === percent);
      return {percent, trials: bin.length, hits: bin.filter(hit).length};
    }),
  };
}

function exportRecord() {
  const report = {...session, summary: summary()};
  const link = document.createElement("a");
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type: "application/json"}));
  link.href = url;
  const suffix = report.summary.formal_trials === TOTAL ? "" : "-partial-" + report.summary.formal_trials;
  link.download = session.id + "-human-recall" + suffix + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function screen(id) {
  for (const section of document.querySelectorAll("main > section")) section.hidden = section.id !== id;
}

function stage(name, title, hint) {
  phase = name;
  screen("task");
  $("step").textContent = name;
  $("prompt").textContent = title;
  $("hint").textContent = hint;
  $("actions").replaceChildren();
  $("stimulus").replaceChildren();
  $("partial").hidden = true;
  $("prompt").focus();
}

function button(text, handler, primary = false) {
  const node = document.createElement("button");
  node.textContent = text;
  if (primary) node.className = "primary";
  node.addEventListener("click", () => { if (node.isConnected) handler(); });
  $("actions").append(node);
}

function displayText(text) {
  const node = document.createElement("strong");
  node.className = "query";
  node.textContent = text;
  $("stimulus").append(node);
}

function stamp(name) {
  trial.times_ms[name] = Math.round((performance.now() - trialStart) * 10) / 10;
}

function beginTrial() {
  const kind = completed("practice").length ? "formal" : "practice";
  const number = completed(kind).length + 1;
  if (kind === "formal" && number > TOTAL) return finish();
  trialStart = performance.now();
  trial = {kind, number, status: "active", sides: LETTERS.map(() => draw(2)), times_ms: {}};
  session.attempts.push(trial);
  $("progress").textContent = kind === "practice" ? "练习 · 1 / 1" : "正式 · " + number + " / " + TOTAL;
  stage("记方向", "记住四个字母的方向", "4 秒后，提示会自动消失。");
  const cards = document.createElement("div");
  cards.className = "cards";
  LETTERS.forEach((letter, i) => {
    const card = document.createElement("div");
    card.className = "card";
    const symbol = document.createElement("b");
    symbol.textContent = letter;
    const side = document.createElement("span");
    side.textContent = trial.sides[i] === 0 ? "← 左" : "右 →";
    card.append(symbol, side);
    cards.append(card);
  });
  $("stimulus").append(cards);
  stamp("cue_shown");
  timer = setTimeout(distractor, CUE_MS);
  store();
}

function distractor() {
  if (!trial || phase !== "记方向") return;
  stamp("cue_hidden");
  trial.addends = [2 + draw(8), 2 + draw(8)];
  stage("算术题", "相加的结果是奇数还是偶数？", "选一次后进入回忆。");
  displayText(trial.addends.join(" + "));
  stamp("distractor_shown");
  ["偶数", "奇数"].forEach((label, parity) => button(label, () => {
    trial.parity = parity;
    stamp("distractor_answer");
    recall();
  }));
  store();
}

function recall() {
  const pool = [...LETTERS];
  trial.query = [pool.splice(draw(pool.length), 1)[0], pool.splice(draw(pool.length), 1)[0]];
  stage("回忆", "按顺序选出两个方向", "答案中第一个方向对应第一个字母。记不清时可以猜。");
  displayText(trial.query.join(" → "));
  stamp("recall_shown");
  for (const pair of [[0, 0], [0, 1], [1, 0], [1, 1]]) {
    button(describe(pair), () => {
      trial.report = pair;
      stamp("recall_answer");
      confidence();
    });
  }
  store();
}

function confidence() {
  stage("把握程度", "你有多大把握两个都答对了？", "25% 表示完全靠猜，100% 表示完全确定。");
  stamp("confidence_shown");
  for (const percent of LEVELS) button(percent + "%", () => {
    trial.confidence = percent;
    stamp("confidence_answer");
    trial.status = "complete";
    trial = null;
    store();
    if (completed("formal").length === TOTAL) finish();
    else intermission();
  });
  store();
}

function intermission(interrupted = false) {
  const count = completed("formal").length;
  const practice = completed("practice")[0];
  $("progress").textContent = "正式题已完成 " + count + " / " + TOTAL;
  if (interrupted) {
    stage("已暂停", "这一题已中断", "已完成的题目已保留。继续后将生成新的提示，中断题不计分。");
  } else if (!count && practice) {
    const correct = describe(correctPair(practice));
    stage("练习反馈", hit(practice) ? "练习题答对了" : "练习题已完成",
      practice.query.join(" → ") + " 的实际方向为「" + correct + "」，你选了「" + describe(practice.report) + "」。");
  } else {
    stage("题间休息", "准备好后再继续", "正式题结束后统一显示结果。");
  }
  const next = !practice ? "重新练习" : count ? "开始第 " + (count + 1) + " 题" : "开始正式实验";
  button(next + " →", beginTrial, true);
  $("partial").hidden = false;
}

function interrupt(reason) {
  if (!trial) return;
  clearTimeout(timer);
  trial.status = "interrupted";
  trial.interrupted_at = phase;
  trial.reason = reason;
  stamp("interrupted");
  trial = null;
  store();
  intermission(true);
}

function finish() {
  phase = "完成";
  const stats = summary();
  $("counts").textContent = "12 道正式题中，方向和顺序全部答对 " + stats.exact_hits +
    " 道，算术题答对 " + stats.distractor_hits + " 道。";
  $("confidenceRows").replaceChildren();
  for (const group of stats.by_confidence) {
    const row = $("confidenceRows").insertRow();
    row.insertCell().textContent = group.percent + "%";
    row.insertCell().textContent = group.trials ? group.hits + " / " + group.trials : "未选择";
  }
  screen("done");
  $("doneTitle").focus();
}

function start() {
  session = {protocol: PROTOCOL, id: crypto.randomUUID(), mode: "behavior_only", eeg: null,
             symbol_order: LETTERS, planned_formal: TOTAL, cue_ms: CUE_MS, attempts: []};
  beginTrial();
}

$("start").onclick = start;
$("partial").onclick = $("download").onclick = exportRecord;
$("restart").onclick = () => {
  // Keep the previous result recoverable until the participant starts again.
  screen("intro");
};
document.addEventListener("visibilitychange", () => { if (document.hidden) interrupt("hidden"); });
window.addEventListener("pagehide", () => interrupt("pagehide"));
document.addEventListener("keydown", event => { if (event.key === "Escape") interrupt("escape"); });

try {
  session = JSON.parse(sessionStorage.getItem(STORAGE));
} catch { $("storageNote").hidden = false; }
if (session && session.protocol === PROTOCOL) {
  const last = session.attempts.at(-1);
  if (last?.status === "active") {
    last.status = "interrupted";
    last.reason = "reload";
    store();
  }
  if (completed("formal").length === TOTAL) finish();
  else intermission(last?.status === "interrupted");
}
