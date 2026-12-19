(() => {
  "use strict";
  const el=id=>document.getElementById(id);
  const stages=[
    {name:"Enrollment",title:"Meet the two endpoints",phase:"Before the exchange",dir:"Trusted authority · enrollment",head:"Synthetic identities",
     text:"The trusted authority assigns a pseudonym to each participant. This trial starts with those two enrolled identities."},
    {name:"Vehicle hello",title:"The vehicle initiates",phase:"Message 1",dir:"Vehicle → roadside unit",head:"Message contents",
     text:"The vehicle generates a fresh lattice share. It sends the public share and its pseudonym to the roadside unit."},
    {name:"Roadside reply",title:"The roadside unit replies",phase:"Message 2",dir:"Roadside unit → vehicle",head:"Message contents",
     text:"The roadside unit returns its public share, a reconciliation hint, a check value called a tag, and its pseudonym. The vehicle derives its bits and checks the tag."},
    {name:"Confirmation",title:"The vehicle confirms",phase:"Message 3",dir:"Vehicle → roadside unit",head:"Message contents",
     text:"After its check passes, the vehicle sends its confirmation tag and pseudonym. The roadside unit computes the tag independently and compares the values."},
    {name:"Session key",title:"Compare the two keys",phase:"Key derivation",dir:"Vehicle + roadside unit · local derivation",head:"Key fingerprints",
     text:"Each endpoint hashes its reconciled bits and the exchange fields. Equal fingerprints show that the two independently derived session keys agree in this trial."}
  ];
  let step=0, data, timer=null;
  const shorten=x=>x.slice(0,10)+"…"+x.slice(-5);
  function fields(rows){
    el("fields").replaceChildren(...rows.map(([label,value])=>{
      const div=document.createElement("div");div.className="field";
      const b=document.createElement("b"), v=document.createElement("span");b.textContent=label;v.textContent=value;
      div.append(b,v);return div;
    }));
  }
  const steps=stages.map((s,i)=>{
    const b=document.createElement("button");b.type="button";b.setAttribute("aria-label","Step "+(i+1)+": "+s.name);
    const k=document.createElement("b");k.textContent=i===0?"SETUP":i===4?"END":"M"+i;b.append(k,["Enroll","Request","Reply","Confirm","Key"][i]);
    b.onclick=()=>select(i);el("steps").append(b);return b;
  });
  function render(){
    const s=stages[step], m=data.messages, f=data.fields;
    el("phase").textContent=s.phase;el("count").textContent="0"+(step+1)+" OF 05";el("stepTitle").textContent=s.title;
    el("direction").textContent=s.dir;el("desc").textContent=s.text;el("fieldHead").textContent=s.head;
    const rows=[
      [["Vehicle DID",shorten(data.vehicle)],["RSU DID",shorten(data.rsu)]],
      [["Public share xᵢ",f.xi+"…"],["Vehicle DID",shorten(data.vehicle)]],
      [["Public share xⱼ",f.xj+"…"],["Hint ω",f.hint+"…"],["RSU tag αₛ",shorten(f.rsuTag)],["RSU DID",shorten(data.rsu)]],
      [["Vehicle DID",shorten(data.vehicle)],["Vehicle tag αᵥ",shorten(f.carTag)]],
      [["Vehicle",shorten(data.keyFingerprints[0])],["Roadside unit",shorten(data.keyFingerprints[1])]]
    ];fields(rows[step]);
    const status=["Ready to exchange",m[0].size.toLocaleString()+" bytes sent",
      m[1].size.toLocaleString()+" bytes · RSU tag "+(data.checks[0]?"matches":"differs"),
      m[2].size+" bytes · vehicle tag "+(data.checks[1]?"matches":"differs"),
      data.matched?"Verified · both derived keys match":"Check failed · session rejected"];
    el("result").textContent=status[step];el("back").disabled=step===0;el("next").disabled=step===4;
    el("play").classList.toggle("running",!!timer);
    el("play").textContent=timer?"Pause":step===4?"Replay":"Play exchange";
    el("runId").textContent="TRIAL "+String(data.trial);
    steps.forEach((b,i)=>{if(i===step)b.setAttribute("aria-current","step");else b.removeAttribute("aria-current");});
    const technical=[...m.slice(0,Math.min(3,step)).map((v,i)=>["M"+(i+1)+" · "+v.size+" bytes",v.hash])];
    if(step===4)technical.push(["Vehicle key digest",data.keyFingerprints[0]],["RSU key digest",data.keyFingerprints[1]]);
    el("bytes").replaceChildren(...technical.map(([label,value])=>{
      const row=document.createElement("div");row.className="trow";const a=document.createElement("span"),b=document.createElement("code");
      a.textContent=label;b.textContent=value;row.append(a,b);return row;}));
    el("technicalHelp").textContent=step===0?"Advance to the first message to inspect its SHA3-256 digest.":"Shown values are SHA3-256 digests of the reconstructed bytes.";
    window.updateScene(step,!!timer,data.matched);
  }
  function stop(){if(timer)clearInterval(timer);timer=null;}
  function select(i){stop();step=Math.min(4,Math.max(0,i));render();}
  function newTrial(seed){stop();data=Handshake.simulate(seed);step=0;render();}
  el("back").onclick=()=>select(step-1);el("next").onclick=()=>select(step+1);
  el("new").onclick=()=>{let seed;do{seed=crypto.getRandomValues(new Uint32Array(1))[0]&0x7fffffff;}while(seed===data.trial);newTrial(seed);};
  el("play").onclick=()=>{
    if(timer){stop();render();return;}if(step===4)step=0;
    timer=setInterval(()=>{step++;if(step>=4||!data.checks[0]&&step===2||!data.checks[1]&&step===3)stop();render();},4300);
    render();
  };
  function tab(context){
    stop();render();
    if(context)el("context").showModal();else el("context").close();
  }
  el("exchangeTab").onclick=()=>tab(false);el("frameworkTab").onclick=()=>tab(true);el("return").onclick=()=>{tab(false);location.hash="sim"};
  window.pauseHandshake=()=>{stop();render()};
  newTrial(0);
})();

