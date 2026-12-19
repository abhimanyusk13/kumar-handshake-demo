"""Estimate the R1 handoff budget using paired contacts from the extended lab.

Examples (Python 3.9+, standard library only)

    python3 experiments/handoff_budget.py --lab /path/to/kumar-lab-extended
    python3 experiments/handoff_budget.py --run /path/to/mac-handoff --deadline-ms 100
    python3 experiments/handoff_budget.py --lab "$LAB" --export /tmp/handoffs.csv
    python3 experiments/handoff_budget.py --input /tmp/handoffs.csv

The default reads results/continuity/{corridor,platoon-25,platoon-250} under
--lab. Repeat --run for custom study folders containing contacts.csv.
The optional CSV export excludes identifiers. Keep personal measurements private.

A fixed additional cost is hypothetical, charged only to successful resumptions.
Blocking starts retrieval at the head of the FIFO. Overlap starts retrieval on
arrival with unlimited concurrency and preserves FIFO service order. Both keep
the recorded decisions, service times and revocation checks unchanged. Neither
simulates a radio, transfer failures, expiry changes or a deployed context store.
"""
import argparse
import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import NamedTuple

MS = 1_000_000  # nanoseconds
STUDIES = ("corridor", "platoon-25", "platoon-250")


class Contact(NamedTuple):
    arrival_ns: int
    fresh_ns: int
    resume_ns: int
    method: str  # method in the resumption arm. Denials still use the station.


def ns(ms):
    value = Decimal(ms) * MS
    if not value.is_finite() or value < 0 or value != int(value):
        raise ValueError("Expected nonnegative milliseconds at nanosecond precision")
    return int(value)


def extract(folder):
    """Pair on event order as well as ID. Never sort away arrival ties."""
    if (folder / "INCOMPLETE").exists():
        raise ValueError(f"Unfinished run in {folder}")
    arms = {"fresh": [], "resume": []}
    with (folder / "contacts.csv").open(newline="") as source:
        for r in csv.DictReader(source):
            if r["event"] == "handoff":
                if r["rsu"] != "R1":
                    raise ValueError("Expected a two-station R1 handoff")
                arms[r["arm"]].append(r)
    if len(arms["fresh"]) != len(arms["resume"]):
        raise ValueError("Unequal arm lengths")
    rows = []
    for f, r in zip(arms["fresh"], arms["resume"]):
        if any(f[k] != r[k] for k in ("vehicle", "time_ms", "outcome")):
            raise ValueError("Unpaired rows or different admission decisions")
        if f["outcome"] == "accepted":
            if f["method"] != "full" or r["method"] not in ("full", "resume"):
                raise ValueError("Unexpected accepted handoff method")
            method = r["method"]
        elif f["outcome"] in ("revoked", "no_join", "recovery_failed"):
            method = "denied"
        else:
            raise ValueError("Unknown handoff outcome")
        rows.append(Contact(ns(f["time_ms"]), ns(f["host_service_ms"]),
                            ns(r["host_service_ms"]), method))
    return rows


def validate(rows):
    if not any(row.method != "denied" for row in rows):
        raise ValueError("No accepted handoffs")
    last = 0
    for row in rows:
        if (row.arrival_ns < last or min(row.fresh_ns, row.resume_ns) < 0
                or row.method not in ("resume", "full", "denied")):
            raise ValueError("Invalid or unordered handoffs")
        last = row.arrival_ns


def replay(rows, mode, extra=0):
    """Return accepted completion times in nanoseconds, in original order."""
    if mode not in ("fresh", "blocking", "overlap") or extra < 0:
        raise ValueError("Invalid replay mode or cost")
    free = 0
    times = []
    for t, fresh, resume, method in rows:
        delay = extra if method == "resume" else 0
        if mode == "fresh":
            free = max(t, free) + fresh
        elif mode == "blocking":
            free = max(t, free) + delay + resume
        else:
            free = max(t + delay, free) + resume
        if method != "denied":
            times.append(free - t)
    return times


def p95(times):
    return sorted(times)[(95 * len(times) - 1) // 100]


def crossover(rows, mode, target):
    """First integer nanosecond where p95 is at least the fresh p95."""
    def catches_up(cost):
        return p95(replay(rows, mode, cost)) >= target

    # Both FIFO recurrences are monotone. At this bound every completion
    # from the first delayed job onward reaches or exceeds the target.
    low, high = 0, rows[-1].arrival_ns - rows[0].arrival_ns + target
    if not catches_up(high):
        return None
    while low < high:
        mid = (low + high) // 2
        if catches_up(mid):
            high = mid
        else:
            low = mid + 1
    return low


def report(name, rows, deadline):
    validate(rows)
    fresh = replay(rows, "fresh")
    rank = (95 * len(fresh) + 99) // 100
    resumed = sum(row.method == "resume" for row in rows)
    print(f"\n{name}   {len(rows)} arrivals   {len(fresh)} accepted   "
          f"{resumed} resumed   p95 rank {rank}")
    print("Mode         0 ms p95 / met     +1 ms p95 / met     +2 ms p95 / met    Break-even ms")

    def cell(times):
        count = sum(t <= deadline for t in times)
        return f"{p95(times) / MS:9.3f} / {count:<7d}"

    print(f"{'Fresh':<10}{cell(fresh)}")
    for mode in ("blocking", "overlap"):
        limit = crossover(rows, mode, p95(fresh))
        label = "never" if limit is None else f"{limit / MS:.6f}"
        cells = "".join(cell(replay(rows, mode, extra * MS)) for extra in range(3))
        print(f"{mode.capitalize():<10}{cells}{label}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = parser.add_mutually_exclusive_group()
    src.add_argument("--lab", type=Path, default=Path("lab"))
    src.add_argument("--run", type=Path, action="append")
    src.add_argument("--input", type=Path)
    parser.add_argument("--export", type=Path, help="Create a new private CSV without vehicle IDs")
    parser.add_argument("--deadline-ms", default="100")
    args = parser.parse_args()
    data = {}
    try:
        deadline = ns(args.deadline_ms)
        if args.input:
            with args.input.open(newline="") as source:
                for r in csv.DictReader(source):
                    values = [int(r[k]) for k in Contact._fields[:3]]
                    data.setdefault(r["study"], []).append(Contact(*values, r["method"]))
        else:
            for folder in args.run or [args.lab / "results" / "continuity" / name for name in STUDIES]:
                if folder.name in data:
                    raise ValueError("Use distinct run directory names")
                data[folder.name] = extract(folder)
        if not data:
            raise ValueError("Empty input")
        print(f"Each cell gives p95 in ms and accepted handoffs within {deadline/MS:g} ms.")
        print("Break-even is the first added cost at which resumption p95 reaches fresh p95.")
        for name, rows in data.items():
            report(name, rows, deadline)
        if args.export:
            with args.export.open("x", newline="") as out:
                writer = csv.writer(out)
                writer.writerow(("study", *Contact._fields))
                for name, rows in data.items():
                    writer.writerows((name, *row) for row in rows)
    except (ValueError, InvalidOperation, OSError, KeyError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
