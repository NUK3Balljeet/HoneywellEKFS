"""Bounded unauthenticated historical-source probes; preserves response bytes.

Never reads credentials, performs login, requests current TLEs, or constructs
elements from derived fields. Use a new output directory for each attempt.
"""
from datetime import datetime, timezone
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "space_track_history": "https://www.space-track.org/basicspacedata/query/class/gp_history/NORAD_CAT_ID/43931/EPOCH/2026-10-29--2026-11-01/orderby/EPOCH%20asc/format/tle",
    "celestrak_archives": "https://celestrak.org/NORAD/archives/",
    "celestrak_request": "https://celestrak.org/NORAD/archives/request.php",
    "space_track_bulk": "https://ln5.sync.com/dl/afd354190/c5cd2q72-a5qjzp4q-nbjdiqkr-cenajuqu",
    "wayback_iridium_index": "https://web.archive.org/cdx/search/cdx?url=celestrak.org%2FNORAD%2Felements%2Fgp.php%3FGROUP%3Diridium-NEXT%26FORMAT%3Dtle&from=20261029&to=20261031&output=json&filter=statuscode%3A200&collapse=timestamp%3A8",
}


def retrieve(output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    result = []
    for name, url in SOURCES.items():
        row = dict(name=name, url=url, retrieved_utc=datetime.now(timezone.utc).isoformat(),
                   purpose="Recover authentic October29-31 NORAD43931 orbital evidence; no replacement elements")
        request = urllib.request.Request(url, headers={"User-Agent":"Honeywell-offline-research/9.2"})
        try:
            response = urllib.request.urlopen(request, timeout=20)
        except urllib.error.HTTPError as error:
            response = error
        except (urllib.error.URLError, TimeoutError) as error:
            row["error"] = str(error)
            result.append(row)
            continue
        with response:
            data = response.read(2*1024*1024+1)
            if len(data) > 2*1024*1024:
                raise ValueError("Response exceeds explicit metadata bound; no partial TLE accepted")
            row.update(status=response.status, final_url=response.url,
                content_type=response.headers.get("Content-Type"), response_date=response.headers.get("Date"),
                bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), response_file=name+".response")
            (output/row["response_file"]).write_bytes(data)
            # A response containing TLE-like text is only a candidate; strict
            # catalog/epoch/checksum validation is required before orbit use.
            text = data.decode("utf-8", errors="replace")
            row["contains_43931_element_lines"] = "1 43931" in text and "2 43931" in text
            row["accepted_orbital_records"] = 0
        result.append(row)
    (output/"retrievals.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT/"docs/independent_iridium/tle_retrieval_v1")
    retrieve(parser.parse_args().output)
