# Iridium orbit propagation, decoded-ID association and Doppler prediction

For location-based 24-hour/3-day visibility tables, graphs and sky animations,
start with [satellite_prediction/README.md](satellite_prediction/README.md).

This C++ module takes GP orbital elements and decoded spacecraft ECEF positions,
propagates every candidate satellite to the observation UTC, and builds a
session-scoped decoded-ID → NORAD association. It exports Earth-fixed position
**and velocity**, forward geometric Doppler curves, and matched phase-frequency
observations. Python is used only to draw the exported results.

The main `iridium_pipeline.exe` now launches this stage and both plotting scripts
automatically. It prompts for missing recording-start UTC and receiver latitude,
longitude and ellipsoidal height, then writes results under `OUTPUT/orbits/`.
See the [main package instructions](../../README.md). The standalone commands
below remain available for reviewing existing CSVs without reprocessing IQ.
An explicitly supplied empty decoded CSV yields no associated trajectories;
whole-catalog propagation remains available only in catalog-only mode.

The main run also exports causal, IRA-initialized Channel 3 Doppler candidates
under `OUTPUT/channel3/`. See [Channel 3 tracking](CHANNEL3_TRACKING.md) for
carrier scaling, original grey-point ambiguity, causal confirmation, configurable
engineering gates and the still-unconfigured navigation uncertainty boundary.

The real-data review is in [`results/review_20261117/README_RESULTS.md`](results/review_20261117/README_RESULTS.md).
This stage does not solve receiver position, estimate TLE error covariance or
change the existing navigation filter. The supplied receiver coordinates are
inputs to forward prediction, not a position solution derived from Doppler.

## Folder organization and future orbital files

```text
satellite_orbits/
  tle_data/                      paste dated orbital snapshots here
    tle11_17_26                  original supplied file, moved unchanged
  include/                       catalog, time, frame and association APIs
  src/                           all new C++ propagation/association/CLI code
  third_party/sgp4/               unmodified Vallado C++ kernel, MIT license,
                                 source hashes and published verification data
  tests/TestOrbitPipeline.cpp    numerical and association tests
  run_recording_reviews.ps1      reproducible operator-supplied recordings
  plot_orbits.py                 plots C++ CSVs only
  results/review_20261117/       primary results for the two real recordings
  CMakeLists.txt                 builds within the existing EKF project
```

**Put each new reference file in `tle_data/`**, for example `tle11_18_26`.
The filename format is `tleMM_DD_YY`, with optional `.txt`, `.csv` or `.tle`.
Single-digit months/days and four-digit years are also accepted. Two-digit years
mean 2000–2099. The filename date is parsed as a calendar date, not sorted as text
and not taken from Windows modification time. All older files remain untouched.

The newest filename date is selected once at startup and held for that run;
adding a file during a run does not change its orbit model midstream. Run again
or reload the catalog explicitly to use a newly added snapshot.
Invalid filename dates fail
explicitly. Multiple files with the same newest date are ambiguous: use
`--tle-file PATH` to choose explicitly. A malformed newest snapshot is not
silently replaced by an older one. Build-time and runtime do not download or
overwrite orbital snapshots.

**The filename date selects a file; each satellite's own element epoch determines
its age.** Newest-file selection is the requested default, not a claim that a
November snapshot is the best reference for an October recording. Use
`--tle-file` when choosing a historical reference. No archive error model is
estimated in this implementation.

Your supplied `tle11_17_26` is actually CelesTrak **GP/OMM-keyword CSV**, containing
80 satellites. The loader supports that format and traditional 2LE/3LE text.
No lossy CSV-to-fixed-width-TLE conversion is needed. The GP CSV defaults are
Earth/TEME/UTC/SGP4, as documented by
[CelesTrak](https://celestrak.org/NORAD/documentation/gp-data-formats.php).
Incompatible explicit metadata, duplicate catalog IDs, malformed numbers and
bad traditional TLE checksums are rejected. This vendored record implementation
is guarded to numeric NORAD identifiers 1–99999; Alpha-5 and 9-digit identifiers
are not silently truncated. The supplied Iridium catalog fits that range.

## Processing and association rules

1. Convert the recording-relative `time_ms` into UTC using an explicit recording
   start. Observation timestamps require an ISO UTC `Z` suffix; local-time and
   daylight-saving conversion belongs in the recording metadata.
2. Read usable decoded `satellite_id` and `ecef_x/y/z_km`. These IDs are broadcast
   identifiers: they are **not assumed equal to NORAD IDs or object-name numbers**.
3. Only `position_type == spacecraft_position` and `header_id_usable == 1`
   provide positional association evidence. The current decoder's type label is
   a WGS-84 height heuristic, so the orbit matcher also checks spacecraft radius.
   Spot-beam ground positions cannot be matched directly to a satellite orbit.
4. Propagate all candidate GP elements with **SGP4 first**. The output is TEME
   position/velocity in km and km/s; convert to SI. The kernel uses WGS72 gravity
   constants appropriate to conventional GP/SGP4, while receiver geodetic
   coordinates use the project's existing WGS-84 ellipsoid.
5. Convert TEME to PEF using GMST82 at UT1, then apply polar motion. Velocity
   includes the `−omega × r` term. This is not a generic J2000 rotation. A supplied
   6×6 covariance is transformed with the complete position/velocity Jacobian.
6. Calculate 3D ECEF distances to decoded spacecraft position. Save the nearest,
   runner-up, their separation and each element's age. Provisional defaults are
   maximum distance **50 km**, runner-up margin **20 km**, element age **30 days**.
   These are editable engineering association gates, **not an orbit covariance**
   or guaranteed accuracy bound. Age over seven days also receives a review note.
7. Require **two distinct position observations separated by at least one second**
   to confirm an ID/NORAD mapping. One point stays tentative. Repeated copies of
   the same observation do not add evidence. A contradictory eligible match
   quarantines the mapping as `conflict`; it does not silently reassign the ID.
8. Save `id_associations.csv`. Use `--mapping-in` plus its original `--session`
   for later lookup/continuation. A new orbital snapshot propagates the saved
   **NORAD object**, not a fresh nearest neighbor at every prediction step.
   Session scoping prevents accidental reuse of broadcast IDs across unrelated
   recordings. Tentative trajectories are exported distinctly, but tentative IDs
   do not label frequency measurements.
9. For confirmed IDs, join only existing unique decoded-packet frequency matches.
   Anonymous frequency candidates never inherit an ID merely by lying near a
   curve. Partial/page errors outside the usable header remain visible rather
   than being silently erased. The original decoder and frequency CSVs are not
   modified.

The joined result is an offline **retrospective** session association: later
position evidence can identify earlier packets in the same session. An online
consumer must wait for confirmation or explicitly buffer tentative packets.

## Frame options and Doppler

For a supplied constant EOP set, pass all four:

```text
--dut1-s VALUE --xp-arcsec VALUE --yp-arcsec VALUE --lod-s VALUE
```

Alternatively, explicitly select `--approx-eop`: UT1=UTC, zero polar motion and
zero excess length of day. Approximate mode is tagged in every trajectory row.
It is useful for exploratory coarse position matching, not a precision EOP
calibration. EOP values are held constant over the run; a varying EOP provider
can call the library converter per epoch. GMST82 TEME conversion here does not
require TT/TAI. The existing strict `SatelliteEphemeris` API retains its explicit
TAI field requirement when that wrapper is used.

For receiver and satellite states in ECEF:

\[
u=\frac{r_s-r_r}{\|r_s-r_r\|},\quad
\dot\rho=u^T(v_s-v_r),\quad
f_D=-\frac{f_0}{c}\dot\rho,\quad
f_{\rm RF,pred}=f_0+f_D.
\]

The CLI uses a stationary receiver (`v_r=0`) at the supplied latitude, longitude
and **ellipsoidal** height. It calls the existing `predictDoppler()` with zero
receiver-frequency and transmitter corrections to expose geometric Doppler.
IRA's default nominal carrier is the existing channel-7 reference
`1626000000 + 13*(500000/24)` Hz; override with `--nominal-hz` for another carrier.
Measured phase-frequency rows use their own explicit nominal-frequency field.
The IQ center frequency is already accounted for in the existing RF measurements
and is not added or subtracted again here.

This is the existing first-order, simultaneous-state Doppler model: light-time,
precision propagation corrections and transmitter/receiver frequency biases are
not silently introduced. Residuals therefore contain those effects plus orbit,
timing and estimator errors. Every exported `navigation_ready` field remains 0:
TLE covariance/error modeling was intentionally deferred. Numerical SGP4
conformance does not establish actual satellite orbit accuracy.

## Optional exploratory UTC alignment

`--fit-time-offset-bound-s 60` searches a shared offset added to the nominal
recording start within ±60 seconds. `--alignment-step-s` defaults to 0.5 s, followed
by a local grid at step/20. The score is the mean of per-decoded-ID median nearest
ECEF separations, preventing a heavily sampled ID from dominating solely through
its count. The scan and chosen offset are saved. A search-boundary optimum is
flagged. This mode is incompatible with a manual `--time-offset-s` or a saved map.

**A fitted offset is not independent UTC truth.** It can absorb along-track TLE
error, decoded-coordinate quantization and position-message timing. The 25 ms
search grid is not 25 ms timing accuracy. The nominal-time runs are kept as
separate results; fitting does not change original recording metadata.

## Build and run

From `C:\Users\tpfar\Desktop\Honeywell` in PowerShell:

```powershell
$project = Join-Path (Get-Location) 'iridium_pipeline\LEO_INS_EKF'
$orbit = Join-Path $project 'satellite_orbits'
$cmake = Join-Path $project 'deps\cmake-3.31.6-windows-x86_64\bin'
$env:Path = 'C:\msys64\ucrt64\bin;' + $env:Path
& "$cmake\cmake.exe" -S $project -B "$project\build"
& "$cmake\cmake.exe" --build "$project\build" --parallel 2
& "$cmake\ctest.exe" --test-dir "$project\build" --output-on-failure -V
```

For a new capture, supply its real metadata and choose a new output folder:

```powershell
& "$project\build\satellite_orbits\orbit_pipeline.exe" `
  --tle-dir "$orbit\tle_data" `
  --decoded-csv 'PATH_TO_DECODED_IRA_REVIEW.csv' `
  --frequency-csv 'PATH_TO_IRA_CHANNEL7_MEASUREMENTS.csv' `
  --utc-start '2026-10-31T00:41:00Z' --utc-uncertainty-s 60 `
  --receiver-lat-deg 44.987374 --receiver-lon-deg -93.231784 `
  --receiver-height-m 250 --duration-s 600 --step-s 1 --approx-eop `
  --output "$orbit\results\new_capture_review"
```

The 60-second bound in the supplied recording-review script is an explicit
minute-resolution **review assumption**, not measured synchronization accuracy.
Use an actual characterized timing bound for a future capture. Keep capture UTC,
sample clock/rate and receiver position independent of a desired Doppler fit.

Catalog-only propagation needs no receiver coordinates or decoder input:

```powershell
& "$project\build\satellite_orbits\orbit_pipeline.exe" `
  --utc-start '2026-11-17T12:00:00Z' --norad 43927 `
  --duration-s 600 --step-s 1 --approx-eop --output "$orbit\results\new_catalog_run"
```

`--mapping-in saved_id_associations.csv --session ORIGINAL_SESSION --decoded-id 72`
selects a saved confirmed object for a trajectory instead of `--norad`. Query UTC
may advance, but the session must be explicitly the saved one. Reprocessing old
evidence cannot increase its count. Use `--help` for association-gate options.
Existing nonempty result folders are refused rather than overwritten.

To repeat all four real-recording review variants, use a **new** output root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$orbit\run_recording_reviews.ps1" `
  -OutputRoot "$orbit\results\another_review"
$env:MPLCONFIGDIR = Join-Path $orbit 'results\matplotlib-cache'
Get-ChildItem "$orbit\results\another_review" -Directory | ForEach-Object {
  & .\.venv-plot\Scripts\python.exe "$orbit\plot_orbits.py" $_.FullName
}
```

The execution policy applies only to that PowerShell process; no machine policy
was changed. The script contains no numerical propagation or fitting.

## Offline 3D globe animations

Open [`results/review_20261117/globe_animations.html`](results/review_20261117/globe_animations.html)
in Chrome or Edge for the two recordings and their retained timing variants.
Each animation is self-contained and works offline: play/pause, recording-time
slider, playback speed, drag rotation, wheel/pinch zoom and a receiver-centered
reset. The globe is a WGS-84 ellipsoid with public-domain Natural Earth coastline.
Earth remains fixed in ECEF. Orbital altitude is drawn to scale; markers are enlarged.

The 10-minute main view uses nominal UTC. The 5-minute main view uses the explicitly
exploratory time fit, including its dashed, tentative ID-71 association. The nominal
5-minute view shows the receiver alone because no orbit passed association gates.
No missing associations are invented for the animation.

Satellite panels show the existing C++ range, elevation and geometric Doppler.
Links appear only above the receiver's geometric horizon; that is not a guarantee
of RF reception. The tick marks show only ID-associated decoded packet times.
Other positions along a path are propagated states, not additional detections.
Only the recorded interval is plotted, not an inferred full revolution.

From the workspace root, regenerate the current animations and their index:

```powershell
& .\.venv-plot\Scripts\python.exe "$orbit\animate_orbits.py" `
  "$orbit\results\review_20261117" --review-all
```

For one new C++ result folder:

```powershell
& .\.venv-plot\Scripts\python.exe "$orbit\animate_orbits.py" "$orbit\results\new_capture_review"
```

Output is `plots/globe_animation.html`. Python only packages the exported C++
states into a plot. The browser linearly interpolates states and readouts for
display; it does not run SGP4, refit timing, associate IDs or estimate frequency.
The UTC/orbit assumptions remain visible. No new dependencies are required.
Template and map provenance are in `visualization/README.md`.

## Output files

| File | Purpose |
|---|---|
| `element_catalog.csv` | Selected file, NORAD/name, element epoch and age |
| `position_matches.csv` | Every decoded packet, nearest/runner-up distances and eligibility/rejection reason |
| `id_associations.csv` | Persistent session ID/NORAD map, evidence counts, tentative/confirmed/conflict status |
| `satellite_trajectories.csv` | ECEF position/velocity, age, EOP quality, optional range/range-rate/Doppler/RF and visibility; tentative curves labeled |
| `associated_decoded_observations.csv` | All packets, confirmed mappings, decoder RF offsets and forward-prediction residuals |
| `associated_frequency_measurements.csv` | Existing precise phase-frequency measurements with conservative ID/NORAD joins; unmatched points retained |
| `time_alignment_scan.csv` | Optional shared time-offset search, explicitly exploratory |
| `run_manifest.csv` | Options, source, effective UTC, session, assumptions and navigation-readiness status |
| `plots/` | Distances, Doppler overlay/residuals, ECEF trajectories and optional time-alignment diagnostic |

## Existing EKF interface

Link CMake target `honeywell_orbits`. The already existing strict ephemeris API
can now use this concrete backend:

```cpp
#include "OrbitFrames.h"
auto catalog = std::make_shared<leo::orbits::OrbitCatalog>(
    leo::orbits::OrbitCatalog::load(selected_file));
leo::SatelliteEphemeris ephemeris;
ephemeris.setBackend(leo::orbits::sgp4Backend(catalog));
// Supply real UTC and EarthOrientation. ID here is the associated NORAD string.
auto result = ephemeris.getEcefState(norad_id, utc_unix_s, earth_orientation);
```

The module does not fabricate a satellite covariance or automatically submit
observations as accepted navigation measurements. The existing EKF guards for
orbit/measurement uncertainty, synchronized UTC and missing initialization remain
in place. A receiver-position solution must fit unknown receiver coordinates and
clock terms to measured Doppler with sufficient geometry and a justified error
budget; it cannot be claimed merely from predicting curves at supplied coordinates.

## Numerical validation and provenance

The 16-check `OrbitPipeline` suite includes UTC/date handling, filename selection,
CSV/TLE equivalence and validation, the real 80-object file, **666 published SGP4
state comparisons**, frame conversion, full covariance rotation, time-differenced
velocity/Doppler, the strict backend interface, coordinate quantization, gates,
ambiguity/conflict behavior, saved-map persistence and injected time-offset recovery.
Full project result: **97 named checks / 10 CTest suites passed**.

Maximum difference against published SGP4 vectors: **0.004121 m position** and
**1.851e−6 m/s velocity**. Deliberately invalid reference initialization is handled
as an error, not a fabricated state. The Appendix-C TEME/ITRF reference differs
by **0.009674 m position** and **7.066e−6 m/s velocity**. These are numerical
conformance results against reference values, not real orbit-accuracy estimates.

Kernel and verification sources are unmodified copies from
[python-sgp4](https://github.com/brandon-rhodes/python-sgp4), with the MIT license
and per-file SHA-256/source URLs in `third_party/sgp4/SOURCE_MANIFEST.csv`.
Theory/reference data originate in
[Vallado et al., Revisiting Spacetrack Report #3](https://celestrak.org/publications/AIAA/2006-6753/).
The TEME/ITRF numerical reference is also published in
[Astropy's coordinate tests](https://github.com/astropy/astropy/blob/main/astropy/coordinates/tests/test_intermediate_transformations.py).

The supplied orbital file's preserved SHA-256 is
`5C5C11C0CF8AAC6E1513585D0FD7C06B7CBD8549EB5FABD75C5136C8FECEBC92`.
Its original location was `analysis/tle11_17_26`; only its location changed.
The existing decoder, IQ processing, calibration constants, navigation equations
and saved SDR result files were not changed by this stage.

