import {dishSlice} from "./dish-slice.js";
const word = (zh,en) => document.documentElement.lang === "en" ? en : zh;
const chamber=document.querySelector("#fly-chamber");
const canvas=document.querySelector("#fly-world");
const screen=canvas.parentElement;
const feedback=screen.querySelector(".scene-fallback");
const slider=chamber.querySelector("#fly-frame");
const play=chamber.querySelector(".scene-play");
const rule=chamber.querySelector("#fly-rule");
const cameraTools=chamber.querySelector(".camera-tools");
const lens=chamber.querySelector(".lens-tools");
const motion=matchMedia("(prefers-reduced-motion: reduce)");
const cameraHome={yaw:-.43,pitch:.66,range:1,macro:false};
const layers={};
const state={...cameraHome,frame:0,rule:"baseline",side:1,layers};
const clamp=(x,lo,hi)=>Math.max(lo,Math.min(x,hi));
const byId=id=>document.getElementById(id);
const panel=chamber.querySelector(".telemetry");
const section=byId("dish-slice");
const clock=byId("replay-time");
let data,paint,paintSlice,visible=false,playing=false,request=0,lastTick=null,ready=false,starting=false;

// The generated HTML embeds the sealed run-length encoded side sequences.
// Use them for the readings, and cross-check every coordinate before playback.
const sides={};
for(const [i,strip] of document.querySelectorAll(".fly-runs").entries()) {
  sides[["baseline","candidate"][i]]=Array.from(strip.children).flatMap(block=>
    Array(Number(block.dataset.frames)).fill(block.classList.contains("side-2")?2:
      block.classList.contains("side-0")?0:1));
}
const portNames=[word("B 侧","B"),word("等距","Tie"),word("A 侧","A")];
const sideNames=[word("低奖励侧","lower-food side"),word("等距","equidistant"),word("高奖励侧","higher-food side")];
const pad=n=>String(n).padStart(slider.max.length,"0");
const signed=n=>(n<0?"−":"+")+Math.abs(n).toFixed(5);
function validate(record) {
  if(![1,-1].includes(record.a_side)||!Number.isFinite(record.fps)||record.fps<=0) throw Error("Invalid replay parameters");
  for(const key of ["baseline","candidate"]) {
    const track=record.tracks[key], log=sides[key];
    if(track.length!==Number(slider.max)+1 || track.length!==log.length) throw Error("Unexpected track length");
    track.forEach(([x,y],i)=>{
      if(!Number.isFinite(x)||!Number.isFinite(y)||Math.hypot(x,y)>1.000001||
          log[i]!==1+Math.sign(x*record.a_side)) throw Error("Track and side ledger disagree");
    });
  }
}
function redraw() {
  if(!ready) return;
  paint?.(state);
  paintSlice(state);
}
function readFrame() {
  if(!ready) return;
  const {rule,frame}=state;
  state.side=sides[rule][frame];
  const [x,y]=data.tracks[rule][frame];
  const seconds=(frame/data.fps).toFixed(2);
  const time=seconds.padStart(5,"0")+" s";
  byId("frame-now").value=pad(frame);
  byId("position-x").value=signed(x);
  byId("position-y").value=signed(y);
  const port=byId("current-side");
  port.value=portNames[state.side];
  port.dataset.side=String(state.side);
  port.title=sideNames[state.side];
  clock.value=time;
  slider.style.setProperty("--fill",(frame/Number(slider.max)*100)+"%");
  slider.setAttribute("aria-valuetext",time+word(" · 原规则 "," · Original: ")+sideNames[sides.baseline[frame]]
    +word(" · 候选 "," · Alternative: ")+sideNames[sides.candidate[frame]]);
  redraw();
}
for(const name of ["route","odor","side"]) {
  const box=byId("show-"+name);
  layers[name]=box.checked;
  box.addEventListener("change",()=>{layers[name]=box.checked;redraw();});
}
function setPlaying(value) {
  playing=value;
  play.textContent=value?word("暂停","Pause"):state.frame===Number(slider.max)?word("重播","Replay"):word("播放","Play");
  lastTick=null;
  if(!value){cancelAnimationFrame(request);request=0;}
  else schedule();
}
function showFrame(frame) {
  slider.value=String(frame);
  slider.dispatchEvent(new Event("input"));
}
function schedule() {
  if(!request&&playing&&visible&&!document.hidden&&ready) request=requestAnimationFrame(tick);
}
function tick(now){
  request=0;
  if(!playing||!visible||document.hidden) return;
  if(lastTick===null) lastTick=now;
  const count=Math.floor((now-lastTick)*data.fps/1000);
  if(count){
    const limit=Number(slider.max);
    showFrame(Math.min(limit,state.frame+count));
    lastTick+=count*1000/data.fps;
    if(state.frame===limit){setPlaying(false);return;}
  }
  schedule();
}
function syncView(follow) {
  state.macro=follow;
  cameraTools.querySelectorAll("[data-camera]").forEach(b=>
    b.setAttribute("aria-pressed",String((b.dataset.camera==="macro")===follow)));
  redraw();
}
function rotate(dx,dy){
  state.yaw-=dx*.009;
  state.pitch=clamp(state.pitch+dy*.008,.14,1.43);
  redraw();
}
function zoom(factor){state.range=clamp(state.range*factor,.52,1.8);redraw();}
function reset(){Object.assign(state,cameraHome);syncView(false);}
function updateScreenLabel(){
  const active=document.fullscreenElement===chamber||chamber.classList.contains("expanded");
  lens.querySelector('[data-lens="screen"]').textContent=active?word("退出","Exit"):word("全屏","Full screen");
  redraw();
}
async function toggleScreen(){
  if(document.fullscreenElement===chamber) await document.exitFullscreen();
  else if(chamber.classList.contains("expanded")) chamber.classList.remove("expanded");
  else {
    try {await chamber.requestFullscreen();}
    catch {chamber.classList.add("expanded");}
  }
  updateScreenLabel();
}

slider.addEventListener("input",()=>{
  state.frame=Number(slider.value);
  if(!playing) play.textContent=state.frame===Number(slider.max)?word("重播","Replay"):word("播放","Play");
  readFrame();
});
slider.addEventListener("pointerdown",()=>setPlaying(false));
slider.addEventListener("keydown",()=>setPlaying(false));
play.addEventListener("click",()=>{
  if(!playing&&state.frame===Number(slider.max)) showFrame(0);
  setPlaying(!playing);
});
rule.addEventListener("change",()=>{state.rule=rule.value;readFrame();});
cameraTools.addEventListener("click",e=>{
  const b=e.target.closest("[data-camera]");
  if(b){state.range=1;syncView(b.dataset.camera==="macro");}
});
lens.addEventListener("click",e=>{
  const action=e.target.closest("[data-lens]")?.dataset.lens;
  if(action==="screen") toggleScreen();
  if(action==="reset") reset();
  if(action==="in"||action==="out") zoom(action==="in"?.83:1.2);
});
document.addEventListener("fullscreenchange",updateScreenLabel);
document.addEventListener("keydown",e=>{
  if(e.key==="Escape"&&chamber.classList.contains("expanded")){chamber.classList.remove("expanded");updateScreenLabel();}
});
canvas.addEventListener("keydown",e=>{
  const keys={ArrowLeft:[18,0],ArrowRight:[-18,0],ArrowUp:[0,12],ArrowDown:[0,-12]};
  if(keys[e.key]){e.preventDefault();rotate(...keys[e.key]);}
  if(e.key==="+"||e.key==="=") zoom(.83);
  if(e.key==="-") zoom(1.2);
});
canvas.addEventListener("wheel",e=>{
  if(!paint)return;
  e.preventDefault();zoom(Math.exp(clamp(e.deltaY,-120,120)*.0016));
},{passive:false});
const pointers=new Map();
const distance=()=>{const [a,b]=pointers.values();return Math.hypot(a.x-b.x,a.y-b.y);};
canvas.addEventListener("pointerdown",e=>{
  if(!paint)return;
  canvas.setPointerCapture(e.pointerId);
  pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
});
canvas.addEventListener("pointermove",e=>{
  const old=pointers.get(e.pointerId);
  if(!old) return;
  const previous=pointers.size===2?distance():0;
  pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
  if(pointers.size===1)rotate(e.clientX-old.x,e.clientY-old.y);
  else if(previous>0&&distance()>0)zoom(previous/distance());
});
for(const event of ["pointerup","pointercancel","lostpointercapture"])
  canvas.addEventListener(event,e=>pointers.delete(e.pointerId));
function planarOnly() {
  paint=null;
  screen.classList.remove("has-world");
  screen.classList.add("planar");
  screen.prepend(section);
  for(const el of [cameraTools,lens,...screen.querySelectorAll("[data-port]")]) el.hidden=true;
  feedback.hidden=false;
  feedback.textContent=word("此设备无法显示三维画面，当前为培养皿俯视切片。","3D unavailable. Showing the dish from above.");
  redraw();
}
async function enableWorld() {
  try {
    const {renderer}=await import("./fly-renderer.js?v=scope");
    paint=renderer(canvas,data);
    chamber.querySelector(".slice-view").append(section);
    screen.classList.remove("planar");
    screen.classList.add("has-world");
    cameraTools.hidden=lens.hidden=false;
    feedback.hidden=true;
    redraw();
  } catch(e) {console.warn("Fly chamber:",e);planarOnly();}
}
async function start(){
  if(starting||ready)return;
  starting=true;
  try {
    const response=await fetch(new URL("./fly-tracks.json",import.meta.url));
    if(!response.ok) throw Error("Trajectory unavailable");
    data=await response.json();
    validate(data);
    state.frame=Number(slider.value);
    state.rule=rule.value;
    paintSlice=dishSlice(section,data);
    byId("frame-end").textContent=" / "+slider.max;
    for(const el of [play,rule.parentElement,panel,slider.parentElement,chamber.querySelector(".chamber-options")]) el.hidden=false;
    ready=true;
    readFrame();
    await enableWorld();
    setPlaying(!motion.matches);
  } catch(e) {
    ready=false;
    console.warn("Fly data:",e);
    feedback.textContent=word("轨迹未能载入或核对，回放已停止。","Track unavailable or inconsistent. Replay stopped.");
  } finally {starting=false;}
}
canvas.addEventListener("webglcontextlost",e=>{e.preventDefault();if(ready) planarOnly();});
canvas.addEventListener("webglcontextrestored",()=>{if(ready)enableWorld();});
new IntersectionObserver(([entry])=>{
  visible=entry.isIntersecting;
  if(visible){start();lastTick=null;schedule();}
  else {cancelAnimationFrame(request);request=0;lastTick=null;}
}).observe(screen);
const resize=new ResizeObserver(redraw);
resize.observe(canvas);
resize.observe(section);
document.addEventListener("visibilitychange",()=>{lastTick=null;if(!document.hidden)schedule();});
motion.addEventListener("change",()=>{if(motion.matches)setPlaying(false);});
