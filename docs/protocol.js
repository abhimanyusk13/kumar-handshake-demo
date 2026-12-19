// Browser reproduction of the lab's Figure 2 encoding. Uses public synthetic
// inputs so that a student can reproduce each transcript independently.
(() => {
  "use strict";
  const hashes = typeof module === "object" ? require("./vendor/sha3.js") : window;
  const N = 512, Q = 7557773, HALF = (Q - 1) / 2;
  const enc = new TextEncoder();
  const mod = (x, q) => (x % q + q) % q;
  const centered = x => mod(x + HALF, Q) - HALF;
  const hex = bytes => Array.from(bytes, n => n.toString(16).padStart(2,"0")).join("");
  function concat(...fields) {
    const out = new Uint8Array(fields.reduce((n, f) => n + f.length, 0));
    let at = 0;
    for (const f of fields) { out.set(f, at); at += f.length; }
    return out;
  }
  function digest(...fields) { return Uint8Array.from(hashes.sha3_256.array(concat(...fields))); }
  function stream(label) { return Uint8Array.from(hashes.shake_256.array(enc.encode(label), 4096 * 8)); }
  function publicA() {
    const b = stream("fig2/a"), a = [];
    for (let i=0; i+2<b.length && a.length<N; i+=3) {
      const x=(b[i]+256*b[i+1]+65536*b[i+2]) & 0x7fffff;
      if(x<Q) a.push(x);
    }
    if(a.length!==N) throw Error("Incomplete public parameter");
    return a;
  }
  const cdf=[];
  let sum=0;
  for (let i=-40;i<=40;i++) { sum+=Math.exp(-i*i/(2*3.192**2)); cdf.push(sum); }
  for (let i=0;i<cdf.length;i++) cdf[i]/=sum;
  function samples(trial,label) {
    const b=stream("fig2/"+trial+"/"+label), view=new DataView(b.buffer);
    return Array.from({length:N},(_,i)=>{
      const lo=view.getUint32(8*i,true), hi=view.getUint32(8*i+4,true);
      const p=(hi*2097152+(lo>>>11))/9007199254740992;
      return cdf.findIndex(v=>v>p)-40;
    });
  }
  function multiply(a,b) {
    // The second argument is a small secret polynomial. Accumulators fit
    // exactly in IEEE doubles for all inputs used by these experiments.
    const tmp=new Float64Array(2*N);
    for(let i=0;i<N;i++) for(let j=0;j<N;j++) tmp[i+j]+=a[i]*b[j];
    return Array.from({length:N},(_,i)=>mod(tmp[i]-tmp[i+N],Q));
  }
  function pack(values,width) {
    const bytes=new Uint8Array(values.length*width/8);
    let acc=0,bits=0,i=0;
    for(const val of values) {
      acc+=val*2**bits; bits+=width;
      while(bits>=8) {bytes[i++]=acc%256; acc=Math.floor(acc/256); bits-=8;}
    }
    return bytes;
  }
  function share(a,r,f) { return multiply(a,r).map((x,i)=>mod(x+2*f[i],Q)); }
  function reconcile(k,h) { return pack(k.map((x,i)=>mod(centered(x+h[i]*HALF),2)),1); }
  function simulate(trial,vehicle="vehicle",station="rsu") {
    if(!Number.isSafeInteger(trial)||trial<0||trial>2147483647) throw Error("Invalid trial");
    const a=publicA(), v=digest(enc.encode("fig2/"+vehicle)), r=digest(enc.encode("fig2/"+station));
    const vi=samples(trial,"ri"), rs=samples(trial,"rj");
    const x=share(a,vi,samples(trial,"fi")), y=share(a,rs,samples(trial,"fj"));
    const xi=pack(x,23), xj=pack(y,23);
    const ks=multiply(x,rs), hint=ks.map(k=>Number(4*Math.abs(centered(k))>Q)), omega=pack(hint,1);
    const sigmaS=reconcile(ks,hint), sigmaV=reconcile(multiply(y,vi),hint);
    const senderTag=digest(xi,xj,omega,sigmaS,v);
    const receivedTag=digest(xi,xj,omega,sigmaV,v);
    const vehicleTag=digest(xj,xi,omega,sigmaV,r);
    const checkedTag=digest(xj,xi,omega,sigmaS,r);
    const checks=[hex(senderTag)===hex(receivedTag),hex(vehicleTag)===hex(checkedTag)];
    const mk=(secret)=>digest(v,r,xi,xj,omega,secret,senderTag,vehicleTag);
    const keys=[mk(sigmaV),mk(sigmaS)];
    const messages=[concat(xi,v),concat(xj,omega,senderTag,r),concat(v,vehicleTag)];
    return {trial,vehicle:hex(v),rsu:hex(r),checks,matched:checks.every(Boolean)&&hex(keys[0])===hex(keys[1]),
      keyFingerprints:keys.map(key=>hex(digest(key))), keyFingerprint:hex(digest(keys[0])), messages:messages.map(b=>({size:b.length,hash:hex(digest(b))})),
      fields:{xi:hex(xi.slice(0,8)),xj:hex(xj.slice(0,8)),hint:hex(omega.slice(0,8)),rsuTag:hex(senderTag),carTag:hex(vehicleTag)}};
  }
  if(typeof module==="object") module.exports={simulate}; else window.Handshake={simulate};
})();

