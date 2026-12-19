#!/usr/bin/env python3
"""Replay measured CPU service times on a mobility trace under three policies."""
import argparse
from collections import defaultdict, deque
import csv
from dataclasses import asdict, dataclass
from heapq import heappop, heappush, heapreplace
import math
from pathlib import Path
import random
from typing import NamedTuple


class Transition(NamedTuple):
    time_ms: float
    vehicle: str
    rsu: str
    event: str


class Service(NamedTuple):
    vehicle_ms: float
    rsu_ms: float
    sign_ms: float
    verify_ms: float
    ledger_ms: float


@dataclass(frozen=True)
class Settings:
    reports: int = 1
    interval_ms: float = 100
    radio_ms: float = 0
    edge_oneway_ms: float = 0.25
    forward_ms: float = 0.01
    edge_workers: int = 2
    local_threshold: int = 4
    edge_limit: int = 32
    deadline_ms: float = 10

    def check(self):
        for name, value in asdict(self).items():
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and nonnegative")
            if name in ("reports", "edge_workers", "local_threshold", "edge_limit"):
                if type(value) is not int or value < 1:
                    raise ValueError(f"{name} must be a positive integer")


def duration(raw):
    value = float(raw)
    if not math.isfinite(value) or value < 0:
        raise ValueError("expected finite nonnegative milliseconds")
    return value


def read_rows(path, fields):
    with path.open(newline="", encoding="utf-8-sig") as source:
        data = csv.DictReader(source)
        if not set(fields).issubset(data.fieldnames or ()):
            raise ValueError(f"{path} requires these columns: {', '.join(fields)}")
        for row in data:
            if None in row or not all((row[f] or "").strip() for f in fields):
                raise ValueError(f"bad CSV row in {path} at line {data.line_num}")
            yield row


def transition(row):
    return Transition(duration(row['time_ms']), row['vehicle'], row['rsu'], row['event'])


def workload(trace, profile, seed, resample=False):
    """Pair service draws before any routing decisions, preserving correlations."""
    arrivals, state = [], {}
    for row in read_rows(trace, Transition._fields):
        event = transition(row)
        if arrivals and event.time_ms < arrivals[-1].time_ms:
            raise ValueError("sort the trace by time_ms")
        old = state.get(event.vehicle)
        if event.event != ("join" if old is None else "handoff") or old == event.rsu:
            raise ValueError(f"invalid coverage transition for {event.vehicle}")
        state[event.vehicle] = event.rsu
        arrivals.append(event)
    measurements = []
    mismatch = False
    for i, row in enumerate(read_rows(profile, Service._fields)):
        measurements.append(Service(*(duration(row[f]) for f in Service._fields)))
        if not resample and i < len(arrivals) and set(Transition._fields).issubset(row):
            mismatch |= transition(row) != arrivals[i]
    if not arrivals or not measurements:
        raise ValueError("trace and profile must both have data rows")
    if not resample and len(measurements) == len(arrivals):
        if mismatch:
            raise ValueError("profile and trace identifiers differ in row order")
        return arrivals, measurements, "row_order"
    choose = random.Random(seed).choice
    return arrivals, [choose(measurements) for _ in arrivals], "resampled"


def p95(values):
    """Nearest-rank 95th percentile, in milliseconds."""
    values.sort()
    return values[(95*len(values) - 1)//100]


def offload(policy, busy, in_flight, cfg):
    # Only observable queue counts enter the decision. No job duration is given.
    return policy == "edge" or (policy == "adaptive" and
           busy >= cfg.local_threshold and in_flight < cfg.edge_limit)


def replay(arrivals, demands, policy, cfg):
    cfg.check()
    if policy not in ("local", "edge", "adaptive") or not arrivals or len(arrivals) != len(demands):
        raise ValueError("invalid policy or unpaired workloads")
    # Shared FIFO per RSU. Only its depth is visible to the adaptive policy.
    rsus = defaultdict(deque)
    vehicles = defaultdict(float)
    workers = [0.0] * cfg.edge_workers
    ledger_free = 0.0
    edge_pending = routed = late = 0
    vehicle_cpu = rsu_cpu = edge_cpu = ledger_cpu = 0.0
    handshake, report, verification, lag = [], [], [], []

    # Events sort by time, phase, original trace row and report creation time.
    # A decision at time t releases the edge slot before subsequent routing at t.
    DECISION, CONTACT, AUTH, SIGN, ROUTE, EDGE = range(6)
    pending = []
    next_index = 0
    while next_index < len(arrivals) or pending:
        if next_index < len(arrivals) and (
            not pending or (arrivals[next_index].time_ms, CONTACT) < pending[0][:2]
        ):
            idx = next_index
            next_index += 1
            now, phase = arrivals[idx].time_ms, CONTACT
        else:
            now, phase, idx, created, received, remote = heappop(pending)
        item = arrivals[idx]
        s = demands[idx]
        if phase == CONTACT:
            end = max(now, vehicles[item.vehicle]) + s.vehicle_ms
            vehicles[item.vehicle] = end
            vehicle_cpu += s.vehicle_ms
            heappush(pending, (end+cfg.radio_ms, AUTH, idx, 0, 0, False))
        elif phase == SIGN:
            end = max(now, vehicles[item.vehicle]) + s.sign_ms
            vehicles[item.vehicle] = end
            vehicle_cpu += s.sign_ms
            heappush(pending, (end+cfg.radio_ms, ROUTE, idx, now, 0, False))
        elif phase == AUTH or phase == ROUTE:
            queue = rsus[item.rsu]
            while queue and queue[0] <= now:
                queue.popleft()
            start = queue[-1] if queue else now
            if phase == AUTH:
                end = start + s.rsu_ms
                queue.append(end)
                rsu_cpu += s.rsu_ms
                ready = end + 2*cfg.radio_ms
                handshake.append(ready - item.time_ms)
                for j in range(cfg.reports):
                    heappush(pending, (ready+j*cfg.interval_ms, SIGN, idx, 0, 0, False))
            else:
                remote = offload(policy, len(queue), edge_pending, cfg)
                cost = cfg.forward_ms if remote else s.verify_ms
                end = start + cost
                rsu_cpu += cost
                queue.append(end)
                if remote:
                    routed += 1
                    edge_pending += 1
                    heappush(pending, (end+cfg.edge_oneway_ms, EDGE, idx, created, now, True))
                else:
                    heappush(pending, (end, DECISION, idx, created, now, False))
        elif phase == EDGE:
            end = max(workers[0], now) + s.verify_ms
            heapreplace(workers, end)
            edge_cpu += s.verify_ms
            heappush(pending, (end+cfg.edge_oneway_ms, DECISION, idx, created, received, True))
        else:
            edge_pending -= int(remote)
            verification.append(now - received)
            report.append(now - created)
            late += int(now - created > cfg.deadline_ms)
            ledger_free = max(ledger_free, now) + s.ledger_ms
            ledger_cpu += s.ledger_ms
            lag.append(ledger_free - now)
    n = len(report)
    if edge_pending or n != len(arrivals)*cfg.reports or len(handshake) != len(arrivals):
        raise RuntimeError("unfinished work after queue drain")
    return dict(policy=policy, handshakes=len(handshake), completed_reports=n,
                offloaded=routed, late_fraction=late/n,
                p95_handshake_ms=p95(handshake), p95_verify_ms=p95(verification),
                p95_report_ms=p95(report), p95_ledger_lag_ms=p95(lag),
                cpu_ms_per_report=(vehicle_cpu+rsu_cpu+edge_cpu+ledger_cpu)/n,
                vehicle_cpu_ms_per_report=vehicle_cpu/n, rsu_cpu_ms_per_report=rsu_cpu/n,
                edge_cpu_ms_per_report=edge_cpu/n, ledger_cpu_ms_per_report=ledger_cpu/n)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("trace", "profile", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--resample", action="store_true",
                        help="bootstrap profile rows even for a trace of the same size")
    defaults = asdict(Settings())
    for name, value in defaults.items():
        kind = int if name in ("reports", "edge_workers", "local_threshold", "edge_limit") else float
        parser.add_argument("--"+name.replace("_", "-"), default=value, type=kind,
                            help=f"default {value}")
    args = parser.parse_args()
    if args.output.resolve() in (args.trace.resolve(), args.profile.resolve()):
        parser.error("choose an output file distinct from the two inputs")
    try:
        cfg = Settings(**{k: getattr(args, k) for k in defaults})
        cfg.check()
        arrivals, service, pairing = workload(args.trace, args.profile, args.seed, args.resample)
        rows = []
        for policy in ("local", "edge", "adaptive"):
            result = replay(arrivals, service, policy, cfg)
            result.update(pairing=pairing, seed=args.seed, **asdict(cfg))
            rows.append({k: round(v, 9) if isinstance(v, float) else v for k, v in result.items()})
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
