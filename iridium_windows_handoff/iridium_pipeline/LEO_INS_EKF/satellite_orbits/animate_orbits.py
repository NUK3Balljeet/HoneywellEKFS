"""Build offline 3D globe plots from existing C++ orbit CSVs only.

No propagation, association, timing fit or frequency estimation is performed here.
Python embeds the exported positions in a standalone, animated browser plot.
"""
import argparse
import html
import json
import math
from pathlib import Path

import pandas as pd


HERE = Path(__file__).resolve().parent


def build_animation(folder, output):
    """Export one result folder. Keep the C++ data and assumptions unchanged."""
    manifest = pd.read_csv(folder / "run_manifest.csv").set_index("key").value
    states = pd.read_csv(folder / "satellite_trajectories.csv")
    associations = pd.read_csv(folder / "id_associations.csv")
    packets = pd.read_csv(folder / "associated_decoded_observations.csv")
    duration = float(manifest["duration-s"])
    start = pd.Timestamp(manifest["effective_start_utc"]).timestamp()
    receiver = {
        "lat": float(manifest["receiver-lat-deg"]),
        "lon": float(manifest["receiver-lon-deg"]),
        "height_m": float(manifest["receiver-height-m"]),
    }
    if not all(math.isfinite(v) for v in [duration, start, *receiver.values()]):
        raise ValueError("Non-finite recording metadata")

    fitted = manifest["time_alignment_status"] == "position_fitted_not_independent_UTC"
    minutes = int(round(duration / 60))
    title = f"{minutes}-minute recording: satellite trajectories"
    offset = float(manifest["fitted_time_offset_s"])
    timing_label = (
        f"Exploratory time alignment: {offset:+.3f} s"
        if fitted else "Nominal recording UTC · minute-level start time"
    )
    note = (
        f"Start: {manifest['effective_start_utc']}. "
        f"Orbital elements: {Path(manifest['selected_element_file']).name}, approximately "
        f"{float(manifest['max_element_age_days']):.1f} days from the recording. "
        "Approximate Earth orientation; orbit and UTC accuracy remain provisional. "
        "Receiver position is supplied, not estimated. Geometric Doppler excludes receiver/transmitter frequency errors. "
    )
    if fitted:
        note += "The fitted time offset can absorb orbital error and is not verified UTC. "
    if not states.empty and (states.association_status == "tentative").any():
        note += "Dashed trajectories and a question mark identify tentative associations. "

    satellites = []
    for norad, group in states.groupby("norad_id", sort=True):
        group = group.sort_values("recording_time_s")
        if group.recording_time_s.duplicated().any():
            raise ValueError(f"Duplicate trajectory timestamps for NORAD {norad}")
        columns = ["recording_time_s", "ecef_x_m", "ecef_y_m", "ecef_z_m",
                   "elevation_deg", "range_m", "geometric_doppler_hz"]
        if not group[columns].apply(lambda column: column.map(math.isfinite)).all().all():
            raise ValueError(f"Non-finite trajectory values for NORAD {norad}")
        # Scale position only for drawing: one visual unit = Earth's equatorial radius.
        rows = group[columns].to_numpy(dtype=float)
        rows[:, 1:4] /= 6378137.0
        rows[:, 5] /= 1000.0
        ids = associations.loc[associations.norad_id == norad, "decoded_satellite_id"]
        events = packets.loc[packets.norad_id == norad, "time_s"].dropna().tolist()
        satellites.append({
            "id": int(norad), "name": str(group.object_name.iloc[0]),
            "decoded_ids": [int(v) for v in ids],
            "status": str(group.association_status.iloc[0]),
            "rows": rows.tolist(), "events": sorted(set(events)),
        })

    # Geography is static public-domain map geometry, not a satellite input.
    coast_source = json.loads((HERE / "visualization/ne_110m_coastline.geojson").read_text(encoding="utf-8"))
    coasts = []
    for feature in coast_source["features"]:
        geometry = feature["geometry"]
        if geometry["type"] == "LineString":
            coasts.append(geometry["coordinates"])
        elif geometry["type"] == "MultiLineString":
            coasts.extend(geometry["coordinates"])
        else:
            raise ValueError("Unexpected coastline geometry")

    payload = {"title": title, "duration": duration, "start_unix_s": start,
               "receiver": receiver, "timing_label": timing_label, "note": note,
               "satellites": satellites, "coasts": coasts}
    # Reject NaN and escape '<' so data can never terminate the JSON script element.
    encoded = json.dumps(payload, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    template = (HERE / "visualization/globe_template.html").read_text(encoding="utf-8")
    document = template.replace("__TITLE__", html.escape(title)).replace("__DATA__", encoded)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(document, encoding="utf-8")
    print(f"Saved {output} ({len(satellites)} satellites, {len(states)} exported states)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result_folder", type=Path, help="Existing C++ orbit result folder or review root")
    parser.add_argument("--review-all", action="store_true", help="Animate all capture_* subfolders and write an index")
    parser.add_argument("--output", type=Path, help="Default: RESULT/plots/globe_animation.html")
    args = parser.parse_args()
    if not args.review_all:
        build_animation(args.result_folder, args.output or args.result_folder / "plots/globe_animation.html")
        return
    if args.output:
        parser.error("--output applies to one result folder; omit it with --review-all")
    folders = sorted(p for p in args.result_folder.glob("capture_*")
                     if p.is_dir() and (p / "run_manifest.csv").exists())
    if not folders:
        parser.error("No capture_* result folders found")
    links = []
    for folder in folders:
        build_animation(folder, folder / "plots/globe_animation.html")
        name = folder.name.replace("capture_ira_", "").replace("_", " ")
        if folder.name == "capture_ira_5min_position_fitted_time":
            name += " — main 5-minute view; exploratory alignment, one tentative ID"
        elif folder.name == "capture_ira_10min_nominal_utc":
            name += " — main 10-minute view"
        elif folder.name == "capture_ira_5min_nominal_utc":
            name += " — no accepted orbit associations"
        href = html.escape(folder.name + "/plots/globe_animation.html", quote=True)
        links.append(f'<li><a href="{href}">{html.escape(name)}</a></li>')
    index = '''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Recording globe animations</title>
<style>body{font:17px system-ui;background:#091421;color:#e7eef5;max-width:950px;margin:60px auto;padding:20px;line-height:1.6}a{color:#83ccff}li{margin:20px 0}p{color:#a9bdcf}</style>
<h1>Recording globe animations</h1><p>Offline 3D playback of existing C++ orbit outputs. Receiver positions are supplied inputs. UTC and orbital accuracy remain provisional.</p>
<ul>''' + "\n".join(links) + "</ul></html>"
    destination = args.result_folder / "globe_animations.html"
    destination.write_text(index, encoding="utf-8")
    print(f"Animation index: {destination}")


if __name__ == "__main__":
    main()
