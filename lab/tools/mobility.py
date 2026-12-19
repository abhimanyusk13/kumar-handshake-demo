#!/usr/bin/env python3
"""Emit a sorted join/handoff CSV from synthetic arrivals or SUMO FCD XML."""
import argparse
import csv
import math
import random
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path


def departures(count, seed, burst_size=25):
    """Requested entry times. SUMO may delay actual vehicle insertion."""
    if count < 1 or burst_size < 1:
        raise ValueError("vehicle count and burst size must be positive")
    rng = random.Random(seed)
    return sorted((2000 * (i // burst_size) + rng.randrange(25), i) for i in range(count))


def synthetic(count, seed, burst_size=25):
    """A repeatable load generator with no car-following or radio model."""
    speeds = random.Random(seed ^ 0x5A17)
    rows = []
    for entry, i in departures(count, seed, burst_size):
        travel_ms = round(500_000 / speeds.uniform(12, 20))
        rows.append((entry, i, "R0", "join"))
        rows.append((entry + travel_ms, i, "R1", "handoff"))
    return sorted(rows)


def transitions(steps, split_x):
    """Renumber vehicles at first sight. Sort simultaneous entries by source ID."""
    if not math.isfinite(split_x):
        raise ValueError("split coordinate must be finite")
    states, rows = {}, []
    previous = -1
    for ms, positions in steps:
        if ms <= previous:
            raise ValueError("timestep times must increase in whole milliseconds")
        previous = ms
        seen = set()
        for name, x in sorted(positions):
            if not name.strip() or not math.isfinite(x) or name in seen:
                raise ValueError(f"invalid or duplicate vehicle at {ms} ms")
            seen.add(name)
            i, old = states.get(name, (len(states), None))
            rsu = "R0" if x < split_x else "R1"
            if old != rsu:
                rows.append((ms, i, rsu, "join" if old is None else "handoff"))
                states[name] = (i, rsu)
    if not rows:
        raise ValueError("trace contains no vehicles")
    return sorted(rows)


def fcd_steps(source):
    """Stream a SUMO floating car data file with Cartesian x coordinates."""
    parser = ET.iterparse(source, events=("start", "end"))
    _, root = next(parser)
    if root.tag != "fcd-export":
        raise ValueError("expected SUMO <fcd-export> XML")
    for event, step in parser:
        if event != "end" or step.tag != "timestep":
            continue
        seconds = Decimal(step.get("time", "NaN"))
        if not seconds.is_finite() or seconds < 0:
            raise ValueError("expected finite, nonnegative simulation seconds")
        ms = int((seconds * 1000).to_integral_value(rounding=ROUND_HALF_UP))
        yield ms, [(car.get("id", ""), float(car.get("x", "nan")))
                   for car in step.findall("vehicle")]
        root.clear()  # Discard processed time steps and their vehicle positions.


def read_fcd(source, split_x=500.0):
    return transitions(fcd_steps(source), split_x)


def live_trace(command):
    try:
        import traci
    except ImportError as exc:
        raise ValueError("--traci requires the SUMO traci Python module") from exc

    def steps():
        position = traci.constants.VAR_POSITION
        while traci.simulation.getMinExpectedNumber() > 0:
            # SUMO labels FCD samples with the beginning of the executed step.
            ms = round(1000 * traci.simulation.getTime())
            traci.simulationStep()
            for vehicle in traci.simulation.getDepartedIDList():
                traci.vehicle.subscribe(vehicle, [position])
            yield ms, [(name, data[position][0])
                       for name, data in traci.vehicle.getAllSubscriptionResults().items()]

    traci.start(command)
    try:
        return transitions(steps(), 500.0)
    finally:
        traci.close()


def sumo_trace(count, seed, burst_size=25, live=False):
    if not all(shutil.which(exe) for exe in ("netconvert", "sumo")):
        raise ValueError("SUMO modes require netconvert and sumo on PATH")
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        (tmp / "road.nod.xml").write_text(
            '<nodes><node id="A" x="0" y="0"/><node id="B" x="1000" y="0"/></nodes>')
        (tmp / "road.edg.xml").write_text(
            '<edges><edge id="AB" from="A" to="B" numLanes="2" speed="20"/></edges>')
        with (tmp / "cars.rou.xml").open("w") as out:
            print('<routes><route id="east" edges="AB"/>', file=out)
            for ms, i in departures(count, seed, burst_size):
                print(f'<vehicle id="v{i}" route="east" depart="{ms / 1000:.3f}" '
                      'departLane="free" departSpeed="max"/>', file=out)
            print('</routes>', file=out)
        subprocess.run(["netconvert", "--node-files", "road.nod.xml", "--edge-files",
                        "road.edg.xml", "--output-file", "road.net.xml"], cwd=tmp, check=True)
        command = ["sumo", "--net-file", str(tmp / "road.net.xml"),
                   "--route-files", str(tmp / "cars.rou.xml"), "--seed", str(seed),
                   "--step-length", "0.5", "--precision", "7", "--no-step-log", "true"]
        if live:
            rows = live_trace(command)
        else:
            subprocess.run(command + ["--fcd-output", str(tmp / "cars.xml")], check=True)
            rows = read_fcd(tmp / "cars.xml")
        if sum(row[3] == "join" for row in rows) != count or len(rows) != 2 * count:
            raise ValueError("incomplete SUMO corridor crossing")
        return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vehicles", type=int, default=100)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--burst-size", type=int, default=25, help="requested arrivals every 2 s")
    parser.add_argument("--output", type=Path, required=True)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--sumo", action="store_true", help="run SUMO on the small built-in road")
    source.add_argument("--traci", action="store_true", help="use live TraCI on the same SUMO road")
    source.add_argument("--fcd", type=Path, help="import an existing SUMO FCD XML file")
    parser.add_argument("--split-x", type=float, help="R0/R1 boundary in meters for --fcd (default 500)")
    args = parser.parse_args()
    if args.split_x is not None and args.fcd is None:
        parser.error("--split-x applies only to --fcd")
    if args.vehicles < 1 or args.burst_size < 1 or not 0 <= args.seed < 2**31:
        parser.error("use positive counts and a seed between 0 and 2147483647")
    try:
        if args.fcd:
            if args.fcd.resolve() == args.output.resolve():
                parser.error("use a different filename for the CSV and FCD")
            rows = read_fcd(args.fcd, 500.0 if args.split_x is None else args.split_x)
        elif args.sumo or args.traci:
            rows = sumo_trace(args.vehicles, args.seed, args.burst_size, live=args.traci)
        else:
            rows = synthetic(args.vehicles, args.seed, args.burst_size)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", newline="", encoding="utf-8") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(["time_ms", "vehicle", "rsu", "event"])
            writer.writerows((ms, f"v{i}", rsu, event) for ms, i, rsu, event in rows)
    except (OSError, ValueError, InvalidOperation, ET.ParseError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
