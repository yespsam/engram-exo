"use strict";

const $ = id => document.getElementById(id);
const protocol = "exo-paired-send/1";
const words = ["收音机","钥匙","台灯","茶壶","手表","邮票","书包","雨伞","相机","杯子","铅笔","剪刀"];
const deviceShort = new URLSearchParams(location.search).get("bench") === "device-short";
const storeKey = protocol + (deviceShort ? "/device-short/last" : "/last");
let learning, studyIndex, run, index, busy = false, generation = 0;

function shuffle(input) {
  const out = [...input];
  for (let i = out.length - 1; i > 0; i--) {
    const max = 256 - 256 % (i + 1);
    let b;
    do { b = crypto.getRandomValues(new Uint8Array(1))[0]; } while (b >= max);
    const j = b % (i + 1);
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}
function pattern() {
  let p;
  do { p = shuffle([1,1,1,1,1,0,0,0,0,0]); } while (/0000|1111/.test(p.join("")));
  return p;
}
function screen(id) {
  for (const s of document.querySelectorAll("main > section")) s.hidden = s.id !== id;
}
function download(name, obj) {
  const a = document.createElement("a");
  const url = URL.createObjectURL(new Blob([JSON.stringify(obj, null, 2)], {type:"application/json"}));
  a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function action(label, callback) {
  const b = document.createElement("button");
  b.textContent = label;
  b.onclick = () => { if (b.isConnected) callback(); };
  $("actions").append(b);
}
function checkpoint() {
  try { sessionStorage.setItem(storeKey, JSON.stringify(run)); }
  catch { $("message").textContent = "本标签页无法保存刷新进度，请在结束时导出。"; }
}
function studyCard() {
  const item = learning.items[studyIndex];
  $("study-progress").textContent = "学习 " + (studyIndex + 1) + " / 12";
  for (const side of ["left","right"]) $(side+"-item").textContent = side === item.studied ? item.word : "";
  screen("study");
}
$("learn").onclick = () => {
  const sides = shuffle(Array(6).fill("left").concat(Array(6).fill("right")));
  learning = {protocol: protocol + "/study", study_id: crypto.randomUUID(),
              items: shuffle(words).map((word, i) => ({word, studied:sides[i]}))};
  studyIndex = 0; studyCard();
};
$("study-next").onclick = () => {
  if ($("study").hidden) return;
  if (++studyIndex < words.length) return studyCard();
  learning.completed_at = Date.now(); screen("learned");
};
$("save-study").onclick = () => download(learning.study_id+"-study-key.json", learning);
$("back").onclick = () => { screen("home"); $("recall").disabled = false; };
function validStudy(s) {
  return s && s.protocol === protocol+"/study" && typeof s.study_id === "string" && s.study_id.length > 0 &&
    Number.isSafeInteger(s.completed_at) && s.completed_at > 0 && s.completed_at <= Date.now() &&
    Array.isArray(s.items) && s.items.length === words.length &&
    new Set(s.items.map(x=>x.word)).size === words.length &&
    s.items.every(x=>words.includes(x.word) && ["left","right"].includes(x.studied)) &&
    s.items.filter(x=>x.studied==="left").length === 6;
}
$("restore").onchange = async () => {
  $("recall").disabled = true;
  try {
    const s = JSON.parse(await $("restore").files[0].text());
    if (!validStudy(s)) throw Error("invalid study");
    learning = s; $("message").textContent = "已载入 12 个物品的学习记录。"; $("recall").disabled = false;
  } catch { learning = null; $("message").textContent = "学习文件不完整或格式不符。"; }
};
function lamps(l, r) {
  const nodes = document.querySelectorAll("#markers i");
  nodes[0].classList.toggle("lit", l); nodes[1].classList.toggle("lit", r);
}
function showSymbols(greenLeft) {
  for (const [node, green] of [[$("sym-left"),greenLeft],[$("sym-right"),!greenLeft]]) {
    node.textContent = greenLeft === null ? "" : (green ? "+" : "×");
    node.className = green ? "yes" : "no";
  }
  lamps(greenLeft === 1, greenLeft === 0);
}
function end(status, reason) {
  generation++; busy = false; showSymbols(null);
  run.status = status; checkpoint();
  $("key").hidden = Boolean(run.probe);
  $("instructions").hidden = !deviceShort || !run.probe || run.status !== "complete";
  $("outcome").textContent = status === "complete" ? "本场已完成" : "本场已中断";
  $("reason").textContent = reason; screen("end");
}
if (deviceShort) {
  document.title = "真实设备短录 · ENGRAM//EXO";
  $("home").querySelector("h1").textContent = "四条已知方向的设备短录";
  $("home").querySelector("p").textContent = "先准备设备，记下场次号。两路光敏与 EEG 在同一时钟上开始记录后，再按提示逐题发送。";
  $("memory-entry").hidden = true;
  $("device-short").hidden = false;
  $("device-short").onclick = () => startPhysicalProbes(crypto.randomUUID(), ["left","right","right","left"], "recorded");
  $("instructions").onclick = () => {
    if (!run?.probe || run.status !== "complete") return;
    download(run.session+"-instructions.json", {session:run.session,
      trials:run.rows.map(({trial, physical}) => ({trial, physical}))});
  };
}
function calibrationCount() { return run.reverse || run.probe ? 0 : 48; }

// New instructed transmissions in the synthetic bench. No learning file or recall report is used.
function startPhysicalProbes(session, directions, origin = "synthetic") {
  if (run?.status === "in_progress" || !session || !Array.isArray(directions) ||
      directions.length !== 4 || directions.filter(x=>x==="left").length !== 2 ||
      directions.filter(x=>x==="right").length !== 2) throw Error("Invalid probe schedule");
  if (origin !== "synthetic" && !(deviceShort && origin === "recorded")) throw Error("Invalid probe origin");
  run = {protocol, session, origin, status:"in_progress", probe:true,
         rows:directions.map(physical=>({physical, trial:crypto.randomUUID(), green_left:pattern()}))};
  index = 0; checkpoint(); rest();
}

// A synthetic follow-up uses the same send/confirm/export controls as the original run.
function startReverseAudit(session, schedule) {
  if (!validStudy(learning) || run?.status === "in_progress" || !session ||
      !Array.isArray(schedule) || schedule.length !== 4 ||
      new Set(schedule.map(x => x.word)).size !== schedule.length) throw Error("Invalid audit schedule");
  const rows = schedule.map(({word, green_left}) => {
    const item = learning.items.find(x => x.word === word);
    if (!item || !Array.isArray(green_left) || green_left.length !== 10 ||
        green_left.filter(x => x === 1).length !== 5 || green_left.filter(x => x === 0).length !== 5)
      throw Error("Invalid audit presentation");
    return {...item, trial:crypto.randomUUID(), green_left, report:null, report_ms:null,
            send_end_ms:null, feedback_ms:null};
  });
  run = {protocol, session, study_id:learning.study_id, studied_at:learning.completed_at,
         started_at:Date.now(), origin:"synthetic", status:"in_progress", reverse:true, rows};
  index = 0; checkpoint(); rest();
}
function rest() {
  busy = false; showSymbols(null); screen("trial"); $("actions").replaceChildren();
  const row = run.rows[index];
  $("session-label").hidden = index !== 0 || run.origin !== "recorded";
  $("session-label").textContent = "采集场次号 " + run.session;
  if (run.probe) {
    $("progress").textContent = "物理方向探针 " + (index+1) + " / " + run.rows.length;
    $("prompt").textContent = row.physical === "left" ? "请发送物理左" : "请发送物理右";
    $("guide").textContent = deviceShort
      ? "保持注视中央，注意" + (row.physical === "right" ? "绿色 +" : "红色 ×") + "，符号会交换位置。"
      : "按屏幕给出的方向发送。";
    action("开始发送", send);
    return;
  }
  const cal = calibrationCount();
  $("progress").textContent = index < cal ? "校准 " + (index+1) + " / 48" :
    (run.reverse ? "反向抽查 " : "回忆 ") + (index-cal+1) + " / " + (run.rows.length-cal);
  $("prompt").textContent = index < cal ? (index < 24 ? "请发送「是」" : "请发送「否」") : row.word;
  const side = run.reverse ? "左" : "右";
  $("guide").textContent = (index < cal ? "" : "这个物品原来在"+side+"边吗？先回想。") +
    "注视中央，回答「是」时注意绿色 +，回答「否」时注意红色 ×。两种符号会交换位置。";
  action("开始发送", send);
}
$("recall").onclick = () => {
  if (!validStudy(learning)) return;
  const items = shuffle(learning.items);
  run = {protocol, session:crypto.randomUUID(), study_id:learning.study_id, studied_at:learning.completed_at,
         started_at:Date.now(), origin:$("origin").value, status:"in_progress",
         rows:[...Array.from({length:48},()=>({})),...items].map(item=>(
           {...item, trial:crypto.randomUUID(), green_left:pattern(), report:null, report_ms:null,
            send_end_ms:null, feedback_ms:null}))};
  index = 0; checkpoint(); rest();
};
async function after(ms) {
  await new Promise(resolve=>setTimeout(resolve, ms));
  await new Promise(resolve=>requestAnimationFrame(resolve));
}
async function send() {
  if (busy || !run || run.status !== "in_progress") return;
  if (document.hidden) { end("interrupted","发送时页面未在前台。"); return; }
  $("session-label").hidden = true;
  busy = true; const token = ++generation;
  $("actions").replaceChildren(); $("prompt").textContent = "注视中央";
  $("guide").textContent = ""; const row = run.rows[index];
  await after(600);
  for (const side of row.green_left) {
    if (token !== generation) return;
    showSymbols(side); await after(250);
    if (token !== generation) return;
    showSymbols(null); await after(600);
  }
  if (token !== generation) return;
  row.send_end_ms = performance.now();
  lamps(true,true); await after(250);
  if (token !== generation) return;
  lamps(false,false);
  if (run.probe || index < calibrationCount()) { next(); return; }
  $("prompt").textContent = row.word;
  $("guide").textContent = "请单独确认：你刚才想发送的物品位置是哪一边？";
  for (const [label, side] of [["左边","left"],["右边","right"],["无法确认",null]]) {
    action(label, () => { row.report = side; row.report_ms = performance.now(); next(); });
  }
}
function next() {
  index++; checkpoint();
  if (index < run.rows.length) rest();
  else end("complete",run.probe ? "探针已完成，可导出盲显示清单。" : "盲测清单和评分键应分别保管。离线接收端只读取盲测清单和同步采集的脑电。");
}
function stop() {
  if (run?.status === "in_progress") end("interrupted","可导出已记录的尝试。下一场使用新的场次编号。");
}
document.addEventListener("visibilitychange",()=>{ if (busy && document.hidden) stop(); });
document.addEventListener("keydown",e=>{ if (e.key === "Escape") stop(); });
$("manifest").onclick = () => download(run.session+"-manifest.json",
  {protocol,session:run.session,origin:run.origin,status:run.status,
   trials:run.rows.map(({trial,green_left})=>({trial,green_left}))});
$("key").onclick = () => download(run.session+"-key.json",
  {protocol,session:run.session,origin:run.origin,status:run.status,study_id:run.study_id,
   studied_at:run.studied_at,started_at:run.started_at,
   trials:run.rows.slice(calibrationCount()).map(({green_left,...row})=>row)});
try {
  const saved = JSON.parse(sessionStorage.getItem(storeKey));
  if (saved?.protocol === protocol && Array.isArray(saved.rows)) {
    run = saved;
    end(saved.status === "complete" ? "complete" : "interrupted","已恢复本场记录，可分别导出。");
  }
} catch { /* The study key and completed run can still be exported directly. */ }
const again = document.createElement("button");
again.textContent = "返回入口"; again.onclick = () => { run = null; screen("home"); };
$("end").append(again);
