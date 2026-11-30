"""Verify that the rendered plots preserve the existing C++ trajectory data."""
import argparse
import json
from pathlib import Path
import re

import numpy as np
import pandas as pd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review_root", type=Path)
    args = parser.parse_args()
    reports = []
    for folder in sorted(args.review_root.glob("capture_*")):
        page = folder / "plots/globe_animation.html"
        if not page.exists():
            continue
        document = page.read_text(encoding="utf-8")
        match = re.search(r'<script id="scene-data" type="application/json">(.*?)</script>', document, re.S)
        payload = json.loads(match.group(1))
        states = pd.read_csv(folder / "satellite_trajectories.csv")
        maximum = 0.0
        embedded_count = 0
        for sat in payload["satellites"]:
            source = states[states.norad_id == sat["id"]].sort_values("recording_time_s")
            embedded = np.array(sat["rows"])
            assert len(source) == len(embedded), "State count changed"
            error = float(np.max(np.abs(
                embedded[:, 1:4] * 6378137.0
                - source[["ecef_x_m", "ecef_y_m", "ecef_z_m"]].to_numpy())))
            maximum = max(maximum, error)
            assert error < 1e-8, "Coordinates changed beyond floating-point scaling"
            assert np.array_equal(embedded[:, 0], source.recording_time_s.to_numpy()), "Times changed"
            assert np.array_equal(embedded[:, 6], source.geometric_doppler_hz.to_numpy()), "Doppler changed"
            embedded_count += len(embedded)
        assert embedded_count == len(states), "An orbit was dropped or duplicated"
        assert "<script src=" not in document and "fetch(" not in document, "External dependency found"
        reports.append({"run": folder.name, "satellites": len(payload["satellites"]),
                        "source_states": len(states), "result": "PASS",
                        "max_position_roundtrip_error_m": maximum,
                        "offline": True, "bytes": page.stat().st_size})
    assert reports, "No animations were checked"
    output = args.review_root / "animation_validation/data_consistency.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(reports, indent=2), encoding="utf-8")
    print(json.dumps(reports, indent=2))


if __name__ == "__main__":
    main()
