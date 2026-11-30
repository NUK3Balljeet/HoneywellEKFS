# Honeywell — six-hour V5 sensor recording handoff

Start here. This package contains the **unchanged original recording**, units/column definitions, timing diagnostics, a quality review, plots, producer-family source snapshots and reproducible read-only inspection scripts. It is prepared for Allan-variance/noise-characterization work; **Allan coefficients have not been fitted or approved**.

## Recording at a glance

- File: `data/HoneywellV5_20261117_085344.csv`; **475,661 rows**,41 columns,127,040,156bytes.
- PC receipt range:2026-11-17 **14:53:44.118–21:11:24.496 UTC**, nominal local filename time08:53:44 America/Chicago.
- Recorded span: **6h17m40.378s by host endpoints**; diagnostic MCU elapsed6h17m39.479112s. PC UTC is not independently verified and steps backward once.
- Hardware family: BNO055 IMU + DPS310 pressure/temperature, V5 Arduino/115200baud telemetry. The exact flashed binary, mounting axes, environment and clock calibration are not attested.
- SHA256:`70d9fb0c90c55d6493ddaae827fbb289486f13164cdab069d0ea3af39182a393`.
- No missing saved sequence identifiers:5487–481147 inclusive. This is not proof every internal sensor conversion was sampled.
- Target25Hz; median MCU loop interval40ms; achieved saved rate **20.991656Hz**. The data are **not uniformly sampled at25Hz or20.99Hz**.

## Important limitations before analysis

1. **Motion/handling is present** at the beginning and again around12,360–12,540s (roughly3h26m–3h29m), with a lasting attitude/acceleration-axis change. These minute-bin boundaries are review markers, not an approved exclusion mask. Gyro ranges reach−191.875 to+239.5deg/s on Y. Do not label the entire recording stationary, combine different orientations without an explicit method, or feed every row into a static-noise fit.
2. **19,026 intervals exceed100ms**. All follow the recovered V5 status-call sequence phase; observed maximum MCU interval233.588ms. Prior V5 source/library analysis identifies a200ms status-read delay. No rows have been dropped or interpolated here to hide it.
3. **Five32-bit `micros()` rollovers** were consistently reconstructed only in a separate diagnostic sidecar. Original `t_us` is unchanged. These are loop/poll timestamps before sequential reads, not synchronized sensor conversion timestamps.
4. **One PC-clock reversal**,−7.977s between saved rows202698 and202699 (CSV physical line202701 for the latter). Sequence and MCU time continue. Do not use host timestamps as a monotonic sampling clock. The event is retained in `quality/timing_events.csv`.
5. Calibration status changes during the recording. All gyro-calibration values are3, but only441,813rows have all four levels3. Status3 alone does not prove stationarity or constant bias. All system-error values are0 and self-test values15; these are cached/status telemetry, not independent tests each sample.
6. DPS310 temperature is **barometer/board temperature**, not measured IMU die temperature or ambient temperature. Pressure drift and derived altitude are not independent vertical motion truth. Only rows with `baro_new=1` represent a newly fetched barometer observation; held rows are preserved.

## Package layout

|Path|Purpose|
|---|---|
|`data/`|Original byte-for-byte CSV; unfiltered|
|`DATA_DICTIONARY.csv`|Each column's unit, origin and caveats|
|`ANALYST_HANDOFF.md`|Analysis requirements and requested return products|
|`OPERATOR_NOTES_TEMPLATE.md`|Missing mounting/environment/handling details for the recorder to fill|
|`quality/quality_summary.json`|Machine-readable counts, timing, state distributions|
|`quality/timing_sidecar.csv`|Row-aligned diagnostic MCU unwrapping; original row/sequence identifiers|
|`quality/timing_events.csv`|Five rollovers and the PC-clock reversal|
|`quality/column_statistics.csv`, `minute_statistics.csv`|Descriptive statistics; minute bins are display/review products|
|`quality/recording_overview.png`, `timing_diagnostics.png`|Motion/thermal/pressure and timing overview|
|`scripts/inspect_recording.py`|Reproduce quality outputs; no serial/device access|
|`scripts/read_example.py`|Load primary IMU axes and convert gyrodeg/s to rad/s|
|`scripts/verify_checksums.py`|Verify every packaged file before use|
|`provenance/`|Recovered source family and snapshot provenance; **do not run dashboard/flash sketch**|
|`evidence/`|User-supplied dashboard screenshot during recording, not final counts|
|`SHA256SUMS.txt`|Integrity manifest, relative portable paths|

## Quick start

Use Python with NumPy and Matplotlib. From the extracted package root:

```powershell
python scripts/verify_checksums.py
python -m pip install -r requirements.txt
python scripts/read_example.py
python scripts/inspect_recording.py --csv data/HoneywellV5_20261117_085344.csv --output quality_reproduced
```

The verification script needs only Python's standard library. The inspection command creates a new output directory and never overwrites the CSV or opens COM8. Memory requirement is several hundredMB for the numeric table/plots. Requirements are minimal analysis dependencies, not a certified locked environment; actual versions used are recorded in `provenance/analysis_environment.json`.

Do not open and save the original CSV through Excel: the file has475,661 rows but raw timestamp formatting and byte integrity must be preserved. Derived work should go in a new directory. No GNSS/Iridium recordings, HWA1/HWA2 data, EKF changes, calibration coefficients or navigation claims are included.
