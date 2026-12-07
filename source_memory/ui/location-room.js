"use strict";

// Two pinhole cameras face the same back wall. Moving sideways preserves all room coordinates.
function drawLocationRoom(canvas, view) {
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  const eye = view === "A" ? -1.5 : 1.5;
  function point(x, y, z) { return [w*.5 + (x-eye)*w*.56/z, h*.48 + (1.35-y)*w*.56/z]; }
  function polygon(vertices, color) {
    ctx.beginPath();
    vertices.forEach((vertex, i) => {
      const [x,y] = point(...vertex);
      if (i) ctx.lineTo(x,y); else ctx.moveTo(x,y);
    });
    ctx.closePath(); ctx.fillStyle = color; ctx.fill();
  }
  function wallRect(x, y, z, width, height, color) {
    polygon([[x,y,z],[x+width,y,z],[x+width,y+height,z],[x,y+height,z]],color);
  }
  function box(x, y, z, width, height, depth, front, side, top) {
    const edge = eye < x ? x : x+width;
    polygon([[edge,y,z],[edge,y,z+depth],[edge,y+height,z+depth],[edge,y+height,z]],side);
    polygon([[x,y+height,z],[x+width,y+height,z],[x+width,y+height,z+depth],[x,y+height,z+depth]],top);
    wallRect(x,y,z,width,height,front);
  }
  ctx.fillStyle="#99a5a0"; ctx.fillRect(0,0,w,h);
  polygon([[-4,0,.4],[4,0,.4],[4,0,8],[-4,0,8]],"#958879");
  polygon([[-4,3.3,.4],[4,3.3,.4],[4,3.3,8],[-4,3.3,8]],"#d8d7c9");
  wallRect(-4,0,8,8,3.3,"#c3cabe");
  wallRect(-3.5,0,8,1.4,2.5,"#4b605e");
  wallRect(-3.40,0,8,1.2,2.39,"#7b9390");
  wallRect(-2.44,1.02,8,.11,.085,"#dfc17f");
  wallRect(1.38,.84,8,2.05,1.68,"#ebe3cc");
  wallRect(1.48,.94,8,.88,1.48,"#86afbb");
  wallRect(2.45,.94,8,.88,1.48,"#93bdc9");
  wallRect(-.56,1.35,8,.95,.8,"#6e665a");
  wallRect(-.49,1.42,8,.81,.66,"#c3ab87");
  for (const x of [-1.04,.92]) box(x,0,4.0,.10,.75,.15,"#564d46","#4a423d","#817064");
  box(-1.18,.74,3.85,2.34,.13,1.04,"#916d53","#715640","#b58d66");
  box(-.43,.87,4.18,.35,.31,.29,"#ac674d","#94533e","#c28064");
  box(.19,.87,4.02,.57,.07,.39,"#456a70","#3d595e","#76908e");
}
