// A schematic of two endpoints, rendered locally without map or image services.
(() => {
  "use strict";
  const canvas=document.getElementById("scene"), ctx=canvas.getContext("2d");
  let phase=0, tick=0, moving=false;
  const reduced=matchMedia("(prefers-reduced-motion: reduce)");
  const project=(x,y,z=0)=>[55+x*.9+y*.42,165+x*.12-y*.58-z*.83];
  const polygon=(points,fill,stroke) => {
    ctx.beginPath(); points.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));ctx.closePath();
    if(fill){ctx.fillStyle=fill;ctx.fill();} if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=1;ctx.stroke();}
  };
  function block(x,y,z,w,d,h,top,front,side) {
    const p=(dx,dy,dz)=>project(x+dx,y+dy,z+dz);
    polygon([p(0,0,0),p(w,0,0),p(w,0,h),p(0,0,h)],front);
    polygon([p(w,0,0),p(w,d,0),p(w,d,h),p(w,0,h)],side);
    polygon([p(0,0,h),p(w,0,h),p(w,d,h),p(0,d,h)],top);
  }
  function line(a,b,color,width=1,dash=[]) {
    ctx.beginPath();ctx.setLineDash(dash);ctx.moveTo(...a);ctx.lineTo(...b);ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke();ctx.setLineDash([]);
  }
  function caption(x,y,label,detail) {
    ctx.fillStyle="#e6f4ee";ctx.font="bold 15px system-ui";ctx.fillText(label,x,y);
    ctx.font="11px ui-monospace,monospace";ctx.fillStyle="#a5c7bb";ctx.fillText(detail,x,y+17);
  }
  function car() {
    const x=109,y=20;
    block(x-3,y-4,0,106,42,3,"#182c30","#182c30","#182c30");
    for(const dx of [17,78]){
      const [wx,wy]=project(x+dx,y-2,9);ctx.fillStyle="#0b1c21";ctx.beginPath();ctx.ellipse(wx,wy,9,11,-.18,0,7);ctx.fill();
      ctx.fillStyle="#82a6a0";ctx.beginPath();ctx.ellipse(wx,wy,4,6,-.18,0,7);ctx.fill();
    }
    block(x,y,10,103,38,13,"#91e7c5","#42ad8c","#307b6d");
    const p=(i,j,h)=>project(x+i,y+j,h);
    polygon([p(15,2,23),p(30,3,42),p(61,3,43),p(80,2,23)],"#244a4a","#a4ebcc");
    polygon([p(61,3,43),p(64,32,43),p(81,35,23),p(80,2,23)],"#8ac0bb","#b5e2ce");
    polygon([p(30,3,42),p(33,32,42),p(64,32,43),p(61,3,43)],"#c2eed6");
    line(p(45,2,23),p(45,3,42),"#7ec5ab",2);
    line(p(95,0,16),p(102,0,17),"#f7e5a5",3);
    line(p(4,0,16),p(10,0,16),"#ed8f67",2);
  }
  function unit() {
    block(426,102,0,49,38,8,"#708984","#415b5b","#365152");
    block(447,117,8,6,7,87,"#a2bbb1","#7d9b91","#516b68");
    block(437,113,55,22,18,31,"#bdcabc","#829a90","#627a71");
    for(let j=0;j<3;j++) line(project(440,113,61+j*4),project(455,113,61+j*4),"#496860",1.2);
    block(437,112,91,24,21,9,"#f2be66","#cc944f","#a27642");
    const tip=project(449,122,103); line(project(449,122,96),tip,"#edcf93",2);
    for(let n=1;n<=3;n++) {ctx.strokeStyle="rgba(240,176,84,"+(.54-n*.085)+")";ctx.lineWidth=1.4;
      for(const rot of [0,Math.PI]){ctx.beginPath();ctx.ellipse(tip[0],tip[1],n*8,n*8,0,rot-.63,rot+.63);ctx.stroke();}
    }
  }
  function render(now=0) {
    const w=canvas.clientWidth,h=canvas.clientHeight;if(!w||!h)return;
    const dpr=Math.min(devicePixelRatio||1,2);const bw=Math.round(w*dpr),bh=Math.round(h*dpr);
    if(canvas.width!==bw||canvas.height!==bh){canvas.width=bw;canvas.height=bh;}
    ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
    for(let y=6;y<h;y+=16)for(let x=6;x<w;x+=16){ctx.fillStyle="#2c494b";ctx.fillRect(x,y,1,1);}
    ctx.save();const s=Math.min(w/635,h/265);ctx.translate((w-635*s)/2,(h-265*s)/2);ctx.scale(s,s);
    block(-8,-15,-13,541,172,13,"#284743","#183b3b","#163437");
    block(0,0,0,524,85,2,"#46585b","#30494d","#314647");
    const strip=(ax,ay,bx,by,col,width)=>line(project(ax,ay,2.2),project(bx,by,2.2),col,width);
    strip(0,3,524,3,"#a1b7ac",1.4);strip(0,81,524,81,"#a1b7ac",1.4);
    for(let i=0;i<510;i+=37)strip(i,43,i+19,43,"#e2d4a9",2);
    block(0,86,1,520,12,3,"#76877e","#526b61","#4b5e59");
    [[30,125],[49,131],[204,134],[225,133],[324,119],[340,133],[490,136]].forEach(([x,y])=>{
      block(x,y,0,12,11,4,"#3d5f50","#304f47","#2d4942");block(x+3,y+2,4,7,6,5,"#62836b","#456751","#3d5949");
    });
    unit();car();
    const a=project(166,47,59), b=project(447,118,105);
    const isMsg=phase>=1&&phase<=3, color=phase===2?"#f5b65c":"#83e6b9";
    const start=phase===2?b:a,end=phase===2?a:b;
    line(a,b,isMsg?color:"#5a7971",isMsg?1.8:1,[5,5]);
    if(isMsg){
      const t=moving&&!reduced.matches ? ((now/1550)%1) : .53;
      const px=start[0]+(end[0]-start[0])*t,py=start[1]+(end[1]-start[1])*t;
      ctx.save();ctx.translate(px,py);ctx.rotate(Math.atan2(end[1]-start[1],end[0]-start[0]));
      polygon([[8,0],[-5,-4],[-3,0],[-5,4]],color);ctx.restore();
    }
    line(project(152,17,0),[170,222],"#548278");caption(123,238,"Vehicle","ONBOARD UNIT");
    line(project(452,126,104),[505,37],"#8c9678");caption(424,19,"Roadside unit","RSU");
    let label=["ENROLLED","M1  VEHICLE TO RSU","M2  RSU TO VEHICLE","M3  VEHICLE TO RSU","SESSION ESTABLISHED"][phase];
    ctx.fillStyle=phase===2?"#f4bf70":"#91dfb9";ctx.font="bold 11px ui-monospace,monospace";
    ctx.fillText(label,195,84);
    ctx.restore();
  }
  function animate(now){render(now);if(moving&&!reduced.matches)tick=requestAnimationFrame(animate);}
  function update(step,playing){phase=step;moving=playing;cancelAnimationFrame(tick);animate(performance.now());}
  new ResizeObserver(()=>render(performance.now())).observe(canvas);
  window.updateScene=update;
})();
