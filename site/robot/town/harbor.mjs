// Orthographic coastal diorama. The room's projection primitives and sam sprite
// are adapted here so a change to the town cannot alter the original room.
import {nodes} from './life.mjs';
export const palette=['#ff967d','#ffd070','#79e8b1','#abacff','#ff9acf','#96dcff','#e9bdff','#6cf4ff','#ffe6a4'];
const tau = Math.PI*2, cyan='#5ef6f5';

const tint = (hex,f) => '#'+[1,3,5].map(i=>Math.min(255,Math.round(parseInt(hex.slice(i,i+2),16)*f)).toString(16).padStart(2,'0')).join('');

export function createHarbor(canvas,onPick) {
  const ctx=canvas.getContext('2d'), cache=document.createElement('canvas');
  let g=ctx, yaw=.265, tilt=.77, zoom=1, size=1, w=0,h=0, ratio=1, dirty=true, last;
  let c,s,k,l;
  const project=(x,y,z)=>[w/2+size*((x-8)*c-(z-6.4)*s),h*.535+size*(((x-8)*s+(z-6.4)*c)*k-y*l)];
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
  const buildings=[[1.55,1.15],[14.38,1.12],[.25,5.57],[15.65,5.43],[.72,9.5],[15.23,9.57],[8,.88],[8,12.25],[9.52,5.58]];
  const face=(v,f,e)=>poly(v.map(p=>project(...p)),f,e,.7);
  const walk=(x,z,u,v,color,y=.02)=>face([[x-u/2,y,z-v/2],[x+u/2,y,z-v/2],[x+u/2,y,z+v/2],[x-u/2,y,z+v/2]],color);
  const random=i=>Math.abs(Math.sin(i*144.109+6.73)*71.331)%1;
  let night=false, lamps=0, savedKey, moving, hotspots=[];
  const bulb=(x,y,z,r,color)=>{
    halo(x,y,z,r*4,color+'78');g.beginPath();g.arc(...project(x,y,z),size*r,0,tau);paint(color);
  };
  function water(){
    g.fillStyle=grad(0,0,0,h,...(night?['#091526','#112d42','#061528']:['#072031','#13526a','#082137']));
    g.fillRect(0,0,w,h);
    for(let i=0;i<380;i++){
      const x=random(i+855)*w,y=random(i)*h;
      g.fillStyle=i%5?'#9ff8ff15':'#b4fff939';
      g.fillRect(x,y,random(i+100)*size*.65+.8,1);
    }
    halo(7,0,6,16,'#22d3dd35',.7);
  }
  function deck(){
    box(8,-.79,6.42,19.5,.48,14.7,'#15758a','#42c1ca',1.36);
    box(8,-.37,6.42,19.24,.41,14.4,night?'#486479':'#6f9a9f','#91faff',1.28);
    box(8,.04,6.42,18.89,.06,14.05,night?'#204055':'#487a7c',null,1.1);
    for(const x of [2,8,14]){
      walk(x,7,1.35,9.5,night?'#192c44':'#2c485b',.11);
      for(const side of [-1,1])walk(x+side*.645,7,.046,9.55,'#77b9c4',.116);
    }
    for(const z of [3,7,11]){
      walk(8,z,13.35,1.38,night?'#192c44':'#2c485b',.12);
      for(const x of [5,11])for(const side of [-1,1]){
        walk(x,z+side*.65,4.68,.046,'#77b9c4',.13);
      }
      for(const x of [2,8,14]){
        walk(x,z,1.38,1.38,night?'#243954':'#36566c',.14);
        for(const dir of [-1,1])for(let i=-2;i<=2;i++){
          if(z+dir>2&&z+dir<12)walk(x+i*.21,z+dir*.93,.11,.34,'#abcaca',.15);
          if(x+dir>1&&x+dir<15)walk(x+dir*.93,z+i*.21,.4,.11,'#abcaca',.15);
        }
      }
    }
    for(const x of [5,11])for(const z of [5,9]){
      box(x,.11,z,4.35,.12,2.39,night?'#325659':'#769f87','#8ab5ae',.44);
      box(x,.23,z,4.02,.05,2.12,night?'#21525c':'#369077',null,.42);
      for(let i=0;i<14;i++)oval(x+random(z*21+i)*3.4-1.7,.3,z+random(x*5+i)*1.4-.7,.045,i%2?'#baf3bd':'#ebc395');
    }
    for(let i=0;i<2;i++){
      const x=5+i*6;
      box(x,-.39,13.67,1.42,.31,2.35,'#b48160','#dfaa77',.08);
      for(let j=0;j<7;j++)box(x,-.06,12.7+j*.32,1.5,.04,.27,'#9f7255');
      for(const u of [-.65,.65])drum(x+u,-.58,14.62,.085,.85,'#6c5347','#ffdc89');
    }
    for(let i=0;i<23;i++){
      const x=.35+i*.694;
      drum(x,.09,13,.098,.13,i<lamps?'#fdaf61':'#436476');
      if(i<lamps)bulb(x,.29,13,.077,'#ffda79');
    }
  }

  function roof(x,y,z,width,length,col){
    const a=width/2,b=length/2;
    const A=[x-a,y,z-b],B=[x+a,y,z-b],C=[x+a,y,z+b],D=[x-a,y,z+b];
    const U=[x,y+.64,z-b],V=[x,y+.64,z+b];
    face(c>0?[C,D,V]:[A,B,U],'#ebd6b2');
    face([A,U,V,D],tint(col,.8),'#212f4099');face([U,B,C,V],col,'#d1f2fa66');
    if(c<0)face([A,B,U],'#eddbb6');else face([C,D,V],'#f2d8b6');
    rod(U,V,.08,tint(col,1.12));
    for(const side of [-1,1]){
      rod([x+side*a,y,z+(c>0?b:-b)],c>0?V:U,.087,col);
      for(let k=1;k<5;k++){
        const u=k/5;
        rod([x+side*u*a,y+.64*(1-u),z-b],[x+side*u*a,y+.64*(1-u),z+b],.025,'#27374077');
      }
    }
  }
  function house(x,z,i){
    const col=palette[i];
    box(x,.13,z,2.57,.14,1.86,'#adc7c4','#1a3e59');
    box(x,.27,z,2.18,1.3,1.52,night?'#728998':'#e2daca','#284754');
    const sign=c>0?1:-1;
    for(const offset of [-.7,.7]){
      box(x+offset,.73,z+sign*.77,.47,.55,.06,'#193653');
      box(x+offset,.8,z+sign*.81,.37,.39,.06,night?'#ffe5a4':'#80dcea');
      rod([x+offset,.8,z+sign*.85],[x+offset,1.2,z+sign*.85],.042,'#4d5365');
      if(night)halo(x+offset,.98,z+sign*.85,.65,'#ffca574d');
    }
    box(x,.28,z+sign*.77,.52,.88,.13,'#294456');
    box(x,.32,z+sign*.85,.37,.74,.05,col);
    box(x+.72,1.68,z-.36,.34,.97,.32,'#95564b');
    roof(x,1.56,z,2.63,1.97,i===0?'#e45644':i===6?'#9575d3':i===4?'#cc5983':'#488ede');
    if(i===0){
      for(let j=0;j<9;j++)box(x+(j-4)*.25,1.34,z+.99,.254,.14,.65,j%2?'#fff6d8':'#f3634c');
      drum(x,2.15,z,.28,.41,'#fff4d9','#673c27');
      oval(x+.3,2.38,z,.16,null,'#fff4e3',2);
    }else if(i===6){
      rod([x,2,z],[x,2.91,z],.06,'#b6ddff');
      face([[x,2.92,z],[x+.65,2.68,z],[x,2.52,z]],'#fda0d9');
    }
  }
  function beacon(x,z){
    drum(x,.12,z,1.09,.3,'#4c7b91','#abc4c3');
    for(let i=0;i<5;i++)drum(x,.42+i*.6,z,.72-i*.067,.62,i%2?'#ed584d':'#f4f5d7');
    drum(x,3.39,z,.69,.23,'#22374e','#537180','#a9d9ef');
    drum(x,3.62,z,.44,.6,'#ffb447','#ffeb8f');
    for(const n of [-1,1])rod([x+n*.39,3.61,z],[x+n*.39,4.24,z],.053,'#283f57');
    drum(x,4.21,z,.6,.12,'#d84139');
    drum(x,4.31,z,.41,.18,'#f45544');
    bulb(x,3.89,z,.21,'#fff9bf');
    rod([x,4.34,z],[x,4.95,z],.045,'#f9bca1');
  }
  function glass(x,z){
    drum(x,.14,z,1.28,.3,'#366d62','#459671','#8ff4c7');
    for(let j=0;j<6;j++){
      const a=tau*j/6;
      drum(x+.76*Math.cos(a),.44,z+.76*Math.sin(a),.26,.45,'#6cb75e','#affe7d');
    }
    const cap=(a,r)=>project(x+1.24*Math.cos(a)*Math.sin(r),.46+1.72*Math.cos(r),z+1.24*Math.sin(a)*Math.sin(r));
    for(let j=0;j<12;j++)for(let t=0;t<4;t++){
      const a=tau*j/12, b=a+tau/12, u=t*tau/16,v=u+tau/16;
      poly([cap(a,u),cap(a,v),cap(b,v),cap(b,u)],j%2?'#71ffbb52':'#50cabb50','#bbffe595',.75);
    }
    bulb(x,2.21,z,.11,'#baffdd');
  }
  function library(x,z){
    box(x,.13,z,2.68,.29,2,'#a4b4cf');
    box(x,.42,z,2.24,1.46,1.5,'#676d9b');
    for(const n of [-1,1])for(const j of [-1,0,1]){
      box(x+.74*j,.54,z+n*.79,.58,1.07,.11,night?'#fabb88':'#708cd2');
      drum(x+j*.78,.43,z+n*.97,.095,1.56,'#eef1ff');
    }
    box(x,1.92,z,2.7,.28,2.13,'#989fea','#d3c9ff');
    for(const n of [-1,1]){
      const spine=[x,2.32,z+.57], edge=[x+n*.81,2.62,z+.57];
      face([spine,edge,[x+n*.81,2.62,z-.44],[x,2.32,z-.44]],'#f7f1d7','#cab8fc');
      rod(spine,edge,.11,'#6566da');
    }
  }
  function base(x,z){
    drum(x,.13,z,1.23,.27,'#244262','#4795ad','#8eedff');
    drum(x,.4,z,.89,.38,'#cbe7fc','#9cb8d5');
    drum(x,.78,z,.79,.23,'#1b394a','#4f98a3');
    drum(x,1,z,.68,.23,'#d5f5fc','#f2f9ff');
    oval(x,1.24,z,.42,null,'#14deee',2);
    bulb(x,1.26,z,.17,'#73ffff');
  }
  function clock(x,z){
    box(x,.28,z,1.19,.29,1.09,'#b48762');
    box(x,.57,z,.79,1.68,.75,'#f0c586');
    box(x,2.25,z,1.15,.94,1.08,'#36455c');
    roof(x,3.17,z,1.42,1.25,'#4597a2');
    const [u,v]=project(x,2.65,z), r=.39*size;
    g.beginPath();g.arc(u,v,r,0,tau);paint('#fff1bb','#b66d49',2);
    poly([[u,v-r*.67],[u,v],[u+r*.47,v+r*.22]],null,'#252d3f',1.65,false);
  }
  function tree(x,z,f,n){
    oval(x,.3,z,.37*f,'#092b32aa');
    drum(x,.29,z,.11*f,.72*f,'#71534a');
    const fill=n%4===0?'#eb9eb3':n%2?'#239d83':'#57bd93';
    for(let i=0;i<3;i++)drum(x,.29+(.59+.33*i)*f,z,(.54-.113*i)*f,.4*f,tint(fill,(night?.54:.83)+.115*i));
  }
  function friend(x,z,i){
    const col=palette[i];
    drum(x,.24,z,.21,.43,col);
    drum(x,.66,z,.28,.35,'#fcf8e1');
    const [u,v]=project(x,.78,z);
    g.beginPath();g.roundRect(u-.25*size,v-.135*size,.50*size,.25*size,.11*size);paint('#173246');
    for(const dir of [-1,1]){
      g.beginPath();g.arc(u+dir*.1*size,v,.039*size,0,tau);paint(col);
    }
    drum(x,1,z,.22,.09,col);
  }
  function backdrop(){
    g.clearRect(0,0,w,h);
    water();deck();
    const parts=[];
    const push=(x,z,fn)=>parts.push([depth(x,z),fn]);
    const functions=[house,beacon,glass,library,house,house,house,base,clock];
    buildings.forEach(([x,z],i)=>{
      push(x,z,()=>functions[i](x,z,i));
      if(i>=4&&i<=6){
        const [a,b]=nodes[i], u=a+(i===5?.79:-.79),v=b-.46;
        push(u,v,()=>friend(u,v,i));
      }
    });
    const forest=[[3.83,4.62],[4.78,5.37],[6,4.31],[11.6,4.7],[12.64,5.6],
      [4.12,8.46],[5.79,9.38],[6.5,8.37],[10.18,8.67],[12.36,9.26],[11.65,8.51],
      [4.4,1.32],[5.46,.36],[11.23,.51],[11.99,1.38],[.24,3.17],[16,7.73],[16.2,3.26],[3.52,12.24],[12.64,12.28]];
    forest.forEach(([x,z],i)=>push(x,z,()=>tree(x,z,.63+.51*random(i*13),i)));
    for(const x of [3.22,7.12,12.88])for(const z of [2.22,6.09,10.25]){
      push(x,z,()=>{
        rod([x,.15,z],[x,1.47,z],.05,'#20384c');bulb(x,1.49,z,.095,night?'#ffe281':'#c0faff');
      });
    }
    parts.sort(([a],[b])=>a-b).forEach(([,fn])=>fn());
  }
  function vessel(x,z,r){
    const y=-.29;
    box(x,y,z,.61*r,.27*r,1.48*r,'#e38456');
    box(x,y+.27*r,z,.47*r,.29*r,.72*r,'#eff5ed');
    box(x,y+.56*r,z,.5*r,.085*r,.75*r,'#59a7bb');
    bulb(x,y+.64*r,z,.074*r,'#ffe88c');
  }
  function badges(active,names,labels,samX,samY,body) {
    hotspots=[];
    const heights=[2.9,4.9,2.45,2.92,2.52,2.52,3.1,1.65,3.95];
    const fs=Math.max(10,Math.min(13,size*.365)), occupied=[];
    g.textBaseline='middle';g.textAlign='center';
    for(const i of [active,...nodes.map((_,i)=>i).filter(i=>i!==active)]){
      const [x,z]=buildings[i], [X,Y]=project(x,heights[i],z);
      const selected=i===active, col=palette[i];
      const [cx,cy]=project(x,heights[i]*.58,z);
      hotspots.push({i,x:cx,y:cy,r:Math.max(18,size*1.11)});
      if(!selected&&(!labels||w<540&&i>=4&&i<=6))continue;
      g.font=(selected?'700 ':'550 ')+fs+'px system-ui,sans-serif';
      const width=g.measureText(names[i]).width+14, height=fs+8;
      let u=Math.max(width/2+4,Math.min(w-width/2-4,X)), v=Math.max(54,Y-height*.48);
      if(Math.abs(u-samX)<width/2+body*.36 && v>samY-body-height && v<samY+height){
        if(!selected)continue;
        const dx=body*.4+width/2;
        u=samX+(samX>w/2?-dx:dx);
        v=Math.max(58,samY-body*.62);
      }
      if(!selected&&(v>h-41||occupied.some(q=>Math.abs(q.u-u)<(q.width+width)/2+3&&Math.abs(q.v-v)<height+2)))continue;
      occupied.push({u,v,width});
      g.beginPath();g.roundRect(u-width/2,v-height/2,width,height,5);
      paint(selected?col:'#071b2edb',selected?'#ffffffcc':col+'80',1);
      g.fillStyle=selected?'#071829':'#e3f5ff';g.fillText(names[i],u,v+.5);
      hotspots.unshift({i,x:u,y:v,r:Math.max(15,width*.46)});
    }
  }
  function draw(state){
    last=state;
    if(!w||!h)return;
    const {minutes,path,step,trace,active,names,labels,blocked,walking,delivery,finished}=state;
    night=minutes>=1060;
    lamps=state.lamps;
    c=Math.cos(yaw);s=Math.sin(yaw);k=Math.sin(tilt);l=Math.cos(tilt);
    size=zoom*Math.min((w-10)/(19.9*Math.abs(c)+15.65*Math.abs(s)),(h-49)/(k*(19.4*Math.abs(s)+15.1*Math.abs(c))+4.3*l));
    const key=night+'-'+lamps;
    if(dirty||key!==savedKey){
      cache.width=canvas.width;cache.height=canvas.height;
      g=cache.getContext('2d');g.setTransform(ratio,0,0,ratio,0,0);
      g.lineJoin=g.lineCap='round';backdrop();g=ctx;savedKey=key;dirty=false;
    }
    g.setTransform(1,0,0,1,0,0);g.clearRect(0,0,canvas.width,canvas.height);g.drawImage(cache,0,0);
    g.setTransform(ratio,0,0,ratio,0,0);g.lineJoin=g.lineCap='round';
    vessel(3.6,14.1,.9); vessel(12.43,14.57,1.03);
    const openSky=minutes<580?'#ffce9c13':minutes>945&&minutes<1060?'#ff976324':night?'#06153a33':'#00000000';
    g.fillStyle=openSky;g.fillRect(0,0,w,h);
    // Reflections advance with the playback clock, including on manual seeks.
    for(let i=0;i<58;i++){
      const x=random(i+751)*w,y=random(i+49)*h;
      if(x>w*.12&&x<w*.88&&y>h*.12&&y<h*.88)continue;
      const pulse=.5+.5*Math.sin(minutes*.07+i);
      g.fillStyle='rgba(142,243,255,'+(.06+.3*pulse)+')';
      g.fillRect(x+pulse*8,y,2+pulse*size*.5,1.15);
    }
    if(night){
      const angle=minutes*.11;
      const beam=[14.38,3.85,1.12];
      face([beam,...[-.15,.15].map(t=>[14.38+Math.cos(angle+t)*10,.24,1.12+Math.sin(angle+t)*10])],'#ffdd7835');
      halo(...beam,.99,'#ffe594a5');
    }
    if(blocked){
      const [x,z]=blocked, along=x===8;
      box(x,.17,z,along?1.32:.25,.44,along?.25:1.32,'#ff694f','#ffcf71');
      for(let j=-1;j<=1;j++)
        box(x+(along?j*.45:0),.61,z+(along?0:j*.45),.17,.065,.17,'#ffdf98');
    }
    const n=Math.floor(step), t=step-n, [x,z]=path[n], [X,Z]=path[n+1]||path[n];
    const u=x+(X-x)*t, v=z+(Z-z)*t;
    if(trace){
      const pts=path.map(([p,q])=>[p,.18,q]);
      g.setLineDash([size*.17,size*.15]);line(pts,'#e8fcffba',Math.max(1,size*.066));g.setLineDash([]);
      const done=pts.slice(0,n+1).concat([[u,.19,v]]);
      line(done,'#2bfbff77',size*.19);line(done,'#9ffffe',Math.max(1.15,size*.075));
    }
    const [a,b]=nodes[active];
    halo(a,.2,b,.99,palette[active]+'b8',k);
    oval(a,.21,b,.53,null,palette[active],2);
    const [U,V]=project(u,0,v);
    const scale=Math.min(1.79,Math.max(1.06,30/size));
    g.save();g.translate(U,V-2);g.scale(scale,scale);g.translate(-U,-V);
    sam(u,v,step*tau,walking,X-x,Z-z);
    if(delivery)box(u+.34,.3,v+.1,.47,.46,.37,'#ffad55','#ffdc8c');
    g.restore();
    if(finished){
      for(let i=0;i<26;i++){
        const dx=random(i+2)*w,dy=h*(.09+random(i+512)*.23);
        g.fillStyle=i%2?'#ffce83':'#9afaf7';
        g.beginPath();g.arc(dx,dy,1+random(i+132)*1.6,0,tau);g.fill();
      }
    }
    badges(active,names,labels,U,V,2.16*scale*size);
  }
  function redraw(){dirty=true;if(last)draw(last)}
  const resize=new ResizeObserver(()=>{
    w=canvas.clientWidth;h=canvas.clientHeight;ratio=Math.min(devicePixelRatio||1,2);
    canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);redraw();
  });
  resize.observe(canvas);
  canvas.onpointerdown=e=>{
    moving=[e.clientX,e.clientY,yaw,tilt];
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove=e=>{
    if(!moving)return;
    const x=e.clientX-moving[0],y=e.clientY-moving[1];
    if(Math.hypot(x,y)<5)return;
    yaw=moving[2]+x*.008;
    if(e.pointerType==='mouse')tilt=Math.max(.42,Math.min(1.22,moving[3]+y*.005));
    redraw();
  };
  canvas.onpointerup=e=>{
    if(moving&&Math.hypot(e.clientX-moving[0],e.clientY-moving[1])<6){
      const box=canvas.getBoundingClientRect(), x=e.clientX-box.left,y=e.clientY-box.top;
      const hit=hotspots.find(h=>Math.hypot(h.x-x,h.y-y)<=h.r);
      if(hit)onPick(hit.i);
    }
    moving=null;
  };
  canvas.onlostpointercapture=canvas.onpointercancel=()=>{moving=null};
  return {draw,zoom:f=>{zoom=Math.min(1.8,Math.max(.67,zoom*f));redraw()},
    rotate:d=>{yaw+=d;redraw()},reset:()=>{yaw=.265;tilt=.77;zoom=1;redraw()}};
}
