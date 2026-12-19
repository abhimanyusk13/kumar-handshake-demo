"""Check recorded outcomes and timing summaries independently of the simulation driver."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import statistics
import roadside


def rows(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def verify(path):
    require(not (path/"INCOMPLETE").exists(), "incomplete run")
    cfg=json.loads((path/"manifest.json").read_text())
    trace=path/"events.csv"
    require(hashlib.sha256(trace.read_bytes()).hexdigest()==cfg["trace_sha256"],"trace digest")
    events=rows(trace)
    names=sorted({r["vehicle"] for r in events},key=lambda x:int(x[1:]))
    revoked=set(names[::cfg["revoke_every"]]) if cfg["revoke_every"] else set()
    require(len(names)==cfg["vehicles"],"vehicle count")
    contacts=rows(path/"contacts.csv")
    summaries=rows(path/"summary.csv")
    reads=rows(path/"recovery.csv")
    probes=rows(path/"revocation.csv")
    require(sorted(r["arm"] for r in summaries)==["fresh","resume"],"missing study arm")
    for summary in summaries:
        name=summary["arm"]
        samples=[r for r in contacts if r["arm"]==name]
        all_events=sorted(tuple(r[k] for k in ("time_ms","vehicle","rsu","event")) for r in events)
        require(sorted(tuple(r[k] for k in ("time_ms","vehicle","rsu","event")) for r in samples)==all_events,
                "events missing or duplicated")
        recovered={(r["device"],r["sample"]):int(r["recovered"]) for r in reads if r["arm"]==name}
        require(len(recovered)==2*(len(names)+2),"credential result count")
        positions={name:0.0 for name in ("R0","R1")}
        joins={}
        handoffs=[]
        for r in samples:
            phase,car,unit=r["event"],r["vehicle"],r["rsu"]
            t=int(r["time_ms"])
            wait=max(0.0,positions[unit]-t)
            completion=wait+float(r["host_service_ms"])
            require(abs(wait-float(r["modeled_queue_ms"]))<1e-7 and
                    abs(completion-float(r["modeled_completion_ms"]))<1e-7,"queue replay")
            positions[unit]=t+completion
            if phase=="handoff" and car in revoked:
                expected="revoked"
            elif not recovered[car,phase] or not recovered[unit,phase]:
                expected="recovery_failed"
            elif phase=="handoff" and car not in joins:
                expected="no_join"
            else:
                expected="accepted"
            require(r["outcome"]==expected,"wrong access decision")
            if expected=="accepted":
                method="resume" if phase=="handoff" and name=="resume" and t-joins[car]<cfg["ttl_ms"] else "full"
                require(r["method"]==method and float(r["crypto_cpu_ms"])>0 and int(r["payload_bytes"])>0,
                        "handoff method or CPU count")
                require(int(r["within_deadline"])==int(completion<=cfg["deadline_ms"]),"deadline accounting")
                if phase=="join":
                    joins[car]=t
                else:
                    handoffs.append(r)
        require(int(summary["accepted"])==len(handoffs) and int(summary["refused_revoked"])==len(revoked),
                "denominator mismatch")
        require(int(summary["deadline_met"])==sum(int(r["within_deadline"]) for r in handoffs),"deadline summary")
        if handoffs:
            cpu=[float(r["crypto_cpu_ms"]) for r in handoffs]
            require(abs(statistics.median(cpu)-float(summary["median_cpu_ms"]))<1e-8,"CPU median")
            for field in ("host_service_ms","modeled_completion_ms"):
                values=sorted(float(r[field]) for r in handoffs)
                require(abs(values[math.ceil(.95*len(values))-1]-float(summary["p95_"+field]))<1e-7,"p95")
        observed=[r for r in probes if r["arm"]==name]
        require(len(observed)==len(revoked) and {r["vehicle"] for r in observed}==revoked,"missing revocation probes")
        require(all(float(r["visibility_probe_ms"])>=0 for r in observed),"probe clock")
        db=path/f"{name}.sqlite"
        count=roadside.verify(db)
        require(count==int(summary["ledger_records"])==len(names)+len(revoked)+len(joins)+len(handoffs),"audit total")
        with sqlite3.connect(f"file:{db.resolve()}?mode=ro",uri=True) as conn:
            require(conn.execute("SELECT COUNT(*) FROM vehicles WHERE revoked=1").fetchone()[0]==len(revoked),
                    "persistent revocation state")
    print(f"{path}: verified two arms, {len(events)} contacts per arm, both audit chains and timing summaries.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path,nargs="+")
    for path in parser.parse_args().run:
        verify(path)
