// Scene geometry uses the arena radius as one world unit; +Y is height.
export const arenaRadius = 1;
const TAU = Math.PI * 2;
const point = (x, y, z) => [x, y, z];
const sub = (a, b) => a.map((v, i) => v - b[i]);
const cross = (a, b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
const unit = v => { const n = Math.hypot(...v) || 1; return v.map(x => x/n); };
const colorRGB = hex => [0, 2, 4].map(i => parseInt(hex.slice(i, i+2), 16)/255);

class Mesh {
  constructor() { this.vertices = []; }
  material(hex, kind = 0) { this.color = colorRGB(hex); this.kind = kind; return this; }
  tri(a, b, c, normals) {
    const n = normals || Array(3).fill(unit(cross(sub(b,a), sub(c,a))));
    [a,b,c].forEach((p, i) => this.vertices.push(...p, ...n[i], ...this.color, this.kind));
  }
  quad(a,b,c,d,ns) {
    this.tri(a,b,c,ns && [ns[0],ns[1],ns[2]]);
    this.tri(a,c,d,ns && [ns[0],ns[2],ns[3]]);
  }
  sphere(center, radii, lat=12, lon=24) {
    const sample = (i,j) => {
      const v = Math.PI*i/lat, h = TAU*j/lon;
      const n = [Math.sin(v)*Math.cos(h), Math.cos(v), Math.sin(v)*Math.sin(h)];
      return [n.map((k,t) => center[t]+k*radii[t]), unit(n.map((k,t) => k/radii[t]))];
    };
    for (let i=0;i<lat;i++) for (let j=0;j<lon;j++) {
      const q = [sample(i,j),sample(i,j+1),sample(i+1,j+1),sample(i+1,j)];
      this.quad(...q.map(k=>k[0]),q.map(k=>k[1]));
    }
  }
  tube(a,b,ra,rb=ra,segments=8) {
    const dir=unit(sub(b,a)), u=unit(cross(dir, Math.abs(dir[1])>.9 ? [1,0,0] : [0,1,0])), v=cross(dir,u);
    const sample=(origin,r,t) => {
      const n=u.map((k,i)=>k*Math.cos(t)+v[i]*Math.sin(t));
      return [origin.map((k,i)=>k+r*n[i]),n];
    };
    for(let j=0;j<segments;j++) {
      const t=TAU*j/segments, e=TAU*(j+1)/segments;
      const q=[sample(a,ra,t),sample(b,rb,t),sample(b,rb,e),sample(a,ra,e)];
      this.quad(...q.map(k=>k[0]),q.map(k=>k[1]));
    }
  }
  // Revolved parts share the same center axis, including the profiled glass rim.
  lathe(cx,cz,profile,count=120,from=0,to=TAU) {
    for(let i=0;i<profile.length-1;i++){
      const [r,y]=profile[i], [rr,yy]=profile[i+1];
      const q=(rad,height,t) => [cx+rad*Math.cos(t),height,cz+rad*Math.sin(t)];
      const n=t=>unit([(yy-y)*Math.cos(t),r-rr,(yy-y)*Math.sin(t)]);
      for(let j=0;j<count;j++){
        const a=from+(to-from)*j/count, b=from+(to-from)*(j+1)/count;
        this.quad(q(r,y,a),q(rr,yy,a),q(rr,yy,b),q(r,y,b),[n(a),n(a),n(b),n(b)]);
      }
    }
  }
  ring(cx,cz,r,y,w,segments=120,from=0,to=TAU) {
    this.lathe(cx,cz,[[r-w,y],[r,y+w*.55],[r+w,y]],segments,from,to);
  }
}

export function chamberGeometry(aSide) {
  const solid=new Mesh(), glass=new Mesh();
  const metal=(hex)=>solid.material(hex,1), light=(hex)=>solid.material(hex,2);
  // Optical breadboard, dark milled chassis and graduated retaining collar.
  solid.material('16232b',5).quad([-12,-.27,-12],[-12,-.27,12],[12,-.27,12],[12,-.27,-12]);
  metal('49565f').lathe(0,0,[[0,-.25],[1.20,-.25],[1.27,-.20],[1.27,-.135],[1.21,-.105],[1.19,-.065],[0,-.065]]);
  metal('22323c').lathe(0,0,[[1.269,-.186],[1.276,-.18],[1.276,-.153],[1.269,-.148]]);
  for(let i=0;i<3;i++) metal('92a5aa').ring(0,0,1.257+i*.004,-.132-i*.008,.003);
  for(let j=0;j<12;j++){
    const t=j*TAU/12;
    light(j%3===0?'ffe0a0':'6adfd7').lathe(0,0,[[1.277,-.18],[1.277,-.17]],12,t+.04,t+.37);
    metal('58666c').lathe(0,0,[[1.04,-.064],[1.04,-.045],[1.195,-.045],[1.208,-.062]],12,t+.015,t+.502);
    for(let k=0;k<8;k++) {
      const a=t+k*TAU/96;
      solid.material(k===0?'adcac7':'46565c').lathe(0,0,[[k===0?1.13:1.155,-.043],[1.184,-.043]],1,a-.003,a+.003);
    }
  }
  // Large metal fasteners in the four mounting ears.
  for(let i=0;i<4;i++){
    const a=Math.PI*.25+i*Math.PI*.5,x=1.145*Math.cos(a),z=1.145*Math.sin(a);
    metal('222c32').lathe(x,z,[[.042,-.044],[.036,-.029],[0,-.029]],24);
    metal('869399').lathe(x,z,[[.027,-.029],[.023,-.02],[0,-.02]],6);
    solid.material('35434e').lathe(x,z,[[.012,-.019],[0,-.019]],6);
  }
  // The circular floor is the same arena used by the planar walk.
  solid.material('395158',6).lathe(0,0,[[arenaRadius,.001],[0,.001]],144);
  metal('768c91').lathe(0,0,[[1.001,-.07],[1.026,-.055],[1.026,.005],[1.014,.016],[1,.002]]);
  glass.material('a5edf4',7).lathe(0,0,[[1.016,.005],[1.016,.095],[1.009,.104],[1.001,.099],[1.001,.005]]);
  metal('a1c7c9').ring(0,0,1.009,.101,.007);
  for(let j=0;j<2;j++){
    const x=(j===0?1:-1)*aSide*.6, hue=j===0?'79f9dc':'f6ba79';
    metal('333f48').lathe(x,0,[[.122,.004],[.12,.012],[.107,.016],[0,.016]],64);
    metal('9dacab').ring(x,0,.098,.019,.005,64);
    solid.material(hue,2).ring(x,0,.086,.02,.005,64);
    solid.material('36494b',1).lathe(x,0,[[.078,.018],[0,.018]],42);
    for(let k=0;k<3;k++) solid.material(hue,2).ring(x,0,.025+k*.018,.020,.0017,48);
    for(let k=0;k<3;k++) {
      const r=.15+k*.05;
      solid.material(j===0?'4e9288':'ac8566').ring(x,0,r,.003,.0015,52,.25+k,5.8+k);
    }
  }
  // Three broken concentric contours give the two odor ports a volumetric display.
  // Their shapes are instrument graphics, separate from the motion model.
  const field=new Mesh();
  for (const [side,hue] of [[aSide,'71ebd5'],[-aSide,'ffbf87']]) {
    for(let band=0;band<3;band++) {
      field.material(hue,10);
      const radius=.13+.034*band;
      for(let j=0;j<72;j++) {
        const a=.18+TAU*j/78, b=.18+TAU*(j+1)/78;
        const edge=(t,offset)=>[side*.6+(radius+offset)*Math.cos(t),
          .026+.012*band+.014*Math.sin(t*3+band*.7), (radius+offset)*Math.sin(t)];
        field.quad(edge(a,-.0016),edge(b,-.0016),edge(b,.0016),edge(a,.0016),Array(4).fill([0,1,0]));
      }
    }
  }
  // Sparse illuminated alignment arcs sit outside the specimen dish.
  for(let i=0;i<4;i++){
    const a=i*Math.PI*.5+.1;
    solid.material('547d87').ring(0,0,1.49,-.262,.003,36,a,a+1.30);
    for(let j=0;j<11;j++) {
      const b=a+.11*j;
      solid.material('517274').lathe(0,0,[[1.505,-.26],[1.53,-.26]],1,b,b+.0035);
    }
  }
  return {solid,glass,field};
}

export function specimenGeometry() {
  const body=new Mesh(), wings=new Mesh();
  // Local +Z points towards the head. Legs, eye facets and wing venation are visual anatomy.
  const ell=(color,c,r,kind=0)=>body.material(color,kind).sphere(c,r,16,28);
  ell('ad783e',[0,.090,-.065],[.052,.049,.103],4);
  ell('8e653e',[0,.106,.025],[.060,.058,.078],8);
  ell('bf8651',[0,.106,.101],[.055,.044,.043]);
  for (const sign of [-1,1]){
    ell('a52f21',[sign*.040,.115,.109],[.027,.036,.035],3);
    const limb=(a,b,ra,rb,kind=0)=>body.material('67432d',kind).tube(a,b,ra,rb,7);
    for(const [i,z] of [.066,.022,-.032].entries()){
      const d=[.073,0,-.07][i];
      const hip=point(sign*.038,.072,z), knee=point(sign*(.095+i*.008),.078,z+d*.45);
      const ankle=point(sign*(.106+i*.018),.018,z+d), toe=point(sign*(.142+i*.015),.008,z+d*1.5);
      const tripod=(i+(sign>0?1:0))%2===0?11:12;
      limb(hip,knee,.009,.007,tripod); limb(knee,ankle,.006,.004,tripod); limb(ankle,toe,.003,.0015,tripod);
      limb(toe,point(toe[0]+sign*.009,.006,toe[2]+.01),.002,.0008,tripod);
    }
    limb([sign*.014,.116,.133],[sign*.019,.137,.154],.0045,.002);
    limb([sign*.019,.137,.154],[sign*.039,.153,.17],.002,.0006);
    for(let i=0;i<9;i++){
      const a=i*.64;
      limb([sign*.038,.145,.028+.043*Math.cos(a)],
           [sign*(.049+.009*Math.sin(a)),.163,.020+.048*Math.cos(a)],.0013,.0003);
    }
    const at=(x,y,z)=>[sign*x,y,z];
    const outline=[at(.026,.145,.058),at(.064,.156,.042),at(.116,.158,-.018),
      at(.149,.135,-.111),at(.147,.123,-.161),at(.125,.119,-.182),
      at(.091,.118,-.157),at(.055,.129,-.078),at(.026,.145,.058)];
    const mid=at(.086,.151,-.063);
    // Subdivide the membrane outline to round each vein attachment.
    const rounded=[];
    const boundary=outline.slice(0,-1);
    for(let i=0;i<boundary.length;i++) {
      const a=boundary[i], b=boundary[(i+1)%boundary.length];
      for(const t of [.14,.86]) rounded.push(a.map((v,k)=>v*(1-t)+b[k]*t));
    }
    rounded.push(rounded[0]);
    wings.material('bddcd8',9);
    for(let i=0;i<rounded.length-1;i++){
      wings.tri(mid,rounded[i],rounded[i+1],[[0,1,0],[0,1,0],[0,1,0]]);
      body.material('897d69').tube(rounded[i],rounded[i+1],.0016,.0013,5);
    }
    const join=at(.116,.143,-.097), wrist=at(.070,.151,-.023);
    for(const [a,b] of [[outline[0],wrist],[wrist,join],[join,outline[4]],[wrist,outline[6]],
                          [wrist,outline[2]],[join,outline[6]],[join,outline[3]]]) {
      body.material('a69884').tube(a,b,.0011,.0008,5);
    }
  }
  return {body,wings};
}
