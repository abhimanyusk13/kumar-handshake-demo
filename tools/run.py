#!/usr/bin/env python3
"""Rebuild a paired measurement set. Invoked from the project root."""
import argparse
import csv
import hashlib
import io
import json
import platform
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable


def run(args, output=None):
    with (output.open("w") if output else io.StringIO()) as dest:
        result = subprocess.run(list(map(str, args)), check=True, cwd=ROOT,
                                stdout=dest if output else None, stderr=subprocess.PIPE, text=True)
        if result.stderr:
            print(result.stderr.strip(), file=sys.stderr)
        return result.stderr.strip()


def table(path):
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def write(path, rows):
    with path.open("w", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def describe(name, data):
    xs = sorted(data)
    return dict(metric=name, n=len(xs), mean_ms=round(statistics.mean(xs), 6),
                **{f"p{p}_ms": round(xs[(len(xs)*p-1)//100], 6) for p in (50, 95, 99)})


def summarize(out, trace, profile, simulated):
    rows = table(profile)
    fields = ("time_ms","vehicle","rsu","event")
    if [[r[k] for k in fields] for r in rows] != [list(r.values()) for r in table(trace)]:
        raise ValueError("incomplete profile or trace mismatch")
    def combined(row, prefix=""):
        return sum(float(row[prefix+k]) for k in ("v1_ms","r2_ms","v3_ms","r4_ms"))
    if not rows or any(r["handshake_bytes"] != "8008" or r["report_bytes"] != "2588" or
                       abs(combined(r)-float(r["vehicle_ms"])-float(r["rsu_ms"])) > 1e-6
                       for r in rows):
        raise ValueError("invalid measurements")
    summary = [describe("baseline_handshake_cpu", [combined(r,"base_") for r in rows]),
               describe("signed_handshake_cpu",[combined(r) for r in rows])]
    for key in ("vehicle_ms","rsu_ms","sign_ms","verify_ms","auth_log_ms","ledger_ms"):
        summary.append(describe("signed_"+key[:-3]+"_cpu", [float(r[key]) for r in rows]))
    if simulated:
        for mode in ("baseline","signed"):
            for paired in (False,True):
                suffix = "paired" if paired else "transport"
                attribute = "completion_ms" if paired else "transport_ms"
                sample = table(out / f"{mode}_{suffix}.csv")
                if len(sample) != len(rows):
                    raise ValueError("unexpected ns-3 attempt count")
                ok = [float(r[attribute]) for r in sample if r["delivered"]=="1"]
                if ok:
                    summary.append(describe(f"{mode}_{suffix}",ok))
    write(out/"summary.csv",summary)
    print((out/"summary.csv").read_text())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path, help="fresh output directory")
    src=p.add_mutually_exclusive_group()
    src.add_argument("--traci", action="store_true", help="regenerate built-in SUMO corridor")
    src.add_argument("--trace", type=Path, help="local CSV in trace format")
    p.add_argument("--ns3", action="store_true", help="enable packet replay")
    p.add_argument("--seed",type=int,default=7)
    args=p.parse_args()
    out=args.out.resolve()
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        p.error("choose a new output directory to preserve earlier runs")
    out.mkdir(parents=True,exist_ok=True)
    trace=out/"events.csv"
    if args.traci:
        run([PYTHON,"tools/mobility.py","--traci","--vehicles",100,"--seed",args.seed,"--output",trace])
    else:
        shutil.copyfile(args.trace.resolve() if args.trace else ROOT/"scenarios/corridor.csv",trace)
    profile=out/"profile.csv"
    run(["bin/primitives"],out/"primitives.csv")
    info=run(["bin/lab","--trace",trace],profile)
    run([PYTHON,"tools/queues.py","--trace",trace,"--profile",profile,"--output",out/"policies.csv",
         "--seed",args.seed])
    network=[]
    if args.ns3:
        for mode in ("baseline","signed"):
            for paired in (False,True):
                suffix="paired" if paired else "transport"
                cmd=["bin/ns3-replay",trace,mode]+([profile] if paired else [])
                output=run(cmd, out/f"{mode}_{suffix}.csv")
                network.append(suffix+" "+output)
        (out/"network.txt").write_text("\n".join(network)+"\n")
    summarize(out,trace,profile,args.ns3)
    meta=dict(architecture=platform.machine(), system=platform.system(),python=platform.python_version(),
              source="TraCI" if args.traci else ("external" if args.trace else "bundled"),
              trace_sha256=hashlib.sha256(trace.read_bytes()).hexdigest(),
              scenario_seed=args.seed,crypto_randomness="fresh OpenSSL input per endpoint, per trial",
              warmup_handshakes_per_mode=16,replay=info,ns3=args.ns3)
    (out/"manifest.json").write_text(json.dumps(meta,indent=2)+"\n")


if __name__=="__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(e.stderr or str(e))
