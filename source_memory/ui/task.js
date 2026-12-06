"use strict";

const words = {
  calibration: ["茶杯","木梳","信封","烛台","围巾","画笔","钥匙","手套","闹钟","折扇","书签","水壶","纸船","纽扣","铃铛","木尺"],
  evaluation: ["怀表","铅笔","竹篮","眼镜","相框","音叉","邮票","毛巾","棋子","墨盒","手帕","皮带","灯笼","剪刀","硬币","雨伞"]
};
const roomName = {A:"阅览室", B:"温室"};
const $ = id => document.getElementById(id);
const sections = ["setup","ready","stage","complete","stopped"];
let run;
let running = false;
let timer, frame;
let epoch = 0;

function token(bytes) {
  return Array.from(crypto.getRandomValues(new Uint8Array(bytes)), b => b.toString(16).padStart(2, "0")).join("");
}

function shuffle(items) {
  const out = [...items];
  for (let i = out.length-1; i > 0; i--) {
    const n = i+1;
    const limit = 0x100000000 - (0x100000000 % n);
    let x;
    do { x = crypto.getRandomValues(new Uint32Array(1))[0]; } while (x >= limit);
    const j = x % n;
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

function screen(id) {
  for (const name of sections) $(name).hidden = name !== id;
}

function download(name, value) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], {type:"application/json"}));
  const a = document.createElement("a");
  a.href = url;
  a.download = run.meta.session+"-"+name+".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function manifest() {
  download("manifest", {...run.meta, trial_ids:run.recall.map(t => t.id)});
}

// Timing values describe browser frames. The optical marker supplies device-clock edges.
function afterFrame(delay, paint) {
  const generation = epoch;
  const scheduled = performance.now()+delay;
  timer = setTimeout(() => {
    if (generation !== epoch) return;
    frame = requestAnimationFrame(now => {
      if (generation === epoch) paint(now, scheduled);
    });
  }, delay);
}

function stimulus(progress, context, cue, room = "") {
  $("progress").textContent = progress;
  $("context").textContent = context;
  $("cue").textContent = cue;
  $("box").className = room ? "room"+room : "";
  $("choices").replaceChildren();
  $("optical").classList.remove("on");
}

function button(label, callback) {
  const node = document.createElement("button");
  node.textContent = label;
  node.onclick = callback;
  return node;
}

function stop(message) {
  running = false;
  epoch++;
  clearTimeout(timer);
  cancelAnimationFrame(frame);
  $("optical").classList.remove("on");
  $("why").textContent = message;
  screen("stopped");
}

function study(i) {
  if (i === run.study.length) {
    stimulus("回想阶段", "", "准备回想");
    $("choices").append(button("进入回想", () => recall(0)));
    return;
  }
  const t = run.study[i];
  stimulus("记忆 "+(i+1)+" / 16", roomName[t.room], t.word, t.room);
  t.studyFrameMs = performance.now();
  afterFrame(1700, () => {
    stimulus("", "", "＋");
    afterFrame(450, () => study(i+1));
  });
}

function recall(i) {
  if (i === run.recall.length) {
    running = false;
    screen("complete");
    return;
  }
  const trial = run.recall[i];
  stimulus("回想 "+(i+1)+" / 16", "", "＋");
  afterFrame(700, (now, planned) => {
    trial.cueFrameMs = now;
    trial.cuePlannedMs = planned;
    stimulus("回想 "+(i+1)+" / 16", "", trial.word);
    $("optical").classList.add("on");
    afterFrame(1200, (gate, plannedGate) => {
      trial.choicesFrameMs = gate;
      trial.choicesPlannedMs = plannedGate;
      stimulus("回想 "+(i+1)+" / 16", "最初出现在哪个房间？", trial.word);
      const order = shuffle(["A","B"]);
      trial.buttonOrder = order;
      for (const item of [...order,"unknown"]) {
        $("choices").append(button(roomName[item] || "不记得", () => {
          if (trial.choice !== undefined) return;
          trial.responseMs = performance.now();
          trial.choice = item;
          recall(i+1);
        }));
      }
    });
  });
}

$("pair").value = token(4);
try {
  const previous = JSON.parse(localStorage.getItem("exo-source-pair") || "null");
  if (previous && /^[a-f0-9]{8}$/.test(previous.pair) && ["0","1"].includes(previous.group)) {
    $("pair").value = previous.pair;
    $("group").value = previous.group;
  }
} catch { /* The task also works without browser storage. */ }

$("setupForm").onsubmit = event => {
  event.preventDefault();
  const phase = $("phase").value, pair = $("pair").value, group = $("group").value;
  if (!/^[a-f0-9]{8}$/.test(pair)) return;
  const meta = {protocol:"exo-source-memory/1", pair, session:token(8), phase, origin:$("origin").value};
  const trials = words[phase].map((word,i) => ({
    id:token(8), word, room: (i+Number(group))%2 ? "B" : "A"
  }));
  run = {meta, group, study:shuffle(trials), recall:shuffle(trials)};
  try { localStorage.setItem("exo-source-pair", JSON.stringify({pair, group})); } catch {}
  $("identifier").textContent = "场次 "+meta.session+" · 配对 "+pair+" · 组 "+(Number(group)+1);
  screen("ready");
};
$("manifest").onclick = $("manifestAgain").onclick = manifest;
$("begin").onclick = () => { running = true; screen("stage"); study(0); };
$("key").onclick = () => download("key", {...run.meta, trials:run.recall.map(t => ({...t, group:run.group}))});
$("restart").onclick = () => { run = undefined; screen("setup"); };
document.addEventListener("visibilitychange", () => {
  if (running && document.hidden) stop("实验中途离开了页面。重新开始将生成新的场次编号。");
});
document.addEventListener("keydown", e => {
  if (running && e.key === "Escape") stop("已退出本场。重新开始将生成新的场次编号。");
});
