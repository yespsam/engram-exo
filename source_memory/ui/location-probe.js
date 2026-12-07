"use strict";

const $ = id => document.getElementById(id);
const schema = "exo-location-probe/1";
const moment = {A:"A", B:"B", both:"同一瞬间在两处", other:"其他位置", unsure:"无法判断"};
const recall = {simultaneous:"有过同一瞬间在 A 和 B", sequential:"先后在 A 和 B，从未同时",
                A:"只在 A", B:"只在 B", other:"其他经历", unsure:"无法判断"};
const hold = 20000, windowMs = 5000, maxGap = 500;
let session, blockNo, phaseNo, lastFrame, frameId, page;

function randomInt(limit) {
  const buf = new Uint32Array(1);
  const bound = 2**32 - 2**32 % limit;
  do { crypto.getRandomValues(buf); } while (buf[0] >= bound);
  return buf[0] % limit;
}
function makeBlock(probed, first) {
  const omitted = [2*randomInt(4), 2*randomInt(4)+1];
  const phases = Array.from({length:8}, (_, i) => {
    const view = i%2 === 0 ? first : (first === "A" ? "B" : "A");
    const probe = probed && !omitted.includes(i) ? {
      delay_ms:5000+randomInt(8001), shown_ms:null, closed_ms:null, answer_ms:null, answer:null
    } : null;
    return {view, start_ms:null, end_ms:null, max_gap_ms:0, probe};
  });
  return {probed, phases, recall:null, recall_ms:null};
}
function show(id) {
  page=id;
  document.querySelectorAll("main > section").forEach(s => s.hidden = s.id !== id);
  $("stop").hidden = !["watch","review","pause"].includes(id);
}
function checkpoint() {
  try { sessionStorage.setItem(schema, JSON.stringify(session)); }
  catch { /* Manual export remains available in this tab. */ }
}
function finish(reason=null) {
  cancelAnimationFrame(frameId);
  session.status = reason ? "interrupted" : "complete";
  session.reason = reason; checkpoint();
  $("result").textContent = reason ? "本场已中断" : "两段报告已记录";
  $("reason").textContent = reason || "可以保存匿名记录，用于核对即时回答与整段回顾。";
  show("finished");
}
function buttons(id, options, respond) {
  $(id).replaceChildren();
  for (const [key, label] of Object.entries(options)) {
    const button = document.createElement("button");
    button.type = "button"; button.textContent = label; button.value=key;
    button.onclick = () => respond(key);
    $(id).append(button);
  }
}
function answer(key) {
  if (page !== "watch" || $("prompt").hidden) return;
  const probe = session.blocks[blockNo].phases[phaseNo].probe;
  const now = performance.now();
  if (now < probe.shown_ms || now >= probe.shown_ms+windowMs) return;
  probe.answer = key; probe.answer_ms = probe.closed_ms = now;
  $("prompt").hidden = true; checkpoint();
}
function review(key) {
  if (page !== "review") return;
  const block = session.blocks[blockNo];
  block.recall = key; block.recall_ms = performance.now();
  if (blockNo === 1) finish();
  else { checkpoint(); show("pause"); }
}
function startPhase(now) {
  const phase = session.blocks[blockNo].phases[phaseNo];
  phase.start_ms = now;
  drawLocationRoom($("room"),phase.view);
  $("prompt").hidden = true;
  checkpoint();
}
function tick(now) {
  if (page !== "watch") return;
  if (lastFrame === null) {
    startPhase(now);
  } else {
    const phase = session.blocks[blockNo].phases[phaseNo];
    const gap = now-lastFrame;
    phase.max_gap_ms = Math.max(phase.max_gap_ms, gap);
    if (gap > maxGap || document.hidden) { finish("呈现中断，保留已记录的部分。"); return; }
    const elapsed = now-phase.start_ms, probe = phase.probe;
    if (probe && probe.shown_ms === null && elapsed >= probe.delay_ms) {
      probe.shown_ms = now; $("prompt").hidden = false; checkpoint();
    }
    if (probe && probe.shown_ms !== null && probe.closed_ms === null && now >= probe.shown_ms+windowMs) {
      probe.closed_ms = now; $("prompt").hidden = true; checkpoint();
    }
    if (elapsed >= hold) {
      phase.end_ms = now;
      if (++phaseNo === session.blocks[blockNo].phases.length) {
        checkpoint(); show("review"); return;
      }
      startPhase(now);
    }
  }
  lastFrame = now;
  frameId = requestAnimationFrame(tick);
}
function startBlock(number) {
  blockNo=number; phaseNo=0; lastFrame=null;
  show("watch"); $("prompt").hidden=true;
  frameId=requestAnimationFrame(tick);
}
$("start").onclick = () => {
  const first = randomInt(2) ? "A" : "B", probedFirst = Boolean(randomInt(2));
  session = {schema, session:crypto.randomUUID(),
             source:navigator.webdriver ? "browser_test" : "desktop", status:"running", reason:null,
             blocks:[makeBlock(probedFirst,first), makeBlock(!probedFirst,first)]};
  checkpoint(); startBlock(0);
};
$("resume").onclick = () => { if (page === "pause") startBlock(1); };
$("stop").onclick = () => finish("已主动停止。");
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && session?.status === "running") finish("已主动停止。");
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden && ["watch","review"].includes(page)) finish("离开了活动标签页。");
});
window.addEventListener("pagehide", () => {
  if (session?.status === "running") finish("活动页已关闭或刷新。");
});
$("save").onclick = () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(session,null,2)], {type:"application/json"}));
  const link = document.createElement("a"); link.href=url; link.download=session.session+"-location-probe.json";
  link.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
};
$("again").onclick = () => { show("setup"); };
buttons("choices",moment,answer); buttons("retrospective",recall,review);
for (const view of ["A","B"]) drawLocationRoom($("preview"+view),view);
show("setup");
try {
  const saved = JSON.parse(sessionStorage.getItem(schema));
  if (saved?.schema === schema) {
    session=saved;
    finish(saved.status === "complete" ? null : (saved.reason || "活动页已刷新。"));
  }
} catch { /* There is no recoverable session in this tab. */ }
