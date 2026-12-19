import io
import importlib.util
import csv
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.mobility import synthetic, read_fcd, sumo_trace


class MobilityTests(unittest.TestCase):
    def test_reproducible_by_seed(self):
        rows = synthetic(100, 7)
        self.assertEqual(rows, synthetic(100, 7))
        self.assertNotEqual(rows, synthetic(100, 8))
        self.assertEqual(rows, sorted(rows))
        self.assertEqual(len(rows), 200)
        self.assertEqual(sum(row[0] < 25 for row in rows), 25)
        self.assertEqual(sum(row[0] < 25 for row in synthetic(100, 7, 4)), 4)
        join = {i: t for t, i, r, e in rows if (r, e) == ("R0", "join")}
        end = {i: t for t, i, r, e in rows if (r, e) == ("R1", "handoff")}
        self.assertEqual(set(join), set(range(100)))
        self.assertEqual(set(join), set(end))
        for i, ms in join.items():
            self.assertTrue(25000 <= end[i]-ms <= 41667)

    def test_fcd_times_and_transitions(self):
        xml = """<fcd-export>
        <timestep time="0.0005"><vehicle id="AB" x="2"/><vehicle id="CD" x="3"/></timestep>
        <timestep time="1.35"><vehicle id="AB" x="3"/><vehicle id="CD" x="4"/></timestep>
        <timestep time="2.5"><vehicle id="CD" x="1"/><vehicle id="AB" x="2"/></timestep>
        </fcd-export>"""
        self.assertEqual(read_fcd(io.StringIO(xml), 3), [
            (1, 0, "R0", "join"), (1, 1, "R1", "join"), (1350, 0, "R1", "handoff"),
            (2500, 0, "R0", "handoff"), (2500, 1, "R0", "handoff")])

    def test_rejects_inconsistent_inputs(self):
        for part in ['<timestep time="-1"/>', '<timestep time="2"/><timestep time="1"/>',
                     '<timestep time="0"><vehicle id="c" x="nan"/></timestep>',
                     '<timestep time="0"><vehicle id="c" x="1"/><vehicle id="c" x="2"/></timestep>',
                     '']:
            with self.assertRaises(ValueError):
                read_fcd(io.StringIO("<fcd-export>" + part + "</fcd-export>"))
        with self.assertRaises(ValueError):
            synthetic(0, 7)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "dir" / "calls.csv"
            cmd = [sys.executable, "tools/mobility.py", "--vehicles", "1", "--output", str(out)]
            subprocess.run(cmd, check=True)
            with out.open() as stream:
                data = list(csv.reader(stream))
            self.assertEqual(data[0], ["time_ms", "vehicle", "rsu", "event"])
            self.assertEqual(data[1][1:], ["v0", "R0", "join"])
            self.assertEqual(data[2][1:], ["v0", "R1", "handoff"])

    @unittest.skipUnless(shutil.which("sumo") and shutil.which("netconvert"), "SUMO tools absent")
    def test_live_sumo(self):
        rows = sumo_trace(4, 7)
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows, sumo_trace(4, 7))


    @unittest.skipUnless(shutil.which("sumo") and shutil.which("netconvert")
                         and importlib.util.find_spec("traci"), "SUMO and TraCI required")
    def test_fcd_matches_traci(self):
        self.assertEqual(sumo_trace(8, 7), sumo_trace(8, 7, live=True))


if __name__ == "__main__":
    unittest.main()
