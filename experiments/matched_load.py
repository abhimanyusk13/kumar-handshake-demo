"""Replay the same paired service measurements under two R1 arrival schedules.

Run from the repository root with Python 3.9+. See README for the build step.
    python3 experiments/matched_load.py --collect /path/to/new-directory
    python3 experiments/matched_load.py --read /path/to/existing-directory

The modeled lookup is an additional resumption-specific metadata request.
Every car in the resumption arm pays for it, including later denials. The
lookup never grants access. Decisions and station processing stay in FIFO
order. This is an offline timing model, not a modification of the protocol.
"""
import argparse
import csv
import heapq
import json
from pathlib import Path
import random
import statistics
import subprocess
import sys

if __package__:
    from .handoff_budget import MS, extract, p95, replay, validate
else:
    from handoff_budget import MS, extract, p95, replay, validate

LAB = Path(__file__).resolve().parents[1] / "lab"
SEEDS = range(7, 12)
DELAY_MS = (0, 1, 2, 5, 10)
WIDTHS = (0, 1, 2, 4, 8)  # zero means a blocking call at the head of the queue
DEADLINE = 100 * MS


def collect(root):
    worker = LAB / "bin" / "continuity"
    if not worker.is_file():
        raise ValueError("First build the reference worker with make -C lab bin/continuity")
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    for seed in SEEDS:
        folder = root / f"seed-{seed}"
        subprocess.run([sys.executable, LAB / "tools/continuity.py", "--worker", worker,
                        "--platoon", "--vehicles", "250", "--burst-size", "250",
                        "--seed", str(seed), "--out", folder], check=True)
        subprocess.run([sys.executable, LAB / "tools/check_continuity.py", folder], check=True)


def schedule(folder, seed, size):
    """Keep each car's jitter, outcome and pair of service times fixed."""
    cfg = json.loads((folder / "manifest.json").read_text())
    if (cfg["seed"], cfg["vehicles"], cfg["revoke_every"], cfg["readings"]) != (seed,250,10,"synthetic"):
        raise ValueError("Expected synthetic 250-car run with every tenth car revoked")
    rows = extract(folder)
    validate(rows)
    rng = random.Random(seed)
    original = sorted((30_000 + rng.randrange(25), f"v{i}") for i in range(250))
    with (folder / "contacts.csv").open(newline="") as handle:
        handoffs = [r for r in csv.DictReader(handle)
                    if r["event"] == "handoff" and r["arm"] == "fresh"]
        keys = [(int(r["time_ms"]), r["vehicle"]) for r in handoffs]
        for r in handoffs:
            expected = "revoked" if int(r["vehicle"][1:]) % 10 == 0 else "accepted"
            if r["outcome"] != expected:
                raise ValueError("Unexpected outcome for a synthetic handoff")
    if keys != original or len(rows) != 250:
        raise ValueError("Wrong 30 s platoon schedule or arrival order")
    shifted = []
    for (arrival, car), row in zip(keys, rows):
        i = int(car[1:])
        if row.method != ("denied" if i % 10 == 0 else "resume"):
            raise ValueError("Admission mismatch")
        time = (arrival + 2000 * (i // size)) * MS
        shifted.append((time, car, row._replace(arrival_ns=time)))
    return [item[2] for item in sorted(shifted)]


def simulate(rows, slots, cost):
    """Waiting for metadata never permits a later request to bypass a prior one."""
    if slots < 0 or cost < 0:
        raise ValueError("Negative slot count or request time")
    free = 0
    available = [0] * slots
    times = []
    for row in rows:
        arrival = row.arrival_ns
        if slots:
            ready = max(arrival, available[0]) + cost
            heapq.heapreplace(available, ready)
            start = max(ready, free)
        else:
            start = max(arrival, free) + cost
        free = start + row.resume_ns
        if row.method != "denied":
            times.append(free - arrival)
    return times


def threshold(rows, target):
    """Smallest blocking cost per arrival where resumed p95 reaches fresh p95."""
    lo, hi = 0, target
    while lo < hi:
        mid = (lo + hi) // 2
        if p95(simulate(rows, 0, mid)) >= target:
            hi = mid
        else:
            lo = mid + 1
    return lo


def evaluate(root):
    for seed in SEEDS:
        for size in (25, 250):
            rows = schedule(root / f"seed-{seed}", seed, size)
            fresh = replay(rows, "fresh")
            ref = p95(fresh)
            bound = threshold(rows, ref)
            for cost in DELAY_MS:
                for slots in WIDTHS:
                    times = simulate(rows, slots, cost * MS)
                    if len(times) != 225 or len(fresh) != 225:
                        raise ValueError("Unexpected score denominator")
                    yield dict(seed=seed, burst=size, cost_ms=cost, slots=slots,
                               fresh_p95_ms=ref/MS, fresh_hits=sum(t<=DEADLINE for t in fresh),
                               resume_p95_ms=p95(times)/MS, resume_hits=sum(t<=DEADLINE for t in times),
                               blocking_crossover_ms=bound/MS)


def summarize(records):
    print("Medians across five seeds. Hits count accepted handoffs within 100 ms out of 225.")
    print("Slots=0 means blocking. Positive slots are parallel lookups with FIFO processing.")
    print("Burst  Read-ms  Slots  Fresh-p95  Hits  Resume-p95  Hits  Both-goals/seeds")
    for size in (25, 250):
        for cost in DELAY_MS:
            for slots in WIDTHS:
                if not cost and slots:
                    continue
                block = [r for r in records if (r["burst"],r["cost_ms"],r["slots"]) == (size,cost,slots)]
                def median(key):
                    return statistics.median(r[key] for r in block)
                wins = sum(r["resume_p95_ms"] < r["fresh_p95_ms"] and
                           r["resume_hits"] >= r["fresh_hits"] for r in block)
                print(f"{size:5} {cost:8} {slots:6} {median('fresh_p95_ms'):10.3f} "
                      f"{median('fresh_hits'):5} {median('resume_p95_ms'):11.3f} "
                      f"{median('resume_hits'):5} {wins:4}/5")
        bounds = [r["blocking_crossover_ms"] for r in records
                  if r["burst"]==size and r["cost_ms"]==r["slots"]==0]
        print(f"Blocking break-even (ms), median {statistics.median(bounds):.3f}, "
              f"range {min(bounds):.3f} to {max(bounds):.3f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--collect", type=Path, help="New private output folder for five native runs")
    source.add_argument("--read", type=Path, help="Reuse five completed run directories")
    parser.add_argument("--csv", type=Path, help="Optional new file for per-seed summaries")
    args = parser.parse_args()
    if args.collect:
        collect(args.collect)
    records = list(evaluate(args.collect or args.read))
    summarize(records)
    if args.csv:
        with args.csv.open("x", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=records[0].keys())
            writer.writeheader()
            writer.writerows(records)


if __name__ == "__main__":
    main()
