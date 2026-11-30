"""Populate the shared globe template from C++ forecast exports; drawing only."""
import csv
import html
import json
import math
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "visualization"


def build_globe(source, output, meta, globe_meta, names, counts, intervals,
                first_s, duration_s, title, step_s, scope):
    groups = {}
    # Stream the larger globe CSV, retaining only the renderer's compact tuples.
    with source.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            values = [float(row[k]) for k in ["elapsed_s", "ecef_x_m", "ecef_y_m", "ecef_z_m",
                                             "elevation_deg", "range_m", "geometric_doppler_hz"]]
            if not all(math.isfinite(x) for x in values):
                raise ValueError("Non-finite C++ globe export: " + str(source))
            values[0] -= first_s
            # Unit conversion/rounding for display only; full precision stays in CSV.
            values[1:4] = [round(v / 6378137.0, 12) for v in values[1:4]]
            values[4] = round(values[4], 9)
            values[5] = round(values[5] / 1000.0, 6)
            values[6] = round(values[6], 6)
            group = groups.setdefault(row["norad_id"], [])
            if group and values[0] <= group[-1][0]:
                raise ValueError("Duplicate/nonmonotonic C++ trajectory time")
            group.append(values)
    satellites = []
    for norad, rows in sorted(groups.items(), key=lambda p: int(p[0])):
        if len(rows) < 2 or abs(rows[0][0]) > 1e-6 or abs(rows[-1][0]-duration_s) > 1e-6:
            raise ValueError(f"Incomplete globe endpoints for {norad}: {source}")
        satellites.append({"id": int(norad), "name": names[norad], "rows": rows,
                           "status": "catalog_prediction", "decoded_ids": [], "events": []})
    coast_source = json.loads((ASSETS / "ne_110m_coastline.geojson").read_text(encoding="utf-8"))
    coasts = []
    for feature in coast_source["features"]:
        geometry = feature["geometry"]
        if geometry["type"] == "LineString":
            coasts.append(geometry["coordinates"])
        elif geometry["type"] == "MultiLineString":
            coasts.extend(geometry["coordinates"])
        else:
            raise ValueError("Unexpected coastline geometry")
    start = datetime.fromisoformat(meta["start_utc"].replace("Z", "+00:00")).timestamp()+first_s
    payload = {
        "forecast": True, "title": title, "duration": duration_s, "start_unix_s": start,
        "receiver": {"lat": meta["latitude_deg"], "lon": meta["longitude_deg"],
                     "height_m": meta["ellipsoidal_height_m"],
                     "ecef_scaled": [v/6378137.0 for v in globe_meta["receiver_ecef_m"]]},
        "timing_label": f'Catalog forecast · {meta["display_timezone"]}',
        "timezone": meta["display_timezone"], "masks": meta["elevation_masks_deg"],
        "ranking_mask": meta["ranking_elevation_deg"], "minimum": meta["minimum_satellites"],
        "counts": counts, "intervals": intervals, "export_step_s": step_s,
        "playback_speed": step_s * meta["animation_fps"],
        "satellites": satellites, "coasts": coasts,
        "note": f'{scope} TLE: {Path(meta["selected_tle_original"]).name}. '
                f'Trajectories exported by C++ every {step_s} seconds, including display endpoints. '
                f'Geometric Doppler is referenced to {globe_meta["nominal_frequency_hz"]/1e6:.6f} MHz '
                'and excludes receiver/transmitter frequency errors. '
                'Catalog objects are not confirmed radio identities. Visible geometry does not guarantee '
                'transmission, reception, calibration, good Doppler geometry or position accuracy. '
                'Receiver location is supplied, not estimated. Approximate Earth orientation and public TLE limitations apply.'}
    encoded = json.dumps(payload, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    template = (ASSETS / "globe_template.html").read_text(encoding="utf-8")
    if "__DATA__" not in template or "__TITLE__" not in template:
        raise ValueError("Globe template placeholders missing")
    output.write_text(template.replace("__TITLE__", html.escape(title)).replace("__DATA__", encoded), encoding="utf-8")
    print(f"Globe: {output.name} · {len(satellites)} catalog objects", flush=True)


def generate_globes(root, period, meta, names, timeline, ranks, interval_rows):
    folder = root / period
    globe_meta = json.loads((root / "globe_manifest.json").read_text(encoding="utf-8"))
    title = "Next 24 hours" if period == "next_24_hours" else "Next 3 days"
    start_epoch = datetime.fromisoformat(meta["start_utc"].replace("Z", "+00:00")).timestamp()

    def display_data(first, duration):
        end = first + duration
        counts = [[int(row["elapsed_s"])-first] + [int(row[f"count_above_{m:g}deg"]) for m in meta["elevation_masks_deg"]]
                  for row in timeline if first <= int(row["elapsed_s"]) < end]
        intervals = []
        for row in interval_rows:
            if float(row["elevation_mask_deg"]) != meta["ranking_elevation_deg"]:
                continue
            a = datetime.fromisoformat(row["start_utc"].replace("Z", "+00:00")).timestamp()-start_epoch
            b = datetime.fromisoformat(row["end_utc_exclusive"].replace("Z", "+00:00")).timestamp()-start_epoch
            if a < end and b > first:
                intervals.append([max(a,first)-first,min(b,end)-first,int(row["count"])])
        return counts, intervals

    duration = (24 if period == "next_24_hours" else 72) * 3600
    counts, intervals = display_data(0, duration)
    build_globe(folder/"data/globe_states.csv", folder/"animations/globe_overview.html", meta,
                globe_meta, names, counts, intervals, 0, duration, title+" · Earth-fixed globe",
                meta["animation_step_s"], "All catalog objects are exported for this full horizon.")
    for rank in ranks:
        first = round(datetime.fromisoformat(rank["start_utc"].replace("Z", "+00:00")).timestamp()-start_epoch)
        duration = int(float(rank["duration_s"]))
        counts, intervals = display_data(first, duration)
        number = int(rank["rank"])
        build_globe(folder/f"data/best_window_{number:02d}_globe_states.csv",
                    folder/f"animations/best_window_{number:02d}_globe.html", meta, globe_meta,
                    names, counts, intervals, first, duration,
                    f"{title} · best recording window #{number} · globe",meta["best_animation_step_s"],
                    "This window exports catalog objects above the horizon at any scientific sample in the window; no identity confirmation is implied.")
