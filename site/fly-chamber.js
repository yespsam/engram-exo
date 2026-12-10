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
const state={...cameraHome,frame:0,rule:"baseline"};
const clamp=(x,lo,hi)=>Math.max(lo,Math.min(x,hi));
let data,paint,visible=false,playing=false,request=0,lastTick=null,ready=false,starting=false;

function redraw(){
  if(!paint) return;
  paint(state);
  const [x,y]=data.tracks[state.rule][state.frame];
  chamber.querySelector("#fly-xy").value="X "+x.toFixed(2)+"   Y "+y.toFixed(2);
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
  if(!request&&playing&&visible&&!document.hidden&&paint) request=requestAnimationFrame(tick);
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
  redraw();
});
slider.addEventListener("pointerdown",()=>setPlaying(false));
slider.addEventListener("keydown",()=>setPlaying(false));
play.addEventListener("click",()=>{
  if(!playing&&state.frame===Number(slider.max)) showFrame(0);
  setPlaying(!playing);
});
rule.addEventListener("change",()=>{state.rule=rule.value;redraw();});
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
  if(!ready)return;
  e.preventDefault();zoom(Math.exp(clamp(e.deltaY,-120,120)*.0016));
},{passive:false});
const pointers=new Map();
const distance=()=>{const [a,b]=pointers.values();return Math.hypot(a.x-b.x,a.y-b.y);};
canvas.addEventListener("pointerdown",e=>{
  if(!ready)return;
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
function unavailable(){
  setPlaying(false);ready=false;paint=null;screen.classList.remove("has-world");
  for(const el of [play,cameraTools,lens,rule.parentElement,screen.querySelector(".pose-meter"),...screen.querySelectorAll("[data-port]")]) el.hidden=true;
  feedback.hidden=false;
  feedback.textContent=word("当前显示三维静帧。仍可拖动时间轴，查看奖励侧记录。","Showing a still image. Use the timeline to see which side the fly visited.");
}
async function start(){
  if(starting||ready)return;
  starting=true;
  try {
    const [{renderer},response]=await Promise.all([import("./fly-renderer.js"),fetch(new URL("./fly-tracks.json",import.meta.url))]);
    if(!response.ok) throw Error("Trajectory unavailable");
    data=await response.json();
    const end=Number(slider.max)+1;
    if(![data.tracks.baseline,data.tracks.candidate].every(t=>t.length===end)) throw Error("Unexpected track length");
    paint=renderer(canvas,data);
    feedback.hidden=true;
    for(const el of [play,cameraTools,lens,rule.parentElement,screen.querySelector(".pose-meter")]) el.hidden=false;
    ready=true;redraw();screen.classList.add("has-world");setPlaying(!motion.matches);
  } catch(e){console.warn("Fly chamber:",e);unavailable();}
  finally {starting=false;}
}
canvas.addEventListener("webglcontextlost",e=>{e.preventDefault();unavailable();});
canvas.addEventListener("webglcontextrestored",start);
new IntersectionObserver(([entry])=>{
  visible=entry.isIntersecting;
  if(visible){start();lastTick=null;schedule();}
  else {cancelAnimationFrame(request);request=0;lastTick=null;}
}).observe(screen);
new ResizeObserver(redraw).observe(canvas);
document.addEventListener("visibilitychange",()=>{lastTick=null;if(!document.hidden)schedule();});
motion.addEventListener("change",()=>{if(motion.matches)setPlaying(false);});
