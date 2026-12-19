// Local protocol and UI gate checks. No public API, tunnel or native lab required.
"use strict";
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const vm = require("node:vm");
const crypto = require("node:crypto");
const elements = new Map();
function $(id) {
  if (!elements.has(id)) elements.set(id, {
    classList: { toggle() {} }, showModal() {}, close() {}, focus() {}
  });
  return elements.get(id);
}
const calls = [], messages = [], received = [], stops = [];
const code = crypto.randomBytes(24).toString("base64url");
let current, server, replay = 0;
class Socket {
  constructor(url) {
    assert.equal(url, "wss://demo-test.trycloudflare.com/live");
    current = this;
    queueMicrotask(() => this.onopen());
  }
  send(value) {
    messages.push(value);
    if (value === "status") queueMicrotask(() => this.onmessage({data:"ready"}));
  }
  close() {}
}
const window = {addEventListener() {}};
vm.runInNewContext(readFileSync(require.resolve("../docs/live.js"), "utf8"), {
  window, document:{getElementById:$}, WebSocket:Socket,
  location:{origin:"https://abhimanyusk13.github.io"},
  atob, AbortSignal, setTimeout:(f,ms)=>setTimeout(f,ms).unref(), clearTimeout,
  async fetch(url,opts) {
    assert.equal(opts.credentials, "omit");
    assert(!url.includes(code));
    calls.push(url);
    return {ok:true, json:async()=>({content:btoa(JSON.stringify(server))})};
  }
});
const flush = () => new Promise(resolve => setImmediate(resolve));
async function check() {
  server = {v:1,host:null,expires:0};
  window.LiveSession.start(frame=>received.push(frame), reason=>stops.push(reason), ()=>++replay);
  await flush();
  assert.equal($("presence").textContent,"Server offline");
  assert($("liveMode").disabled);
  const expires = Math.floor(Date.now()/1000)+600;
  const host = "demo-test.trycloudflare.com";
  for (server of [{v:1,host,expires:1},{v:1,host:host+".example.org",expires}]) {
    await $("recheck").onclick();
    assert($("liveMode").disabled);
    assert.equal(messages.length,0);
  }
  server = {v:1,host,expires};
  await $("recheck").onclick();
  assert(!$("liveMode").disabled);
  assert.deepEqual(messages,["status"]);
  assert.equal(received.length,0);
  $("liveMode").onclick();
  $("pass").value=code;
  $("viewer").onsubmit({preventDefault() {}});
  await flush();
  assert.equal($("pass").value,"");
  assert.deepEqual(messages,["status",code]);
  assert.equal(received.length,0);
  const frame = {v:1,run:"0123456789af",t:500,lag_ms:0,done:false,cars:[[0,10,0]],
                 events:[[500,0,0,1,2,4,5,2]]};
  current.onmessage({data:JSON.stringify(frame)});
  assert.equal(received.length,1);
  assert.equal($("presence").textContent,"Connected");
  frame.t+=500;
  frame.events[0][3] = 2; // A fresh frame cannot rewrite an earlier measurement.
  current.onmessage({data:JSON.stringify(frame)});
  assert.deepEqual(stops,["Invalid data. Stream stopped."]);
  assert.equal(received.length,1);
  assert.equal(replay,0);
  assert($("liveMode").disabled);
  server = {v:1,host:null,expires:0};
  $("leave").onclick();
  await flush();
  assert.equal(replay,1);
  assert.equal(calls.length,5);
  assert.equal($("presence").textContent,"Server offline");
  console.log("Offline, expiry, host, probe, authentication, stream and replay checks passed.");
}
check().catch(error => { console.error(error); process.exitCode=1; });
