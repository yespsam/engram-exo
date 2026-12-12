// Orthographic 3D projection in grid units. Composite opaque parts are drawn back to front.
// Canvas paths keep the room usable on browsers without a WebGL context.
import {stands,dock} from './memory.mjs';

const tau = Math.PI*2, cyan='#5ef6f5';
const colors = ['#38ceff','#ffb454','#74f4a6','#bd9bff'];
const tint = (hex,f) => '#'+[1,3,5].map(i=>Math.min(255,Math.round(parseInt(hex.slice(i,i+2),16)*f)).toString(16).padStart(2,'0')).join('');

export function createScene(canvas) {
  const ctx=canvas.getContext('2d'), cache=document.createElement('canvas');
  let g=ctx, yaw=.28, tilt=.66, zoom=1, size=1, w=0,h=0, ratio=1, dirty=true, last;
  let c,s,k,l;
  const project=(x,y,z)=>[w/2+size*((x-5)*c-(z-4)*s),h*.54+size*(((x-5)*s+(z-4)*c)*k-y*l)];
  const depth=(x,z)=>x*s+z*c;
  function paint(fill,stroke,width=1) {
    if(fill){g.fillStyle=fill;g.fill()}
    if(stroke){g.strokeStyle=stroke;g.lineWidth=width;g.stroke()}
  }
  function poly(points,fill,stroke,width=1,close=true) {
    g.beginPath();points.forEach(([x,y],i)=>i?g.lineTo(x,y):g.moveTo(x,y));
    if(close)g.closePath();paint(fill,stroke,width);
  }
  function line(points,color,width=1) {poly(points.map(p=>project(...p)),null,color,width,false)}
  function grad(x,y,X,Y,...colors) {
    const f=g.createLinearGradient(x,y,X,Y);
    colors.forEach((v,i)=>f.addColorStop(i/(colors.length-1),v));return f;
  }
  function halo(x,y,z,r,color,flat=1) {
    const [X,Y]=project(x,y,z);
    g.save();g.translate(X,Y);g.scale(1,flat);
    const fill=g.createRadialGradient(0,0,0,0,0,size*r);
    fill.addColorStop(0,color);fill.addColorStop(1,color.slice(0,7)+'00');
    g.fillStyle=fill;g.fillRect(-size*r,-size*r,2*r*size,2*r*size);g.restore();
  }
  function oval(x,y,z,r,fill,stroke,width=1) {
    g.beginPath();g.ellipse(...project(x,y,z),r*size,r*size*k,0,0,tau);paint(fill,stroke,width);
  }
  function box(x,y,z,a,b,d,color,edge,cut=.05) {
    const u=a/2,v=d/2, r=Math.min(cut,u*.98,v*.98);
    const corners=[[-u+r,-v],[u-r,-v],[u,-v+r],[u,v-r],[u-r,v],[-u+r,v],[-u,v-r],[-u,-v+r]];
    const ring=Y=>corners.map(([X,Z])=>project(x+X,Y,z+Z));
    const lo=ring(y),hi=ring(y+b);
    corners.forEach(([X,Z],i)=>{
      const j=(i+1)%8,dx=corners[j][0]-X,dz=corners[j][1]-Z;
      if((dz*s-dx*c)<=0) return;
      const f=.56+.22*(dz+.3*dx)/Math.hypot(dx,dz);
      poly([lo[i],lo[j],hi[j],hi[i]],tint(color,f));
    });
    poly(hi,color,edge,Math.min(1,size*.025));
  }
  function drum(x,y,z,r,b,color,top,edge) {
    const [X,Y]=project(x,y,z), R=r*size, H=b*l*size;
    g.beginPath();g.ellipse(X,Y,R,R*k,0,0,Math.PI);
    g.lineTo(X-R,Y-H);g.ellipse(X,Y-H,R,R*k,0,Math.PI,tau);g.closePath();
    paint(grad(X-R,Y,X+R,Y,tint(color,.45),tint(color,1.16),color,tint(color,.55),tint(color,.34)));
    oval(x,y+b,z,r,top||color,edge,1);
  }
  function rod(a,b,r,color) {line([a,b],color,Math.max(1,r*size))}
  function deck() {
    g.clearRect(0,0,w,h);
    halo(5,-.75,4,9,'#0c94a33a',k);
    box(5,-.66,4,11.58,.32,9.58,'#243345','#476078',.65);
    box(5,-.4,4,11.66,.09,9.66,'#2bafc5','#74f9ff',.69);
    box(5,-.31,4,11.71,.29,9.71,'#293c4e','#54778a',.67);
    box(5,-.04,4,11.15,.03,9.15,'#0a1927','#4e7281',.35);
    for(let x=0;x<=10;x++)for(let z=0;z<=8;z++) {
      const center=Math.hypot((x-5)*.8,z-4);
      box(x,-.02,z,.979,.02,.979,tint('#213846',1.12-center*.066),'#365568',.042);
      if((x+z)%2===0) {
        line([[x-.06,.002,z],[x+.06,.002,z]],'#557a8b');
        line([[x,.002,z-.06],[x,.002,z+.06]],'#557a8b');
      }
    }
    for (const z of [-.62,8.62]) for (let x=0;x<11;x+=2)
      line([[x-.24,0,z],[x+.24,0,z]],'#65dce3',2);
    for(const x of [-.62,10.62]) for (let z=0;z<=8;z+=2)
      line([[x,0,z-.18],[x,0,z+.18]],'#61dce0',2);
    // The front walls are cut away as the camera turns.
    const wall=(side,back)=>{
      const len=side?9:11;
      const pos=(i,y,t)=>side?[t,y,i]:[i,y,t];
      const part=(i,y,t,a,b,d,col,edge)=>box(...pos(i,y,t),side?d:a,b,side?a:d,col,edge);
      const t=back?-.54:len===9?10.54:8.54;
      const sign=back?1:-1;
      for(let i=0;i<len;i++){
        const ht=side?1.2:1.73;
        part(i,0,t,.985,ht,.3,'#456276','#69869a');
        part(i,.15,t+sign*.165,.89,ht-.26,.08,'#1b3346');
        part(i,.06,t+sign*.21,.94,.06,.06,'#53c7dc','#7fefff');
        if(i%3===0 || i===len-1) {
          part(i,0,t+sign*.08,.23,ht+.15,.45,'#637f90','#95b0bb');
          line([pos(i,.26,t+sign*.323),pos(i,ht-.12,t+sign*.323)],'#8ef9ff',2);
        } else {
          for(let j=0;j<4;j++) line([pos(i-.25,.49+.095*j,t+sign*.23),pos(i+.25,.49+.095*j,t+sign*.23)],'#091824',2);
          line([pos(i-.3,ht-.2,t+sign*.23),pos(i+.3,ht-.2,t+sign*.23)],'#78e7ff',1.4);
        }
        halo(...pos(i,.07,t+sign*.22),.95,'#00cafa46',.5);
      }
    };
    if(Math.abs(c)>.3) wall(false,c>0);
    if(Math.abs(s)>.22) wall(true,s>0);
    for(const [x,z] of stands) halo(x,.01,z,1.6,'#000810de',k);
    for(const z of [3,4,5]) halo(5,.01,z,1.2,'#030710f5',k);
    oval(...[5,.01,7],.94,'#091924','#4d97a5');
    oval(5,.02,7,.8,'#133744','#5be9fa',1.5);
    oval(5,.025,7,.65,'#101f30','#388094');
    for(let i=0;i<16;i++) {
      const a=i*tau/16;
      line([.82,.91].map(r=>[5+Math.cos(a)*r,.04,7+Math.sin(a)*r]),'#9deffd');
    }
  }
  function moduleBlock(z) {
    box(5,.015,z,.97,.58,.96,'#45657b','#7898ac',.13);
    box(5,.60,z,.88,.09,.85,'#152737','#395870',.1);
    if(z===4) {
      drum(5,.68,z,.37,.16,'#9cafbb','#335465');
      drum(5,.84,z,.29,.47,'#2b758b','#b6f9ff');
      for(const y of [.91,1.07,1.23]) oval(5,y,z,.297,null,'#91ffff',1.6);
      drum(5,1.31,z,.35,.1,'#608397','#223d4f','#80c9e0');
      halo(5,1,z,.96,'#21ddff66');
    } else for(let i=-2;i<=2;i++)box(5,.7,z+i*.123,.49,.03,.044,i===-2?'#54f9ff':'#55819d');
  }
  function barrier(x,z) {
    halo(x,.01,z,.95,'#e26a223b',k);
    box(x,.02,z,.96,.25,.94,'#854126','#e98e4e',.09);
    box(x,.27,z,.87,.12,.87,'#2b3036','#f5a24f');
    for (let i=-1;i<=1;i++) line([[x-.19,.4,z+i*.2+.08],[x+.19,.4,z+i*.2-.08]],'#ffb659',size*.082);
  }
  function object(x,z,id) {
    const y=.63;
    if(id===0){
      const [X,Y]=project(x,y+.34,z);
      g.beginPath();g.ellipse(X+size*.3,Y,size*.15,size*.18,0,0,tau);paint(null,'#5ecaff',size*.075);
      drum(x,y,z,.31,.58,'#2498dc','#103d60','#8ee7ff');
      oval(x,y+.58,z,.263,'#073459','#91e1ff',1.8);
      oval(x,y+.59,z,.22,'#134876');
    } else if(id===1){
      drum(x,y,z,.29,.08,'#aa7740','#ffcf74');
      rod([x,y,z],[x,y+.67,z],.084,'#f4b866');
      const [X,Y]=project(x,y+.55,z),R=size*.39;
      oval(x,y+.55,z,.39,'#fff1be','#ffbc37',2);
      poly([[X-R,Y],[X-R*.6,Y-size*.34],[X+R*.6,Y-size*.34],[X+R,Y]],grad(X-R,Y,X+R,Y,'#b96b1a','#ffcf70','#ff9138'));
      g.beginPath();g.ellipse(X,Y,R,R*k,0,0,Math.PI);paint('#ffad40');
      g.beginPath();g.ellipse(X,Y-size*.34,R*.6,R*k*.6,0,0,tau);paint('#ffe3a1');
      halo(x,y+.48,z,1.05,'#ffbb4270');
    } else if(id===2){
      drum(x,y,z,.30,.42,'#c1d1dd','#2f282a','#e2f9f9');
      drum(x,y+.31,z,.33,.12,'#e8eef5','#1b3637','#deedef');
      for(let i=0;i<13;i++) {
        const a=i*2.4,h=.43+.18*(i%3),r=.25+.16*Math.sin(a*4);
        const [X,Y]=project(x,y+.42,z),[U,V]=project(x+Math.cos(a)*r,y+.42+h,z+Math.sin(a)*r);
        const f=grad(X,Y,U,V,'#05786b',i%2?'#a6ff98':'#34ebaa');
        g.beginPath();g.moveTo(X,Y);g.quadraticCurveTo(X-size*.19,V,U,V);
        g.quadraticCurveTo(X+size*.19,V+size*.1,X,Y);paint(f,'#1cae89',.65);
      }
    } else if(id===3){
      for(let i=0;i<3;i++){
        const a=x+i*.04,b=y+.155*i;
        box(a,b,z,.7,.15,.51,i===1?'#7a6de7':'#ab8bf1','#d1bcff');
        box(a+.024,b+.03,z,.67,.086,.52,'#ebdcff');
      }
      line([[x-.13,y+.47,z],[x+.25,y+.47,z]],'#f0e2ff',2);
    }
  }
  function platform(i,id,active) {
    const [x,z]=stands[i], glow=id===null?'#528195':colors[id];
    halo(x,.015,z,1.3,glow+'56',k);
    drum(x,.01,z,.83,.19,'#35506b','#486776','#97b9ca');
    drum(x,.20,z,.71,.25,'#304359','#79a2ac');
    drum(x,.45,z,.79,.07,glow,glow,glow);
    drum(x,.52,z,.8,.11,'#738fa4','#183344','#91aabb');
    oval(x,.64,z,.64,null,glow,1.7);
    if(active) {
      oval(x,.04,z,.96,null,cyan,2);
      halo(x,.7,z,1.45,glow+'48');
    }
    if(id!==null) object(x,z,id);
  }
  function sam(x,z,phase,walking,dx,dz) {
    const sway=walking?Math.sin(phase):0;
    const [cx,cy]=project(x,.035,z), S=size*1.04;
    halo(x,.04,z,.86,'#010915e3',k);
    g.save();g.translate(cx,cy);g.scale(S,S);
    const turn=(dx*c-dz*s)*.14;
    const plate=(x,y,a,b,r,fill,stroke)=>{
      g.beginPath();g.roundRect(x,y,a,b,r);paint(fill,stroke,.016);
    };
    const coat=(x,y,a,b)=>grad(x,y,x+a*.55,y+b,'#ffffff','#eefaff','#91bacb','#466979');
    for(const sign of [-1,1]){
      const shift=sign*sway;
      plate(sign*.17-.098,-.51,.20,.37,.08,'#284656');
      plate(sign*.17-.152+shift*.12,-.26-Math.max(shift,0)*.11,.30,.24,.095,coat(0,-.28,0,.3),'#63889a');
      plate(sign*.17-.14+shift*.12,-.07-Math.max(shift,0)*.11,.28,.05,.02,'#112839');
    }
    g.translate(0,-Math.abs(sway)*.045);
    plate(-.32,-.99,.64,.72,.23,coat(-.3,-.9,.5,.6),'#aacbd5');
    plate(-.22+turn*.6,-.66,.44,.22,.08,'#143342','#608ea7');
    plate(-.12+turn*.7,-.586,.24,.055,.02,'#76fff3');
    for(const sign of [-1,1]){
      g.save();g.translate(sign*.33,-.78);g.rotate(-sign*.21+sway*.32);
      plate(-.11,0,.22,.48,.11,coat(-.12,.02,.25,.31),'#7da0b4');
      plate(-.10,.32,.2,.13,.055,'#305064');g.restore();
    }
    g.translate(turn*.25,0);
    plate(-.029,-1.95,.058,.35,.03,'#a4c7d6');
    g.shadowColor=cyan;g.shadowBlur=12;
    plate(-.077,-2.04,.154,.154,.077,cyan);g.shadowBlur=0;
    plate(-.595,-1.43,1.19,.4,.16,'#6c90a4','#173949');
    plate(-.53,-1.76,1.06,.94,.32,coat(-.5,-1.7,1,.94),'#b5e4f2');
    plate(-.44+turn,-1.53,.88,.56,.209,grad(0,-1.54,0,-.94,'#42627b','#0c2433','#092336'),'#557689');
    plate(-.32+turn,-1.48,.49,.035,.019,'#6894a8');
    g.shadowColor=cyan;g.shadowBlur=8;
    for(const sign of [-1,1])plate(sign*.19-.048+turn,-1.37,.104,.218,.05,'#8bffff');
    g.beginPath();g.moveTo(-.078+turn,-1.139);g.quadraticCurveTo(turn,-1.06,.078+turn,-1.139);
    paint(null,'#79fffa',.028);g.restore();
  }
  function draw(state) {
    last=state;
    if (!w||!h) return;
    c=Math.cos(yaw);s=Math.sin(yaw);k=Math.sin(tilt);l=Math.cos(tilt);
    size=zoom*Math.min((w-18)/(12.3*Math.abs(c)+10.3*Math.abs(s)),
      (h-46)/(k*(12*Math.abs(s)+10*Math.abs(c))+2.7*l));
    if(dirty){
      cache.width=canvas.width;cache.height=canvas.height;
      g=cache.getContext('2d');g.setTransform(ratio,0,0,ratio,0,0);g.lineJoin=g.lineCap='round';
      deck();dirty=false;g=ctx;
    }
    g.setTransform(1,0,0,1,0,0);g.clearRect(0,0,canvas.width,canvas.height);g.drawImage(cache,0,0);
    g.setTransform(ratio,0,0,ratio,0,0);g.lineJoin=g.lineCap='round';
    const {x,z,step,path,trace,station,items,restart,walking,dx,dz}=state;
    if(trace && path.length>1) {
      const points=path.map(([X,Z])=>[X,.025,Z]);
      g.setLineDash([.11*size,.1*size]);line(points,'#78eaffaf',size*.039);g.setLineDash([]);
      const done=points.slice(0,Math.floor(step)+1).concat([[x,.026,z]]);
      line(done,'#40eafc',size*.065);line(done,'#b9fffe',size*.021);
      points.forEach(([X,Y,Z])=>oval(X,Y,Z,.059,'#afffff'));
    }
    const parts=[];
    const push=(x,z,render)=>parts.push({depth:depth(x,z),render});
    for(const i of [3,4,5])push(5,i,()=>moduleBlock(i));
    if(restart)for(const i of [3,7])push(i,5,()=>barrier(i,5));
    stands.forEach(([X,Z],i)=>push(X,Z,()=>platform(i,items[i],station===i)));
    push(x,z,()=>sam(x,z,step*Math.PI*2,walking,dx,dz));
    parts.sort((a,b)=>a.depth-b.depth).forEach(o=>o.render());
    stands.forEach(([X,Z],i)=>{
      const [u,v]=project(X,.19,Z);
      const R=Math.min(13,Math.max(size*.255,9)), y=v+size*.56;
      g.beginPath();g.roundRect(u-R,y-R,2*R,2*R,4);
      paint(station===i?'#76f5ff':'#0b1926',station===i?'#d7ffff':'#5f859e');
      g.fillStyle=station===i?'#071320':'#c9e9fa';g.font='600 '+(R*1.3)+'px Rajdhani, sans-serif';
      g.textAlign='center';g.textBaseline='middle';g.fillText('ABCD'[i],u,y+1);
    });
  }
  function redraw(){dirty=true;if(last)draw(last)}
  const observer=new ResizeObserver(()=>{
    w=canvas.clientWidth;h=canvas.clientHeight;ratio=Math.min(devicePixelRatio||1,2);
    canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);redraw();
  });
  observer.observe(canvas);
  let drag;
  canvas.onpointerdown=e=>{drag=[e.clientX,e.clientY,yaw,tilt];canvas.setPointerCapture(e.pointerId)};
  canvas.onpointermove=e=>{
    if(!drag)return;
    yaw=drag[2]+(e.clientX-drag[0])*.009;
    if(e.pointerType==='mouse')tilt=Math.min(1.16,Math.max(.45,drag[3]+(e.clientY-drag[1])*.005));
    redraw();
  };
  canvas.onpointercancel=canvas.onpointerup=canvas.onlostpointercapture=()=>{drag=null};
  return {draw, adjust:factor=>{zoom=Math.min(1.6,Math.max(.72,zoom*factor));redraw()},
          reset:()=>{yaw=.28;tilt=.66;zoom=1;redraw()},rotate:delta=>{yaw+=delta;redraw()}};
}
