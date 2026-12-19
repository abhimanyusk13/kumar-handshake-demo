import csv
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools.queues import Settings, Service, Transition, replay, workload, offload


class QueueTests(unittest.TestCase):
    event = Transition(0, "v0", "R0", "join")
    cost = Service(2, 3, 1, 4, 8)

    def test_known_single_session(self):
        cfg = Settings(radio_ms=1, edge_oneway_ms=3, forward_ms=0.5, deadline_ms=6)
        local = replay([self.event], [self.cost], "local", cfg)
        edge = replay([self.event], [self.cost], "edge", cfg)
        self.assertEqual(local["p95_handshake_ms"], 8)
        self.assertEqual(local["p95_verify_ms"], 4)
        self.assertEqual(local["p95_report_ms"], 6)
        self.assertEqual(edge["p95_report_ms"], 12.5)
        self.assertEqual(local["p95_ledger_lag_ms"], 8)
        self.assertEqual(local["late_fraction"], 0)
        self.assertEqual(edge["late_fraction"], 1)
        self.assertEqual(local["cpu_ms_per_report"], 18)
        self.assertEqual(edge["cpu_ms_per_report"], 18.5)

    def test_shared_rsu_and_ledger(self):
        # Second handshake arrives while RSU verifies first report.
        arrivals = [self.event, Transition(3, 'v1', 'R0', 'join')]
        demand = Service(0, 1, 0, 5, 20)
        local = replay(arrivals, [demand]*2, "local", Settings())
        self.assertEqual(local["p95_handshake_ms"], 4)
        self.assertEqual(local["p95_report_ms"], 5)
        self.assertEqual(local["p95_ledger_lag_ms"], 34)

    def test_adaptive_counts_and_conservation(self):
        cfg = Settings(local_threshold=1, edge_limit=1, forward_ms=0.5)
        self.assertFalse(offload("adaptive", 0, 0, cfg))
        self.assertFalse(offload("adaptive", 2, 1, cfg))
        self.assertTrue(offload("adaptive", 2, 0, cfg))
        events = [Transition(0, f'v{i}', 'R0', 'join') for i in range(5)]
        demands = [self.cost]*5
        result = replay(events, demands, 'adaptive', cfg)
        self.assertEqual(result['offloaded'], 1)
        self.assertAlmostEqual(result['cpu_ms_per_report'], 18 + 0.5/5)
        result = replay(events, demands, 'edge', Settings(reports=3, forward_ms=0))
        self.assertEqual(result["completed_reports"], 15)
        self.assertAlmostEqual(result["cpu_ms_per_report"], 5/3 + 13)

    def test_edges_can_serve_two_reports_in_parallel(self):
        events = [self.event, Transition(0, 'v1', 'R1', 'join')]
        for workers, expected in [(1, 8), (2, 4)]:
            result = replay(events, [self.cost]*2, 'edge',
                            Settings(edge_workers=workers, forward_ms=0, edge_oneway_ms=0))
            self.assertEqual(result["p95_verify_ms"], expected)

    def test_cli_and_pairing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            t, p, out = root/'trace.csv', root/'measured.csv', root/'result.csv'
            t.write_text("time_ms,vehicle,rsu,event\n0,v0,R0,join\n20,v0,R1,handoff\n")
            profile = "vehicle_ms,rsu_ms,sign_ms,verify_ms,ledger_ms,other\n2,3,1,4,8,extra\n"
            p.write_text(profile)
            args = [sys.executable, "tools/queues.py", "--trace", str(t), "--profile", str(p),
                    "--output", str(out), "--seed", "7"]
            subprocess.run(args, check=True)
            with out.open() as stream:
                data = list(csv.DictReader(stream))
            self.assertEqual([r['policy'] for r in data], ['local','edge','adaptive'])
            self.assertTrue(all(r['pairing']=='resampled' for r in data))
            p.write_text(profile+'1,2,3,4,5,extra\n')
            self.assertEqual(workload(t, p, 7)[2], "row_order")
            self.assertEqual(workload(t, p, 7, True)[2], "resampled")
            p.write_text("time_ms,vehicle,rsu,event,vehicle_ms,rsu_ms,sign_ms,verify_ms,ledger_ms\n"
                         "0,v2,R0,join,1,2,3,4,5\n20,v2,R1,handoff,1,2,3,4,5\n")
            with self.assertRaises(ValueError):
                workload(t, p, 7)
            self.assertEqual(workload(t, p, 7, True)[2], "resampled")
            p.write_text(profile+'1,2,nan,4,5,extra\n')
            with self.assertRaises(ValueError):
                workload(t, p, 7)
            with self.assertRaises(ValueError):
                Settings(edge_workers=0).check()


if __name__ == "__main__":
    unittest.main()
