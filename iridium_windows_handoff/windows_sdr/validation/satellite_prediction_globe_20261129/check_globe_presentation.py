"""Verify embedding/unit conversion against C++ CSVs; no orbit calculation."""
import csv
import html.parser
import json
import math
import re
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
template = Path(sys.argv[2]).resolve()
meta = json.loads((root/"metadata.json").read_text(encoding="utf-8"))

class Links(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(); self.paths=[]
    def handle_starttag(self,tag,attrs):
        for key,value in attrs:
            if key in ("src","href") and value and ":" not in value:
                self.paths.append(value)

globe_count = sky_count = checked_values = 0
for page in sorted(root.rglob("*.html")):
    document = page.read_text(encoding="utf-8")
    links=Links();links.feed(document)
    for path in links.paths:
        assert (page.parent/path).is_file(), f"Missing link: {page}: {path}"
    if page.parent.name != "animations":
        continue
    if 'id="scene-data"' not in document:
        assert 'id="payload"' in document
        sky_count += 1
        continue
    match = re.search(r'<script id="scene-data" type="application/json">(.*?)</script>',document,re.S)
    assert match and "__DATA__" not in document and "__TITLE__" not in document
    data = json.loads(match.group(1))
    assert data["forecast"] is True
    assert data["receiver"]["lat"] == meta["latitude_deg"]
    assert data["receiver"]["lon"] == meta["longitude_deg"]
    assert data["receiver"]["height_m"] == meta["ellipsoidal_height_m"]
    assert data["counts"] and data["intervals"]
    assert all(s["decoded_ids"]==[] and s["events"]==[] and s["status"]=="catalog_prediction" for s in data["satellites"])
    overview=page.name=="globe_overview.html"
    source=page.parent.parent/"data"/("globe_states.csv" if overview else page.name.replace("_globe.html","_globe_states.csv"))
    if overview:
        assert len(data["satellites"])==meta["catalog_objects"]
    source_start=min(float(s["rows"][0][0]) for s in data["satellites"])
    assert abs(source_start)<1e-9
    original_start = None
    samples={}
    for sat in data["satellites"]:
        assert sat["rows"][0][0]==0 and sat["rows"][-1][0]==data["duration"]
        for index in {0,len(sat["rows"])//2,len(sat["rows"])-1}:
            row=sat["rows"][index]
            samples[(str(sat["id"]),row[0])]=row
    matches=0
    with source.open(newline="",encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            t=float(row["elapsed_s"])
            if original_start is None: original_start=t
            wanted=samples.get((row["norad_id"],t-original_start))
            if wanted is None: continue
            reference=[t-original_start]+[float(row[k])/6378137 for k in ("ecef_x_m","ecef_y_m","ecef_z_m")]+[float(row["elevation_deg"]),float(row["range_m"])/1000,float(row["geometric_doppler_hz"])]
            tolerances=[1e-8,6e-13,6e-13,6e-13,6e-10,6e-7,6e-7]
            for actual,expected,tolerance in zip(wanted,reference,tolerances):
                assert math.isfinite(actual) and abs(actual-expected)<=tolerance,(page.name,row["norad_id"],actual,expected)
                checked_values += 1
            matches += 1
    assert matches==len(samples),f"Unmatched source samples in {page}"
    assert not re.search(r'<script[^>]+src\s*=|\bfetch\s*\(|https?://',document)
    assert 'id="show-below"' in document and 'id="time"' in document
    globe_count += 1
assert sky_count==14 and globe_count==14,(sky_count,globe_count)
print(f"PASS: {globe_count} globe + {sky_count} sky pages; {checked_values} sampled embedded values agree with C++ source CSVs; endpoints, labels, offline resources and all local links verified.")

# Browser fixture exercising the original recorded-data mode of the same template.
sample=root/"next_24_hours/animations/best_window_01_globe.html"
payload=json.loads(re.search(r'<script id="scene-data" type="application/json">(.*?)</script>',sample.read_text(encoding="utf-8"),re.S).group(1))
payload["forecast"]=False
payload["title"]="TEST ONLY: legacy globe template compatibility"
payload["note"]="Presentation fixture only, not received evidence."
payload["duration"]=payload["satellites"][0]["rows"][1][0]
payload["satellites"]=payload["satellites"][:1]
payload["satellites"][0]["rows"]=payload["satellites"][0]["rows"][:2]
payload["satellites"][0]["decoded_ids"]=[999]
payload["satellites"][0]["status"]="synthetic_fixture"
blob=json.dumps(payload,separators=(",",":"),allow_nan=False).replace("<","\\u003c")
fixture=Path(__file__).parent/"legacy_template_fixture.html"
fixture.write_text(template.read_text(encoding="utf-8").replace("__TITLE__",payload["title"]).replace("__DATA__",blob),encoding="utf-8")
print("Saved legacy presentation fixture for browser checks.")
