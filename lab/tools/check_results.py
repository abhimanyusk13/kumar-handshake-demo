#!/usr/bin/env python3
"""Check the saved experiment and summarize the transport-only sensitivity run."""
import csv
from itertools import groupby
from pathlib import Path
from statistics import mean
import hashlib
import json
import math
import sys


def rows(path):
    with path.open(newline="") as src:
        return list(csv.DictReader(src))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def p95(values):
    v=sorted(values)
    return v[(len(v)*95-1)//100]


def check_run(folder):
    meta=json.loads((folder/"manifest.json").read_text())
    check(hashlib.sha256((folder/"events.csv").read_bytes()).hexdigest()==meta["trace_sha256"],"trace checksum")
    events=rows(folder/"events.csv")
    service=rows(folder/"profile.csv")
    check(len(events)==len(service)>0,"trace size")
    summary={row["metric"]:row for row in rows(folder/"summary.csv")}
    def same(r,event):
        return all(r[k]==v for k,v in event.items())
    for e,r in zip(events,service):
        check(same(r,e),"input order")
        check(r["handshake_bytes"]=="8008" and r["report_bytes"]=="2588","payload size")
        for k in r:
            if k.endswith('_ms'):
                check(math.isfinite(float(r[k])) and float(r[k])>=0,"invalid measurement")
        for role,a,b in [("vehicle","v1","v3"),("rsu","r2","r4")]:
            check(abs(float(r[role+"_ms"])-float(r[a+"_ms"])-float(r[b+"_ms"]))<1e-6,"timing decomposition")
    for mode in ("baseline","signed"):
        prefix="base_" if mode=="baseline" else ""
        demand=[sum(float(r[prefix+k+"_ms"]) for k in ("v1","r2","v3","r4")) for r in service]
        check(abs(p95(demand)-float(summary[mode+"_handshake_cpu"]["p95_ms"]))<1e-6,"CPU p95")
        if not meta["ns3"]:
            continue
        for typ in ("paired","transport"):
            key=mode+"_"+typ
            samples=rows(folder/(key+".csv"))
            check(len(samples)==len(events),"attempt count")
            latency=[]
            for r,e,cpu in zip(samples,events,demand):
                check(same(r,e) and r["mode"]==mode,"network order")
                if r["delivered"]=="0":
                    check(not r["transport_ms"],"loss with latency")
                    continue
                check(r["received_messages"]=="3" and r["delivered"]=="1","delivery state")
                if typ=="paired":
                    check(abs(float(r["compute_ms"])-cpu)<3e-6,"paired CPU cost")
                    total=sum(float(r[k]) for k in ("compute_ms","transport_ms","rsu_queue_ms","vehicle_queue_ms"))
                    check(abs(total-float(r["completion_ms"]))<3e-6,"paired elapsed time")
                latency.append(float(r["completion_ms" if typ=="paired" else "transport_ms"]))
            if latency:
                check(abs(p95(latency)-float(summary[key]["p95_ms"]))<1e-6 and
                      len(latency)==int(summary[key]["n"]),"network summary")
    print(f"Validated {len(events)} paired inputs and measurement summaries.")


def check_queues(path):
    key=lambda r: (r.get("vehicles"),r.get("burst_size"),r["seed"])
    data=rows(path)
    for _,group in groupby(data,key):
        g=list(group)
        check([r["policy"] for r in g]==["local","edge","adaptive"],"routing policy order")
        for r in g:
            total=float(r["cpu_ms_per_report"])
            expected=float(g[0]["cpu_ms_per_report"])+int(r["offloaded"])*float(r["forward_ms"])/int(r["completed_reports"])
            check(abs(total-expected)<1e-7,"CPU conservation")
            check(int(r["completed_reports"])==int(r["handshakes"])*int(r["reports"]),"completion count")
    print(f"Validated {len(data)} queue outcomes.")


def check_transport(path):
    data=rows(path)
    check(all(int(r["attempts"])==2*int(r["vehicles"]) and 0<=int(r["delivered"])<=int(r["attempts"]) for r in data),"attempts")
    print("Burst   Baseline delivery   Signed delivery   Mean signed p95 (ms)")
    for b in (25,50,100,150,250,500):
        group=[r for r in data if r["vehicles"]=="1000" and int(r["burst_size"])==b]
        rates=[]
        for mode in ("baseline","signed"):
            subset=[r for r in group if r["mode"]==mode]
            check(len(subset)==5 and {int(r["arrival_seed"]) for r in subset}=={7,17,29,43,71},"sensitivity coverage")
            rates.append(sum(int(r["delivered"]) for r in subset)/10000)
        print(f'{b:5d}   {rates[0]:17.2%}   {rates[1]:15.2%}   {mean(float(r["p95_ms"]) for r in subset):20.3f}')


if __name__=="__main__":
    path=Path(sys.argv[1] if len(sys.argv)>1 else "results/paired")
    check_run(path)
    check_queues(path/"policies.csv")
    scale=Path(sys.argv[2] if len(sys.argv)>2 else "results/sweep")
    if scale.is_dir():
        check_queues(scale/"queue_sweep.csv")
        if (scale/"transport_sweep.csv").exists():
            check_transport(scale/"transport_sweep.csv")
