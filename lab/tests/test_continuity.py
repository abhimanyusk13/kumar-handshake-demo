import concurrent.futures
import csv
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import continuity
import roadside

WORKER = Path(os.environ.get("CONTINUITY_WORKER", ROOT / "bin/continuity")).resolve()


class LedgerTests(unittest.TestCase):
    def test_shared_commit_revocation_retry_and_atomic_conflict(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)/"ledger.sqlite"
            roadside.initialize(path)
            with sqlite3.connect(path) as db:
                roadside.write(db, "R0", "enroll", "car", 0)
                roadside.write(db, "R0", "full", "car", 1, None, "s0", 40)
                roadside.write(db, "R0", "full", "car", 1, None, "s0", 40)
            def move(candidate):
                with sqlite3.connect(path) as conn:
                    try:
                        roadside.write(conn, "R1", "resume", "car", 5, "s0", candidate, 40)
                        return True
                    except ValueError:
                        return False
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(sorted(pool.map(move, ["a","b"])), [False, True])
            with sqlite3.connect(path) as db:
                roadside.write(db, "R0", "revoke", "car", 6)
            with sqlite3.connect(path) as other:
                state = roadside.status(other, "car")
                self.assertEqual(state["state"], "revoked")
                with self.assertRaises(ValueError):
                    roadside.write(other, "R0", "full", "car", 7, state["session"], "again", 30)
            self.assertEqual(roadside.verify(path), 4)


@unittest.skipUnless(WORKER.is_file(),"build continuity worker for integration tests")
class CombinedTests(unittest.TestCase):
    def run_study(self, root, *args):
        out = root/"run"
        subprocess.run([sys.executable, str(ROOT/"tools/continuity.py"), "--worker", str(WORKER),
                        "--out", str(out), "--platoon", "--vehicles", "4", *args], check=True,
                       stdout=subprocess.PIPE, text=True)
        self.assertFalse((out/"INCOMPLETE").exists())
        with (out/"contacts.csv").open() as src:
            return list(csv.DictReader(src))

    def test_expiration_falls_back_and_revocation_reaches_R1(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = self.run_study(Path(tmp),"--ttl-ms","30000","--revoke-every","2")
        handoffs = [r for r in rows if r["arm"]=="resume" and r["event"]=="handoff"]
        self.assertEqual([r["outcome"] for r in handoffs].count("revoked"),2)
        ok = [r for r in handoffs if r["outcome"]=="accepted"]
        self.assertEqual([r["method"] for r in ok],["full","full"])

    def test_readings_and_recovery_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            labels = {"R0","R1","v0","v1","v2","v3"}
            samples = continuity.synthetic_devices(labels,7)
            # Four differing reads within the first repetition group change the recovered credential.
            for name, phase in [("v0","handoff"),("v1","join")]:
                raw = bytearray.fromhex(samples[name]["enroll"])
                raw[0] ^= 15
                samples[name][phase]=raw.hex()
            capture=root/"fixture.csv"
            continuity.save_rows(capture,["device","sample","response_hex"],
                                 (dict(device=name,sample=phase,response_hex=value)
                                  for name,record in samples.items() for phase,value in record.items()))
            rows = self.run_study(root,"--readings",str(capture),"--revoke-every","0")
            result = {(r["arm"],r["vehicle"]):r for r in rows if r["event"]=="handoff"}
            for arm in ("fresh","resume"):
                self.assertEqual(result[arm,"v0"]["outcome"],"recovery_failed")
                self.assertEqual(result[arm,"v1"]["outcome"],"no_join")
                self.assertEqual(result[arm,"v2"]["outcome"],"accepted")
                self.assertEqual(result[arm,"v3"]["method"], "full" if arm=="fresh" else "resume")
            manifest=json.loads((root/"run/manifest.json").read_text())
            self.assertEqual(manifest["readings"],"supplied")
            self.assertNotIn(samples["v0"]["enroll"],(root/"run/recovery.csv").read_text())
