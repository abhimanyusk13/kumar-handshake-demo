"""Run the paired enrollment, revocation and handoff experiment on a two-RSU trace."""
import argparse
import csv
from contextlib import ExitStack
import hashlib
import json
import math
from pathlib import Path
import random
import re
import statistics
import subprocess
import sys
import time

import mobility
import roadside

ROOT = Path(__file__).resolve().parents[1]
TRACE = ROOT / "scenarios" / "corridor.csv"
BYTES_PER_READING = 224
TRACE_FIELDS = ["time_ms", "vehicle", "rsu", "event"]


def save_rows(path, fields, rows):
    with path.open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def load_trace(path):
    with path.open(newline="") as src:
        reader = csv.DictReader(src)
        if reader.fieldnames != TRACE_FIELDS:
            raise ValueError("expected time_ms,vehicle,rsu,event input")
        rows = [(int(r["time_ms"]), r["vehicle"], r["rsu"], r["event"]) for r in reader]
    seen, last = {}, -1
    for ms, car, unit, event in rows:
        expected = ("R1", "handoff") if seen.get(car) == "join" else ("R0", "join")
        if (ms < 0 or ms < last or not re.fullmatch(r"v[0-9]+", car) or seen.get(car) == "handoff"
                or (unit, event) != expected):
            raise ValueError("expected one ordered R0 join and R1 handoff per vehicle")
        last, seen[car] = ms, event
    if not rows or set(seen.values()) != {"handoff"}:
        raise ValueError("incomplete two-station trace")
    return rows


def synthetic_devices(labels, seed):
    rng = random.Random(seed)
    devices = {}
    for label in sorted(labels):
        enrollment = bytes(rng.randrange(256) for _ in range(BYTES_PER_READING))
        samples = {"enroll": enrollment.hex()}
        for phase in ("join", "handoff"):
            reread = bytearray(enrollment)
            for bit in rng.sample(range(8 * len(reread)), 2):
                reread[bit // 8] ^= 1 << (bit % 8)
            samples[phase] = reread.hex()
        devices[label] = samples
    return devices


def captured_devices(path, labels):
    result = {}
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["device", "sample", "response_hex"]:
            raise ValueError("expected device,sample,response_hex")
        for item in reader:
            device, sample, raw = (item[k] for k in reader.fieldnames)
            if (device not in labels or sample not in ("enroll", "join", "handoff") or
                    not re.fullmatch(r"[0-9a-fA-F]{448}", raw) or sample in result.get(device, {})):
                raise ValueError("invalid or duplicate device reading")
            result.setdefault(device, {})[sample] = raw.lower()
    if set(result) != labels or any(len(samples) != 3 for samples in result.values()):
        raise ValueError("need three readings for every vehicle and both RSUs")
    return result


class Crypto:
    def __init__(self, worker):
        self.proc = subprocess.Popen([str(worker.resolve())], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     text=True, bufsize=1)

    def call(self, *parts):
        self.proc.stdin.write(" ".join(map(str, parts)) + "\n")
        self.proc.stdin.flush()
        response = self.proc.stdout.readline().strip()
        if not response:
            raise RuntimeError("cryptographic worker stopped; see its error above")
        return response

    def close(self):
        self.proc.stdin.close()
        self.proc.stdout.close()
        if self.proc.wait(timeout=10) != 0:
            raise RuntimeError("cryptographic worker exited unsuccessfully")


class Arm:
    def __init__(self, name, worker, path, devices, stack):
        self.name, self.path, self.devices = name, path, devices
        roadside.initialize(path)
        self.units = {}
        for unit in ("R0", "R1"):
            self.units[unit] = roadside.Roadside(path, unit)
            stack.callback(self.units[unit].close)
        self.crypto = Crypto(worker)
        stack.callback(self.crypto.close)
        self.dids, self.recovered = {}, {}
        self.recovery_rows = []
        self.free_at = {"R0": 0.0, "R1": 0.0}
        for label, samples in sorted(devices.items()):
            did = self.crypto.call("ENROLL", label, samples["enroll"])
            self.dids[label] = did
            for phase in ("join", "handoff"):
                ok = self.crypto.call("CHECK", label, samples[phase]) == "match"
                self.recovered[label, phase] = ok
                self.recovery_rows.append(dict(arm=name, device=label, sample=phase, recovered=int(ok)))
            if label.startswith("v"):
                self.units["R0"].call("write", "enroll", did, 0)

    def revoke(self, car, ms):
        did = self.dids[car]
        committed = self.units["R0"].call("write", "revoke", did, ms)
        observation = self.units["R1"].call("lookup", did)
        elapsed_ms = (time.monotonic_ns() - committed) / 1e6
        if observation["state"] != "revoked":
            raise RuntimeError("revocation invisible to second station")
        return dict(arm=self.name, vehicle=car, time_ms=ms, visibility_probe_ms=elapsed_ms)

    def contact(self, ms, car, unit, phase, ttl, deadline):
        station = self.units[unit]
        did = self.dids[car]
        res = dict(arm=self.name, time_ms=ms, vehicle=car, rsu=unit, event=phase,
                   method="", outcome="", crypto_cpu_ms="", payload_bytes="",
                   host_service_ms="", modeled_queue_ms="", modeled_completion_ms="", within_deadline="")
        start = time.monotonic_ns()
        current = station.call("lookup", did)
        if current["state"] != "active":
            res["outcome"] = current["state"]
        elif not all(self.recovered[x, phase] for x in (car, unit)):
            res["outcome"] = "recovery_failed"
        elif phase == "handoff" and not current["session"]:
            res["outcome"] = "no_join"
        else:
            parent = current["session"]
            method = "full"
            if phase == "handoff" and self.name == "resume" and ms < current["expires"]:
                method = "resume"
            values = self.crypto.call(method.upper(), car, unit, ms, parent or "-",
                                      self.devices[car][phase], self.devices[unit][phase]).split()
            session, cpu, size = values
            # Rechecks revocation, parent and expiration atomically with the append.
            station.call("write", method, did, ms, parent, session, ttl)
            res.update(method=method, outcome="accepted", crypto_cpu_ms=float(cpu), payload_bytes=int(size))
        duration = (time.monotonic_ns() - start) / 1e6
        wait = max(self.free_at[unit] - ms, 0)
        self.free_at[unit] = ms + wait + duration
        res.update(host_service_ms=duration, modeled_queue_ms=wait, modeled_completion_ms=wait + duration)
        if res["outcome"] == "accepted":
            res["within_deadline"] = int(wait + duration <= deadline)
        return res


def p95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1] if values else None


def run(args):
    if args.vehicles < 1 or args.burst_size < 1 or args.revoke_every < 0 or args.ttl_ms < 1 or args.deadline_ms <= 0:
        raise ValueError("invalid experiment settings")
    if not args.worker.is_file():
        raise ValueError("build the continuity worker with make continuity first")
    args.out.mkdir(parents=True, exist_ok=False)
    pending = args.out / "INCOMPLETE"
    pending.touch()
    if args.sumo:
        source = "fresh SUMO mobility"
        samples = mobility.sumo_trace(args.vehicles, args.seed, args.burst_size)
        schedule = [(ms, f"v{i}", rsu, phase) for ms, i, rsu, phase in samples]
    elif args.platoon:
        source = "modeled platoons, fixed 30-second travel time"
        schedule = sorted((ms + offset, f"v{i}", unit, kind)
                          for ms, i in mobility.departures(args.vehicles, args.seed, args.burst_size)
                          for offset, unit, kind in [(0, "R0", "join"), (30000, "R1", "handoff")])
    else:
        source = "bundled SUMO trace" if args.trace == TRACE else "supplied trace"
        schedule = load_trace(args.trace)
    trace = args.out / "events.csv"
    save_rows(trace, TRACE_FIELDS, (dict(zip(TRACE_FIELDS, x)) for x in schedule))
    schedule = load_trace(trace)
    cars = sorted({row[1] for row in schedule}, key=lambda x: int(x[1:]))
    labels = set(cars) | {"R0", "R1"}
    devices = captured_devices(args.readings, labels) if args.readings else synthetic_devices(labels, args.seed)
    revoked = set(cars[::args.revoke_every]) if args.revoke_every else set()
    join = {car: ms for ms, car, _, op in schedule if op == "join"}
    actions = [(ms, 0 if phase == "join" else 2, car, unit, phase) for ms, car, unit, phase in schedule]
    for ms, car, _, phase in schedule:
        if phase == "handoff" and car in revoked:
            actions.append(((ms + join[car]) // 2, 1, car, "R0", "revoke"))
    contacts, probes, recovery, summaries = [], [], [], []
    with ExitStack() as stack:
        arms = [Arm(name, args.worker, args.out / f"{name}.sqlite", devices, stack)
                for name in ("fresh", "resume")]
        for index, (ms, _, car, unit, phase) in enumerate(sorted(actions)):
            for arm in (arms if index % 2 == 0 else reversed(arms)):
                if phase == "revoke":
                    probes.append(arm.revoke(car, ms))
                else:
                    contacts.append(arm.contact(ms, car, unit, phase, args.ttl_ms, args.deadline_ms))
        for arm in arms:
            recovery.extend(arm.recovery_rows)
    for arm in arms:
        rows = [r for r in contacts if r["arm"] == arm.name and r["event"] == "handoff"]
        ok = [r for r in rows if r["outcome"] == "accepted"]
        denied = {r["vehicle"] for r in rows if r["outcome"] == "revoked"}
        if denied != revoked or len(rows) != len(cars):
            raise RuntimeError("unexpected handoff or revocation results")
        accepted = sum(r["arm"] == arm.name and r["outcome"] == "accepted" for r in contacts)
        records = roadside.verify(arm.path)
        if records != len(cars) + len(revoked) + accepted:
            raise RuntimeError("missing persistent audit events")
        summaries.append(dict(arm=arm.name, handoffs=len(rows), accepted=len(ok), refused_revoked=len(denied),
                              recovery_or_join_failures=len(rows)-len(ok)-len(denied),
                              resumed=sum(r["method"]=="resume" for r in ok),
                              deadline_met=sum(r["within_deadline"] for r in ok),
                              median_cpu_ms=statistics.median([r["crypto_cpu_ms"] for r in ok]) if ok else None,
                              p95_host_service_ms=p95([r["host_service_ms"] for r in ok]),
                              p95_modeled_completion_ms=p95([r["modeled_completion_ms"] for r in ok]),
                              p95_revocation_probe_ms=p95([r["visibility_probe_ms"] for r in probes if r["arm"]==arm.name]),
                              ledger_records=records))
    save_rows(args.out/"contacts.csv", contacts[0].keys(), contacts)
    save_rows(args.out/"recovery.csv", recovery[0].keys(), recovery)
    save_rows(args.out/"revocation.csv", ["arm","vehicle","time_ms","visibility_probe_ms"], probes)
    save_rows(args.out/"summary.csv", summaries[0].keys(), summaries)
    import platform
    manifest = dict(mobility=source, readings="supplied" if args.readings else "synthetic",
                    seed=args.seed, vehicles=len(cars), ttl_ms=args.ttl_ms, deadline_ms=args.deadline_ms,
                    revoke_every=args.revoke_every, trace_sha256=hashlib.sha256(trace.read_bytes()).hexdigest(),
                    worker=args.worker.name, machine=platform.machine(), host=platform.system(),
                    openssl=subprocess.check_output([str(args.worker.resolve()), "--version"], text=True).strip(),
                    network_model="no radio; one FIFO service queue per RSU per arm")
    (args.out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    pending.unlink()
    print((args.out/"summary.csv").read_text(), end="")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    inputs = p.add_mutually_exclusive_group()
    inputs.add_argument("--trace", type=Path, default=TRACE)
    inputs.add_argument("--platoon", action="store_true")
    inputs.add_argument("--sumo", action="store_true")
    p.add_argument("--out", type=Path, default=Path("continuity-run"))
    p.add_argument("--worker", type=Path, default=ROOT/"bin/continuity")
    p.add_argument("--readings", type=Path)
    p.add_argument("--vehicles", type=int, default=100)
    p.add_argument("--burst-size", type=int, default=25)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--revoke-every", type=int, default=10, help="every Nth car starting at the first; zero disables")
    p.add_argument("--ttl-ms", type=int, default=120000)
    p.add_argument("--deadline-ms", type=int, default=100)
    args = p.parse_args()
    try:
        run(args)
    except (ValueError,OSError,RuntimeError,subprocess.SubprocessError) as exc:
        p.exit(1, f"Run incomplete: {exc}\n")


if __name__ == "__main__":
    main()
