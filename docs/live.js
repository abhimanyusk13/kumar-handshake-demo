"use strict";
window.LiveSession=(()=>{
  const statusURL="https://api.github.com/repos/abhimanyusk13/kumar-handshake-demo/contents/session.json?ref=live-status";
  const rawURL="https://raw.githubusercontent.com/abhimanyusk13/kumar-handshake-demo/live-status/session.json";
  const $=id=>document.getElementById(id);
  const dialog=$("connect"),badge=$("presence"),live=$("liveMode");
  let socket,endpoint,expiry,deadline,receive,stop,active=false,probing=false;
  const validId=n=>Number.isInteger(n)&&n>=0&&n<200;
  const check=x=>{if(!x)throw Error("Malformed snapshot")};
  function parse(message,prev){
    check(typeof message==="string"&&message.length<100000);
    const s=JSON.parse(message);
    check(s.v===1&&typeof s.run==="string"&&/^[a-f0-9]{12}$/.test(s.run));
    check(Number.isInteger(s.t)&&s.t>=0&&s.t<=3600000&&s.t%500===0);
    check(typeof s.done==="boolean"&&Number.isFinite(s.lag_ms)&&s.lag_ms>=0);
    check(Array.isArray(s.events)&&s.events.length<=400&&Array.isArray(s.cars)&&s.cars.length<=200);
    if(prev)check(s.run===prev.run&&s.t>prev.t&&s.events.length>=prev.events.length);
    const phase=Array(200).fill(-1);
    let last=0;
    for(const [i,e] of s.events.entries()){
      check(Array.isArray(e)&&e.length===8&&e.every(Number.isFinite));
      const [ms,id,r,b,c,x,y,a]=e;
      check(validId(id)&&(r===0||r===1)&&phase[id]+1===r&&a===2*(i+1));
      check(ms>=last&&ms<=s.t&&ms%500===0&&0<b&&b<x&&x<500&&0<c&&c<y&&y<500);
      if(prev&&i<prev.events.length)check(e.every((v,j)=>v===prev.events[i][j]));
      phase[id]=r;last=ms;
    }
    const ids=new Set();
    for(const car of s.cars){
      check(Array.isArray(car)&&car.length===3);
      const [id,x,lane]=car;
      check(validId(id)&&!ids.has(id)&&Number.isFinite(x)&&x>=0&&x<=1000);
      check((lane===0||lane===1)&&phase[id]===Number(x>=500));
      ids.add(id);
    }
    check(!s.done||(s.events.length===400&&s.cars.length===0));
    return s;
  }
  function status(label,ready){
    badge.textContent=label;badge.classList.toggle("ready",ready);
    badge.title="";
    live.disabled=!ready||active;
  }
  async function announcement(){
    // The public API can rate-limit visitors on shared campus Wi-Fi.
    for(const url of [statusURL+"&ts=",rawURL+"?ts="]){
      try{
        const response=await fetch(url+Date.now(),{
          cache:"no-store",credentials:"omit",signal:AbortSignal.timeout(4000)
        });
        if(!response.ok)continue;
        const record=await response.json();
        return url.startsWith(statusURL)?JSON.parse(atob(record.content)):record;
      }catch{}
    }
    throw Error("No status record");
  }
  function ping(url){
    return new Promise((resolve,reject)=>{
      const ws=new WebSocket(url);
      const timeout=setTimeout(()=>{ws.close();reject()},5000);
      ws.onopen=()=>ws.send("status");
      ws.onmessage=e=>{if(e.data==="ready")resolve();else reject();ws.close()};
      ws.onclose=()=>{clearTimeout(timeout);reject()};
      ws.onerror=()=>reject();
    });
  }
  async function refresh(){
    if(active||socket||probing)return;
    probing=true;endpoint=null;clearTimeout(expiry);
    $("recheck").disabled=true;
    status("Checking server…",false);
    let address;
    try{
      if(location.origin==="http://127.0.0.1:8080"){
        address="ws://127.0.0.1:8765/live";
      }else{
        const {host,expires,v}=await announcement();
        if(v!==1||!Number.isInteger(expires)||expires*1000<=Date.now()||typeof host!=="string"||
           !/^[a-z0-9-]{1,63}\.trycloudflare\.com$/.test(host)){
          status("Server offline",false);return;
        }
        address="wss://"+host+"/live";
        expiry=setTimeout(()=>{if(!active&&!socket){endpoint=null;status("Server offline",false)}},
          Math.min(1800000,expires*1000-Date.now()));
      }
      await ping(address);
      endpoint=address;
      status("Server online",true);
    }catch{
      status("Server offline",false);
      if(!address)badge.title="Could not check availability. Refresh to try again.";
    }finally{
      probing=false;$("recheck").disabled=false;
    }
  }
  function end(reason,done=false){
    clearTimeout(deadline);
    const ws=socket;socket=null;ws?.close();
    $("join").disabled=false;$("pass").disabled=false;
    if(active){
      active=false;stop(reason,done);
      endpoint=null;status(done?"Session ended":"Server offline",false);
    }else if(reason){
      $("feedback").textContent=reason;
      if(reason!=="Check the viewer code and try again."){
        endpoint=null;status("Server offline",false);$("join").disabled=true;
      }
    }
  }
  function connect(e){
    e.preventDefault();
    if(!endpoint||socket)return;
    let key=$("pass").value.trim();
    $("pass").value="";
    if(!/^[A-Za-z0-9_-]{32}$/.test(key)){
      $("feedback").textContent="Enter the 32-character viewer code.";return;
    }
    $("feedback").textContent="Waiting for the first frame…";
    $("join").disabled=true;$("pass").disabled=true;
    let previous;
    const ws=socket=new WebSocket(endpoint);
    deadline=setTimeout(()=>end("No response. Check the Mac and refresh."),20000);
    ws.onopen=()=>{if(ws===socket){ws.send(key);key=""}};
    ws.onmessage=event=>{
      if(ws!==socket)return;
      let snapshot;
      try{snapshot=parse(event.data,previous)}
      catch{end("Invalid data. Stream stopped.");return}
      clearTimeout(deadline);
      if(!active){
        active=true;dialog.close();status("Connected",true);
      }
      receive(snapshot,!previous);
      previous=snapshot;
      if(snapshot.done)end("Run complete",true);
      else deadline=setTimeout(()=>end("Stream stalled"),8000);
    };
    ws.onclose=e=>{
      if(socket===ws)end(e.code===4401?"Check the viewer code and try again.":
        e.code===1011?"Simulation stopped on the Mac":e.code===1013?"Server busy":"Connection lost");
    };
  }
  function start(onFrame,onStop,onReplay){
    receive=onFrame;stop=onStop;
    $("recheck").onclick=refresh;
    live.onclick=()=>{
      if(!endpoint||active)return;
      $("feedback").textContent="";$("join").disabled=false;
      dialog.showModal();$("pass").focus();
    };
    $("dismiss").onclick=()=>dialog.close();
    dialog.onclose=()=>{$("pass").value="";if(!active&&socket)end("")};
    $("viewer").onsubmit=connect;
    $("leave").onclick=$("replayMode").onclick=()=>{
      if(active)end("Disconnected");
      onReplay();refresh();
    };
    window.addEventListener("pagehide",()=>{if(socket)end("Disconnected")});
    window.addEventListener("pageshow",e=>{if(e.persisted)refresh()});
    refresh();
  }
  return {start};
})();
