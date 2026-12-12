// A fixed top view of the recorded walking plane, with the same layers as the
// orbit view. No height or position is inferred between samples.
export function dishSlice(canvas, data) {
  const ctx=canvas.getContext("2d");
  const a=data.a_side;
  const ports=[[.6*a,"A","#55eeff"],[-.6*a,"B","#ffbb75"]];
  // The planar odor model uses exp(-2 * squared distance) at each port.
  // Cache the background separately from the time-dependent position.
  let field;
  function odorField() {
    const img=document.createElement("canvas");
    img.width=img.height=320;
    const c=img.getContext("2d"), pixels=c.createImageData(320,320);
    for(let j=0;j<320;j++) for(let i=0;i<320;i++) {
      const x=(i+.5)/160-1, y=(j+.5)/160-1;
      const A=Math.exp(-2*((x-.6*a)**2+y*y)), B=Math.exp(-2*((x+.6*a)**2+y*y));
      const k=4*(j*320+i);
      pixels.data[k]=104*B; pixels.data[k+1]=107*A+48*B;
      pixels.data[k+2]=134*A+15*B; pixels.data[k+3]=220;
    }
    c.putImageData(pixels,0,0);
    return img;
  }
  return function draw({frame,rule,layers,side}) {
    const size=Math.round(canvas.clientWidth*Math.min(devicePixelRatio||1,2));
    if(!size) return;
    if(canvas.width!==size) canvas.width=canvas.height=size;
    const r=size*.426;
    const pixel=1/r;
    ctx.setTransform(r,0,0,r,size/2,size/2);
    ctx.clearRect(-1.2,-1.2,2.4,2.4);
    const points=data.tracks[rule], [x,y]=points[frame];
    const line=(x1,y1,x2,y2)=>{ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);};
    function circle(x,y,r,fill,border,width=.01) {
      ctx.beginPath(); ctx.arc(x,y,r,0,2*Math.PI);
      if(fill){ctx.fillStyle=fill;ctx.fill();}
      if(border){ctx.lineWidth=width;ctx.strokeStyle=border;ctx.stroke();}
    }
    for(let i=0;i<64;i++) {
      const t=i*Math.PI/32, u=Math.cos(t),v=Math.sin(t);
      const len=i%8===0 ? 1.13 : 1.075;
      ctx.beginPath();line(1.04*u,1.04*v,len*u,len*v);
      ctx.strokeStyle=i%8===0?"#85baca":"#295366";ctx.lineWidth=.012;ctx.stroke();
    }
    ctx.save();
    circle(0,0,1,"#091c28");
    ctx.clip();
    if(layers.odor) {
      field ||= odorField();
      ctx.drawImage(field,-1,-1,2,2);
    }
    if(layers.side && side!==1) {
      ctx.fillStyle=side===2?"#1cccec3b":"#ffba6b33";
      ctx.fillRect(0,-1,(side===2?a:-a),2);
    }
    ctx.beginPath();
    for(let i=-4;i<=4;i++) {line(i/5,-1,i/5,1);line(-1,i/5,1,i/5);}
    ctx.strokeStyle="#88d5ff28";ctx.lineWidth=pixel;ctx.stroke();
    ctx.setLineDash([.05,.04]);
    ctx.beginPath();line(0,-1,0,1);ctx.strokeStyle="#d3faff99";ctx.stroke();
    ctx.setLineDash([]);
    if(layers.route) {
      ctx.lineWidth=Math.max(pixel,.011);ctx.lineJoin="round";
      for(const [start,end,color] of [[0,frame-45,"#9aeaff70"],[Math.max(0,frame-45),frame,"#aff7ff"]]) {
        ctx.beginPath();
        for(let i=start;i<=end;i++) ctx.lineTo(...points[i]);
        ctx.strokeStyle=color;ctx.stroke();
      }
    }
    for(const [px,label,color] of ports) {
      circle(px,0,.123,"#09121fde",color,.012);
      ctx.fillStyle=color; ctx.textAlign="center";ctx.font="600 .18px Rajdhani, sans-serif";
      ctx.fillText(label,px,.058);
    }
    ctx.restore();
    circle(0,0,1,null,"#6099ad",.013);
    if(layers.side && side!==1) {
      const start=(side===2?a:-a)>0?-Math.PI/2:Math.PI/2;
      ctx.beginPath();ctx.arc(0,0,1,start,start+Math.PI);
      ctx.lineWidth=.026; ctx.strokeStyle=side===2?"#55eeff":"#ffbb75";ctx.stroke();
    }
    // Keep the marker visible even at the rim of the arena.
    ctx.beginPath();line(x-.145,y,x+.145,y);line(x,y-.145,x,y+.145);
    ctx.lineWidth=.016;ctx.strokeStyle="#fff";ctx.stroke();
    circle(x,y,.079,"#092f45","#fff",.017);
    circle(x,y,.044,"#fff");
  };
}
