"""Exercise the full native simulation locally without a server or a tunnel."""
import argparse
from contextlib import closing
from pathlib import Path
from time import monotonic

from engine import frames


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(lab, worker):
    print("Testing SUMO, native handshakes, reports and ns-3 without pacing…", flush=True)
    started = monotonic()
    route = {}
    tick, count, done = 0, 0, False
    with closing(frames(lab, worker)) as source:
        for ms, cars, contacts, final in source:
            check(not done and ms == tick * 500, "Missing or unexpected frame")
            tick += 1
            expected = []
            for car, x, lane in cars:
                check(0 <= car < 200 and 0 <= x <= 1000 and lane in (0, 1), "Invalid dot")
                station = int(x >= 500)
                if route.get(car) != station:
                    check(route.get(car, -1) + 1 == station, "Unexpected station transition")
                    route[car] = station
                    expected.append([car, station])
            check([c[:2] for c in contacts] == sorted(expected), "Contact and map mismatch")
            for _, _, cpu, signed_cpu, elapsed, signed_elapsed, audit in contacts:
                count += 1
                check(0 < cpu < elapsed < 500 and 0 < signed_cpu < signed_elapsed < 500,
                      "Invalid paired timing")
                check(audit == count * 2, "Audit mismatch")
            done = final
            check(not final or not (cars or contacts), "Run ended before corridor emptied")
    check(done and len(route) == 200 and count == 400, "Incomplete simulation")
    print(f"PASS · {len(route)} vehicles · {count} contacts per mode · "
          f"{count} verified reports · {count * 2} audit entries")
    print(f"SUMO, baseline, signed, ledger and ns-3 checks passed in "
          f"{monotonic() - started:.1f} s unpaced.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("--worker", type=Path)
    args = parser.parse_args()
    run(args.lab, args.worker or args.lab / "bin/live-worker")
