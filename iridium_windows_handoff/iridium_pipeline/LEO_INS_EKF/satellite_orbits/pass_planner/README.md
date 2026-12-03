# Iridium Working-Satellite Pass Planner

Finds upcoming time windows when **3 or more working Iridium satellites** (and separately **2+ satellites**) are simultaneously above a minimum elevation from a fixed receiver site.

It reuses the existing C++ SGP4 + TEME-to-ECEF library (`honeywell_orbits` in `iridium_pipeline/LEO_INS_EKF/satellite_orbits`) for fast 1-second propagation (~6–7 s for a full 48-hour forecast), filters out non-transmitting parked spares (`period` outside `100.40 ± 0.10 min`), merges co-located orbital-slot pairs that stay within `200 km` across the entire forecast span (e.g. Iridium 105 / `41921` merged into Iridium 166 / `43570`), and formats tables and CSVs in `America/Chicago` local time.

## Quick Start

### 1. Default 48-hour forecast (downloads fresh TLEs from CelesTrak)
Uses default site from `pass_planner.ini` (`lat=44.9`, `lon=-93.21`, `alt=300 m`, `min_el=15°`, `step=1 s`, `span=48 h`, `colocated_threshold_km=200`):

```bash
python3 iridium_windows_handoff/iridium_pipeline/LEO_INS_EKF/satellite_orbits/pass_planner/iridium_pass_planner.py
```

Windows PowerShell:
```powershell
.\iridium_windows_handoff\iridium_pipeline\LEO_INS_EKF\satellite_orbits\pass_planner\run_pass_planner.ps1
```

If the C++ binary (`iridium_pass_planner`) is not built yet, the wrapper automatically builds it via CMake (`-DBUILD_TESTING=OFF`, no FFTW required).

### 2. Use a local TLE file (offline) & custom site coordinates
Full decimal precision is supported on CLI or in `pass_planner.ini`:

```bash
python3 .../pass_planner/iridium_pass_planner.py \
  --tle-file iridium_windows_handoff/iridium_pipeline/LEO_INS_EKF/satellite_orbits/tle_data/tle11_29_26 \
  --lat 44.971789 --lon -93.220045 --alt 336 \
  --min-el 15 --span-hours 48 --step 1
```

You can also pass `--tle-dir .../tle_data` to pick the newest dated `tleMM_DD_YY` file automatically. If elements are older than 3 days (configurable via `--stale-warn-days`), a warning is printed.

### 3. Co-located slots & manual NORAD overrides
- Pairs whose ECEF separation stays under `--colocated-km` (default `200`, `0` disables) for the **entire** forecast span count as **1 slot** (brief polar crossings are never merged). Representative preference defaults to `43570` over `41921` (`--prefer-norad` / `prefer_norad=`), falling back to the lower NORAD ID.
- Manually exclude specific satellites with repeatable `--exclude-norad ID` (or `exclude_norad=` in `pass_planner.ini`).

### 4. Model an azimuth obstruction (e.g., east blockage 45°–135°)
Apply one or more masks with `--exclude-az START:END` (supports North wrap-around like `350:10`):

```bash
python3 .../pass_planner/iridium_pass_planner.py --exclude-az 45:135
```

Or compare **full 360° sky vs masked sky** side-by-side in one run:

```bash
python3 .../pass_planner/iridium_pass_planner.py --compare-az-mask 45:135
```

### 5. Validate against the 2026-11-29 live run (`21:25–22:05 CST`)
Compares predicted working satellites (with and without an east `45:135°` mask) and excluded parked spares (`43478`, `43482`, `43928`) against actual decoded IRAs and reception angles in `results/windows_live_20261129_212524_19f522*`:

```bash
python3 .../pass_planner/iridium_pass_planner.py --validate-20261129
```

## Outputs

Each run writes CSVs and a JSON summary into `--output` (default `pass_planner/results/plan_<timestamp>/`):

- `windows_3plus.csv` — chronological 3+ working-satellite windows (local `America/Chicago` & UTC times, duration, `is_longest` / `duration_rank`, satellites, max elevation, azimuth range).
- `windows_2sat.csv` — chronological 2+ working-satellite windows (`peak_satellites` and `seconds_3plus` included).
- `satellite_passes.csv` — individual working-satellite passes above `--min-el` and outside excluded azimuths.
- `excluded_spares.csv` — every excluded parked/non-operational spare with NORAD ID, name, orbital period, inclination, and reason.
- `excluded_colocated.csv` — every merged co-located satellite with kept representative NORAD ID, min/max separation (km), and reason.
- `plan_summary.json` — full run metadata, staleness status, and exclusion summaries.

## Building & Running Tests

```bash
cmake -S iridium_windows_handoff/iridium_pipeline/LEO_INS_EKF -B build-pass-planner -DCMAKE_BUILD_TYPE=Release
cmake --build build-pass-planner --target iridium_pass_planner TestPassPlanner -j 4
ctest --test-dir build-pass-planner -R PassPlanner --output-on-failure
python3 -m unittest iridium_windows_handoff/iridium_pipeline/LEO_INS_EKF/satellite_orbits/pass_planner/test_pass_planner.py -v
```
