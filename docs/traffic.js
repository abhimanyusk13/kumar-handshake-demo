(()=>{
"use strict";
const $=id=>document.getElementById(id), modes=["baseline","signed"];
const ms=x=>Number.isFinite(x)?x.toFixed(3)+" ms":"—";
const fmt=t=>(t/1000).toFixed(1)+"s";
let data,tracks,rows,now,end,seen,selected,playing=false,last,animation,priorFrame=-1;
let streaming=false;
let worker,checked,queued,localJob,durations;
const tally=()=>{
  const slice=checked.slice(0,seen);
  const matches=slice.filter(v=>v===true).length, failures=slice.filter(v=>v===false).length;
  $("matches").innerHTML=matches+"<em>/"+seen+"</em>";
  $("matches").style.color=failures?"#ff817b":"";
  const sorted=durations.slice(0,seen).sort((a,b)=>a-b);
  $("browserMedian").textContent=sorted.length?sorted[Math.ceil(sorted.length/2)-1].toFixed(2)+" ms":"—";
  $("localNote").textContent="Figure 2 wall time on this device · "+(matches+failures)+" checks · "+(seen-matches-failures)+" pending · "+failures+" failed";
  $("matches").title=failures+" failed, "+(seen-matches-failures)+" pending";
};
function verify(){
  if(worker){
    while(queued<seen){
      const id=queued++,e=rows[id];
      worker.postMessage({id,vehicle:e.vehicle,station:e.rsu});
    }
  }else if(!localJob&&queued<seen){
    localJob=setTimeout(function next(){
      localJob=null;
      if(queued>=seen)return;
      const id=queued++,e=rows[id];
      const start=performance.now();
      checked[id]=Handshake.simulate(id,e.vehicle,e.rsu).matched;
      durations[id]=performance.now()-start;
      tally();verify();
    },0);
  }
  tally();
}
function resetChecks(restart=true){
  worker?.terminate();worker=null;checked=[];durations=[];queued=0;clearTimeout(localJob);localJob=null;
  if(!restart||location.protocol==="file:"||typeof Worker==="undefined")return;
  try{
    const current=worker=new Worker("./verify-worker.js");
    current.onmessage=({data:{id,ok,elapsed}})=>{if(streaming||worker!==current)return;checked[id]=ok;durations[id]=elapsed;tally()};
    current.onerror=()=>{if(worker!==current)return;current.terminate();worker=null;queued=0;verify()};
  }catch{worker=null}
}
function field(name,a,b){
  return "<tr><th>"+name+"</th><td>"+a+"</td><td>"+b+"</td></tr>";
}
function stats(){
  const metric=(attr,p)=>{
    return modes.map(mode=>{
      const xs=rows.slice(0,seen).filter(e=>e[mode].delivered).map(e=>e[mode][attr]).sort((a,b)=>a-b);
      return ms(p?xs[Math.ceil(xs.length*p/100)-1]:xs.reduce((a,b)=>a+b,0)/xs.length);
    });
  };
  const totals=modes.map(mode=>rows.slice(0,seen).reduce((n,e)=>n+e[mode].delivered,0));
  $("reports").textContent=totals[1];
  $("audit").textContent=streaming?(rows.at(-1)?.audit_count??0):2*totals[1];
  $("contacts").innerHTML=seen+"<em>/"+(streaming?400:rows.length)+"</em>";
  $("running").innerHTML=field("Delivered",...totals.map(n=>n+" / "+seen))+
    field("CPU · mean",...metric("compute_ms"))+
    field("CPU · median",...metric("compute_ms",50))+
    field("CPU · p95",...metric("compute_ms",95))+
    field("Completion · median",...metric("completion_ms",50))+
    field("Completion · p95",...metric("completion_ms",95))+
    field("Data per exchange","3,168 B","8,008 B");
  if(!streaming){$("scope").textContent=now>=end?"Final":playing?"Running":"Paused";verify()}
  plot();
}
function fullRun(){
  const get=(suffix,key)=>modes.map(m=>ms(data.summary.find(s=>s.metric===m+"_"+suffix)[key]));
  $("full").innerHTML='<p class="note">'+tracks.length+' vehicles · '+rows.length+' contacts per mode · Linux x86-64 · '+(tracks.length===200?'New run with NTL 11.5.1 and ns-3 3.44':'Extended lab archive')+'</p>'+
    '<table class="compare"><thead><tr><th>Entire run</th><th>Baseline</th><th>Signed</th></tr></thead><tbody>'+
    field("Mean CPU",...get("handshake_cpu","mean_ms"))+
    field("CPU · p99",...get("handshake_cpu","p99_ms"))+
    field("Transport only · p95",...get("transport","p95_ms"))+
    field("Completion · mean",...get("paired","mean_ms"))+
    field("Completion · p95",...get("paired","p95_ms"))+
    field("Completion · p99",...get("paired","p99_ms"))+
    field("IP packets / exchange",5,7)+'</tbody></table>'+
    '<p class="note">The transport-only replay omits CPU. The paired completion run schedules native CPU steps between packets. The baseline checks key agreement. The signed extension also verifies enrolled signing keys.</p>';
}
function plot(){
  const canvas=$("plot"),c=canvas.getContext("2d"),w=canvas.clientWidth,h=canvas.clientHeight;
  if(!w)return;
  const d=Math.min(devicePixelRatio||1,2);
  canvas.width=w*d;canvas.height=h*d;c.scale(d,d);
  const total=streaming?400:rows.length;
  const top=Math.ceil(Math.max(4,...rows.flatMap(e=>modes.map(m=>e[m].completion_ms)))/4)*4;
  const x=i=>34+(w-53)*i/(total-1),y=v=>h-24-(h-39)*v/top;
  c.font="11px monospace";c.fillStyle="#bcbfd3";c.textAlign="right";
  for(let j=0;j<=4;j++){
    const v=j*top/4;c.fillText(v,25,y(v)+4);c.fillRect(34,y(v),w-53,.25);
  }
  c.textAlign="center";
  for(let k=0;k<=4;k++){const n=Math.max(1,total*k/4);c.fillText(n,x(n-1),h-5)}
  for(const mode of modes){
    c.strokeStyle=mode==="baseline"?"#ffbc60":"#68e3de";c.fillStyle=c.strokeStyle;
    c.beginPath();
    rows.forEach((e,i)=>c.lineTo(x(i),y(e[mode].completion_ms)));
    c.globalAlpha=.22;c.stroke();c.globalAlpha=1;
    c.beginPath();
    for(let i=0;i<seen;i++)c.lineTo(x(i),y(rows[i][mode].completion_ms));
    c.stroke();
    if(seen){c.beginPath();c.arc(x(seen-1),y(rows[seen-1][mode].completion_ms),3.5,0,Math.PI*2);c.fill()}
  }
}
function inspect(){
  const auto=selected===-1,id=auto?(seen?Number(rows[seen-1].vehicle.slice(1)):-1):selected;
  if(id<0){$("record").textContent="Waiting for the first vehicle.";return}
  const list=rows.filter(e=>e.vehicle==="v"+id);
  if(!list.length){$("record").textContent="Waiting for this vehicle to enter.";return}
  $("record").replaceChildren(...list.map(e=>{
    const b=document.createElement("button");
    b.innerHTML='<span>'+e.vehicle+' · '+e.rsu+' '+fmt(e.time_ms)+'</span><span class="base">'+ms(e.baseline.completion_ms)+'</span><span class="signed">'+ms(e.signed.completion_ms)+'</span>';
    b.title="Jump to "+e.event+" · baseline and signed completion";
    if(e.time_ms>now)b.classList.add("future");
    else if(e.time_ms===rows[seen-1]?.time_ms)b.classList.add("selected");
    if(streaming){b.disabled=true;b.title="Measured contact"}else b.onclick=()=>jump(e);
    return b;
  }));
}
function jump(e){
  if(streaming){if(e)selectVehicle(Number(e.vehicle.slice(1)));return}
  pause();selected=Number(e.vehicle.slice(1));$("vehicle").value=selected;
  setTime(e.time_ms,true);
}
function selectVehicle(id){
  selected=id;$("vehicle").value=String(id);
  if(streaming){
    Array.from($("fleet").children).forEach((b,i)=>b.setAttribute("aria-pressed",String(i===id)));
    inspect();Corridor.draw(tracks,now,selected);return;
  }
  if(id>=0){
    const tr=tracks[id];
    if(now<tr.start*500||now>=tr.end*500){pause();now=tr.start*500}
  }
  setTime(now,true);
}
function setTime(t,force=false){
  now=Math.max(0,Math.min(t,end));
  if(!playing)$("toggle").textContent=now>=end?"Replay":"Play";
  $("clock").textContent=fmt(now)+" / "+fmt(end);
  $("seek").value=now/1000;
  const frame=Math.floor(now/500);
  if(force||frame!==priorFrame){
    let joins=0,handoffs=0,active=0;
    const buttons=$("fleet").children;
    tracks.forEach(({start,end,cross},id)=>{
      if(frame>=start)joins++;
      if(frame>=cross)handoffs++;
      if(frame>=start&&frame<end)active++;
      const state=frame<start?"":frame>=end?"out":frame>=cross?"r1":"r0";
      if(buttons[id].className!==state)buttons[id].className=state;
      if(force)buttons[id].setAttribute("aria-pressed",String(selected===id));
    });
    $("joins").textContent=joins;$("switches").textContent=handoffs;
    $("active").textContent=active;
    if(seen!==joins+handoffs||force){
      seen=joins+handoffs;stats();inspect();
    }
    priorFrame=frame;
  }
  Corridor.draw(tracks,now,selected);
}
function tick(stamp){
  if(!playing)return;
  const delta=Math.max(0,Math.min(stamp-last,250));last=stamp;
  setTime(now+delta*Number($("speed").value));
  if(now>=end)pause();else animation=requestAnimationFrame(tick);
}
function pause(){
  if(streaming)return;
  playing=false;cancelAnimationFrame(animation);
  $("toggle").textContent=now>=end?"Replay":"Play";
  $("scope").textContent=now>=end?"Final":"Paused";
}
function play(){
  if(playing)return;
  if(now>=end){resetChecks();setTime(0,true)}
  playing=true;$("toggle").textContent="Pause";$("scope").textContent="Running";
  last=performance.now();animation=requestAnimationFrame(tick);
}
function setup(){
  pause();resetChecks();
  const large=$("run").value==="200";
  data=large?window.LAB200:window.LAB;rows=data.events;
  tracks=Corridor.decode(large?window.SUMO_TRACKS200:window.SUMO_TRACKS);
  end=Math.max(...tracks.map(t=>t.end))*500;
  $("seek").max=end/1000;
  buildFleet();selected=-1;fullRun();Corridor.prepare();setTime(0,true);pause();
}
function buildFleet(){
  $("fleetSize").textContent=tracks.length+" vehicles";
  $("vehicle").replaceChildren(new Option("Latest contact","-1"));
  $("fleet").replaceChildren(...tracks.map((t,id)=>{
    const b=document.createElement("button");
    const label=streaming?"Vehicle "+id:"v"+id+" · joins "+fmt(t.start*500)+" · handoff "+fmt(t.cross*500);
    b.title=label;b.setAttribute("aria-label",label);b.tabIndex=-1;
    b.onclick=()=>selectVehicle(id);
    $("vehicle").add(new Option("Vehicle "+id,id));
    return b;
  }));
}
$("toggle").onclick=()=>playing?pause():play();
$("reset").onclick=()=>{pause();resetChecks();selected=-1;$("vehicle").value="-1";setTime(0,true);play()};
$("finish").onclick=()=>{setTime(end,true);pause()};
$("seek").oninput=e=>{pause();setTime(Number(e.target.value)*1000,true);pause()};
$("run").onchange=()=>{setup();play()};
$("vehicle").onchange=e=>selectVehicle(Number(e.target.value));
$("map").onclick=e=>{const id=Corridor.pick(e);if(id>=0)selectVehicle(id)};
$("plot").onclick=e=>{
  const i=Math.round((e.offsetX-34)/($("plot").clientWidth-53)*(streaming?399:rows.length-1));
  if(streaming&&i>=seen)return;
  jump(rows[Math.max(0,Math.min(i,rows.length-1))]);
};
$("csv").onclick=()=>{
  if(!rows.length)return;
  const fields=["time_ms","vehicle","rsu","event"];
  if(streaming)fields.push("audit_count");
  const names=Object.keys(rows[0].baseline),profile=streaming?[]:Object.keys(data.profile[0]);
  const out=[[...fields,...modes.flatMap(m=>names.map(k=>m+"_"+k)),...profile.map(k=>"signed_"+k)]];
  rows.forEach((r,i)=>out.push([...fields.map(k=>r[k]),...modes.flatMap(m=>names.map(k=>r[m][k])),...profile.map(k=>data.profile[i][k])]));
  const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([out.map(r=>r.join(",")).join("\n")+"\n"],{type:"text/csv"}));
  a.download=(streaming?"live-":"corridor-")+tracks.length+"-cars.csv";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
};
function route(initial=false){
  const screen=[...document.querySelectorAll(".page")].find(s=>s.id===location.hash.slice(1))||$("traffic");
  document.querySelectorAll(".page").forEach(s=>s.hidden=s!==screen);
  for(const a of $("views").children){
    if(a.hash==="#"+screen.id)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");
  }
  window.pauseHandshake();
  if(screen===$("traffic")){
    Corridor.prepare();if(streaming){Corridor.draw(tracks,now,selected);plot()}else setTime(now,true);
    if(initial){
      if(matchMedia("(prefers-reduced-motion: reduce)").matches)setTime(40000,true);
      else play();
    }
  }else pause();
  window.scrollTo(0,0);
}
window.addEventListener("hashchange",()=>route());
$("frameworkTab").addEventListener("click",pause);
document.addEventListener("visibilitychange",()=>{last=performance.now()});
new ResizeObserver(()=>{if(!$("traffic").hidden){Corridor.prepare();Corridor.draw(tracks,now,selected);plot()}}).observe($("map"));
// Only validated, authenticated snapshots enter this path. No replay rows or
// browser verification jobs are consulted while a Mac session is displayed.
let streamFrame,streamTimer,streamArrival;
const originalText=Object.fromEntries(["provider","timingNote","localTitle","pickNote","chartNote","sourceNote","csv"].map(id=>[id,$(id).textContent]));
function source(isLive){
  streaming=isLive;
  $("traffic").classList.toggle("streaming",isLive);
  $("run").closest(".toolbar").classList.toggle("streaming-bar",isLive);
  $("liveMode").setAttribute("aria-pressed",String(isLive));
  $("replayMode").setAttribute("aria-pressed",String(!isLive));
  $("broadcast").hidden=!isLive;
  for(const id of ["run","player","recheck"])$(id).hidden=isLive;
  if(!isLive){
    for(const [id,label] of Object.entries(originalText))$(id).textContent=label;
    return;
  }
  $("sourceNote").textContent="Mac host · 200 cars";
  $("provider").textContent="Mac session";
  $("timingNote").textContent="Measured CPU on the host Mac. Completion includes simulated ns-3 transport and queues. P95 covers 95% of completed exchanges.";
  $("localTitle").textContent="Host clock lag";
  $("localNote").textContent="The Mac runs SUMO, both handshakes and report checks. Lag compares processing with the target simulation clock.";
  $("pickNote").textContent="Choose a dot to follow a car. Its contact times appear as each exchange finishes.";
  $("chartNote").textContent="Completed exchanges in order of arrival. Select a point to inspect its car.";
  $("csv").textContent="Export live CSV";
}
function receive(s,first){
  if(first){
    pause();resetChecks(false);source(true);
    selected=-1;seen=0;rows=[];streamFrame=null;
    tracks=Array.from({length:200},()=>({start:Infinity,cross:Infinity,end:Infinity,samples:[]}));
    buildFleet();
    $("streamStatus").classList.remove("lost");
    $("streamStatus").textContent="Live · Mac mini";
    $("matches").style.color="";
    $("matches").title="Native key checks passed";
  }
  const f=s.t/500,old=streamFrame;
  streamFrame=s;streamArrival=performance.now();
  for(let i=rows.length;i<s.events.length;i++){
    const [time,id,rsu,b,c,x,y,audit]=s.events[i];
    tracks[id][rsu?"cross":"start"]=time/500;
    rows.push({time_ms:time,vehicle:"v"+id,rsu:"R"+rsu,event:rsu?"handoff":"join",
      baseline:{compute_ms:b,completion_ms:x,delivered:1},
      signed:{compute_ms:c,completion_ms:y,delivered:1},audit_count:audit});
  }
  // Preserve the first exit frame so interpolation cannot bring exited cars back.
  for(const tr of tracks)if(tr.start!==Infinity&&tr.end===Infinity)tr.end=f;
  for(const [id,x,lane] of s.cars){
    const tr=tracks[id],i=f-tr.start;
    const pos=Math.floor(x*10)*2+lane;
    tr.samples[i]=pos;
    if(i>0&&tr.samples[i-1]===undefined)tr.samples[i-1]=pos;
    tr.end=Infinity;
  }
  now=s.t;seen=rows.length;
  $("liveTime").textContent=fmt(now)+" · "+seen+" of 400 contacts";
  $("browserMedian").textContent=s.lag_ms.toFixed(1)+" ms";
  $("joins").textContent=tracks.filter(t=>t.start<=f).length;
  $("switches").textContent=tracks.filter(t=>t.cross<=f).length;
  $("active").textContent=s.cars.length;
  $("matches").textContent=seen+" / "+seen;
  const dots=$("fleet").children;
  tracks.forEach((t,i)=>{
    dots[i].className=t.start>f?"":t.end<=f?"out":t.cross<=f?"r1":"r0";
  });
  if(first||s.events.length!==old.events.length){stats();inspect()}
  $("scope").textContent="Live";
  cancelAnimationFrame(streamTimer);
  // Ease between received positions. Never extrapolate past a measured frame.
  if(!s.done&&!$("traffic").hidden&&old&&old.t+500===s.t&&!matchMedia("(prefers-reduced-motion: reduce)").matches){
    const animate=()=>{
      const progress=Math.min(1,(performance.now()-streamArrival)/450);
      Corridor.draw(tracks,now-500+progress*500,selected);
      if(progress<1)streamTimer=requestAnimationFrame(animate);
    };
    animate();
  }else Corridor.draw(tracks,now,selected);
}
function onStop(reason,done){
  cancelAnimationFrame(streamTimer);
  $("streamStatus").textContent=reason;
  $("streamStatus").classList.toggle("lost",!done);
  $("scope").textContent=done?"Final":"Last data";
  Corridor.draw(tracks,now,selected);
}
function replay(){
  if(!streaming)return;
  cancelAnimationFrame(streamTimer);
  source(false);streamFrame=null;setup();
  if(matchMedia("(prefers-reduced-motion: reduce)").matches)setTime(40000,true);
  else play();
}

setup();route(true);LiveSession.start(receive,onStop,replay);
})();
