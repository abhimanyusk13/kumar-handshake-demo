// Native timings in the replay never include these separate browser trials.
self.window=self;
importScripts("./vendor/sha3.js","./protocol.js?v=200");
onmessage=({data:{id,vehicle,station}})=>{
  const start=performance.now();
  const ok=Handshake.simulate(id,vehicle,station).matched;
  postMessage({id,ok,elapsed:performance.now()-start});
};
