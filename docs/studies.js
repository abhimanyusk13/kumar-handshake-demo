(()=>{
const $=id=>document.getElementById(id);
const num=n=>n.toLocaleString("en-US");
const ms=v=>v.toFixed(3)+" ms";
const pct=(n,total)=>(100*n/total).toFixed(2)+"%";
const sum=(rs,key)=>rs.reduce((s,r)=>s+r[key],0);
const avg=(rs,key)=>sum(rs,key)/rs.length;
function options(id,choices,active,choose){
  for(const [label,value] of choices){
    const b=document.createElement("button");
    b.textContent=label;b.setAttribute("aria-pressed",String(value===active));
    b.onclick=()=>{
      for(const t of $(id).children)t.setAttribute("aria-pressed",String(t===b));
      choose(value);
    };
    $(id).append(b);
  }
  choose(active);
}
const table=(header,rows,cls="")=>'<table class="'+cls+'"><thead><tr>'+header.map(h=>"<th>"+h+"</th>").join("")+
  "</tr></thead><tbody>"+rows.map(([label,...values])=>"<tr><th>"+label+"</th>"+values.map(v=>"<td>"+v+"</td>").join("")+"</tr>").join("")+"</tbody></table>";
function bar(label,detail,ratio,cls){
  return '<div class="line '+cls+'"><b>'+label+'</b><span>'+detail+'</span></div><div class="bar '+cls+'"><div style="width:'+ratio*100+'%"></div></div>';
}
options("burstOptions",[25,50,100,150,250,500].map(n=>[n,n]),150,n=>{
  const match=r=>r.vehicles===1000&&r.burst_size===n;
  const runs=LAB.transport.filter(match),queues=LAB.queue.filter(match);
  $("deliveries").innerHTML="<h2>"+n+" arrivals per burst</h2><p class='note'>Three messages delivered per successful exchange</p>"+
    ["baseline","signed"].map((m,i)=>{
      const rs=runs.filter(r=>r.mode===m),a=sum(rs,"attempts"),d=sum(rs,"delivered");
      return bar(i?"Signed":"Baseline",num(d)+" / "+num(a)+" · "+pct(d,a),d/a,i?"signed":"base");
    }).join("")+table(["Transport","Baseline","Signed"],[["Mean of p95",...["baseline","signed"].map(m=>ms(avg(runs.filter(r=>r.mode===m),"p95_ms")))]],"compare");
  $("strategy").innerHTML=table(["Policy","Offloaded","Late","P95 report"],["local","edge","adaptive"].map((p,i)=>{
    const g=queues.filter(r=>r.policy===p);
    return [["Local","Edge","Adaptive"][i],num(sum(g,"offloaded")),pct(avg(g,"late_fraction"),1),ms(avg(g,"p95_report_ms"))];
  }));
});
$("sizes").innerHTML=table(["Vehicles","Contacts","Baseline","Signed"],[100,1000,10000,100000].map(n=>{
  const rs=LAB.transport.filter(r=>r.vehicles===n&&r.burst_size===25&&r.arrival_seed===7);
  return [num(n),num(2*n),...["baseline","signed"].map(m=>{const r=rs.find(r=>r.mode===m);return pct(r.delivered,r.attempts)})];
}));
options("studyOptions",[["Corridor","corridor"],["Burst 25","platoon-25"],["Burst 250","platoon-250"]],"corridor",key=>{
 const g=LAB.continuity[key];
 const max=Math.max(...g.map(r=>r.p95_modeled_completion_ms));
 $("handoffResults").innerHTML="<h2>Handoff completion · p95</h2><p class='note'>"+g[0].handoffs+" attempts per method</p>"+
 g.map((r,i)=>bar(i?"Resume":"Fresh",ms(r.p95_modeled_completion_ms),r.p95_modeled_completion_ms/max,i?"signed":"base")).join("")+
 table(["Handoffs","Fresh","Resume"],[["Accepted","accepted"],["Revoked and denied","refused_revoked"],["Resumed","resumed"],["Within 100 ms","deadline_met"],["Median CPU","median_cpu_ms"],["Host service · p95","p95_host_service_ms"],["Revocation probe · p95","p95_revocation_probe_ms"],["Audit entries","ledger_records"]].map(([label,k])=>[label,...g.map(r=>k.endsWith("_ms")?ms(r[k]):r[k])]),"compare");
});
})();
