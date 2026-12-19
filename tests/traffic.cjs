"use strict";
const assert = require("node:assert/strict");
global.window = {};
require("../docs/tracks.js");
require("../docs/lab-data.js");
require("../docs/tracks200.js");
require("../docs/run200.js");

function near(a, b) { assert(Math.abs(a - b) < 3e-6, a + " differs from " + b); }
function checkStats(summary, metric, samples) {
  const s = summary.find(r => r.metric === metric);
  assert(s, "Missing metric " + metric);
  assert(samples.every(x => Number.isFinite(x) && x >= 0));
  const sorted = samples.sort((a, b) => a - b);
  assert.equal(s.n, sorted.length);
  near(s.mean_ms, sorted.reduce((a, b) => a + b, 0) / s.n);
  for (const p of [50, 95, 99]) {
    near(s["p" + p + "_ms"], sorted[Math.ceil(s.n * p / 100) - 1]);
  }
}

function checkRun(count, tracks, {events, profile, summary, policies}) {
  const bytes = Buffer.from(tracks, "base64");
  let offset = 0;
  function word() {
    const value = bytes.readUInt16LE(offset);
    offset += 2;
    return value;
  }

  // Independently reconstruct each contact from the lanes and half-second frames.
  assert.equal(events.length, 2 * count);
  assert.equal(profile.length, events.length);
  for (let id = 0; id < count; id++) {
    const start = word(), length = word();
    const route = [];
    let previous = -1;
    for (let i = 0; i < length; i++) {
      const dm = word() >> 1; // Low bit stores lane.
      assert(dm >= previous && dm <= 10000);
      if (i === 0) route.push([500 * start, "R0", "join"]);
      if (previous < 5000 && dm >= 5000) route.push([500 * (start + i), "R1", "handoff"]);
      previous = dm;
    }
    assert.equal(route.length, 2);
    assert(route[1][0] > route[0][0]);
    const actual = events.filter(e => e.vehicle === "v" + id);
    assert.deepEqual(actual.map(e => [e.time_ms, e.rsu, e.event]), route);
  }
  assert.equal(offset, bytes.length);
  assert(events.every((e, i) => !i || e.time_ms >= events[i - 1].time_ms));
  assert.equal(new Set(summary.map(r => r.metric)).size, 12);
  for (const mode of ["baseline", "signed"]) {
    const rows = events.map(e => e[mode]);
    rows.forEach((r, i) => {
      assert.equal(r.delivered, 1);
      assert(r.transport_ms > 0 && r.rsu_queue_ms >= 0 && r.vehicle_queue_ms >= 0);
      near(r.completion_ms, r.compute_ms + r.transport_ms + r.rsu_queue_ms + r.vehicle_queue_ms);
      if (mode === "signed") near(r.compute_ms, profile[i].vehicle_ms + profile[i].rsu_ms);
    });
    checkStats(summary, mode + "_paired", rows.map(r => r.completion_ms));
    checkStats(summary, mode + "_handshake_cpu", rows.map(r => r.compute_ms));
    // Standalone transport samples stay in the lab. Paired transport is a different run.
    const t = summary.find(r => r.metric === mode + "_transport");
    assert.equal(t.n, events.length);
    assert(t.mean_ms > 0 && t.p50_ms > 0 && t.p50_ms <= t.p95_ms && t.p95_ms <= t.p99_ms);
  }
  for (const field of ["sign", "verify", "vehicle", "rsu", "ledger", "auth_log"]) {
    checkStats(summary, "signed_" + field + "_cpu", profile.map(r => r[field + "_ms"]));
  }
  assert.deepEqual(policies.map(r => r.policy), ["local", "edge", "adaptive"]);
  for (const row of policies) {
    assert.equal(row.handshakes, events.length);
    assert.equal(row.completed_reports, events.length);
    assert.equal(row.deadline_ms, 10);
    near(row.cpu_ms_per_report, row.vehicle_cpu_ms_per_report + row.rsu_cpu_ms_per_report +
      row.edge_cpu_ms_per_report + row.ledger_cpu_ms_per_report);
  }
  console.log(count + " joins and " + count + " handoffs match SUMO. CPU and latency summaries passed.");
}

checkRun(100, window.SUMO_TRACKS, window.LAB);
checkRun(200, window.SUMO_TRACKS200, window.LAB200);

const {transport, queue, continuity} = window.LAB;
assert.equal(transport.length, 66);
for (const mode of ["baseline", "signed"]) {
  const burst = transport.filter(r => r.mode === mode && r.vehicles === 1000 && r.burst_size === 150);
  assert.deepEqual(burst.map(r => r.arrival_seed).sort((a,b) => a-b), [7,17,29,43,71]);
  assert.equal(burst.reduce((n, r) => n + r.attempts, 0), 10000);
  assert.equal(burst.reduce((n, r) => n + r.delivered, 0), mode === "signed" ? 9086 : 10000);
}
assert.equal(queue.length, 99);
for (const row of queue) {
  assert.equal(row.completed_reports, 2 * row.vehicles);
  assert(row.late_fraction >= 0 && row.late_fraction <= 1);
  assert(row.offloaded >= 0 && row.offloaded <= row.completed_reports);
  if (row.policy === "local") assert.equal(row.offloaded, 0);
  if (row.policy === "edge") assert.equal(row.offloaded, row.completed_reports);
}
for (const [study, counts] of Object.entries({corridor:[90,90], "platoon-25":[211,221], "platoon-250":[21,36]})) {
  const rows = continuity[study];
  assert.deepEqual(rows.map(r => r.arm), ["fresh", "resume"]);
  assert.deepEqual(rows.map(r => r.deadline_met), counts);
  for (const row of rows) {
    assert.equal(row.handoffs, study === "corridor" ? 100 : 250);
    assert.equal(row.accepted + row.refused_revoked, row.handoffs);
    assert.equal(row.resumed, row.arm === "fresh" ? 0 : row.accepted);
  }
}
console.log("Burst delivery, queue and continuity checks passed.");
