import {chamberGeometry, specimenGeometry} from "./fly-geometry.js";

const vertex = `
attribute vec3 pos, normal, color;
attribute float material;
uniform vec3 eye, forward, right, up, origin;
uniform vec2 lens;
uniform float heading, size, moment, stride;
varying vec3 world, local, norm, tint;
varying float kind;
vec3 rotateY(vec3 p) {
  float c=cos(heading), s=sin(heading);
  return vec3(p.x*c+p.z*s, p.y, p.z*c-p.x*s);
}
void main() {
  local=pos;
  vec3 posed=pos;
  if(material>10.5) {
    float weight=1.-smoothstep(.015,.075,pos.y);
    float phase=stride+(material>11.5?3.14159:0.);
    posed.z+=weight*.012*cos(phase);
    posed.y+=weight*.009*max(0.,sin(phase));
  }
  world=origin+rotateY(posed)*size;
  if(material>9.5 && material<10.5) world.y+=.009*sin(pos.x*14.+pos.z*8.-moment*2.);
  norm=rotateY(normal);
  tint=color;
  kind=material;
  vec3 d=world-eye;
  float depth=dot(d,forward);
  gl_Position=vec4(dot(d,right)*lens.x,dot(d,up)*lens.y,depth*1.002-.03,depth);
}`;
const fragment = `
precision highp float;
varying vec3 world, local, norm, tint;
varying float kind;
uniform vec3 eye;
uniform vec2 animal;
uniform float aSide, activeSide, frameIndex;
uniform bool showOdor;
float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
float grid(vec2 p,float width){
  vec2 g=abs(fract(p+.5)-.5);
  return 1.-smoothstep(0.,width,min(g.x,g.y));
}
void main() {
  vec3 n=normalize(norm), v=normalize(eye-world);
  vec3 key=normalize(vec3(-.65,.95,.56)), fill=normalize(vec3(.8,.42,-.75));
  float diffuse=max(0.,dot(n,key)), bounce=max(0.,dot(n,fill));
  vec3 reflected=reflect(-v,n);
  float rim=pow(1.-abs(dot(n,v)),3.);
  float spec=pow(max(0.,dot(n,normalize(v+key))),35.);
  vec3 c=tint*(vec3(.28,.32,.38)+diffuse*vec3(.93,.88,.76)+bounce*vec3(.30,.47,.52));
  c+=vec3(.63,.77,.77)*spec*.52;
  float alpha=1.;
  if(kind>.5 && kind<1.5) {
    float panel=exp(-pow((reflected.y-.35)/.18,2.))*.58;
    c+=tint*(.16+panel)+vec3(.18,.24,.24)*rim;
  } else if(kind>1.5 && kind<2.5) {
    c=tint*1.10;
  } else if(kind>2.5 && kind<3.5) {
    vec2 uv=vec2(atan(n.z,n.x),asin(clamp(n.y,-1.,1.)))*14.;
    uv.x+=mod(floor(uv.y),2.)*.5;
    float facet=1.-smoothstep(.18,.52,length(fract(uv)-.5));
    c*=.65+.52*facet; c+=vec3(.8,.30,.22)*spec;
  } else if(kind>3.5 && kind<4.5) {
    float stripe=smoothstep(.31,.54,fract((local.z+.19)*35.+n.y*.23));
    c*=mix(vec3(.36,.28,.20),vec3(1.03,.85,.61),stripe);
  } else if(kind>4.5 && kind<5.5) {
    float r=length(world.xz);
    c=mix(vec3(.029,.047,.064),vec3(.075,.118,.135),exp(-r*r*.20));
    c+=vec3(.06,.13,.15)*grid(world.xz*4.,.025)*exp(-r*.45);
    c+=vec3(.15,.26,.25)*(1.-smoothstep(.02,.052,length(fract(world.xz*4.+.5)-.5)))*exp(-r*.45);
    c*=1.-.65*exp(-pow((r-1.24)/.11,2.));
  } else if(kind>5.5 && kind<6.5) {
    float r=length(world.xz);
    c=vec3(.043,.10,.14)+.034*(1.-r*r);
    if(showOdor) {
      // Port concentration from the software model, in arena-radius units.
      vec2 da=world.xz-vec2(.60*aSide,0.), db=world.xz+vec2(.60*aSide,0.);
      float A=exp(-2.*dot(da,da)), B=exp(-2.*dot(db,db));
      c+=vec3(.00,.32,.40)*A+vec3(.38,.16,.035)*B;
      vec2 arcs=abs(fract(5.*vec2(A,B)+.5)-.5);
      c+=vec3(.08,.26,.32)*A*(1.-smoothstep(.0,.038,arcs.x));
      c+=vec3(.27,.15,.08)*B*(1.-smoothstep(.0,.038,arcs.y));
    }
    if(activeSide*world.x>0.) {
      vec3 hue=activeSide*aSide>0.?vec3(.04,.8,1.):vec3(1.,.62,.22);
      c+=hue*(.1+.75*smoothstep(.964,.99,r));
    }
    c+=vec3(.055,.11,.12)*grid(world.xz*12.,.034);
    c+=vec3(.23,.52,.57)*(1.-smoothstep(.001,.005,abs(world.x)));
    float d=distance(world.xz,animal);
    c*=1.-.58*exp(-d*d/.011);
    c*=1.-.38*smoothstep(.89,1.,r);
    c+=.008*(hash(floor(world.xz*1300.))-.5);
  } else if(kind>6.5 && kind<7.5) {
    c=vec3(.41,.74,.78)+spec*.45;
    alpha=.055+.28*rim+.17*spec;
  } else if(kind>7.5 && kind<8.5) {
    float bristle=hash(floor(vec2(atan(n.z,n.x),n.y)*80.));
    c*=.77+.31*bristle;
    c+=vec3(.28,.19,.12)*pow(abs(n.z),4.);
  } else if(kind>9.5 && kind<10.5) {
    c=tint*1.45; alpha=.46;
  } else if(kind>8.5 && kind<9.5) {
    c=mix(vec3(.70,.83,.82),vec3(.64,.77,1.),rim)+spec*.45;
    alpha=.36+.30*rim;
  }
  if(kind>12.5) {
    float age=frameIndex-tint.x;
    c=mix(vec3(.14,.47,.59),vec3(.65,1.,1.),1.-smoothstep(0.,45.,age));
  }
  gl_FragColor=vec4(clamp(c,0.,1.),alpha);
}`;
const unit = a => {const n=Math.hypot(...a); return a.map(x=>x/n);};
const dot = (a,b) => a.reduce((s,x,i)=>s+x*b[i],0);
const cross = (a,b) => [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];

function makeProgram(gl) {
  const p=gl.createProgram();
  for(const [type,source] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,fragment]]){
    const shader=gl.createShader(type);
    gl.shaderSource(shader,source); gl.compileShader(shader);
    if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader));
    gl.attachShader(p,shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(p);
  if(!gl.getProgramParameter(p,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(p));
  return p;
}

export function renderer(canvas, data) {
  const gl=canvas.getContext("webgl",{alpha:false,antialias:true,powerPreference:"low-power"});
  if(!gl) throw Error("WebGL unavailable");
  const program=makeProgram(gl);
  gl.useProgram(program);
  const U=Object.fromEntries(["eye","forward","right","up","origin","lens","heading","size","animal","aSide","moment","stride","activeSide","showOdor","frameIndex"]
    .map(k=>[k,gl.getUniformLocation(program,k)]));
  const attrs=["pos","normal","color","material"].map(k=>gl.getAttribLocation(program,k));
  function upload(vertices) {
    const buffer=gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
    gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(vertices),gl.STATIC_DRAW);
    return {buffer,count:vertices.length/10};
  }
  function draw(mesh,count=mesh.count) {
    gl.bindBuffer(gl.ARRAY_BUFFER,mesh.buffer);
    attrs.forEach((a,i)=>{
      gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a,i===3?1:3,gl.FLOAT,false,40,i*12);
    });
    gl.drawArrays(gl.TRIANGLES,0,count);
  }
  // Six vertices per saved segment. Only the prefix through the current
  // frame is drawn. Repeated positions produce zero-area triangles.
  function trailMesh(track) {
    const vertices=[];
    for(let i=1;i<track.length;i++) {
      const [ax,az]=track[i-1], [bx,bz]=track[i];
      const dx=bx-ax, dz=bz-az, len=Math.hypot(dx,dz)||1;
      const nx=-dz/len*.0043, nz=dx/len*.0043;
      for(const [x,z] of [[ax+nx,az+nz],[ax-nx,az-nz],[bx+nx,bz+nz],
                           [bx+nx,bz+nz],[ax-nx,az-nz],[bx-nx,bz-nz]])
        vertices.push(x,.024,z,0,1,0,i,0,0,13);
    }
    return upload(vertices);
  }
  const trails={};
  const strides={};
  for(const [name,points] of Object.entries(data.tracks)){
    trails[name]=trailMesh(points);
    let distance=0;
    strides[name]=points.map(([x,z],i)=>{
      if(i) distance+=Math.hypot(x-points[i-1][0],z-points[i-1][1]);
      return distance*34;
    });
  }
  const chamber=chamberGeometry(data.a_side), fly=specimenGeometry();
  const base=upload(chamber.solid.vertices), rim=upload(chamber.glass.vertices);
  const body=upload(fly.body.vertices), wings=upload(fly.wings.vertices), field=upload(chamber.field.vertices);
  gl.enable(gl.DEPTH_TEST); gl.enable(gl.BLEND);
  gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA);
  gl.uniform1f(U.aSide,data.a_side);
  const markers=[...canvas.parentElement.querySelectorAll("[data-port]")];
  return function paint(state) {
    const {yaw,pitch,range,macro,frame,rule,layers,side}=state;
    const W=canvas.clientWidth,H=canvas.clientHeight;
    if(!W||!H) return;
    const scale=Math.min(window.devicePixelRatio || 1,1.65);
    if(canvas.width!==Math.round(W*scale)||canvas.height!==Math.round(H*scale)){
      canvas.width=Math.round(W*scale); canvas.height=Math.round(H*scale);
    }
    gl.viewport(0,0,canvas.width,canvas.height);
    gl.clearColor(.029,.047,.064,1); gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    const track=data.tracks[rule], [x,z]=track[frame];
    const prev=track[Math.max(0,frame-1)], next=track[Math.min(track.length-1,frame+1)];
    const heading=Math.atan2(next[0]-prev[0],next[1]-prev[1]);
    const target=macro?[x,.065,z]:[0,-.04,0];
    const dist=range*(macro?1.04:3.18)*Math.max(1,1.30/(W/H));
    const orbit=[Math.sin(yaw)*Math.cos(pitch),Math.sin(pitch),Math.cos(yaw)*Math.cos(pitch)];
    const eye=orbit.map((v,i)=>target[i]+v*dist);
    const forward=orbit.map(v=>-v), right=unit(cross(forward,[0,1,0])), up=cross(right,forward);
    const focal=2.40;
    for(const [k,value] of Object.entries({eye,forward,right,up})) gl.uniform3fv(U[k],value);
    gl.uniform2f(U.lens,focal*H/W,focal);
    gl.uniform2f(U.animal,x,z);
    gl.uniform1f(U.moment,frame/data.fps);
    gl.uniform1f(U.stride,strides[rule][frame]);
    function transform(p,ang,k) {
      gl.uniform3fv(U.origin,p); gl.uniform1f(U.heading,ang); gl.uniform1f(U.size,k);
    }
    gl.uniform1i(U.showOdor,layers.odor?1:0);
    gl.uniform1f(U.activeSide,layers.side?(side-1)*data.a_side:0);
    gl.uniform1f(U.frameIndex,frame);
    transform([0,0,0],0,1); draw(base);
    if(layers.route) draw(trails[rule],frame*6);
    const nearPort=Math.min(Math.hypot(x-.6,z),Math.hypot(x+.6,z));
    transform([x,nearPort<.125?.016:.002,z],heading,1.25); draw(body);
    gl.depthMask(false);
    draw(wings); transform([0,0,0],0,1); draw(rim);
    gl.blendFunc(gl.SRC_ALPHA,gl.ONE); if(layers.odor) draw(field);
    gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(true);
    markers.forEach((el,i)=>{
      const p=[(i===0?1:-1)*.60*data.a_side,.036,0].map((v,k)=>v-eye[k]);
      const depth=dot(p,forward),px=W/2+dot(p,right)*H*focal/(2*depth),py=H/2-dot(p,up)*H*focal/(2*depth);
      el.hidden=depth<=0 || px<24 || px>W-36 || py<66 || py>H-40 || macro;
      el.style.left=px+"px"; el.style.top=py+"px";
    });
  };
}
