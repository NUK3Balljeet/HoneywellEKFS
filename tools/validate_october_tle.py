"""Validate a user-obtained original October TLE export with existing orbit code.

This verifies format/catalog/epoch, not provider authenticity or RF association.
No network, credential handling, propagation or recording changes.
"""
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))
from honeywell_nav.orbits.tle import load_tles


def validate(path, source):
    if not source.strip():
        raise ValueError("Source description required")
    if "@" in source or "password" in source.lower() or "token=" in source.lower():
        raise ValueError("Use a public source label without credentials/contact details")
    path = Path(path)
    records = load_tles(path, source=source)
    if any(r.norad_id != 43931 for r in records):
        raise ValueError("This import expects only requested NORAD43931 records")
    dates = [r.epoch_utc.isot for r in records]
    if any(not "2026-10-29T00:00:00Z" <= date < "2026-11-01T00:00:00Z" for date in dates):
        # ISO labels may contain fractional seconds; compare parsed datetimes.
        start, end = datetime(2026, 10, 29, tzinfo=timezone.utc), datetime(2026, 11, 1, tzinfo=timezone.utc)
        if any(not start <= datetime.fromisoformat(date.replace("Z", "+00:00")) < end for date in dates):
            raise ValueError("Element epochs must be October29-31,2026; no substitutions")
    return dict(schema="honeywell.october-tle-validation/1", source=source,
        input_path=str(path.resolve()), raw_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        records=[dict(name=r.name, norad_id=r.norad_id, epoch_utc=r.epoch_utc.isot,
                      element_sha256=r.sha256) for r in records],
        format_catalog_epoch_valid=True, provider_authenticity="requires retrieval evidence",
        reception_identity_verified=False, utc_anchor_verified=False, navigation_admissible=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tle", required=True, type=Path)
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = validate(args.tle, args.source)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
