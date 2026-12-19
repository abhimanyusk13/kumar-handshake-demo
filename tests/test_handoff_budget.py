"""Synthetic tests. Run from the repository root with unittest discovery."""
import tempfile
import unittest
from pathlib import Path

from experiments.handoff_budget import Contact, MS, crossover, extract, ns, p95, replay, validate


class HandoffBudgetTests(unittest.TestCase):
    def test_busy_burst(self):
        # 250 simultaneous arrivals, every tenth denied. With positive
        # service the station stays busy. The 214th accepted job waits
        # through 213 previous retrievals and then its own.
        rows = [Contact(0, 5*MS, 3*MS, "resume") if i % 10 else
                Contact(0, MS, MS, "denied") for i in range(250)]
        validate(rows)
        times = replay(rows, "blocking")
        self.assertEqual(len(times), 225)
        self.assertEqual(p95(times), times[213])
        self.assertEqual(p95(replay(rows, "blocking", MS)) - p95(times), 214*MS)
        # The first denial occupies the server for 1 ms. All parallel
        # retrievals that start at arrival are ready when it completes.
        self.assertEqual(replay(rows, "overlap", MS), times)
        self.assertEqual(crossover(rows, "blocking", p95(replay(rows, "fresh"))), 2*MS)

    def test_idle_gap_and_fallback(self):
        rows = [Contact(0, 8, 3, "resume"), Contact(30, 5, 5, "full")]
        for mode in ("blocking", "overlap"):
            self.assertEqual(replay(rows, mode, 4), [7, 5])
            self.assertEqual(crossover(rows, mode, 8), 5)
            self.assertEqual(crossover(rows, mode, 5), 0)
            self.assertIsNone(crossover(rows[1:], mode, 6))

    def test_validation(self):
        a = Contact(4, 5, 3, "resume")
        with self.assertRaises(ValueError):
            validate([a, a._replace(arrival_ns=3)])
        with self.assertRaises(ValueError):
            validate([a._replace(method="denied")])
        with self.assertRaises(ValueError):
            ns("0.0000001")
        self.assertEqual(ns("0.123456"), 123456)

    def test_extract_paired_arms(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            file = folder / "contacts.csv"
            text = ("arm,event,rsu,time_ms,vehicle,method,outcome,host_service_ms\n"
                    "fresh,join,R0,0,v0,full,accepted,0.1\n"
                    "resume,handoff,R1,12,v0,resume,accepted,1.25\n"
                    "fresh,handoff,R1,12,v0,full,accepted,2\n")
            file.write_text(text)
            self.assertEqual(extract(folder), [Contact(12*MS, 2*MS, 1250000, "resume")])
            file.write_text(text.replace("v0,resume", "v1,resume"))
            with self.assertRaises(ValueError):
                extract(folder)


if __name__ == "__main__":
    unittest.main()
