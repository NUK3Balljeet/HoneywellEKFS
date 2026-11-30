# Existing V3 firmware — diagnostic collection and analysis

Status: collection prepared; actual new CSVs not yet supplied. Keep current firmware and connection. No reset, upload, EEPROM modification, new serial reader or reconnect is required. Existing E00 identity/electrical/preservation checks remain unresolved. Do not change live wiring or move an insecure assembly; postpone motion if it could strain wires, expose conductors or disturb power. Firmware-source identity still needs independent confirmation.

Software verification: 270 tests passed (264 previous + 6 analyzer tests). See `docs/stage82_v1/v3_diagnostic_regression.txt`. Both PowerShell blocks passed syntax parsing without execution; analyzer help ran without opening hardware. The 186 original files in the pre-Stage-8.2 snapshot remain unchanged (`v3_preservation.json`). No real stationary/motion data was analyzed in this change because the new CSVs have not yet been supplied.

## What the local dashboard actually records

Reviewed `honeywell_dashboard_v3.py`: Record opens a timestamp-named `HoneywellDashboard_yyyyMMdd_HHmmss.csv` beside the script; Stop flushes/closes that file and leaves the connection active. It does not use a save dialog. Record only writes accepted GUI samples, not original serial bytes. Wait at least two seconds between starts and verify the next filename is new: the existing code opens with `w` and could overwrite a same-second filename. Do not alter the original dashboard for this experiment.

The 23 CSV columns include time_ms, ax/ay/az, separate linear_x/y/z, gx/gy/gz, mx/my/mz, fused heading/roll/pitch, pressure_hpa, temperature_c, relative_alt_m and four calibration flags. Units are dashboard labels, not a new hardware calibration. Mode is displayed from DIAG_MODE messages but **not stored in the CSV**; capture its display before and after every experiment. Dashboard V3 version does not identify Arduino firmware version. A local candidate `ENOCH/ENOCH.ino` emits DATA and DIAG_MODE, but no screenshot proves that exact source is flashed.

Reader rejects some malformed/nonfinite/out-of-range IMU lines; bad barometer pressure/temperature causes pressure, temperature and altitude all to be replaced by NaN. Its limits (300–1100 hPa, −40–85 °C) are software screening limits, not a calibrated accuracy envelope. Original rejected values cannot be recovered from the dashboard CSV. Queue overflow can discard items without a drop counter. CRC, packet sequence, boot identity, host receipt timestamps and conversion identity are absent. Zero Invalid rows does not establish lossless capture. Lifetime dashboard counters may include activity outside a recording.

## S01 — stationary baseline (perform this first, then report observations)

1. Leave the connected assembly at rest in its current safe support. Record how it is supported, orientation/axis labels if known, nearby magnetic objects/electronics, power arrangement and ambient conditions. This is an **operator-labelled stationary** interval unless independently measured rest is available.
2. Note current Received/Invalid rows/Bad baro counts, mode and all four calibration flags. Save a screenshot. Record wall-clock start time and what reference clock you used; this does not become sensor time.
3. Click **Record once** in the already connected dashboard. Confirm the banner changes from Not recording to REC and note the exact CSV filename. Do not Connect/Disconnect or open another logger.
4. Collect **180 seconds**, leaving the assembly untouched. Record any bump, cable movement, fan/vibration or calibration-state change; retain the interval even if disturbed. Do not deliberately perform calibration movements during this baseline.
5. Click **Stop**, not Disconnect. Confirm Not recording, save final screenshot, note final counters and exact CSV path. Report actual duration, disturbances and whether values continued updating. Keep that CSV unchanged.

Expected qualitative result: gravity-scale ax/ay/az norm and relatively quiet gyro/pressure if physically at rest; exact means are observations, not bias/accuracy targets. A norm of 9.64 does not uniquely identify accelerometer bias. A flat heading can be static behavior or unreliable fusion; it cannot be diagnosed from stillness alone. Retain all bad-pressure increments.

Decision: PASS only for successfully saved diagnostic recording; physical stationarity/calibration remain INCONCLUSIVE without independent evidence. Do not begin S02 until S01 results are reported and the assembly can be moved safely.

## S02 — separate controlled-motion recording

After S01 review, use a new filename/start time and repeat the counter/mode/flag screenshots. Record motion separately; never concatenate files into a single boot or rewrite original times. Prefer one CSV per axis so identification is reproducible without assumed synchronization.

For each clearly marked **sensor/fixture axis**, with safe secure wiring: hold still 10 s, slowly rotate in the documented positive direction, hold 10 s, return in the opposite direction, hold 10 s, then Stop. If using an indexed fixture, record actual angles, uncertainty and wall-clock event times. Without one, label these qualitative hand rotations, not known 90° or calibrated rates. Keep a written phase log. Do not relabel unverified sensor axes as body axes.

Expected checks: corresponding gyro component changes sign between opposite rotations; accel components redistribute for tilts relative to gravity; magnetic components often change with orientation. Interpret cross-axis changes with actual rotation alignment. Return-to-start repeatability, saturation, frozen vector components, calibration transitions and heading behavior are diagnostic findings. Fused angles are not independent truth. Yaw about gravity need not redistribute accel components. Failure to observe an expected response is FAIL/INCONCLUSIVE for that specific response, not grounds for changing scale until it matches.

Do not combine this with a full magnetometer calibration or aggressive motion. Deliberate calibration trajectories, six-pose calibration, mounting verification and physical timing remain separate E04/E05/E07 procedures requiring appropriate references. No propulsion or live wiring changes.

## Analysis — file access only, never opens COM8

Use the actual completed CSV paths in PowerShell. The tool requires the exact local V3 header, reads without changing the source and refuses to overwrite a report. It uses Python standard library only.

```powershell
Set-Location -LiteralPath 'C:\Users\vardh\OneDrive\Documents\HoneywellEKFS'
$StationaryCsv = Read-Host 'Full path of the completed stationary CSV'
$StationaryReport = "$StationaryCsv.diagnostic.json"
python tools/analyze_v3_diagnostic.py $StationaryCsv --label stationary --output $StationaryReport
if ($LASTEXITCODE -ne 0) { throw 'Diagnostic analysis failed; preserve the CSV' }
Get-Content -Raw -LiteralPath $StationaryReport
```

Run separately after a completed motion collection:

```powershell
$MotionCsv = Read-Host 'Full path of the completed motion CSV'
python tools/analyze_v3_diagnostic.py $MotionCsv --label motion --output "$MotionCsv.diagnostic.json"
if ($LASTEXITCODE -ne 0) { throw 'Diagnostic analysis failed; preserve the CSV' }
```

Review the following alongside the screenshots/phase log:

| Check | Report and interpretation |
|---|---|
| Sensor response/axes | Per-axis ranges, means, sample standard deviations and vector norms; compare stationary vs each motion axis and phase log. These are descriptive, not calibrated bias/noise estimates |
| Timing | Positive time_ms intervals/rate, nonpositive intervals and exact duplicate rows. >1.5× median is an exploratory long-interval flag, not a calibrated gate or count of lost conversions. No wrap/reset repair/interpolation; review all boundaries |
| Repetition | Identical adjacent vectors by group; equal values can be genuine quantization, while changing values do not prove new conversions |
| Pressure | Missing/blank/out-of-screen rows and nominal Pa statistics (hPa×100); correlate counter deltas/screenshots. Separate temperature/reference invalidity and pressure; missing original values prevent definitive cause attribution |
| Calibration | All four flags' distributions, transitions and invalid values. Internal 3/3 does not replace external calibration; record mode separately and assess low-calibration intervals without deletion |
| Fused heading | Descriptive angle ranges only; angle wrap can inflate range. Compare with observed motion qualitatively, never feed it as an independent measurement |

Each report includes original SHA256 and `diagnostic_only=true`, `navigation_admitted=false`, `physical_verification=false`. There is no SensorContract, calibration fit, initialization, EKF update or guessed physical timestamp. Preserve raw CSVs, reports, screenshots and phase logs; corrections, if later justified, belong in separate derived artifacts. Required mounting/calibration/clock/conversion evidence and existing admission guards remain unchanged.
