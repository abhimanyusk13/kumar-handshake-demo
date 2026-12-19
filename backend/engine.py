"""Live 200-vehicle SUMO corridor. The caller controls wall-clock pacing.

One native process retains enrollment and audit state. The two ns-3 engines
receive all contacts at the same timestamp together. With 500 ms between
ticks and no background traffic, independent batches are valid only when
every exchange finishes within one tick. Any violation aborts the run.
"""
import csv
from contextlib import contextmanager
import io
import math
from pathlib import Path
import random
import select
import subprocess
import tempfile
from threading import Lock

_SUMO_LOCK = Lock()
COUNT = 200
STEP_MS = 500
EVENT = ("time_ms", "vehicle", "rsu", "event")
STAGES = ("v1_ms", "r2_ms", "v3_ms", "r4_ms")


def _check(ok, message):
    if not ok:
        raise RuntimeError(message)


def _road(tmp, seed):
    # Same demand, insertion rules and geometry as tools/mobility.py.
    (tmp / "nodes.xml").write_text(
        '<nodes><node id="A" x="0" y="0"/><node id="B" x="1000" y="0"/></nodes>')
    (tmp / "edges.xml").write_text(
        '<edges><edge id="AB" from="A" to="B" numLanes="2" speed="20"/></edges>')
    subprocess.run(["netconvert", "--node-files", "nodes.xml", "--edge-files",
                    "edges.xml", "-o", "road.xml"], check=True, cwd=tmp,
                   stdout=subprocess.DEVNULL, timeout=20)
    rng = random.Random(seed)
    schedule = sorted((2000 * (n // 25) + rng.randrange(25), n) for n in range(COUNT))
    with (tmp / "routes.xml").open("w") as out:
        print('<routes><route id="east" edges="AB"/>', file=out)
        for ms, n in schedule:
            print(f'<vehicle id="v{n}" route="east" depart="{ms / 1000:.3f}" '
                  'departSpeed="max" departLane="free"/>', file=out)
        print('</routes>', file=out)


@contextmanager
def _child(args, **kwargs):
    with subprocess.Popen(args, **kwargs) as proc:
        try:
            yield proc
            _check(proc.wait(timeout=8) == 0, f"{Path(args[0]).name} failed")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


@contextmanager
def _sumo(tmp, seed):
    # libsumo exposes the TraCI API in-process. No management port is opened.
    import libsumo as sim

    _road(tmp, seed)
    args = ["sumo", "--net-file", str(tmp / "road.xml"),
            "--route-files", str(tmp / "routes.xml"), "--seed", str(seed),
            "--precision", "7", "--no-step-log", "true", "--step-length", "0.5"]
    _check(_SUMO_LOCK.acquire(blocking=False), "A SUMO simulation is already running")
    try:
        sim.start(args)
        try:
            yield sim
        finally:
            sim.close()
    finally:
        _SUMO_LOCK.release()


def _read(proc):
    _check(select.select([proc.stdout], [], [], 15)[0], "Native worker timed out")
    line = proc.stdout.readline(4096)
    _check(line.endswith("\n"), "Native worker stopped or sent incomplete data")
    return next(csv.reader([line]))


def _network(exe, tmp, mode, events, profiles):
    result = subprocess.run([exe, "events.csv", mode, "profile.csv"], cwd=tmp,
                            text=True, capture_output=True, check=True, timeout=10)
    samples = list(csv.DictReader(io.StringIO(result.stdout)))
    _check(len(samples) == len(events), "Missing network measurements")
    timings = []
    for event, row, profile in zip(events, samples, profiles):
        _check([row[k] for k in EVENT] == event and row["mode"] == mode,
               "Network event order mismatch")
        _check(row["delivered"] == "1" and row["received_messages"] == "3",
               "ns-3 failed to deliver all three messages")
        cpu, elapsed, net, rsu_q, car_q = (
            float(row[key]) for key in ("compute_ms", "completion_ms", "transport_ms",
                                        "rsu_queue_ms", "vehicle_queue_ms"))
        _check(0 < cpu < elapsed < STEP_MS and net > 0 and rsu_q >= 0 and car_q == 0,
               "Network batch overlaps the next step or contains invalid timing")
        prefix = "base_" if mode == "baseline" else ""
        demand = sum(float(profile[prefix + k]) for k in STAGES)
        _check(abs(cpu - demand) < 3e-6 and abs(elapsed - net - cpu - rsu_q) < 3e-6,
               "Network and native timings diverged")
        timings.append((cpu, elapsed))
    return timings


def _measure(exe, tmp, proc, header, ms, changes, total):
    events, profiles = [], []
    for i, station in changes:
        event = [str(ms), f"v{i}", f"R{station}", "handoff" if station else "join"]
        proc.stdin.write(",".join(event) + "\n")
        proc.stdin.flush()
        values = _read(proc)
        _check(len(values) == len(header) and values[:4] == event, "Worker event mismatch")
        row = dict(zip(header, values))
        _check(all(0 <= float(v) < math.inf for v in values[4:]), "Invalid worker timing")
        _check(int(row["audit_count"]) == 2 * (total + len(events) + 1),
               "Unexpected ledger length")
        _check(row["handshake_bytes"] == "8008" and row["report_bytes"] == "2588",
               "Unexpected message sizes")
        events.append(event)
        profiles.append(row)
    with (tmp / "events.csv").open("w", newline="") as out:
        csv.writer(out, lineterminator="\n").writerows([EVENT] + events)
    with (tmp / "profile.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        writer.writerows(profiles)
    base = _network(exe, tmp, "baseline", events, profiles)
    signed = _network(exe, tmp, "signed", events, profiles)
    return [[i, s, a[0], b[0], a[1], b[1], int(p["audit_count"])]
            for (i, s), a, b, p in zip(changes, base, signed, profiles)]


def frames(lab: Path, worker: Path, seed: int = 7):
    """Yield (time_ms, active cars, new measured contacts, done) per SUMO step.

    The final empty frame is emitted only after clean native exits. Call close()
    on this iterator when stopping early to release the local processes.
    """
    exe = lab.resolve() / "bin" / "ns3-replay"
    _check(exe.is_file(), "Build bin/ns3-replay in the selected lab first")
    states, total, ms = {}, 0, -STEP_MS
    with tempfile.TemporaryDirectory(prefix="corridor-") as directory:
        tmp = Path(directory)
        with _sumo(tmp, seed) as sim, _child(
            [worker.resolve()], cwd=tmp, text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE
        ) as proc:
            header = _read(proc)
            _check(tuple(header[:4]) == EVENT and header[-1] == "audit_count",
                   "Unexpected profile header")
            while sim.simulation.getMinExpectedNumber() > 0:
                _check(proc.poll() is None, "Worker exited early")
                # Match SUMO FCD timestamps, labeled at the beginning of the tick.
                ms += STEP_MS
                _check(round(sim.simulation.getTime() * 1000) == ms, "Unexpected SUMO time")
                sim.simulationStep()
                cars, changes = [], []
                for name in sorted(sim.vehicle.getIDList()):
                    x = sim.vehicle.getPosition(name)[0]
                    lane = sim.vehicle.getLaneIndex(name)
                    i, previous = states.get(name, (len(states), -1))
                    _check(i < COUNT and 0 <= x <= 1000 and lane in (0, 1),
                           "Unexpected SUMO position")
                    station = int(x >= 500)
                    if previous != station:
                        _check(station == previous + 1, "Unexpected coverage transition")
                        states[name] = (i, station)
                        changes.append((i, station))
                    cars.append([i, x, lane])
                contacts = (_measure(exe, tmp, proc, header, ms, sorted(changes), total)
                            if changes else [])
                total += len(contacts)
                if not cars and sim.simulation.getMinExpectedNumber() == 0:
                    break
                yield ms, sorted(cars), contacts, False
            proc.stdin.close()
            _check(len(states) == COUNT and total == 2 * COUNT, "Incomplete traffic run")
    yield ms, [], [], True
