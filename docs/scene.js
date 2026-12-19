// Draw the landscape at a low native resolution for crisp pixel edges.
(()=>{
 const canvas=document.getElementById("scene"),ctx=canvas.getContext("2d");
 const bg=document.createElement("canvas"), ink="#17152e";
 let w,h,c,seed,stage=0,playing=false,ok=true,frame,start;
 const rnd=()=>((seed=Math.imul(1664525,seed)+1013904223>>>0)/4294967296);
 function box(x,y,b,d,color){c.fillStyle=color;c.fillRect(Math.round(x),Math.round(y),Math.round(b),Math.round(d))}
 function segment(x,y,a,b,color,n=1){
  const len=Math.max(1,Math.ceil(Math.max(Math.abs(a-x),Math.abs(b-y))));
  for(let i=0;i<=len;i++)box(x+(a-x)*i/len,y+(b-y)*i/len,n,n,color);
 }
 function disc(x,y,r,color){for(let k=-r;k<=r;k++){let q=Math.round(Math.sqrt(r*r-k*k));box(x-q,y+k,2*q+1,1,color)}}
 function landscape(){
  if(!canvas.clientWidth || !canvas.clientHeight)return;
  h=180;w=Math.max(210,Math.round(h*canvas.clientWidth/canvas.clientHeight));
  bg.width=canvas.width=w;bg.height=canvas.height=h;c=bg.getContext('2d');seed=523;
  const sky=c.createLinearGradient(0,0,0,110);
  ['#493770','#a44e83','#f57577','#ffab61','#ffdf89'].forEach((s,i)=>sky.addColorStop(i/4,s));
  box(0,0,w,h,sky);
  for(let i=0;i<w*.11;i++)box(w*rnd(),rnd()*35,1,1,'#ffdfb694');
  disc(w*.52,65,30,'#ffcb6750');disc(w*.52,65,26,'#ffe590');disc(w*.52,65,24,'#fff4bc');
  for(let i=0;i<5;i++)box(w*.52-25,66+5*i,50,1+i*.4,'#ffae69');
  for(let i=0;i<w/13;i++){
   let x=rnd()*w,y=rnd()*67+6;
   if(Math.abs(x-w*.52)<46)continue;
   for(let j=0;j<6;j++)box(x+rnd()*24,y-rnd()*4,3+rnd()*21,1+rnd()*2,y<32?'#ee7d9a55':'#ffcd885c');
   box(x-7,y+1,34,1,'#ffcf9466');
  }
  for(let [layer,color] of ['#d55d70','#9d496c','#623969'].entries()){
   let a=0,y=65+layer*13;
   while(a<w){
    let b=Math.round(a+15+rnd()*35),z=Math.round(49+layer*13+rnd()*22+24*Math.sin(Math.PI*b/w));
    for(let x=a;x<b;x++){
     let top=Math.floor(y+(z-y)*(x-a)/(b-a)+rnd()*2);
     box(x,top,1,135-top,color);
     if(z<y)box(x,top,1,rnd()*4,'#ff947044');
    }
    a=b;y=z;
   }
  }
  for(let x=0;x<w;){
   let width=4+Math.floor(10*rnd()),y=Math.round(114-rnd()*20);
   box(x,y,width,130-y,'#48305c');box(x+2,y-3,2,4,'#48305c');
   for(let u=1;u<width-1;u+=3)for(let v=y+2;v<120;v+=4)if(rnd()<.36)box(x+u,v,1,2,'#ffaf74');
   x+=width+1;
  }
  for(let i=0;i<w*.34;i++){
   let x=rnd()*w, height=7+rnd()*17+35*Math.pow(Math.abs(2*x/w-1),3);
   for(let j=0;j<height;j++){let r=Math.floor(j*.17*(1+j%6/9));box(x-r,124-height+j,r*2+1,1,'#272040')}
  }
  for(let x=0;x<w;x+=16)box(x,117,2,11,ink);
  box(0,117,w,3,ink);box(0,117,w,1,'#e38875');
  box(0,125,w,50,'#39304b');box(0,126,w,1,'#ffa871');
  for(let i=0;i<w*1.6;i++)box(rnd()*w,128+rnd()*31,rnd()*6,1,'#211b394a');
  for(let x=0;x<w;x+=42)box(x,147,23,2,'#d39a86');
  box(0,156,w,2,'#cf7d6a');box(0,160,w,20,'#131224');
  // Radio mast, control cabinet and paired antenna elements
  let x=w*.78;
  box(x-9,124,20,4,ink);box(x-3,61,6,66,ink);box(x-2,62,2,62,'#b5818a');
  box(x-9,86,17,25,ink);box(x-7,88,13,20,'#69617b');box(x-7,88,2,20,'#ffae79');
  for(let i=0;i<3;i++)box(x-3,99+i*2,7,1,ink);
  box(x-3,91,3,2,'#6df9ef');
  box(x-10,59,21,6,ink);box(x-9,59,19,1,'#ffcf8a');
  for(let a of [-8,7])box(x+a,49,2,12,ink);
  disc(x,56,4,ink);disc(x,56,2,'#ffdd78');
  for(let r of [15,21,27])for(let sign of [-1,1])for(let j=-.64;j<.66;j+=.03)
    box(x+sign*Math.cos(j)*r,56+Math.sin(j)*r,1,1,'#ffe6ad');
 }
 function car(x){
  c.save();c.translate(Math.round(x),137);
  box(-45,0,93,3,ink);
  for(let [y,l,r] of [[-27,-17,7],[-26,-21,10],[-25,-23,12],[-23,-25,15],[-21,-28,18],[-19,-31,21],[-17,-39,27],[-15,-42,37],[-13,-42,41],[-10,-43,43],[-7,-42,43]]){
   box(l-1,y-1,r-l+2,5,ink);box(l,y,r-l,3,'#ffad25')
  }
  box(-9,-25,3,10,"#ffbb30");box(-16,-27,23,1,'#fff6ab');
  for(let j=0;j<9;j++){
   box(-17-j,-25+j,8+j,1,'#493352');
   box(-7,-25+j,16+Math.floor(j*1.5),1,'#24213d');
   box(4+j,-25+j,3,1,'#805071');
  }
  box(-41,-14,79,2,'#ffdb59');box(-41,-8,83,4,'#d65a23');box(-41,-5,83,2,ink);
  box(-42,-14,8,4,'#ff4261');box(-42,-14,6,1,'#ffc5a4');box(34,-13,8,3,'#ffffc1');
  box(-42,-19,12,2,ink);box(-40,-18,3,4,ink);box(-10,-13,5,1,ink);box(13,-18,6,3,ink);
  for(let a of [-27,26]){
   disc(a,-6,9,ink);disc(a,-6,6,'#786083');disc(a,-6,4,'#302744');disc(a,-6,2,'#ffc37a');
   box(a-3,-12,6,1,'#ffe4b3');
  }
  c.restore();
 }
 function paint(now){
  if(!w || !canvas.clientWidth)return;
  c=ctx;c.drawImage(bg,0,0);
  let t=Math.min(1,(now-start)/1550),x=w*.25;
  if(stage===0&&playing)x-=Math.min(28,w*.06)*(1-t)**2;
  car(x);
  let a=x,b=w*.78-3,active=stage>0&&stage<4,col=stage===2?'#a1fcff':'#fff398';
  const y=u=>Math.round(101-44*u-17*Math.sin(Math.PI*u));
  for(let i=0;i<b-a;i+=6){
   let j=Math.min(i+3,b-a);
   segment(a+i,y(i/(b-a)),a+j,y(j/(b-a)),ink,2);
   segment(a+i,y(i/(b-a)),a+j,y(j/(b-a)),active?col:'#fff0d1');
  }
  disc(x,101,4,ink);disc(x,101,2,'#fff5ae');
  if(active){
   let d=stage===2?-1:1,u=playing?.06+.88*t:.5;
   if(d<0)u=1-u;
   let px=a+(b-a)*u,py=y(u);
   disc(px,py,7,ink);
   for(let j=-3;j<=3;j++)box(px+d*(2-Math.abs(j)),py+j,2,1,col);
  }else if(stage===4){
   let px=(a+b)/2,py=y(.5);
   disc(px,py,9,ink);
   if(ok){segment(px-5,py,px-2,py+3,'#90e7ce',2);segment(px-2,py+3,px+4,py-4,'#90e7ce',2)}
   else box(px-4,py,9,2,'#ff655a');
  }
  if(playing&&t<1)frame=requestAnimationFrame(paint);
 }
 window.updateScene=(s,run,match)=>{
  cancelAnimationFrame(frame);stage=s;ok=match;playing=run&&!matchMedia('(prefers-reduced-motion:reduce)').matches;
  start=performance.now();if(!w)landscape();paint(start);
 };
 new ResizeObserver(()=>{cancelAnimationFrame(frame);landscape();paint(performance.now())}).observe(canvas);
})();
