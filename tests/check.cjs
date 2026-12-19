const assert = require("node:assert/strict");
const { simulate } = require("../docs/protocol.js");
const vectors = require("./vectors.json");
for(const [i, expected] of vectors.entries()){
  const result=simulate(i);
  assert.deepEqual(result.messages.map(m=>m.size),[1504,1600,64]);
  assert.deepEqual([...result.messages.map(m=>m.hash), result.keyFingerprint],expected);
  assert.equal(result.keyFingerprints[0],result.keyFingerprints[1]);
  assert.deepEqual(result.checks,[true,true]);assert.equal(result.matched,true);
}
for (const i of [143,4321,2147483647]) assert.equal(simulate(i).matched,true);
console.log("Three independent reference transcripts match; fresh trials pass both tag and key checks.");
