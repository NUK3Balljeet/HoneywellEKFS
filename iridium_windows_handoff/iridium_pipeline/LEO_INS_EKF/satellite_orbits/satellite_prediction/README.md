# Satellite prediction operation

Enter a location in `settings.ini`, run one command, then open the generated
`index.html`. Each run contains a **next 24 hours** forecast and a **next 3 days
(72 elapsed hours)** forecast, each with tables, graphs, full-horizon sky
animation and animations/graphs for the best recording windows.
Each horizon and each best window also gets an **Earth-fixed globe animation**
using `../visualization/globe_template.html`, alongside the sky animation.

This is an offline predictor of geometric catalog visibility. It does not
start the SDR, change recording/EKF settings or guarantee received signals.

## Run on this Windows computer

Edit [settings.ini](settings.ini), especially these fields:

```ini
latitude_deg=44.9046103
longitude_deg=-94.2744846
ellipsoidal_height_m=382
```

Longitude is east-positive: use a negative number for west. Height is WGS84
**ellipsoidal height**, not automatically height above mean sea level.

From PowerShell, run:

```powershell
Set-Location 'C:\Users\admiin\Desktop\Iridium_Windows_Handoff_20261124\iridium_windows_handoff\iridium_pipeline\LEO_INS_EKF\satellite_orbits\satellite_prediction'
powershell -NoProfile -ExecutionPolicy Bypass -File .\run_prediction.ps1 -Open
```

`-Open` opens the finished report in your browser. Omit it to only write files.
No administrator privileges, SDR or internet connection is needed to run with
the prepared dependencies. The first run/build on another computer requires
the dependencies below. Expect roughly a few minutes, depending on settings
and computer speed. Do not run multiple forecasts while capturing on a weak Pi.

The command automatically rebuilds only the prediction target. After a successful
build, `-SkipBuild` skips that step. Pass `-Python 'C:\full\path\python.exe'`
to select an interpreter, or `-Config 'C:\full\path\other_settings.ini'` to use
a separate location/settings file. Relative paths inside a settings file are
resolved against **that file's directory**, not the terminal's directory.

## Where every run goes

Default: this folder's `results` subfolder. The run directory uses the command
invocation time in `display_timezone`, for example:

```text
satellite_prediction/
  README.md
  settings.ini
  run_prediction.ps1
  results/
    11_29_26_11_00_am/
      index.html                  <- start here
      metadata.json
      globe_manifest.json
      prediction.log
      provenance_sha256.csv
      RUN_COMPLETE.txt
      inputs/
        settings_used.ini
        catalog.csv
        tle11_29_26               <- frozen input, actual selected filename
      next_24_hours/
        report.html
        tables/
          ranked_windows.csv
          ranked_windows.pdf
          ranked_window_intervals.csv
          overlap_intervals.csv
        plots/
          01_visibility_counts.png
          02_elevation_timeline.png
          03_ranked_windows.png
          best_window_01.png ...
        animations/
          overview.html
          globe_overview.html
          best_window_01.html ...
          best_window_01_globe.html ...
        data/
          visibility_timeline.csv
          sky_samples.csv
          globe_states.csv
          best_window_01_globe_states.csv ...
      next_3_days/
        ... same structure ...
```

A second invocation during the same minute appends `_02`, `_03`, etc. Existing
runs are never overwritten. Failed runs retain data/logs and `RUN_FAILED.txt`;
only a complete run has `RUN_COMPLETE.txt`.

Animations are **standalone HTML files**. Open them directly in a browser:
no server, internet, video codec or browser extension is needed. Press Play,
drag the time slider, change playback speed, or step one frame at a time. Sky
view uses north up/east right, horizon at the outside and zenith in the center.
Labels show Iridium names/numbers and NORAD IDs. Overview frames default to
60 simulated seconds apart; best-window frames default to 5 seconds apart.
Tables and graphs use the finer scientific sampling, even when the overview
animation skips a brief event. These are HTML animations, not MP4/GIF videos.

The **Globe** links open populated copies of the existing globe template, with
the supplied receiver, coastline, rotatable/zoomable WGS84 Earth, satellite
markers, geometric horizon links, time slider, speed selection and receiver-view
reset. Green timeline bars indicate predicted overlap at the ranking threshold;
they are not received-packet ticks. The sidebar hides below-horizon satellites
by default; a checkbox shows them too. Forecast objects are labeled as catalog
predictions, with no claimed decoded identities or radio reception.

Overview globes contain the full catalog at `animation_step_s`; best-window
globes contain satellites above the horizon at any scientific sample within
that window, exported at `best_animation_step_s`. C++ supplies ECEF positions,
elevations, ranges and first-order geometric Doppler at1626.270833MHz.
Both start and end display states are included. These end states are for
interpolation and do not add time to the half-open visibility/ranking windows.
Python only scales the exported coordinates for plotting and fills the template.
The full-precision C++ states remain in CSV. Counts use the preceding sampled
visibility row; linearly interpolated globe positions are playback only.

To keep long horizons readable, globe trails show up to one hour before/after
the displayed time, rather than every orbit over three days. Globe files are
larger than sky views because they embed Earth-fixed trajectories for the full
catalog; increasing `animation_step_s` reduces overview file size. Each file
still opens offline without a server. Open **generated** globe pages from the
report: opening `globe_template.html` itself has no data and shows a template
notice. Older forecast folders from before globe support lack the ECEF exports;
run the command again to generate a new complete forecast folder.

## Latest TLE selection and reproducibility

`tle_directory=../tle_data` uses the existing project's
`newestElementFile` function. It selects the **newest date in filenames** such
as `tle11_29_26`, not the newest filesystem modification time. Accepted filename
extensions and two/four-digit-year behavior are the same as the live project.
Multiple files for the newest date cause an explicit error rather than an
arbitrary choice. The selector never silently falls back from a malformed
newest snapshot to an older one. The catalog is selected once, copied into the
run, and that copy is used for both horizons. No TLE is downloaded.

The report/metadata show the selected input and maximum element ages. The input
settings, TLE and executable/rendering-source hashes are preserved. Numerical
results are calculated in C++ using the existing SGP4, WGS84 and ECEF frame
code. Python only formats tables, plots, local-time labels and animations.

## Settings you can adjust

| Setting | Default | Meaning |
|---|---|---|
| `latitude_deg`, `longitude_deg` | latest requested site | WGS84 coordinates |
| `ellipsoidal_height_m` |382 | Fixed observer height |
| `display_timezone` |`America/Chicago` | IANA timezone for labels and run-directory names, including DST |
| `tle_directory` |`../tle_data` | Local dated orbital snapshots |
| `output_directory` |`results` | Parent folder for all runs |
| `start_utc` |`now` | Command invocation time, or an explicit UTC instant such as `2026-11-29T17:00:00Z` |
| `sample_step_s` |5 | Scientific sample spacing; integer 1..60 dividing 60 |
| `elevation_masks_deg` |`0,10,15,20,30` | Up to 8 distinct masks; include 0, 10 and the ranking elevation |
| `minimum_satellites` |3 | Required simultaneous catalog count, configurable 2..16 |
| `ranking_elevation_deg` |15 | Integer elevation mask used for ranking recording windows |
| `capture_window_minutes` |30 | Length of each ranked capture opportunity, 5..180 |
| `candidate_step_s` |60 | How far candidate recording start times move each time |
| `best_windows` |6 | Number of nonoverlapping ranked windows per horizon, maximum 12 |
| `separation_minutes` |0 | Additional gap between selected recording windows |
| `animation_step_s` |60 | Full-horizon animation frame spacing |
| `best_animation_step_s` |5 | Best-window animation frame spacing |
| `animation_fps` |12 | Playback frames/second at 1× |

Candidate and animation steps must be sample-step multiples. If changing
`sample_step_s` to 60, also change `best_animation_step_s` to 60. A 1-second
scientific grid takes more time, memory and disk space. Horizons are always
24 and72 **elapsed** hours, not local calendar days around DST transitions.
The report states both forecast start and actual invocation time when replaying
a fixed `start_utc`.

## What the ranking means

The table follows the supplied example: rank, local/UTC recording window,
time and percentage with the requested minimum satellites above the selected
elevation, comparison columns above 10 degrees/the horizon, distinct satellites
and maximum simultaneous counts, and exact interval satellite lists. Printable
PDFs and CSVs accompany the HTML table and PNG summary.

1. Score each candidate capture by total sampled seconds with at least the
   requested number above the ranking elevation.
2. Break ties by time with at least one additional satellite, then the integral
   of the minimum-required satellite's elevation above the ranking threshold.
   This is an elevation heuristic, **not Doppler DOP or predicted EKF accuracy**.
3. Break exact remaining ties by earlier start. Greedily retain the highest
   scoring windows that do not overlap previously selected windows, including
   the configured additional gap. This does not optimize a whole-day schedule
   jointly. Candidate starts are aligned to the forecast's sampling grid.

Within each interval, the listed satellite IDs are simultaneously above the
mask. A recording window's distinct-satellite total is a union across time;
it must not be interpreted as that many simultaneous received satellites.
End times are exclusive. Interval accounting holds sampled states over their
following sample interval, so boundaries have sampling resolution, not exact
crossing solutions. Events shorter than the sample step may be missed.

High elevation/long overlap improves the opportunity to collect evidence but
does not model antenna pattern, trees/terrain/buildings, satellite beams or
transmission schedules, decoding, association, calibration or orbital errors.
All catalog objects are considered, including any spares in the input catalog.
An object in the TLE file is not proof of an active usable L-band transmitter.
Earth orientation is explicitly approximate: UT1=UTC, zero polar motion/LOD.

## Dependencies and Linux/Raspberry Pi

The prepared Windows tree uses its existing CMake/MinGW/Eigen tools and Python
with matplotlib/numpy/Pillow. A local `.python_deps` folder supplies timezone
data on this Windows computer. This folder is only a dependency cache, not an
alternative numerical implementation.

For a new Python installation, install the plotting dependencies once:

```powershell
python -m pip install -r .\requirements.txt
```

Linux/Pi uses the same C++ code and CMake target. With CMake, a C++17 compiler,
Eigen 3.4 headers and the Python packages installed:

```bash
cd /path/to/LEO_INS_EKF/satellite_orbits/satellite_prediction
python3 -m pip install -r requirements.txt  # use your normal virtual environment
bash run_prediction.sh
```

`PYTHON` selects the interpreter; `VISIBILITY_BUILD_DIR` selects the build
directory. A settings-file path may be passed as the first argument. The shell
script builds an orbital-only target with live SDR acquisition disabled.

For direct C++ use after CMake build:

```text
satellite_visibility --config /path/to/settings.ini --output /path/to/NEW_RUN
```

Then render `/path/to/NEW_RUN` with `python3 -B render_prediction.py NEW_RUN`.
The entry scripts normally do both steps, date naming and provenance for you.
Regression coverage is the `VisibilityPrediction` CTest suite.
