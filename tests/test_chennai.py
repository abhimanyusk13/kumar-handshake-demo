"""Offline integration fixture. All roads and coordinates below are invented."""
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.chennai import simulate


SYNTHETIC = """<osm version="0.6" generator="synthetic-test">
  <node id="1" lat="12.975" lon="80.159" version="1"/>
  <node id="2" lat="12.979" lon="80.166" version="1"/>
  <node id="3" lat="12.986" lon="80.171" version="1"/>
  <node id="4" lat="12.989" lon="80.175" version="1"/>
  <way id="100" version="1"><nd ref="1"/><nd ref="2"/><nd ref="3"/>
    <tag k="highway" v="primary"/><tag k="oneway" v="yes"/></way>
  <way id="101" version="1"><nd ref="3"/><nd ref="4"/>
    <tag k="highway" v="primary"/><tag k="oneway" v="yes"/></way>
</osm>"""


@unittest.skipUnless(shutil.which("sumo") and shutil.which("netconvert")
                     and importlib.util.find_spec("sumolib"), "SUMO and sumolib required")
class LocalOSMTest(unittest.TestCase):
    def test_offline_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "mock.osm.xml"
            source.write_text(SYNTHETIC)
            out = Path(tmp) / "events.csv"
            subprocess.run([sys.executable, "tools/chennai.py", "--osm", str(source),
                            "--vehicles", "5", "--output", str(out)], check=True)
            with out.open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 10)
            self.assertEqual({r["event"] for r in rows}, {"join", "handoff"})
            data = json.loads(Path(str(out) + ".json").read_text())
            self.assertEqual(data["osm_sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
            self.assertGreaterEqual(len(data["edges"]), 2)
            self.assertIn("OpenStreetMap", data["attribution"])
            source.write_text(SYNTHETIC.replace('v="primary"', 'v="residential"'))
            with self.assertRaisesRegex(ValueError, "major road"):
                simulate(source, 2, 7)
