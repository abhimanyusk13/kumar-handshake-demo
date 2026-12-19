#!/usr/bin/env python3
"""Build a separate SUMO scenario from a local Chennai Airport OSM XML extract."""
import argparse
import csv
import hashlib
import json
import random
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

if __package__:
    from .mobility import read_fcd
else:
    from mobility import read_fcd


def choose_route(source, net):
    """Select a connected passenger-car route near the two study anchors."""
    root = ET.parse(source).getroot()
    nodes = {n.attrib["id"]: (float(n.attrib["lon"]), float(n.attrib["lat"]))
             for n in root.findall("node")}
    public = set()
    for way in root.findall("way"):
        tags = {t.get("k"): t.get("v") for t in way.findall("tag")}
        if (tags.get("highway", "").split("_")[0] in {"motorway", "trunk", "primary", "secondary"}
                and all(tags.get(k) not in {"private", "no"} for k in ("access", "vehicle", "motor_vehicle"))):
            public.add(way.attrib["id"])
    edges = [e for e in net.getEdges() if e.allows("passenger")
             and e.getID().lstrip("-").split("#")[0] in public]
    allowed = {e.getID() for e in edges}

    def nearest(lon, lat, start):
        candidates = []
        for edge in edges:
            node = edge.getFromNode() if start else edge.getToNode()
            if node.getID() in nodes:
                x, y = nodes[node.getID()]
                d2 = (x - lon)**2 + (y - lat)**2
                if d2 < 0.005**2:
                    candidates.append((d2, edge.getID(), edge))
        return [e for _, _, e in sorted(candidates)[:16]]

    for a in nearest(80.159, 12.975, True):
        for b in nearest(80.175, 12.989, False):
            path, _ = net.getShortestPath(a, b, vClass="passenger", maxCost=4000)
            if path and all(e.getID() in allowed for e in path):
                split = (a.getFromNode().getCoord()[0] + b.getToNode().getCoord()[0]) / 2
                return [e.getID() for e in path], split
    raise ValueError("no connected major road at the anchors. Check map coverage and road tags")


def simulate(source, count, seed):
    import sumolib
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        subprocess.run(["netconvert", "--osm-files", str(source.resolve()), "--lefthand",
                        "--keep-edges.by-vclass", "passenger", "--output-file", "road.net.xml"],
                       cwd=tmp, check=True)
        net = sumolib.net.readNet(str(tmp / "road.net.xml"))
        route, split = choose_route(source, net)
        rng = random.Random(seed)
        routes = ET.Element("routes")
        ET.SubElement(routes, "route", id="trip", edges=" ".join(route))
        for i in range(count):
            ET.SubElement(routes, "vehicle", id=f"v{i}", route="trip", depart=f"{i + rng.random():.3f}",
                          departLane="free", departSpeed="max")
        ET.ElementTree(routes).write(tmp / "cars.rou.xml")
        subprocess.run(["sumo", "--net-file", "road.net.xml", "--route-files", "cars.rou.xml",
                        "--fcd-output", "cars.xml", "--step-length", "0.5", "--seed", str(seed),
                        "--no-step-log", "true", "--time-to-teleport", "-1",
                        "--end", str(600 + 10 * count)], cwd=tmp, check=True)
        rows = read_fcd(tmp / "cars.xml", split)
        if (sum(r[2:] == ("R0", "join") for r in rows) != count
                or len({i for _, i, r, e in rows if r == "R1" and e == "handoff"}) != count):
            raise ValueError("incomplete route crossings. Check route, departure queue and simulation horizon")
    version = subprocess.check_output(["sumo", "--version"], text=True).splitlines()[0]
    return rows, {"sumo_version": version, "osm_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                  "seed": seed, "vehicles": count, "edges": route, "split_x_m": split,
                  "step_s": 0.5, "demand": "synthetic", "rsu_positions": "synthetic",
                  "attribution": "© OpenStreetMap contributors, ODbL https://www.openstreetmap.org/copyright"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--vehicles", type=int, default=100)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    metadata = Path(str(args.output) + ".json")
    if args.vehicles < 1 or not 0 <= args.seed < 2**31:
        parser.error("expected at least one vehicle and a nonnegative signed 32-bit seed")
    if args.osm.resolve() in (args.output.resolve(), metadata.resolve()):
        parser.error("the output cannot replace the OSM input")
    try:
        rows, manifest = simulate(args.osm, args.vehicles, args.seed)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", newline="", encoding="utf-8") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(["time_ms", "vehicle", "rsu", "event"])
            writer.writerows((ms, f"v{i}", rsu, e) for ms, i, rsu, e in rows)
        metadata.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    except (OSError, ImportError, ValueError, subprocess.CalledProcessError, ET.ParseError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
