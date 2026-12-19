#!/usr/bin/env python3
"""Export the saved numeric lab results for the static site.

Run python3 tools/export_lab.py path/to/kumar-lab-extended from the demo repo.
No database, credential, native executable or lab source code is copied.
"""
import argparse
import csv
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from statistics import mean

OUTPUT = Path(__file__).resolve().parents[1] / 'docs/lab-data.js'
EVENT = 'time_ms vehicle rsu event'
PAIRED = 'completion_ms compute_ms transport_ms rsu_queue_ms vehicle_queue_ms delivered'
PROFILE = 'sign_ms verify_ms vehicle_ms rsu_ms ledger_ms auth_log_ms'
SUMMARY = 'metric n mean_ms p50_ms p95_ms p99_ms'
SCENARIO = 'vehicles burst_size arrival_seed'
TRANSPORT = SCENARIO + ' mode attempts delivered tx_frames tx_bytes p50_ms p95_ms p99_ms'
QUEUE = SCENARIO + ' policy completed_reports offloaded late_fraction p95_handshake_ms p95_report_ms p95_verify_ms'
POLICY = ('policy handshakes completed_reports offloaded late_fraction p95_handshake_ms p95_verify_ms '
          'p95_report_ms p95_ledger_lag_ms cpu_ms_per_report vehicle_cpu_ms_per_report rsu_cpu_ms_per_report '
          'edge_cpu_ms_per_report ledger_cpu_ms_per_report pairing seed reports interval_ms radio_ms '
          'edge_oneway_ms forward_ms edge_workers local_threshold edge_limit deadline_ms')
HANDOFF = ('arm handoffs accepted refused_revoked recovery_or_join_failures resumed deadline_met median_cpu_ms '
           'p95_host_service_ms p95_modeled_completion_ms p95_revocation_probe_ms ledger_records')
TEXT = {'vehicle', 'rsu', 'event', 'metric', 'mode', 'policy', 'pairing', 'arm'}


def check(condition, description):
    if not condition:
        raise ValueError(description)


def read(path, fields):
    def cast(key, value):
        if key in TEXT:
            check(value and value.replace('_', '').isalnum(), f'Bad label in {path}')
            return value
        n = int(value) if value.isdigit() else float(value)
        check(isfinite(n) and n >= 0, f'Bad {key} in {path}')
        return n

    with path.open(encoding='utf-8', newline='') as source:
        rows = [{k: cast(k, row[k]) for k in fields.split()} for row in csv.DictReader(source)]
    check(rows, f'No data in {path}')
    return rows


def project(row, fields):
    return [row[k] for k in fields.split()]


def verify_summary(summary, metric, samples):
    record, = [row for row in summary if row['metric'] == metric]
    samples = sorted(samples)
    size = len(samples)
    # The lab uses nearest-rank percentiles, even for p50.
    check(size == record['n'] and abs(mean(samples) - record['mean_ms']) < 1e-6, metric)
    for p in (50, 95, 99):
        check(abs(samples[(size * p - 1) // 100] - record[f'p{p}_ms']) < 1e-6, metric)


def export(root, count=100):
    folder = root / 'paired' if count==100 else root.parent/'run200'
    if count==100:
        manifest = json.loads((folder / 'manifest.json').read_text())
        check(sha256((folder/'events.csv').read_bytes()).hexdigest()==manifest['trace_sha256'],'Trace digest')
    else:
        check((folder/'replay.txt').read_text().strip() ==
              '200 vehicles, 400 signed handshakes, 400 verified reports, 800 audit records.', 'Replay')
    trace = folder / 'events.csv'
    events = read(trace, EVENT)
    check(len(events) == count*2 and sorted(r['time_ms'] for r in events) == [r['time_ms'] for r in events],
          'Expected ordered corridor contacts')
    for i in range(count):
        path = [(r['rsu'], r['event']) for r in events if r['vehicle'] == f'v{i}']
        check(path == [('R0', 'join'), ('R1', 'handoff')], f'Bad route for v{i}')

    def paired(file, fields):
        rows = read(folder / file, EVENT + ' ' + fields)
        check([project(r, EVENT) for r in rows] == [project(r, EVENT) for r in events], file)
        return rows

    profile = paired('profile.csv', PROFILE)
    summary = read(folder / 'summary.csv', SUMMARY)
    for field in PROFILE.split():
        verify_summary(summary, 'signed_' + field[:-3] + '_cpu', [r[field] for r in profile])
    samples = []
    for mode in ('baseline', 'signed'):
        rows = paired(mode + '_paired.csv', PAIRED + ' mode received_messages')
        for row, cpu in zip(rows, profile):
            check(row['mode'] == mode and row['delivered'] == 1 and row['received_messages'] == 3,
                  'Expected fully delivered paired run')
            total = sum(row[k] for k in ('compute_ms', 'transport_ms', 'rsu_queue_ms', 'vehicle_queue_ms'))
            check(abs(total - row['completion_ms']) < 3e-6, 'Paired elapsed time')
            if mode == 'signed':
                check(abs(cpu['vehicle_ms'] + cpu['rsu_ms'] - row['compute_ms']) < 3e-6, 'Endpoint CPU')
        verify_summary(summary, mode + '_handshake_cpu', [r['compute_ms'] for r in rows])
        verify_summary(summary, mode + '_paired', [r['completion_ms'] for r in rows])
        transport = paired(mode + '_transport.csv', 'mode transport_ms delivered')
        verify_summary(summary, mode + '_transport', [r['transport_ms'] for r in transport if r['delivered']])
        samples.append(rows)

    policies = read(folder / 'policies.csv', POLICY)
    transport = read(root / 'sweep/transport_sweep.csv', TRANSPORT)
    queue = read(root / 'sweep/queue_sweep.csv', QUEUE)
    cases = {(1000, b, s) for b in (25, 50, 100, 150, 250, 500) for s in (7, 17, 29, 43, 71)}
    cases.update((n, 25, 7) for n in (100, 10000, 100000))
    for rows, key, labels in [(transport, 'mode', ('baseline', 'signed')),
                              (queue, 'policy', ('local', 'edge', 'adaptive'))]:
        actual = [(tuple(project(r, SCENARIO)), r[key]) for r in rows]
        check(len(set(actual)) == len(rows) and set(actual) == {(c, k) for c in cases for k in labels},
              'Missing or duplicate sweep cases')
    for r in transport:
        check(r['delivered'] <= r['attempts'] == 2 * r['vehicles'], 'Transport deliveries')
    for r in queue + policies:
        check(r['late_fraction'] <= 1 and r['offloaded'] <= r['completed_reports'] == 2 * r.get('vehicles', count),
              'Report counts')

    def pack(rows, fields):
        return json.dumps([project(r, fields) for r in rows], separators=(',', ':'))

    def table(rows, fields):
        return f'table("{fields}",{pack(rows, fields)})'

    arms = []
    for name in ('corridor', 'platoon-25', 'platoon-250'):
        rows = read(root / 'continuity' / name / 'summary.csv', HANDOFF)
        check(sorted(r['arm'] for r in rows) == ['fresh', 'resume'], 'Expected two arms')
        for r in rows:
            check(r['deadline_met'] <= r['accepted'] and r['resumed'] <= r['accepted'] and
                  r['accepted'] + r['refused_revoked'] + r['recovery_or_join_failures'] == r['handoffs'],
                  'Handoff counts')
        arms.append(f'    "{name}": {table(rows, HANDOFF)}')

    study = ',\n'.join(arms)
    extra = (f'''transport: {table(transport, TRANSPORT)},
    queue: {table(queue, QUEUE)},
    continuity: {{
{study}
    }}''' if count==100 else '')
    return f'''// Generated by tools/export_lab.py from the extended lab's saved CSV results.
(() => {{
  function table(header, rows) {{
    const keys = header.split(" ");
    return rows.map(row => Object.fromEntries(keys.map((k, i) => [k, row[i]])));
  }}
  const events = {table(events, EVENT)};
  const baseline = {table(samples[0], PAIRED)};
  const signed = {table(samples[1], PAIRED)};
  window.{"LAB" if count==100 else "LAB200"} = {{
    events: events.map((e, i) => ({{...e, baseline: baseline[i], signed: signed[i]}})),
    profile: {table(profile, PROFILE)},
    summary: {table(summary, SUMMARY)},
    policies: {table(policies, POLICY)},
    {extra}
  }};
}})();
'''


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('lab', type=Path, help='Extracted kumar-lab-extended folder')
    args = parser.parse_args()
    js = export(args.lab / 'results')
    OUTPUT.write_text(js, encoding='utf-8')
    print(f'Exported {len(js)} bytes to {OUTPUT.name}.')
    if (args.lab/'run200/summary.csv').is_file():
        OUTPUT.with_name('run200.js').write_text(export(args.lab/'results',200), encoding='utf-8')
