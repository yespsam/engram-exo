// Illustrative specimen in its own local 3D space. No replay or research data.
const canvas = document.querySelector("#model");
const ctx = canvas.getContext("2d");
const cut = document.querySelector("#model-cut");
const reset = document.querySelector("#model-reset");
const level = document.querySelector("#cut-level");
const pi = Math.PI, tau = 2 * pi;
const home = {yaw: .44, pitch: .22};
const view = {...home};
const hulls = [];
const edges = [];
const points = [];
// Repeatable surface sampling keeps the same speckle pattern while rotating.
let seed = 783;
function random() {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
  return seed / 4294967296;
}
const blend = (a,b,t) => a.map((v,i) => v + (b[i]-v)*t);
const mul = (a,b) => a.map((v,i) => v*b[i]);
const add = (a,b) => a.map((v,i) => v+b[i]);
function point(p,light,normal=[0,0,0]) {
  points.push(...p, ...normal, light*(.15 + random()**2*1.9));
}
function line(vertices, intensity, size=.65) { edges.push({vertices, intensity, size}); }
function ring(fn,n=64) { return Array.from({length:n+1}, (_,i) => fn(i*tau/n)); }

// Each shell is an ellipsoid. Plane intersections below use these same radii.
function shell(center,radii,count,light,style) {
  hulls.push({center,radii});
  const [rx,ry,rz] = radii;
  for(let i=0;i<count;i++) {
    const t = random()*tau, u = random()*2-1, r = Math.sqrt(1-u*u);
    const v = [u,r*Math.cos(t),r*Math.sin(t)];
    const p = add(center,mul(radii,v));
    const n = [u/rx,v[1]/ry,v[2]/rz];
    const len = Math.hypot(...n);
    const stripe = style==="abdomen" ? .67+.33*Math.cos(u*17+.8*v[1]) : 1;
    point(p,light*stripe,n.map(k=>k/len));
    if(style==="eye" || i%78) continue;
    const tip = add(p,[.018+random()*.05,v[1]*.035,v[2]*.04]);
    line([p,tip],.25,.5);
  }
  if(style==="abdomen") {
    for(let u=-.8;u<.9;u+=.18) {
      const f=Math.sqrt(1-u*u);
      line(ring(t=>add(center,mul(radii,[u,f*Math.cos(t),f*Math.sin(t)]))),.31);
    }
  }
  if(style==="eye") {
    // Staggered compound-eye facets, tangent to the surface.
    for(let j=-13;j<=13;j++) {
      const b=j*.104, n=Math.round(64*Math.cos(b));
      for(let i=0;i<n;i++) {
        const a=(i+(j%2)*.5)*tau/n;
        const p=add(center,mul(radii,[Math.sin(a)*Math.cos(b), Math.sin(b), Math.cos(a)*Math.cos(b)]));
        point(p,1.35);
      }
    }
  }
}

function limb(a,b,ra,rb) {
  const len = Math.hypot(...a.map((v,i)=>v-b[i]));
  const dir = b.map((v,i)=>(v-a[i])/len);
  const side = [-dir[1],dir[0],0], w=Math.hypot(...side)||1;
  const u=side.map(v=>v/w), v=[-dir[2]*u[1],dir[2]*u[0],dir[0]*u[1]-dir[1]*u[0]];
  for(let i=0;i<len*3400;i++) {
    const t=random(), a0=random()*tau, r=ra*(1-t)+rb*t;
    const p=blend(a,b,t).map((k,j)=>k+r*(u[j]*Math.cos(a0)+v[j]*Math.sin(a0)));
    point(p,.46);
    if(i%95===0) line([p,add(p,dir.map((k,j)=>k*.038+u[j]*.03))],.35,.45);
  }
  line([a,b],.54,.7);
}

function wing(side) {
  // Tapered curved membrane with longitudinal veins and cross-veins.
  function at(t,s) {
    const w=.29*Math.sin(pi*t)**.58*(.61+.61*t);
    return [-.48+2.04*t-.09*w*s, .29+.57*t+.13*Math.sin(pi*t)+w*s*.66,
            side*(.145+.89*t-w*s*.73)];
  }
  for(let i=0;i<19000;i++) {
    const t=random(),s=random()*2-1;
    point(at(t,s), .20+.15*Math.sin(t*18+s*2)**2);
  }
  const veins = [-1,-.61,-.19,.26,.72,1];
  const vein = (t,j)=>veins[j]+(Math.abs(veins[j])===1 ? 0 : .115*Math.sin(pi*t*1.4+j));
  for(let j=0;j<veins.length;j++) {
    const rim = j===0 || j===veins.length-1;
    const path=Array.from({length:101},(_,k)=>at(k/100,vein(k/100,j)));
    line(path,rim?.84:.6,rim?1.1:.65);
    for(let i=0;i<(rim?2100:900);i++) {
      const t=random();
      point(at(t,vein(t,j)+.026*(random()-.5)),rim?.83:.48);
    }
  }
  for(const [j,t] of [[1,.53],[2,.32],[2,.66],[3,.48],[4,.22]]) {
    line([at(t,vein(t,j)),at(t+.035,vein(t+.035,j+1))],.8);
  }
}

shell([.425,-.055,0],[.717,.295,.296],38500,.60,"abdomen");
shell([-.373,.079,0],[.452,.388,.392],37000,.62,"thorax");
shell([-.914,.032,0],[.257,.288,.32],18500,.57);
for(const s of [-1,1]) {
  shell([-.97,.07,.236*s],[.206,.234,.131],11300,.51,"eye");
  wing(s);
  for(let i=0;i<3;i++) {
    const dx=[-.34,.025,.45][i], x=-.62+i*.243;
    const hip=[x,-.105,.18*s], knee=[x+dx,-.24,(.455+i*.044)*s];
    const ankle=[x+dx*1.54,-.61,(.68+i*.061)*s];
    const foot=[x+dx*2.12-.038,-.718,(.806+i*.06)*s];
    limb(hip,knee,.046,.028);
    limb(knee,ankle,.026,.013);
    limb(ankle,foot,.013,.007);
    limb(foot,add(foot,[-.071,.002,.03*s]),.007,.001);
    shell(knee,[.032,.036,.031],186,.83);
  }
  const tip=[-1.23,.126,.147*s];
  limb([-1.08,.091,.065*s],tip,.019,.012);
  limb(tip,[-1.4,.254,.26*s],.008,.001);
  for(let j=0;j<12;j++) {
    const root=blend(tip,[-1.4,.254,.26*s],j/12);
    line([root,add(root,[.004,.038,.048*s])],.54);
  }
  limb([-1.07,-.12,.08*s],[-1.22,-.246,.115*s],.043,.024);
  limb([-.19,.018,.29*s],[.015,.125,.48*s],.015,.007);
  shell([.015,.125,.48*s],[.041,.029,.032],270,.9);
}

const cloud = new Float32Array(points);
points.length=0;
let scheduled=0;
function requestDraw() {
  if(!scheduled) scheduled=requestAnimationFrame(paint);
}
function paint() {
  scheduled=0;
  const dpr=Math.min(2,window.devicePixelRatio||1);
  const w=Math.round(canvas.clientWidth*dpr), h=Math.round(canvas.clientHeight*dpr);
  if(!w || !h) return;
  if(canvas.width!==w || canvas.height!==h) { canvas.width=w; canvas.height=h; }
  const pixels=ctx.createImageData(w,h);
  const density=new Float32Array(w*h);
  const sy=Math.sin(view.yaw), cy=Math.cos(view.yaw);
  const sp=Math.sin(view.pitch), cp=Math.cos(view.pitch);
  const slice=Number(cut.value), plane=slice ? -1.17+2.29*slice/100 : -2;
  // Keep the whole specimen in frame at every angle, including wing tips.
  // Use the uncut hull so a slider change never moves the camera.
  let extent=1.17;
  for(let i=0;i<cloud.length;i+=7) {
    const dy=(-cloud[i]*sy+cloud[i+2]*cy)*sp-cloud[i+1]*cp;
    extent=Math.max(extent,Math.abs(dy));
  }
  const scale=Math.min(w/4.14,h*.445/extent);
  const cx=w*.487, center=h*.512;
  const project=([x,y,z])=>[cx+scale*(x*cy+z*sy),center+scale*((-x*sy+z*cy)*sp-y*cp)];
  const gain=Math.min(3,Math.pow(scale/153,1.5));
  // A coarse depth buffer lets light pass through the mesh while keeping the
  // near compound eye distinct from the far one. Only solid shells occlude.
  const cols=Math.ceil(w/4);
  const depth=new Float32Array(cols*Math.ceil(h/4)).fill(-3);
  for(let i=0;i<cloud.length;i+=7) {
    const x=cloud[i];
    if(x<plane||!(cloud[i+3]||cloud[i+4]||cloud[i+5])) continue;
    const y=cloud[i+1],z=cloud[i+2], dz=-x*sy+z*cy;
    const px=cx+scale*(x*cy+z*sy), py=center+scale*(dz*sp-y*cp);
    const k=(py>>2)*cols+(px>>2);
    depth[k]=Math.max(depth[k],dz*cp+y*sp);
  }
  // Project the same 3D particles on every drag. Facing, depth and rim light
  // differentiate the near surface from the far side of the translucent shell.
  for(let i=0;i<cloud.length;i+=7) {
    const x=cloud[i];
    if(x<plane) continue;
    const y=cloud[i+1],z=cloud[i+2], dz=-x*sy+z*cy;
    const px=cx+scale*(x*cy+z*sy), py=center+scale*(dz*sp-y*cp);
    if(px<1||py<1||px>=w-1||py>=h-1) continue;
    const nx=cloud[i+3],ny=cloud[i+4],nz=cloud[i+5];
    const facing=(nz*cy-nx*sy)*cp+ny*sp;
    const rim=nx||ny||nz ? .51+1.55*(1-Math.abs(facing))**3 : 1;
    const behind=depth[(py>>2)*cols+(px>>2)]-(dz*cp+y*sp);
    const transmission=.075+.925*Math.exp(-Math.max(0,behind-.055)*13);
    const light=cloud[i+6]*gain*rim*transmission*(facing<0?.21:1)*(.9+.54*ny+.16*(dz*cp+y*sp));
    const fx=px%1,fy=py%1,p=Math.floor(py)*w+Math.floor(px);
    density[p]+=light*(1-fx)*(1-fy); density[p+1]+=light*fx*(1-fy);
    density[p+w]+=light*(1-fx)*fy; density[p+w+1]+=light*fx*fy;
  }
  for(let i=0;i<density.length;i++) {
    const a=density[i];
    if(a<=0) continue;
    const k=i*4;
    pixels.data[k]=12+90*a;
    pixels.data[k+1]=175+53*a;
    pixels.data[k+2]=231+26*a;
    pixels.data[k+3]=a*253;
  }
  ctx.putImageData(pixels,0,0);
  ctx.save();
  ctx.globalCompositeOperation="lighter";
  for(const {vertices,intensity,size} of edges) {
    ctx.beginPath();
    let prev=vertices[0];
    for(const p of vertices) {
      if(p[0]>=plane) {
        if(prev[0]<plane) ctx.moveTo(...project(blend(prev,p,(plane-prev[0])/(p[0]-prev[0]))));
        ctx.lineTo(...project(p));
      } else if(prev[0]>=plane) ctx.lineTo(...project(blend(prev,p,(plane-prev[0])/(p[0]-prev[0]))));
      prev=p;
    }
    ctx.strokeStyle='rgba(119,227,255,'+intensity+')';
    ctx.lineWidth=size*dpr; ctx.stroke();
  }
  if(slice) drawSection(ctx,project,plane,dpr);
  ctx.restore();
}

function drawSection(c,project,x,dpr) {
  // For each intersected shell, clip an orthogonal wire grid to its true ellipse.
  for(const {center:[cx,cy,cz],radii:[rx,ry,rz]} of hulls) {
    const ratio=(x-cx)/rx;
    if(Math.abs(ratio)>=1) continue;
    const f=Math.sqrt(1-ratio**2), y=ry*f,z=rz*f;
    c.beginPath();
    for(const p of ring(t=>[x,cy+y*Math.cos(t),cz+z*Math.sin(t)])) c.lineTo(...project(p));
    c.closePath();
    c.globalCompositeOperation="source-over";
    c.fillStyle="rgba(2,61,85,.89)";c.fill();
    c.strokeStyle="#22f5ff";c.lineWidth=1.8*dpr;c.stroke();
    c.beginPath();
    for(let i=-8;i<=8;i++) {
      const t=i/9,r=Math.sqrt(1-t*t);
      c.moveTo(...project([x,cy+y*t,cz-z*r]));c.lineTo(...project([x,cy+y*t,cz+z*r]));
      c.moveTo(...project([x,cy-y*r,cz+z*t]));c.lineTo(...project([x,cy+y*r,cz+z*t]));
    }
    c.strokeStyle="rgba(0,241,255,.9)";c.lineWidth=.75*dpr;c.stroke();
  }
}

let pointer;
canvas.addEventListener("pointerdown",e=>{
  if(!e.isPrimary) return;
  pointer={x:e.clientX,y:e.clientY,id:e.pointerId};
  canvas.setPointerCapture(e.pointerId);
});
function rotate(dx,dy) {
  view.yaw+=dx; view.pitch=Math.max(-1.5,Math.min(1.5,view.pitch+dy));
  requestDraw();
}
canvas.addEventListener("pointermove",e=>{
  if(pointer?.id!==e.pointerId) return;
  // Leave vertical gestures to the page, including the small moves before pointercancel.
  if(e.pointerType==="touch" && Math.abs(e.clientY-pointer.y)>Math.abs(e.clientX-pointer.x)) return;
  const rate=5/canvas.clientWidth;
  rotate((e.clientX-pointer.x)*rate,(e.clientY-pointer.y)*rate);
  pointer.x=e.clientX; pointer.y=e.clientY;
});
canvas.addEventListener("lostpointercapture",e=>{if(pointer?.id===e.pointerId) pointer=null;});
canvas.addEventListener("keydown",e=>{
  const step={ArrowUp:[0,-.11],ArrowDown:[0,.11],ArrowLeft:[-.14,0],ArrowRight:[.14,0]}[e.key];
  if(step) {e.preventDefault();rotate(...step);}
});
function changeCut() {
  level.value=cut.value+"%";
  cut.style.setProperty("--fill",level.value);
  requestDraw();
}
cut.addEventListener("input",changeCut);
reset.addEventListener("click",()=>{Object.assign(view,home);cut.value=0;changeCut();});
cut.parentElement.hidden=reset.hidden=false;
new ResizeObserver(requestDraw).observe(canvas);
changeCut();
