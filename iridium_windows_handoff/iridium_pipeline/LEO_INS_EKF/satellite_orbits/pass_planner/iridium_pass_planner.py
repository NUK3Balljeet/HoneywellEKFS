#!/usr/bin/env python3
"""Iridium Operational Satellite Pass Planner.

Reuses the C++ SGP4 + TEME/ECEF propagation core in
iridium_pipeline/LEO_INS_EKF/satellite_orbits (iridium_pass_planner)
while handling CelesTrak TLE downloads, INI/CLI options, America/Chicago
local-time formatting, table/CSV generation, azimuth-mask comparisons,
and 2026-11-29 live-run validation.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

SCRIPT_DIR = Path(__file__).resolve().parent
ORBITS_DIR = SCRIPT_DIR.parent
EKF_DIR = ORBITS_DIR.parent
RESULTS_DIR = EKF_DIR.parent / "results"
DEFAULT_INI = SCRIPT_DIR / "pass_planner.ini"
DEFAULT_CELESTRAK_TLE_URL = "https://celestrak.org/NORAD/elements/gp.php?GROUP=iridium-NEXT&FORMAT=tle"
DEFAULT_CELESTRAK_CSV_URL = "https://celestrak.org/NORAD/elements/gp.php?GROUP=iridium-NEXT&FORMAT=csv"


def parse_ini(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {path}")
    raw_text = path.read_text(encoding="utf-8-sig")
    for lineno, raw in enumerate(raw_text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if "=" not in line:
            raise ValueError(f"{path}:{lineno}: expected key = value, got: {raw}")
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if key in values:
            raise ValueError(f"{path}:{lineno}: duplicate key: {key}")
        values[key] = val
    return values


def format_duration(seconds: int) -> str:
    m, s = divmod(max(0, int(seconds)), 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}h {m:02d}m {s:02d}s"
    return f"{m}m {s:02d}s"


def parse_utc_iso(ts: str) -> dt.datetime:
    s = ts.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    return dt.datetime.fromisoformat(s).astimezone(dt.timezone.utc)


def to_local_str(utc_iso: str, tz: ZoneInfo) -> str:
    local_dt = parse_utc_iso(utc_iso).astimezone(tz)
    return local_dt.strftime("%Y-%m-%d %H:%M:%S %Z")


def download_celestrak_tle(url: str, dest: Path, timeout_s: float = 20.0) -> Path:
    urls = [url]
    if url == DEFAULT_CELESTRAK_TLE_URL:
        urls.append(DEFAULT_CELESTRAK_CSV_URL)

    last_error = ""
    for candidate_url in urls:
        req = urllib.request.Request(
            candidate_url,
            headers={"User-Agent": "HoneywellEKFS-IridiumPassPlanner/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                if resp.status != 200:
                    last_error = f"HTTP {resp.status} from {candidate_url}"
                    continue
                payload = resp.read().decode("utf-8", errors="replace").strip()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = f"{candidate_url}: {exc}"
            continue

        lines = [ln.strip() for ln in payload.splitlines() if ln.strip()]
        is_csv = bool(lines) and "NORAD_CAT_ID" in lines[0]
        is_tle = any(ln.startswith("1 ") for ln in lines) and any(ln.startswith("2 ") for ln in lines)
        if not (is_csv or is_tle):
            last_error = f"Response from {candidate_url} did not contain valid TLE/GP data"
            continue

        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(payload + "\n", encoding="utf-8")
        return dest

    raise RuntimeError(
        f"Failed to download fresh Iridium NEXT TLEs from CelesTrak ({last_error}). "
        "Provide a local file with --tle-file PATH or --tle-dir DIR."
    )


def find_or_build_binary(explicit_binary: str | None = None, auto_build: bool = True) -> Path:
    if explicit_binary:
        p = Path(explicit_binary).resolve()
        if not p.is_file():
            raise FileNotFoundError(f"Specified --binary not found: {p}")
        return p

    exe_name = "iridium_pass_planner.exe" if os.name == "nt" else "iridium_pass_planner"
    search_dirs = [
        EKF_DIR / "build-pass-planner" / "satellite_orbits",
        EKF_DIR / "build-windows-live" / "satellite_orbits",
        EKF_DIR / "build" / "satellite_orbits",
        EKF_DIR / "build-visibility" / "satellite_orbits",
        Path("/tmp/leo_build/satellite_orbits"),
    ]
    for d in search_dirs:
        cand = d / exe_name
        if cand.is_file():
            return cand

    if not auto_build:
        raise FileNotFoundError(
            f"Could not locate {exe_name}. Build target 'iridium_pass_planner' with CMake "
            "or pass --binary PATH."
        )

    cmake = shutil.which("cmake")
    if not cmake:
        bundled = EKF_DIR / "deps" / "cmake-3.31.6-windows-x86_64" / "bin" / "cmake.exe"
        if bundled.is_file():
            cmake = str(bundled)
    if not cmake:
        raise RuntimeError("cmake not found on PATH; cannot auto-build iridium_pass_planner")

    build_dir = EKF_DIR / "build-pass-planner"
    cfg_cmd = [
        cmake,
        "-S",
        str(EKF_DIR),
        "-B",
        str(build_dir),
        "-DCMAKE_BUILD_TYPE=Release",
        "-DBUILD_TESTING=OFF",
    ]
    if os.name == "nt":
        tool_bin = EKF_DIR.parent.parent / "toolchains" / "ucrt64" / "bin"
        if (tool_bin / "g++.exe").is_file() and (tool_bin / "mingw32-make.exe").is_file():
            cfg_cmd += [
                "-G",
                "MinGW Makefiles",
                f"-DCMAKE_CXX_COMPILER={tool_bin / 'g++.exe'}",
                f"-DCMAKE_MAKE_PROGRAM={tool_bin / 'mingw32-make.exe'}",
            ]
    print(f"Building C++ core target 'iridium_pass_planner' in {build_dir} ...", file=sys.stderr)
    subprocess.run(cfg_cmd, check=True)
    subprocess.run(
        [cmake, "--build", str(build_dir), "--target", "iridium_pass_planner", "--parallel", "4"],
        check=True,
    )
    built = build_dir / "satellite_orbits" / exe_name
    if not built.is_file():
        raise RuntimeError(f"Expected built binary at {built}, but it was not produced")
    return built


def invoke_cpp_planner(
    binary: Path,
    output_dir: Path,
    *,
    tle_file: Path | None,
    tle_dir: Path | None,
    lat: float,
    lon: float,
    alt: float,
    start_utc: str,
    span_hours: float,
    step_s: int,
    min_el: float,
    exclude_az: list[str],
    period_center: float,
    period_tol: float,
    include_spares: bool,
    stale_warn_days: float,
    colocated_km: float = 200.0,
    prefer_norads: list[str] | None = None,
    exclude_norads: list[str] | None = None,
) -> dict[str, Any]:
    cmd = [
        str(binary),
        "--output",
        str(output_dir),
        "--lat",
        repr(lat),
        "--lon",
        repr(lon),
        "--alt",
        repr(alt),
        "--start-utc",
        start_utc,
        "--span-hours",
        repr(span_hours),
        "--step",
        str(step_s),
        "--min-el",
        repr(min_el),
        "--period-center-min",
        repr(period_center),
        "--period-tol-min",
        repr(period_tol),
        "--colocated-km",
        repr(colocated_km),
        "--stale-warn-days",
        repr(stale_warn_days),
    ]
    if tle_file is not None:
        cmd += ["--tle-file", str(tle_file)]
    elif tle_dir is not None:
        cmd += ["--tle-dir", str(tle_dir)]
    if include_spares:
        cmd.append("--include-spares")
    for mask in exclude_az:
        cmd += ["--exclude-az", mask]
    if prefer_norads is not None:
        if not prefer_norads:
            cmd += ["--prefer-norad", ""]
        else:
            for nid in prefer_norads:
                cmd += ["--prefer-norad", nid]
    if exclude_norads:
        for nid in exclude_norads:
            cmd += ["--exclude-norad", nid]

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.stderr.strip():
        print(proc.stderr.strip(), file=sys.stderr)
    if proc.returncode != 0:
        raise RuntimeError(f"iridium_pass_planner exited with {proc.returncode}: {proc.stderr.strip()}")
    return json.loads((output_dir / "plan_summary.json").read_text(encoding="utf-8"))


def load_window_details(detail_csv: Path) -> dict[int, list[dict[str, str]]]:
    by_wid: dict[int, list[dict[str, str]]] = defaultdict(list)
    with detail_csv.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            by_wid[int(row["window_id"])].append(row)
    return by_wid


def format_sat_detail_list(details: list[dict[str, str]]) -> str:
    parts = []
    for d in details:
        el = float(d["max_elevation_deg"])
        az0 = float(d["az_start_deg"])
        az1 = float(d["az_end_deg"])
        label = f"{d['name']} ({d['norad_id']})"
        coloc = (d.get("colocated_norad_ids") or "").strip()
        if coloc:
            coloc_fmt = ", ".join(x.strip() for x in coloc.split(";") if x.strip())
            if coloc_fmt:
                label += f" [+ co-located {coloc_fmt}]"
        parts.append(f"{label}: max {el:.1f}°, az {az0:.0f}°–{az1:.0f}°")
    return "; ".join(parts)


def enrich_and_write_windows(
    raw_csv: Path,
    detail_csv: Path,
    out_csv: Path,
    tz: ZoneInfo,
    include_seconds_3plus: bool = False,
) -> list[dict[str, Any]]:
    details = load_window_details(detail_csv)
    rows: list[dict[str, Any]] = []
    with raw_csv.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            wid = int(r["window_id"])
            dur = int(r["duration_s"])
            rows.append(
                {
                    "window_id": wid,
                    "start_utc": r["start_utc"],
                    "end_utc_exclusive": r["end_utc_exclusive"],
                    "start_local": to_local_str(r["start_utc"], tz),
                    "end_local": to_local_str(r["end_utc_exclusive"], tz),
                    "duration_s": dur,
                    "duration_mmss": format_duration(dur),
                    "peak_satellites": int(r["peak_satellites"]),
                    "seconds_3plus": int(r["seconds_3plus"]),
                    "satellites": r["satellites"],
                    "satellite_details": format_sat_detail_list(details[wid]),
                    "details": details[wid],
                }
            )

    # Sort chronologically by start time, then compute duration rank.
    rows.sort(key=lambda x: x["start_utc"])
    max_dur = max((r["duration_s"] for r in rows), default=0)
    ranked_ids = [
        r["window_id"]
        for r in sorted(rows, key=lambda x: (-x["duration_s"], x["start_utc"]))
    ]
    rank_map = {wid: idx + 1 for idx, wid in enumerate(ranked_ids)}

    for idx, r in enumerate(rows, 1):
        r["window_id"] = idx
        r["duration_rank"] = rank_map[r["window_id"]] if r["window_id"] in rank_map else idx
        r["is_longest"] = bool(max_dur > 0 and r["duration_s"] == max_dur)

    # Recompute rank_map cleanly after re-indexing
    ranked_after = sorted(rows, key=lambda x: (-x["duration_s"], x["start_utc"]))
    for rank_idx, r in enumerate(ranked_after, 1):
        r["duration_rank"] = rank_idx

    fieldnames = [
        "window_id",
        "is_longest",
        "duration_rank",
        "start_local",
        "end_local",
        "duration_s",
        "duration_mmss",
        "peak_satellites",
    ]
    if include_seconds_3plus:
        fieldnames.append("seconds_3plus")
    fieldnames += [
        "satellites",
        "satellite_details",
        "start_utc",
        "end_utc_exclusive",
    ]

    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            out_row = {k: r[k] for k in fieldnames}
            out_row["is_longest"] = "YES" if r["is_longest"] else ""
            writer.writerow(out_row)

    return rows


def enrich_and_write_passes(raw_csv: Path, out_csv: Path, tz: ZoneInfo) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with raw_csv.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            dur = int(r["duration_s"])
            rows.append(
                {
                    "norad_id": r["norad_id"],
                    "name": r["name"],
                    "start_local": to_local_str(r["start_utc"], tz),
                    "end_local": to_local_str(r["end_utc_exclusive"], tz),
                    "duration_s": dur,
                    "duration_mmss": format_duration(dur),
                    "max_elevation_deg": float(r["max_elevation_deg"]),
                    "az_start_deg": float(r["az_start_deg"]),
                    "az_end_deg": float(r["az_end_deg"]),
                    "az_span_deg": float(r["az_span_deg"]),
                    "start_utc": r["start_utc"],
                    "end_utc_exclusive": r["end_utc_exclusive"],
                    "colocated_norad_ids": r.get("colocated_norad_ids", ""),
                }
            )
    fieldnames = [
        "norad_id",
        "name",
        "start_local",
        "end_local",
        "duration_s",
        "duration_mmss",
        "max_elevation_deg",
        "az_start_deg",
        "az_end_deg",
        "az_span_deg",
        "start_utc",
        "end_utc_exclusive",
        "colocated_norad_ids",
    ]
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
    return rows


def print_table(headers: list[str], rows: list[list[str]]) -> None:
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    sep = "+-" + "-+-".join("-" * w for w in widths) + "-+"
    fmt = "| " + " | ".join(f"{{:<{w}}}" for w in widths) + " |"
    print(sep)
    print(fmt.format(*headers))
    print(sep)
    for row in rows:
        print(fmt.format(*row))
    print(sep)


def print_plan_report(
    summary: dict[str, Any],
    excluded: list[dict[str, str]],
    w3: list[dict[str, Any]],
    w2: list[dict[str, Any]],
    tz_name: str,
    top_longest: int,
    max_2sat_rows: int = 40,
) -> None:
    masks_str = (
        ", ".join(f"{m['start_deg']:g}°–{m['end_deg']:g}°" for m in summary["excluded_azimuths"])
        if summary["excluded_azimuths"]
        else "None (full 360° sky)"
    )
    coloc_list = summary.get("excluded_colocated", [])
    manual_list = summary.get("excluded_manual", [])
    print("=" * 96)
    print("IRIDIUM WORKING-SATELLITE PASS PLANNER")
    print("=" * 96)
    print(
        f"Site (WGS84):   lat={summary['latitude_deg']:.6f}°, lon={summary['longitude_deg']:.6f}°, "
        f"alt={summary['altitude_m']:.1f} m"
    )
    print(
        f"Window:         {to_local_str(summary['start_utc'], ZoneInfo(tz_name))} "
        f"for {summary['span_hours']:g} h (step={summary['step_s']} s, tz={tz_name})"
    )
    print(
        f"Visibility:     min_el >= {summary['min_elevation_deg']:g}° | "
        f"Azimuth mask excluded: {masks_str}"
    )
    print(
        f"TLE Source:     {summary['tle_source']}"
    )
    print(
        f"Catalog:        {summary['total_catalog_objects']} total -> "
        f"{summary['working_satellites']} working slots ({summary['period_center_min']:.2f} ± "
        f"{summary['period_tolerance_min']:.2f} min), {summary['excluded_satellites']} spares excluded, "
        f"{len(coloc_list)} co-located merged (<{summary.get('colocated_threshold_km', 200):g} km)"
        + (f", {len(manual_list)} manually excluded" if manual_list else "")
    )
    print(
        f"Element Age:    min={summary['min_element_age_days']:.2f} d, "
        f"max={summary['max_element_age_days']:.2f} d"
    )
    if summary["elements_stale"]:
        print(
            f"*** WARNING: Orbital elements are older than {summary['stale_warning_days']:g} days "
            f"(max {summary['max_element_age_days']:.2f} d)! Refresh TLEs from CelesTrak. ***"
        )
    print()

    # Excluded spares printout
    print(f"--- EXCLUDED NON-OPERATIONAL / PARKED SPARES ({len(excluded)}) ---")
    if excluded:
        ex_rows = [
            [
                e["norad_id"],
                e["name"],
                f"{float(e['period_min']):.4f} min",
                f"{float(e['inclination_deg']):.4f}°",
                e["reason"],
            ]
            for e in excluded
        ]
        print_table(["NORAD", "Name", "Period", "Inclination", "Reason"], ex_rows)
    else:
        print("  None excluded.")
    print()

    # Merged co-located slots printout
    print(f"--- MERGED CO-LOCATED SLOTS ({len(coloc_list)}) ---")
    if coloc_list:
        co_rows = [
            [
                c["norad_id"],
                c["name"],
                c["kept_norad_id"],
                f"{float(c['min_sep_km']):.1f}–{float(c['max_sep_km']):.1f} km",
                c["reason"],
            ]
            for c in coloc_list
        ]
        print_table(["Excluded NORAD", "Name", "Kept NORAD", "Separation", "Reason"], co_rows)
    else:
        print("  None merged.")
    print()

    if manual_list:
        print(f"--- MANUALLY EXCLUDED NORAD IDs ({len(manual_list)}) ---")
        m_rows = [[m["norad_id"], m["name"], m["reason"]] for m in manual_list]
        print_table(["NORAD", "Name", "Reason"], m_rows)
        print()

    # Longest 3+ satellite highlight
    print(f"--- LONGEST 3+ WORKING SATELLITE WINDOWS (TOP {min(top_longest, len(w3))} of {len(w3)}) ---")
    if w3:
        top_w3 = sorted(w3, key=lambda r: (-r["duration_s"], r["start_utc"]))[:top_longest]
        hl_rows = [
            [
                f"#{r['duration_rank']}" + (" ★" if r["is_longest"] else ""),
                r["start_local"],
                r["end_local"],
                f"{r['duration_s']}s ({r['duration_mmss']})",
                str(r["peak_satellites"]),
                r["satellite_details"],
            ]
            for r in top_w3
        ]
        print_table(["Rank", "Start (Local)", "End (Local)", "Duration", "Peak", "Satellites (Max El, Az Range)"], hl_rows)
    else:
        print("  No 3+ working-satellite windows found in this interval.")
    print()

    # All 3+ windows sorted chronologically
    print(f"--- ALL 3+ WORKING SATELLITE WINDOWS (SORTED BY START TIME, n={len(w3)}) ---")
    if w3:
        t3_rows = [
            [
                f"{r['window_id']}" + (" ★" if r["is_longest"] else ""),
                r["start_local"],
                r["end_local"],
                f"{r['duration_s']}s ({r['duration_mmss']})",
                str(r["peak_satellites"]),
                r["satellite_details"],
            ]
            for r in w3
        ]
        print_table(["#", "Start (Local)", "End (Local)", "Duration", "Peak", "Satellites (Max El, Az Range)"], t3_rows)
    else:
        print("  None.")
    print()

    # 2+ satellite windows separately
    pure_2 = sum(1 for r in w2 if r["peak_satellites"] == 2)
    print(
        f"--- 2-SATELLITE WINDOWS (CONTIGUOUS >=2 WORKING SATELLITES, n={len(w2)}, "
        f"pure-2-sat={pure_2}) ---"
    )
    if w2:
        shown = w2[:max_2sat_rows]
        t2_rows = [
            [
                str(r["window_id"]),
                r["start_local"],
                r["end_local"],
                f"{r['duration_s']}s ({r['duration_mmss']})",
                str(r["peak_satellites"]),
                r["satellite_details"],
            ]
            for r in shown
        ]
        print_table(["#", "Start (Local)", "End (Local)", "Duration", "Peak", "Satellites (Max El, Az Range)"], t2_rows)
        if len(w2) > max_2sat_rows:
            print(
                f"  ... showing first {max_2sat_rows} of {len(w2)} windows. "
                "See windows_2sat.csv for the complete list."
            )
    else:
        print("  None.")
    print()


def run_single_plan(
    binary: Path,
    output_dir: Path,
    *,
    tle_file: Path | None,
    tle_dir: Path | None,
    lat: float,
    lon: float,
    alt: float,
    start_utc: str,
    span_hours: float,
    step_s: int,
    min_el: float,
    exclude_az: list[str],
    period_center: float,
    period_tol: float,
    include_spares: bool,
    stale_warn_days: float,
    tz_name: str,
    colocated_km: float = 200.0,
    prefer_norads: list[str] | None = None,
    exclude_norads: list[str] | None = None,
) -> tuple[dict[str, Any], list[dict[str, str]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    tz = ZoneInfo(tz_name)
    summary = invoke_cpp_planner(
        binary,
        output_dir,
        tle_file=tle_file,
        tle_dir=tle_dir,
        lat=lat,
        lon=lon,
        alt=alt,
        start_utc=start_utc,
        span_hours=span_hours,
        step_s=step_s,
        min_el=min_el,
        exclude_az=exclude_az,
        period_center=period_center,
        period_tol=period_tol,
        include_spares=include_spares,
        stale_warn_days=stale_warn_days,
        colocated_km=colocated_km,
        prefer_norads=prefer_norads,
        exclude_norads=exclude_norads,
    )
    with (output_dir / "excluded_spares.csv").open(newline="", encoding="utf-8") as f:
        excluded = list(csv.DictReader(f))
    w3 = enrich_and_write_windows(
        output_dir / "windows_3plus_raw.csv",
        output_dir / "windows_3plus_satellites.csv",
        output_dir / "windows_3plus.csv",
        tz,
        include_seconds_3plus=False,
    )
    w2 = enrich_and_write_windows(
        output_dir / "windows_2sat_raw.csv",
        output_dir / "windows_2sat_satellites.csv",
        output_dir / "windows_2sat.csv",
        tz,
        include_seconds_3plus=True,
    )
    passes = enrich_and_write_passes(
        output_dir / "satellite_passes_raw.csv",
        output_dir / "satellite_passes.csv",
        tz,
    )
    return summary, excluded, w3, w2, passes


def run_validation_20261129(binary: Path, output_dir: Path, tz_name: str = "America/Chicago") -> None:
    """Validate pass planner against the 2026-11-29 21:25-22:05 CST live run."""
    run_dir = RESULTS_DIR / "windows_live_20261129_212524_19f522"
    review_dir = RESULTS_DIR / "windows_live_20261129_212524_19f522_angle_gain_review_20261129_v3"
    tle_file = ORBITS_DIR / "tle_data" / "tle11_29_26"
    for p in (run_dir / "decoded_ira_review.csv", run_dir / "ira_seed_events.csv", review_dir / "reception_angles.csv", tle_file):
        if not p.is_file():
            raise FileNotFoundError(f"Validation input missing: {p}")

    # Recording site from windows_live_20261129_212524_19f522/test_assumptions.txt:14-16
    lat, lon, alt = 44.971789, -93.220045, 336.0
    # 2026-11-29 21:25:00 CST = 2026-11-30T03:25:00Z; 40 minutes -> 22:05:00 CST
    start_utc = "2026-11-30T03:25:00Z"
    span_hours = 40.0 / 60.0

    output_dir.mkdir(parents=True, exist_ok=True)
    sum_full, ex_full, w3_full, w2_full, passes_full = run_single_plan(
        binary,
        output_dir / "unmasked_360",
        tle_file=tle_file,
        tle_dir=None,
        lat=lat,
        lon=lon,
        alt=alt,
        start_utc=start_utc,
        span_hours=span_hours,
        step_s=1,
        min_el=15.0,
        exclude_az=[],
        period_center=100.40,
        period_tol=0.10,
        include_spares=False,
        stale_warn_days=3.0,
        tz_name=tz_name,
    )
    sum_east, _, w3_east, w2_east, passes_east = run_single_plan(
        binary,
        output_dir / "masked_east_45_135",
        tle_file=tle_file,
        tle_dir=None,
        lat=lat,
        lon=lon,
        alt=alt,
        start_utc=start_utc,
        span_hours=span_hours,
        step_s=1,
        min_el=15.0,
        exclude_az=["45:135"],
        period_center=100.40,
        period_tol=0.10,
        include_spares=False,
        stale_warn_days=3.0,
        tz_name=tz_name,
    )
    # Also run with spares included to check which parked spares crossed >=15 deg
    _, _, w3_spares, _, passes_spares = run_single_plan(
        binary,
        output_dir / "with_spares_reference",
        tle_file=tle_file,
        tle_dir=None,
        lat=lat,
        lon=lon,
        alt=alt,
        start_utc=start_utc,
        span_hours=span_hours,
        step_s=1,
        min_el=15.0,
        exclude_az=[],
        period_center=100.40,
        period_tol=0.10,
        include_spares=True,
        stale_warn_days=3.0,
        tz_name=tz_name,
        colocated_km=0.0,
    )

    # Map decoded_ira_review.csv -> NORAD ID using ira_seed_events.csv
    sat_id_to_norad: dict[str, str] = {}
    with (run_dir / "ira_seed_events.csv").open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("norad_status") == "confirmed" and r.get("nearest_norad_id"):
                sat_id_to_norad[r["decoded_satellite_id"]] = r["nearest_norad_id"]

    ira_counts: dict[str, int] = defaultdict(int)
    ira_snrs: dict[str, list[float]] = defaultdict(list)
    with (run_dir / "decoded_ira_review.csv").open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            nid = sat_id_to_norad.get(r["satellite_id"])
            if nid:
                ira_counts[nid] += 1
                ira_snrs[nid].append(float(r["snr_db"]))

    c3_counts: dict[str, int] = defaultdict(int)
    obs_els: dict[str, list[float]] = defaultdict(list)
    obs_azs: dict[str, list[float]] = defaultdict(list)
    with (review_dir / "reception_angles.csv").open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            nid = r["norad_id"]
            if r["kind"] == "C3":
                c3_counts[nid] += 1
            obs_els[nid].append(float(r["elevation_deg"]))
            obs_azs[nid].append(float(r["azimuth_deg"]))

    # Aggregate predicted passes per NORAD ID
    def agg_passes(plist: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for p in plist:
            nid = p["norad_id"]
            if nid not in out:
                out[nid] = dict(p)
            else:
                out[nid]["duration_s"] += p["duration_s"]
                out[nid]["max_elevation_deg"] = max(out[nid]["max_elevation_deg"], p["max_elevation_deg"])
                out[nid]["end_local"] = p["end_local"]
        return out

    pred_full = agg_passes(passes_full)
    pred_east = agg_passes(passes_east)
    pred_all = agg_passes(passes_spares)
    excluded_ids = {e["norad_id"]: e for e in ex_full}

    print("=" * 108)
    print("VALIDATION AGAINST LIVE RUN: windows_live_20261129_212524_19f522 (2026-11-29 21:25–22:05 CST)")
    print("=" * 108)
    print(f"Site: {lat:.6f}°, {lon:.6f}°, {alt:.1f} m | TLE: tle11_29_26 | Capture ended: 22:04:30 CST")
    print(
        f"Working slots in catalog: {sum_full['working_satellites']}/{sum_full['total_catalog_objects']} "
        f"(excluded {len(ex_full)} parked spares, {sum_full.get('excluded_colocated_count', 0)} co-located merged)"
    )
    print()

    def circular_az_range(az_list: list[float]) -> str:
        if not az_list:
            return "—"
        if len(az_list) == 1:
            return f"{az_list[0]:.0f}°–{az_list[0]:.0f}°"
        pts = sorted(a % 360.0 for a in az_list)
        max_gap = -1.0
        gap_idx = 0
        for i in range(len(pts)):
            nxt = pts[(i + 1) % len(pts)]
            gap = (nxt - pts[i]) % 360.0
            if gap > max_gap:
                max_gap = gap
                gap_idx = i
        start_az = pts[(gap_idx + 1) % len(pts)]
        end_az = pts[gap_idx]
        return f"{start_az:.0f}°–{end_az:.0f}°"

    val_rows: list[dict[str, Any]] = []
    table_rows: list[list[str]] = []
    for nid, p in sorted(pred_full.items(), key=lambda kv: kv[1]["start_utc"]):
        in_east = pred_east.get(nid)
        n_ira = ira_counts.get(nid, 0)
        n_c3 = c3_counts.get(nid, 0)
        obs_el_str = f"{min(obs_els[nid]):.1f}°–{max(obs_els[nid]):.1f}°" if obs_els[nid] else "—"
        obs_az_str = circular_az_range(obs_azs[nid])
        east_dur = in_east["duration_s"] if in_east else 0
        east_impacted = east_dur < p["duration_s"]
        if n_ira > 0 or n_c3 > 0:
            if east_impacted and min(obs_azs[nid], default=0.0) >= 150.0:
                status = "PARTIAL (SSE >=162° only; east blocked)"
            else:
                status = "RECEIVED"
        elif east_impacted:
            status = "MISSED (eastern pass; east blocked)"
        elif p["start_local"] >= "2026-11-29 22:02":
            status = "MISSED (late rise near 22:04:30 end)"
        else:
            status = "MISSED"

        rec = {
            "norad_id": nid,
            "name": p["name"],
            "orbit_class": "working",
            "pred_start_local": p["start_local"][11:19],
            "pred_end_local": p["end_local"][11:19],
            "pred_dur_360_s": p["duration_s"],
            "pred_dur_east_mask_s": east_dur,
            "pred_max_el_deg": f"{p['max_elevation_deg']:.1f}",
            "pred_az_range": f"{p['az_start_deg']:.0f}°–{p['az_end_deg']:.0f}°",
            "rx_ira": n_ira,
            "rx_c3": n_c3,
            "obs_el_range": obs_el_str,
            "obs_az_range": obs_az_str,
            "status": status,
        }
        val_rows.append(rec)
        table_rows.append(
            [
                f"{p['name']} ({nid})",
                f"{rec['pred_start_local']}–{rec['pred_end_local']}",
                f"{p['duration_s']}s / {east_dur}s",
                f"{p['max_elevation_deg']:.1f}°",
                rec["pred_az_range"],
                str(n_ira),
                str(n_c3),
                obs_az_str,
                status,
            ]
        )

    print("--- PREDICTED WORKING SATELLITES (>=15°) VS ACTUALLY RECEIVED ---")
    print_table(
        ["Satellite (NORAD)", "Pass (CST)", "Dur 360/Mask", "MaxEl", "Pred Az", "IRAs", "C3", "Obs Az", "Outcome"],
        table_rows,
    )
    print()

    # Check excluded parked spares that crossed >=15°
    spare_rows: list[list[str]] = []
    for nid, p in sorted(pred_all.items(), key=lambda kv: kv[1]["start_utc"]):
        if nid not in excluded_ids:
            continue
        ex = excluded_ids[nid]
        n_ira = ira_counts.get(nid, 0)
        n_c3 = c3_counts.get(nid, 0)
        val_rows.append(
            {
                "norad_id": nid,
                "name": p["name"],
                "orbit_class": "excluded_parked_spare",
                "pred_start_local": p["start_local"][11:19],
                "pred_end_local": p["end_local"][11:19],
                "pred_dur_360_s": p["duration_s"],
                "pred_dur_east_mask_s": 0,
                "pred_max_el_deg": f"{p['max_elevation_deg']:.1f}",
                "pred_az_range": f"{p['az_start_deg']:.0f}°–{p['az_end_deg']:.0f}°",
                "rx_ira": n_ira,
                "rx_c3": n_c3,
                "obs_el_range": "—",
                "obs_az_range": "—",
                "status": f"EXCLUDED SPARE (period {float(ex['period_min']):.3f} min)",
            }
        )
        spare_rows.append(
            [
                f"{p['name']} ({nid})",
                f"{float(ex['period_min']):.4f} min",
                f"{p['max_elevation_deg']:.1f}°",
                f"{p['az_start_deg']:.0f}°–{p['az_end_deg']:.0f}°",
                str(n_ira),
                str(n_c3),
            ]
        )

    print("--- EXCLUDED PARKED SPARES PASSING >=15° DURING 21:25–22:05 CST (ALL 0 RECEIVED) ---")
    print_table(["Spare (NORAD)", "Period", "MaxEl", "Pred Az", "IRAs", "C3"], spare_rows)
    print()

    # Check any low-elevation (<15°) received working satellites
    low_el_received = [nid for nid in set(ira_counts) | set(c3_counts) if nid not in pred_full]
    if low_el_received:
        print("Low-elevation (<15°) working satellites also received during capture:")
        for nid in sorted(low_el_received):
            el_rng = f"{min(obs_els[nid]):.1f}°–{max(obs_els[nid]):.1f}°" if obs_els[nid] else "?"
            az_rng = f"{min(obs_azs[nid]):.0f}°–{max(obs_azs[nid]):.0f}°" if obs_azs[nid] else "?"
            print(f"  - NORAD {nid}: IRAs={ira_counts.get(nid, 0)}, C3={c3_counts.get(nid, 0)}, obs el={el_rng}, az={az_rng}")
        print()

    print("--- OVERLAP WINDOW COMPARISON (21:25–22:05 CST, min_el >= 15°) ---")
    comp_rows = [
        [
            "With parked spares (old planner)",
            str(len(w3_spares)),
            f"{sum(r['duration_s'] for r in w3_spares)}s",
            "—",
        ],
        [
            "Working only, full 360° sky",
            str(len(w3_full)),
            f"{sum(r['duration_s'] for r in w3_full)}s",
            f"{len(w2_full)} windows ({sum(r['duration_s'] for r in w2_full)}s)",
        ],
        [
            "Working only, east mask 45–135°",
            str(len(w3_east)),
            f"{sum(r['duration_s'] for r in w3_east)}s",
            f"{len(w2_east)} windows ({sum(r['duration_s'] for r in w2_east)}s)",
        ],
    ]
    print_table(["Scenario", "3+ Sat Windows", "Total 3+ Time", "2+ Sat Windows"], comp_rows)
    print()

    out_csv = output_dir / "validation_20261129.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(val_rows[0].keys()))
        writer.writeheader()
        writer.writerows(val_rows)
    print(f"Validation CSV saved to: {out_csv}")


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Iridium working-satellite pass planner (SGP4 1s propagation, spare filtering, azimuth masking)."
    )
    p.add_argument("--config", type=Path, default=DEFAULT_INI, help=f"INI config file (default: {DEFAULT_INI})")
    p.add_argument("--lat", type=float, default=None, help="Receiver WGS84 latitude in degrees")
    p.add_argument("--lon", type=float, default=None, help="Receiver WGS84 longitude in degrees")
    p.add_argument("--alt", type=float, default=None, help="Receiver WGS84 altitude in meters")
    p.add_argument("--min-el", type=float, default=None, help="Minimum elevation in degrees (default 15)")
    p.add_argument("--span-hours", type=float, default=None, help="Forecast span in hours (default 48)")
    p.add_argument("--step", type=int, default=None, help="Propagation step in seconds (default 1)")
    p.add_argument("--start-utc", type=str, default=None, help="Start UTC ISO-8601 or 'now'")
    p.add_argument(
        "--exclude-az",
        action="append",
        default=[],
        metavar="START:END",
        help="Exclude azimuth sector in deg (repeatable, e.g. --exclude-az 45:135)",
    )
    p.add_argument(
        "--compare-az-mask",
        type=str,
        default=None,
        metavar="START:END",
        help="Run both unmasked (360°) and masked (START:END) and print side-by-side comparison",
    )
    p.add_argument("--tle-file", type=Path, default=None, help="Use a local TLE or CelesTrak GP CSV file")
    p.add_argument("--tle-dir", type=Path, default=None, help="Use newest dated tleMM_DD_YY file in directory")
    p.add_argument("--tle-url", type=str, default=None, help="Override CelesTrak TLE download URL")
    p.add_argument("--period-center-min", type=float, default=None, help="Operational period center min (default 100.40)")
    p.add_argument("--period-tol-min", type=float, default=None, help="Operational period tolerance min (default 0.10)")
    p.add_argument("--include-spares", action="store_true", help="Include parked spares (disable period filter)")
    p.add_argument(
        "--colocated-km",
        type=float,
        default=None,
        help="Merge co-located pairs staying < KM apart over full span (default 200; 0 disables)",
    )
    p.add_argument(
        "--prefer-norad",
        action="append",
        default=[],
        metavar="ID",
        help="Preferred representative NORAD ID for co-located slots (repeatable; default 43570)",
    )
    p.add_argument(
        "--exclude-norad",
        action="append",
        default=[],
        metavar="ID",
        help="Manually exclude NORAD ID before planning (repeatable)",
    )
    p.add_argument("--stale-warn-days", type=float, default=None, help="Warn if elements older than N days (default 3)")
    p.add_argument("--timezone", type=str, default=None, help="Display timezone (default America/Chicago)")
    p.add_argument("--output", type=Path, default=None, help="Output folder for CSVs and summary")
    p.add_argument("--top-longest", type=int, default=None, help="Number of longest 3+ windows to highlight")
    p.add_argument("--binary", type=str, default=None, help="Path to compiled iridium_pass_planner C++ binary")
    p.add_argument("--no-auto-build", action="store_true", help="Do not auto-build C++ binary if missing")
    p.add_argument(
        "--validate-20261129",
        action="store_true",
        help="Validate predicted working satellites against the 2026-11-29 21:25–22:05 CST live run",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    ini = parse_ini(args.config) if args.config and args.config.is_file() else {}

    def get_float(cli_val: float | None, key: str, fallback: float) -> float:
        if cli_val is not None:
            return cli_val
        return float(ini[key]) if ini.get(key) else fallback

    def get_int(cli_val: int | None, key: str, fallback: int) -> int:
        if cli_val is not None:
            return cli_val
        return int(ini[key]) if ini.get(key) else fallback

    def get_str(cli_val: str | None, key: str, fallback: str) -> str:
        if cli_val is not None:
            return cli_val
        return ini[key] if ini.get(key) else fallback

    tz_name = get_str(args.timezone, "timezone", "America/Chicago")
    binary = find_or_build_binary(args.binary, auto_build=not args.no_auto_build)

    if args.validate_20261129:
        out_dir = args.output or (SCRIPT_DIR / "results" / "validation_20261129")
        run_validation_20261129(binary, out_dir, tz_name=tz_name)
        return 0

    lat = get_float(args.lat, "latitude_deg", 44.9)
    lon = get_float(args.lon, "longitude_deg", -93.21)
    alt = get_float(args.alt, "altitude_m", get_float(None, "ellipsoidal_height_m", 300.0))
    min_el = get_float(args.min_el, "min_elevation_deg", 15.0)
    span_hours = get_float(args.span_hours, "span_hours", 48.0)
    step_s = get_int(args.step, "step_s", 1)
    start_utc = get_str(args.start_utc, "start_utc", "now")
    period_center = get_float(args.period_center_min, "period_center_min", 100.40)
    period_tol = get_float(args.period_tol_min, "period_tolerance_min", 0.10)
    colocated_km = get_float(args.colocated_km, "colocated_threshold_km", 200.0)
    stale_warn_days = get_float(args.stale_warn_days, "stale_warning_days", 3.0)
    top_longest = get_int(args.top_longest, "top_longest", 5)
    include_spares = args.include_spares or (ini.get("include_spares", "").lower() == "true")
    tle_url = get_str(args.tle_url, "tle_url", DEFAULT_CELESTRAK_TLE_URL)

    exclude_az = list(args.exclude_az)
    if not exclude_az and ini.get("exclude_azimuth"):
        exclude_az = [s.strip() for s in ini["exclude_azimuth"].split(",") if s.strip()]

    prefer_norads: list[str] | None = None
    if args.prefer_norad:
        prefer_norads = [s.strip() for item in args.prefer_norad for s in item.split(",") if s.strip()]
    elif "prefer_norad" in ini:
        prefer_norads = [s.strip() for s in ini["prefer_norad"].split(",") if s.strip()]

    exclude_norads = [s.strip() for item in args.exclude_norad for s in item.split(",") if s.strip()]
    if ini.get("exclude_norad"):
        for s in ini["exclude_norad"].split(","):
            s = s.strip()
            if s and s not in exclude_norads:
                exclude_norads.append(s)

    stamp = dt.datetime.now(ZoneInfo(tz_name)).strftime("%Y%m%d_%H%M%S")
    if args.output:
        output_dir = args.output
    else:
        base_out = Path(ini.get("output_directory", "results"))
        if not base_out.is_absolute():
            base_out = (args.config.parent if args.config else SCRIPT_DIR) / base_out
        output_dir = base_out / f"plan_{stamp}"
    output_dir.mkdir(parents=True, exist_ok=True)

    tle_file: Path | None = args.tle_file or (Path(ini["tle_file"]) if ini.get("tle_file") else None)
    tle_dir: Path | None = args.tle_dir or (Path(ini["tle_dir"]) if ini.get("tle_dir") else None)
    if tle_file is not None and not tle_file.is_absolute() and args.tle_file is None:
        tle_file = args.config.parent / tle_file
    if tle_dir is not None and not tle_dir.is_absolute() and args.tle_dir is None:
        tle_dir = args.config.parent / tle_dir

    if tle_file is None and tle_dir is None:
        print(f"Downloading fresh Iridium NEXT TLEs from CelesTrak ({tle_url}) ...", file=sys.stderr)
        tle_file = download_celestrak_tle(tle_url, output_dir / "iridium_next_celestrak.tle")
        print(f"Saved TLE snapshot to {tle_file}", file=sys.stderr)

    if args.compare_az_mask:
        sum_a, ex_a, w3_a, w2_a, _ = run_single_plan(
            binary,
            output_dir / "unmasked_360",
            tle_file=tle_file,
            tle_dir=tle_dir,
            lat=lat,
            lon=lon,
            alt=alt,
            start_utc=start_utc,
            span_hours=span_hours,
            step_s=step_s,
            min_el=min_el,
            exclude_az=[],
            period_center=period_center,
            period_tol=period_tol,
            include_spares=include_spares,
            stale_warn_days=stale_warn_days,
            tz_name=tz_name,
            colocated_km=colocated_km,
            prefer_norads=prefer_norads,
            exclude_norads=exclude_norads,
        )
        sum_b, _, w3_b, w2_b, _ = run_single_plan(
            binary,
            output_dir / "masked",
            tle_file=tle_file,
            tle_dir=tle_dir,
            lat=lat,
            lon=lon,
            alt=alt,
            start_utc=start_utc,
            span_hours=span_hours,
            step_s=step_s,
            min_el=min_el,
            exclude_az=[args.compare_az_mask],
            period_center=period_center,
            period_tol=period_tol,
            include_spares=include_spares,
            stale_warn_days=stale_warn_days,
            tz_name=tz_name,
            colocated_km=colocated_km,
            prefer_norads=prefer_norads,
            exclude_norads=exclude_norads,
        )
        print_plan_report(sum_a, ex_a, w3_a, w2_a, tz_name, top_longest)
        print("=" * 96)
        print(f"AZIMUTH MASK COMPARISON: FULL 360° SKY vs EXCLUDED {args.compare_az_mask}°")
        print("=" * 96)
        comp = [
            [
                "Full 360° sky",
                str(len(w3_a)),
                f"{sum(r['duration_s'] for r in w3_a)}s",
                f"{max((r['duration_s'] for r in w3_a), default=0)}s",
                str(len(w2_a)),
                f"{sum(r['duration_s'] for r in w2_a)}s",
            ],
            [
                f"Exclude az {args.compare_az_mask}°",
                str(len(w3_b)),
                f"{sum(r['duration_s'] for r in w3_b)}s",
                f"{max((r['duration_s'] for r in w3_b), default=0)}s",
                str(len(w2_b)),
                f"{sum(r['duration_s'] for r in w2_b)}s",
            ],
        ]
        print_table(
            ["Scenario", "3+ Windows", "Total 3+ Time", "Longest 3+", "2+ Windows", "Total 2+ Time"],
            comp,
        )
        print(f"\nOutputs saved under: {output_dir}")
        return 0

    summary, excluded, w3, w2, _ = run_single_plan(
        binary,
        output_dir,
        tle_file=tle_file,
        tle_dir=tle_dir,
        lat=lat,
        lon=lon,
        alt=alt,
        start_utc=start_utc,
        span_hours=span_hours,
        step_s=step_s,
        min_el=min_el,
        exclude_az=exclude_az,
        period_center=period_center,
        period_tol=period_tol,
        include_spares=include_spares,
        stale_warn_days=stale_warn_days,
        tz_name=tz_name,
        colocated_km=colocated_km,
        prefer_norads=prefer_norads,
        exclude_norads=exclude_norads,
    )
    print_plan_report(summary, excluded, w3, w2, tz_name, top_longest)
    print(f"CSV outputs written to: {output_dir}")
    print(f"  - {output_dir / 'windows_3plus.csv'}")
    print(f"  - {output_dir / 'windows_2sat.csv'}")
    print(f"  - {output_dir / 'satellite_passes.csv'}")
    print(f"  - {output_dir / 'excluded_spares.csv'}")
    print(f"  - {output_dir / 'excluded_colocated.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
