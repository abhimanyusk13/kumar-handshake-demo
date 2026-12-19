#!/usr/bin/env python3
"""CPU queue and optional ns-3 transport stress tests. No claim of real road demand."""
import argparse
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

from run import ROOT, table, write


def execute(args, profile, folder, writer):
    n, burst, seed = args
    trace=folder/"trace.csv"
    with trace.open("w",newline="") as f:
        out=csv.writer(f,lineterminator="\n")
        out.writerow(("time_ms","vehicle","rsu","event"))
        from mobility import synthetic
        out.writerows((ms,f"v{i}",r,e) for ms,i,r,e in synthetic(n,seed,burst))
    metadata={"vehicles":n,"burst_size":burst,"arrival_seed":seed}
    results=folder/"queues.csv"
    subprocess.run([sys.executable,"tools/queues.py","--trace",trace,"--profile",profile,
                    "--output",results,"--resample","--seed",str(seed)],cwd=ROOT,check=True)
    policies=[{**metadata,**r} for r in table(results)]
    if any(int(row["completed_reports"])!=2*n for row in policies):
        raise ValueError("queue drain incomplete")
    network=[]
    if writer:
        for mode in ("baseline","signed"):
            proc=subprocess.run(["bin/ns3-replay",trace,mode],cwd=ROOT,check=True,
                                stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True)
            stats=dict(v.split("=",1) for v in proc.stderr.splitlines()[-1].split())
            if int(stats["attempts"])!=2*n:
                raise ValueError("frame run incomplete")
            network.append({**metadata,**stats})
    return policies,network


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profile",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--ns3",action="store_true")
    p.add_argument("--quick",action="store_true",help="skip the 10k and 100k workloads")
    args=p.parse_args()
    root=args.out.resolve()
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        p.error("choose a new output directory")
    root.mkdir(parents=True,exist_ok=True)
    size=[100,1000] if args.quick else [100,1000,10000,100000]
    cases=[(n,25,7) for n in size]
    cases+=[(1000,b,s) for b in (25,50,100,150,250,500) for s in (7,17,29,43,71)
            if (b,s)!=(25,7)]
    cpu,network=[],[]
    with tempfile.TemporaryDirectory() as tmp:
        for case in cases:
            print("vehicles %d, burst %d, seed %d"%case,flush=True)
            a,b=execute(case,args.profile.resolve(),Path(tmp),args.ns3)
            cpu.extend(a)
            network.extend(b)
    write(root/"queue_sweep.csv",cpu)
    if args.ns3:
        write(root/"transport_sweep.csv",network)


if __name__=="__main__":
    main()
