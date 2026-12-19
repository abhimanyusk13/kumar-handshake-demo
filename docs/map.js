// XY projection of the lab's 1 km SUMO edge. Lane separation is exaggerated.
(()=>{
const map=document.getElementById("map"),ctx=map.getContext("2d");
const backdrop=document.createElement("canvas"),gold="#ffbc60",ice="#68e3de";
let w,h,road,dy,scale;
function path(c,points,color,width=1){
  c.beginPath();for(const [x,y] of points)c.lineTo(x,y);
  c.strokeStyle=color;c.lineWidth=width;c.stroke();
}
function dot(c,x,y,r,color,outline=0){
  c.beginPath();c.arc(x,y,r,0,2*Math.PI);
  if(outline){c.lineWidth=outline;c.strokeStyle=color;c.stroke()}
  else{c.fillStyle=color;c.fill()}
}
function prepare(){
  w=map.clientWidth;h=map.clientHeight;
  if(!w||!h)return;
  scale=Math.min(devicePixelRatio||1,2);
  backdrop.width=map.width=Math.round(w*scale);
  backdrop.height=map.height=Math.round(h*scale);
  const c=backdrop.getContext("2d");
  c.scale(scale,scale);
  road=h*.627;dy=Math.min(21,h*.075);
  c.fillStyle="#101827";c.fillRect(0,0,w,h);
  // Field contours and a survey grid. No geographic basemap is implied.
  for(let k=-8;k<36;k++){
    const p=[];
    for(let x=0;x<w+4;x+=4){
      const a=x/130;
      p.push([x,k*h/19+18*Math.sin(2*a+k*.18)+28*Math.sin(a-k*.15)+7*Math.cos(3*a+k*.29)]);
    }
    path(c,p,"#202c40",.85);
  }
  for(let x=.04*w;x<w;x+=.046*w)path(c,[[x,0],[x,h]],"#94adcc14");
  for(let y=0;y<h;y+=30)path(c,[[0,y],[w,y]],"#94adcc14");
  for(let side=0;side<2;side++){
    const x=w*(side?.74:.26),y=h*.32,color=side?ice:gold;
    const g=c.createRadialGradient(x,y,0,x,y,w*.244);
    g.addColorStop(0,color+"25");g.addColorStop(1,color+"00");c.fillStyle=g;
    c.fillRect(0,0,w,h);
    for(let radius of [.06,.12,.18,.24])dot(c,x,y,radius*w,color+"30",1);
    c.save();c.translate(x,y);c.strokeStyle=color;c.lineWidth=1.8;
    dot(c,0,0,16,"#101827");dot(c,0,0,16,color,1.3);
    for(let sign of [-1,1]){
      for(let r of [6,10]){
        c.beginPath();c.arc(0,-3,r,sign>0?-.65:Math.PI-.65,sign>0?.65:Math.PI+.65);c.stroke();
      }
      path(c,[[0,-3],[sign*4,9]],color,1.7);
    }
    dot(c,0,-3,2.7,color);c.restore();
  }
  c.fillStyle="#0b1020";c.fillRect(0,road-2*dy,w,4*dy);
  for(const sign of [-1,1]){
    const y=road+sign*dy*2;
    path(c,[[0,y],[w,y]],"#79839e",1.5);
    for(let j=0;j<10;j++){
      const x=(.086+.092*j)*w;
      path(c,[[x-3,road+sign*dy-4],[x+1,road+sign*dy],[x-3,road+sign*dy+4]],"#38415b",1.6);
    }
  }
  c.setLineDash([9,10]);path(c,[[0,road],[w,road]],"#49516b");c.setLineDash([3,4]);
  path(c,[[w*.5,h*.2],[w*.5,h*.86]],"#d2d6eb94");c.setLineDash([]);
  for(let i=0;i<=20;i++){
    const x=w*(.04+.046*i);
    path(c,[[x,road+2*dy+4],[x,road+2*dy+(i%5===0?11:7)]],"#9ba4beaa");
  }
}
function decode(source){
  const buf=atob(source);let k=0;
  const word=()=>buf.charCodeAt(k++)+256*buf.charCodeAt(k++);
  const result=[];
  while(k<buf.length){
    const start=word(),len=word();
    const samples=Array.from({length:len},word);
    result.push({start,end:start+len,samples,cross:start+samples.findIndex(x=>x>=10000)});
  }
  return result;
}
let points=[];
function draw(tracks,now,selected){
  if(!w||!h)return;
  ctx.setTransform(1,0,0,1,0,0);ctx.drawImage(backdrop,0,0);ctx.scale(scale,scale);
  points=[];
  const frame=now/500,r=Math.min(5,Math.max(2.3,w*.0045));
  for(const [id,track] of tracks.entries()){
    if(frame<track.start||frame>=track.end)continue;
    const t=frame-track.start,i=Math.floor(t),f=t-i;
    const a=track.samples[i],b=track.samples[i+1]??20000+(a&1);
    const right=frame>=track.cross, color=right?ice:gold;
    const x=w*(.04+.92*((a>>1)*(1-f)+(b>>1)*f)/10000);
    const y=road+dy*(1-2*((a&1)*(1-f)+(b&1)*f));
    const age=(frame-(right?track.cross:track.start))/4;
    points.push({x,y,id,color,age});
    if(age<1){
      const tx=w*(right?.74:.26),ty=h*.32;
      ctx.globalAlpha=1-age;
      dot(ctx,tx,ty,17+age*22,color,1.5);
      ctx.beginPath();ctx.moveTo(x,y);
      ctx.quadraticCurveTo(x+(tx-x)*.4,h*.31,tx,ty+16);
      ctx.strokeStyle=color;ctx.lineWidth=1.6;ctx.stroke();
      dot(ctx,x,y,r+3+age*11,color,1.5);
      ctx.globalAlpha=1;
    }
  }
  for(const p of points){
    const {x,y,color,id,age}=p;
    ctx.shadowBlur=8;ctx.shadowColor=color;
    dot(ctx,x,y,r,color);ctx.shadowBlur=0;
    dot(ctx,x,y,r*.45,age<1?"#fff":color);
    if(id===selected){
      dot(ctx,x,y,r+3,"#fff",1.4);
      ctx.font="bold 11px monospace";ctx.textAlign="center";
      const labelY=road-2*dy-17;
      path(ctx,[[x,y-r-3],[x,labelY+7]],"#f2f2fb80");
      ctx.fillStyle="#161929";ctx.fillRect(x-16,labelY-8,32,15);
      ctx.fillStyle="#fff";ctx.fillText("v"+id,x,labelY+3);
    }
  }
}
function pick(event){
  let id=-1,best=17;
  for(const p of points){
    const distance=Math.hypot(p.x-event.offsetX,p.y-event.offsetY);
    if(distance<best){id=p.id;best=distance}
  }
  return id;
}
window.Corridor={prepare,decode,draw,pick};
})();
