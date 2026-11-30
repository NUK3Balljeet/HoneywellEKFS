# BNO055 Allan variance export — 21–22 Nov 2026

All measurements from the HoneywellAllan captures, copied (never moved) from
`HoneywellEKFS\allan_recordings\`. Every CSV was checked; see `VERIFICATION.md`.
`SHA256SUMS.txt` lists a SHA-256 for every file.

Sensor: BNO055 in AMG mode (uncalibrated). Gyro ±2000 °/s, 12 Hz bandwidth, 1/16 °/s per count.
Accel ±4 g, 15.63 Hz bandwidth, 0.01 m/s² per count. 40 ms slots (25 Hz) from the Arduino clock.
Times are US Central (CT).

## Folders

| Folder | What it is |
|---|---|
| `01_run1_main_10.76h\` | **Main dataset.** Run 1, 7:04:15 AM–5:49:50 PM CT Nov 21, 967,968 samples, 10.755 h, 0 missed slots. Raw CSV, log, and two analyses: `full_pass_10.755h\` (whole record) and `clean_pass_0-8.113h\` (**reference**: ends 10 s before the 3:11:13 PM bump, so it also excludes the 4:37 PM tap and the end-of-run handling). |
| `02_early_run_2.25h_clean\` | The 4:16 AM run that failed at 6:40 AM (loose I2C jumper). Full raw file (91 missed slots and 2 garbage values at the end) and its clean first 2.249 h with an Allan analysis in `clean_analysis\`. The clean part still contains a table bump at about 6:16 AM (1.998 h), which inflates its gz and ay short-τ values. |
| `03_checks\` | Short checks: smoke test (2 min), launcher check (2 min), rewire check (5 min), and the setup check at the new location (60 s). Each has a raw CSV and an Allan CSV. |
| `04_snapshots\` | Run 1 snapshots taken while it was recording: 6.22 h (1:17 PM) and 8.64 h (3:42 PM, contains the bump). |
| `05_run2_in_progress\` | **Partial** copy of run 2 (new location, recording since 8:07:50 PM CT Nov 21). Not final; no analysis. |
| `code\` | Firmware (`HoneywellAllan.ino`, README), `capture_allan.py`, `test_capture_allan.py`, `sensor_calibration.py`. |

## File formats and units

Raw CSV columns: `slot, micros_raw, elapsed_us, ax, ay, az, gx, gy, gz, calib_stat, bno_temp_c`.
Values are raw counts: accel ÷ 100 = m/s², gyro ÷ 16 = °/s. Temperature is °C. `calib_stat` is 0 in AMG mode.

Allan CSV columns: `tau_s`, `overlapping_pairs`, `ax/ay/az_adev_m_s2` (m/s²),
**`gx/gy/gz_adev_rad_s` (rad/s)**, `ax/ay/az_avar_m2_s4`, `gx/gy/gz_avar_rad2_s2`.
Multiply gyro ADEV by 57.2958 for °/s, or by 206,265 for °/h.

`extended_summary.txt` (in each analysis folder) gives the derived parameters. `adev_curves.png` plots ADEV
with gyro in °/h and accel in µg.

## Reference results: run 1 clean pass (0–8.113 h, 730,200 samples)

ARW/VRW = ADEV at τ = 1 s × 60. Bias instability (BI) = min ADEV / 0.664. "≤" means the minimum was not
reached, so the value is an upper bound.

| Axis | ARW / VRW | Bias instability (τ at min) | Rate random walk |
|---|---|---|---|
| gx | 0.436 °/√h | 4.24 °/h (818 s) | not visible |
| gy | 0.631 °/√h | ≤ 5.08 °/h | not visible |
| gz | 0.520 °/√h | ≤ 4.22 °/h | not visible |
| ax | 0.0685 m/s/√h | 31.5 µg (83 s) | not visible |
| ay | 0.0719 m/s/√h | 49.0 µg (30 s) | not visible |
| az | 0.1013 m/s/√h | 63.2 µg (50 s) | not visible |

The full-record pass agrees except for gz (ARW 0.89 °/√h, inflated by the 3:11 PM bump) and an
unconfirmed ax rate random walk.

## Caveats

- Run 1 is 10.76 h, not 24 h. At the longest τ there are only about 10 nonoverlapping clusters
  (roughly ±30 % uncertainty), and the gy and gz minima are not resolved.
- The temperature fell from 28 to 26 °C during run 1, so part of the long-τ behaviour is thermal drift.
- AMG output is uncalibrated. The accel norm is about 9.65 m/s² (1.5 % low), which doesn't affect the noise terms.
- Sub-LSB gyro quantization (1/16 °/s) adds roughly 0.22 °/√h to the apparent ARW.
- Short checks run with 0 s warm-up start with two all-zero accel rows at power-up. Exclude them.
- Run 2 is still in progress. Its copy here is partial.
