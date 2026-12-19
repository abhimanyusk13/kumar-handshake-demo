"""Regenerate the built-in SUMO corridor and verify events before exporting lanes."""
import base64
import csv
from pathlib import Path
import struct
import sys
import xml.etree.ElementTree as ET

root = Path(sys.argv[1]).resolve()
lab = root if (root / "tools/mobility.py").is_file() else Path(__file__).resolve().parents[1] / "lab"
sys.path.insert(0, str(lab / "tools"))
import mobility

count = int(sys.argv[2]) if len(sys.argv)>2 else 100
assert count in (100,200)
tracks = {}
def capture(path):
    for tick in ET.parse(path).getroot().findall("timestep"):
        frame = round(float(tick.attrib["time"]) * 2)
        for car in sorted(tick.findall("vehicle"), key=lambda v: v.attrib["id"]):
            a = car.attrib
            track = tracks.setdefault(a["id"], [frame, bytearray()])
            assert frame == track[0]+len(track[1])//2
            # Floor to decimetres to preserve the side of the 500 m boundary.
            pos = int(float(a["x"]) * 10)
            lane = int(a["lane"].split("_")[-1])
            assert lane in (0,1) and 0 <= pos <= 10000
            track[1].extend(struct.pack("<H", pos * 2 + lane))
    return mobility.transitions(mobility.fcd_steps(path), 500.0)

mobility.read_fcd = capture
events = mobility.sumo_trace(count, 7)
source = root / "results/paired/events.csv"
if count==200:
    source = root/"run200/events.csv"
    if not source.exists():
        source.parent.mkdir(exist_ok=True)
        with source.open("x",newline="") as stream:
            writer = csv.writer(stream,lineterminator="\n")
            writer.writerow(["time_ms","vehicle","rsu","event"])
            for t,vid,rsu,event in events:
                writer.writerow([t, f"v{vid}",rsu,event])
with source.open() as src:
    expected = [(int(r["time_ms"]),int(r["vehicle"][1:]),r["rsu"],r["event"]) for r in csv.DictReader(src)]
if events != expected:
    raise ValueError(f"Simulation differs from paired events: {set(events)^set(expected)}")
assert len(tracks)==count
parts = []
for start, encoded in tracks.values():
    parts.append(struct.pack("<HH", start, len(encoded)//2)+encoded)
payload = base64.b64encode(b"".join(parts)).decode()
out = Path(__file__).resolve().parents[1] / ("docs/tracks.js" if count==100 else "docs/tracks200.js")
out.write_text('// SUMO, 500 ms samples. See tools/export_tracks.py.\nwindow.SUMO_TRACKS'+('200' if count==200 else '')+' = "'+payload+'";\n')
print(len(events), 'events matched,',len(payload),'encoded bytes, end',max(f+len(t)//2 for f,t in tracks.values())/2)
