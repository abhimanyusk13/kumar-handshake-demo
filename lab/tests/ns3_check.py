"""Optional ns-3 integration checks. Pass a path to the compiled replay binary."""
import csv
import io
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def replay(binary, path, mode, events, expect_ok=True, profile=None):
    path.write_text("time_ms,vehicle,rsu,event\n" + "".join(events))
    command = [binary, path, mode]
    if profile is not None:
        profile_path = path.with_name("profile.csv")
        profile_path.write_text(profile)
        command.append(profile_path)
    run = subprocess.run(command, capture_output=True, text=True, timeout=30)
    if expect_ok != (run.returncode == 0):
        raise RuntimeError(f"unexpected exit {run.returncode} in {mode}: {run.stderr}")
    if expect_ok:
        records = list(csv.DictReader(io.StringIO(run.stdout)))
        summary = dict(item.split("=", 1) for item in run.stderr.splitlines()[-1].split())
        if len(records) != len(events) or summary["attempts"] != str(len(events)):
            raise RuntimeError("input and output lengths differ")
        return records, summary


def check_profiles(binary, path):
    events = ["0,v0,R0,join\n", "0,v1,R0,join\n", "0,v2,R1,join\n"]
    columns = ("time_ms,vehicle,rsu,event,other,v1_ms,r2_ms,v3_ms,r4_ms,"
               "base_v1_ms,base_r2_ms,base_v3_ms,base_r4_ms\n")
    def make_profile(rows):
        return columns + "".join(e.strip() + ",12,1,2,3,4,0.5,1,1.5,2\n" for e in rows)

    profile = make_profile(events)
    for mode, service, transit in [("baseline", 5, 3.26416), ("signed", 10, 3.65488)]:
        rows, stats = replay(binary, path, mode, events, profile=profile)
        if "p95_completion_ms" not in stats or "p95_ms" in stats:
            raise RuntimeError("processor timing labels did not change")
        for r in rows:
            total = sum(float(r[key]) for key in ("transport_ms", "compute_ms",
                                                   "rsu_queue_ms", "vehicle_queue_ms"))
            if float(r["compute_ms"]) != service or abs(float(r["completion_ms"])-total)>1e-6:
                raise RuntimeError("completion breakdown failed")
        if abs(float(rows[2]["completion_ms"])-service-transit)>1e-6:
            raise RuntimeError("independent RSU charged unexpected waiting time")
        if float(rows[1]["rsu_queue_ms"]) <= 0:
            raise RuntimeError("concurrent requests did not serialize at RSU")

    shared_vehicle = ["0,v0,R0,join\n", "0,v0,R1,handoff\n"]
    rows, _ = replay(binary, path, "signed", shared_vehicle, profile=make_profile(shared_vehicle))
    if float(rows[1]["vehicle_queue_ms"]) < 1:
        raise RuntimeError("concurrent work did not serialize at vehicle")

    invalid = [profile.replace("0,v0", "1,v0"), profile.replace("v0", "v9"),
               profile.replace("R0", "R1"), profile.replace("join", "handoff"),
               profile.replace(",12,1,", ",12,-1,"), profile.replace(",12,1,", ",12,nan,"),
               profile.replace("r4_ms", "r2_ms"), profile + "\n", make_profile(events[:-1])]
    for bad in invalid:
        replay(binary, path, "signed", events, expect_ok=False, profile=bad)


def check(binary, path):
    single = ["0,v0,R0,join\n", "0,v1,R1,join\n", "10000,v0,R1,handoff\n"]
    for mode, payloads in [("baseline", (1504, 1600, 64)), ("signed", (1504, 4020, 2484))]:
        # IPv4 header 20, UDP header 8, PPP header 2. No queueing on separate links.
        frames = sum((size + 8 + 1479) // 1480 for size in payloads)
        octets = sum(payloads) + 3*8 + frames*22
        latency = 3 + octets*8/100000
        rows, stats = replay(binary, path, mode, single)
        if int(stats["tx_frames"]) != 3*frames or int(stats["tx_bytes"]) != 3*octets:
            raise RuntimeError(f"incorrect packetization in {mode}")
        if any(row["delivered"] != "1" or row["received_messages"] != "3" or
               abs(float(row["transport_ms"]) - latency) > 1e-6 for row in rows):
            raise RuntimeError(f"incorrect exchange time in {mode}")
        # Overflow the finite queue. Incomplete transactions must retain a blank latency.
        burst = [f"0,v{i},R0,join\n" for i in range(100)]
        rows, stats = replay(binary, path, mode, burst)
        completed = [r for r in rows if r["delivered"] == "1"]
        if not 0 < len(completed) < len(rows) or int(stats["delivered"]) != len(completed):
            raise RuntimeError("burst losses were not counted")
        if any(bool(r["transport_ms"]) != (r["delivered"] == "1") for r in rows):
            raise RuntimeError("latency reported for incomplete exchange")
    replay(binary, path, "signed", ["10,v0,R0,join\n", "5,v0,R1,handoff\n"], False)
    replay(binary, path, "signed", ["0,v0,R2,join\n"], False)
    check_profiles(binary, path)
    print("Passed ns-3 fragmentation, latency, loss, profile alignment and CPU queue checks.")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(sys.argv[1] if len(sys.argv)>1 else "bin/ns3-replay").resolve(),
              Path(directory) / "trace.csv")
