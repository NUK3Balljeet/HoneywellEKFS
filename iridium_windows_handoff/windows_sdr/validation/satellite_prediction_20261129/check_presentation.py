"""Check rendered artifact links, payloads and timezone labels; no orbit analysis."""
import importlib.util
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

root = Path(sys.argv[1]).resolve()
renderer = Path(sys.argv[2]).resolve()
spec = importlib.util.spec_from_file_location("prediction_presentation", renderer)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
zone = module.ZoneInfo("America/Chicago")
assert module.local("2026-11-29T17:00:00Z", zone).strftime("%m_%d_%y_%I_%M_%p").lower() == "11_29_26_11_00_am"
a = module.local("2026-11-01T06:30:00Z", zone)
b = module.local("2026-11-01T07:30:00Z", zone)
assert "CDT" in module.window_text(a,b) and "CST" in module.window_text(a,b)
a = module.local("2026-11-30T05:50:00Z", zone)
b = module.local("2026-11-30T06:20:00Z", zone)
assert "11/30" in module.window_text(a,b), "End date missing at midnight"

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
    def handle_starttag(self, tag, attrs):
        for key,value in attrs:
            if key in ("href","src") and value:
                self.links.append(value)

documents = list(root.rglob("*.html"))
animations = 0
for file in documents:
    text = file.read_text(encoding="utf-8")
    parser = Links()
    parser.feed(text)
    for link in parser.links:
        parsed = urlsplit(link)
        if not parsed.scheme and parsed.path:
            assert (file.parent / unquote(parsed.path)).is_file(), f"Broken local link: {file}: {link}"
    if file.parent.name == "animations":
        payload = re.search(r'<script id="payload" type="application/json">(.*?)</script>',text,re.S)
        assert payload, f"Missing animation payload: {file}"
        data = json.loads(payload.group(1))
        assert data["frames"], f"Empty animation: {file}"
        assert all(len(f["counts"]) == len(data["masks"]) for f in data["frames"])
        assert data["rankMask"] in data["masks"]
        assert 'id="seek"' in text and 'id="play"' in text
        animations += 1
assert animations == 14, f"Expected14 animations with the default6 windows, found{animations}"
print(f"PASS: {len(documents)} HTML documents, {animations} standalone animation payloads, all local links, folder naming, DST and midnight labels.")
