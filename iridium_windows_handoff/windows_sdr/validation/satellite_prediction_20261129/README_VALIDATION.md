# Satellite prediction operation validation

Implemented under `iridium_pipeline/LEO_INS_EKF/satellite_orbits/` using new
VisibilityPrediction C++ code and a separate satellite_visibility executable.
The existing SGP4, orbit selection, frame conversion and WGS84 implementations
are linked unchanged. Python formats only the exported results.

## Executed checks

- Native Windows prediction target built successfully with the existing
  MinGW/CMake/Eigen toolchain. Final prediction build had no warnings.
- `VisibilityPrediction`, `OrbitPipeline`, and `Channel3Tracker` CTest suites
  passed; see `ctest.txt`.
- New tests cover strict/duplicate/invalid settings, UTF8 BOM and relative
  paths, weighted coverage seconds, tie ordering, extra-satellite preference,
  horizon clipping, nonoverlap/gap enforcement, no fabricated empty ranks,
  complete SGP4 export, newest dated TLE selection and ambiguity rejection,
  immutable output folders, exact 24h/72h prefix agreement, exact simultaneous
  interval IDs, independent CSV duration accounting and NED elevation checks.
- Actual 80-object `tle11_29_26` run completed for the latest requested site,
  44.9046103,-94.2744846 at382m, with five-second scientific samples.
  Output: `satellite_prediction/results/11_29_26_11_03_am/index.html`.
  Both horizons have six ranked windows; 14 standalone HTML animations,
  18 PNG graphs/summary tables and two printable PDF table files were generated.
- Plot/animation dependencies were exercised. The Windows-local timezone
  dependency cache supplies tzdata2026.6; the program does not need internet
  during forecasting.
- Headless Edge rendered the real sky animation. Screenshot:
  `sky_animation.png`; browser DOM shows populated clock, frame slider and
  catalog labels.
- Headless browser checks exercised next/previous, slider seeking and
  play/pause controls: `controls_dom.html` contains
  `data-controls-test="PASS_next_previous_seek_play_pause"`.
- `presentation_check.txt` verifies all17 HTML documents/local artifact links,
  all14 embedded animation JSON payloads and controls, requested timestamp
  naming, DST timezone labels and an end date across midnight.
- Invalid-coordinate runs correctly fail. The final failure preserves
  prediction.log and RUN_FAILED.txt without a completion marker. Repeated
  same-minute invocations create distinct suffixed directories. See
  `failure_and_collision_check.txt` and `expected_failure_final.log`.
  Earlier failure fixtures exposed missing log creation when PowerShell treated
  native stderr as terminating; final wrapper catch handling fixes that.
- Linux/Pi shell entry passes `bash -n` under Git Bash. A Linux/Pi build and
  execution were not performed.
- All37 shared DSP/orbit/EKF core SHA256 values match the existing baseline;
  see `shared_math_integrity.csv`. No acquisition, existing result, live
  configuration, scientific kernel or EKF algorithm was changed.

The first preview was rendered again after presentation improvements to show
seconds and midnight/DST labels. Its manifest was refreshed to match the final
presentation/entry code. Numerical C++ outputs were unchanged.

## Limits

These are geometric forecast/numerical/UI checks, not RF acquisition, satellite
transmission verification, known-site calibration or navigation-accuracy tests.
Rank scores are coverage/elevation heuristics, not Doppler DOP. Earth orientation
is approximate; public TLE accuracy and sample spacing limit predictions.
Overview animations are intentionally decimated relative to scientific CSVs.
