# Index: BNO055 Allan session, 21 Nov 2026

Base folder: `C:\Users\vardh\OneDrive\Documents\HoneywellEKFS\allan_recordings\`
Archive: `C:\Users\vardh\OneDrive\Documents\HoneywellEKFS\allan_recordings\archive_20261121T234938Z\`
Zip: `C:\Users\vardh\OneDrive\Documents\HoneywellEKFS\allan_recordings\archive_20261121T234938Z_final.zip`
Narrative, timeline and caveats: `SESSION_SUMMARY.md` in the archive.

## 1. Datasets

| Dataset | Original (in base folder) | Copy in archive | Size |
|---|---|---|---|
| **Final run**, 7:04:15 AM–5:49:50 PM CT, 967,968 rows, 10.755 h, 0 missed | `imu_20261121T125414_924465Z.csv` + `run24h_20261121T125413Z.log` + `imu_20261121T125414_924465Z.malformed.csv` (empty) | `imu_20261121T125414_924465Z_FINAL.csv`, `run24h_20261121T125413Z_FINAL.log`, `imu_20261121T125414_924465Z_FINAL.malformed.csv` | 52.1 MB |
| Final run, **clean segment** (0–8.113 h, before the 3:11 PM bump), 730,200 rows | (derived) | `imu_archive_prebump.csv` | 39.2 MB |
| Final run, live copy at 5:49:38 PM, 967,656 rows | (derived) | `imu_20261121T125414_924465Z_archive.csv`, `run24h_20261121T125413Z_log_copy.log` | 52.1 MB |
| Failed first run, 4:16–6:40 AM, 215,704 rows (first 2.25 h clean; 91 missed at end) | `imu_20261121T100628_362134Z.csv` + `run24h_20261121T100626Z.log` + `.malformed.csv` | `earlier\` | 11.3 MB |
| Stopped first launch (46 s) | `imu_20261121T095212_481467Z.csv` + `run24h_20261121_035210.log` | not copied | 54 KB |
| Smoke test, 3:44 AM, 2 min, 3,002 rows | `imu_20261121T094433_532703Z.csv` + `allan_20261121T094433_532703Z.csv` | `earlier\` | 141 KB |
| 2-min launcher check, 4:03 AM, 3,002 rows | `imu_20261121T100337_735167Z.csv` + `allan_20261121T100337_735167Z.csv` + `check2min_20261121T100336Z.log` | `earlier\` | 142 KB |
| Rewire check, 6:46 AM, 5 min, 7,502 rows | `rewire_check\imu_20261121T124629_408092Z.csv` + `allan_20261121T124629_408092Z.csv` | `earlier\rewire_check\` | 365 KB |
| Snapshot 1, 1:17 PM, 6.22 h, 559,978 rows | `snapshot_20261121T191745Z\` | `earlier\snapshot_20261121T191745Z\` | 30 MB |
| Snapshot 2, 3:42 PM, 8.64 h, 777,688 rows | `snapshot_20261121T214256Z\` | `earlier\snapshot_20261121T214256Z\` | 42 MB |

Raw CSV columns: `slot, micros_raw, elapsed_us, ax, ay, az, gx, gy, gz, calib_stat, bno_temp_c`.
Counts: accel ÷ 100 = m/s²; gyro ÷ 16 = °/s. `slot` increments every 40 ms; a jump means missed samples.

## 2. Where the Allan variance values are

### Allan CSVs (one row per averaging time τ)

| Pass | File |
|---|---|
| **Final, full record** | `final_full\imu_20261121T125414_924465Z_FINAL_allan_20261122T014149_373095Z.csv` (35 τ values, 0.04–3,872 s) |
| **Final, clean (bump-excluded)** | `prebump\imu_archive_prebump_allan_20261121T234956_178162Z.csv` (0.04–2,921 s) |
| Live copy at 5:49:38 PM | `full\imu_20261121T125414_924465Z_archive_allan_20261121T234948_298091Z.csv` |
| Snapshot 2 (8.64 h) | `earlier\snapshot_20261121T214256Z\..._snapshot_allan_20261121T214258_080870Z.csv` |
| Snapshot 1 (6.22 h) | `earlier\snapshot_20261121T191745Z\..._snapshot_allan_20261121T191746_564814Z.csv` |

Columns:
- `tau_s`: averaging time τ (s).
- `overlapping_pairs`: number of overlapping cluster pairs used at that τ.
- `ax_adev_m_s2`, `ay_adev_m_s2`, `az_adev_m_s2`: accel Allan deviation (m/s²).
- `gx_adev_rad_s`, `gy_adev_rad_s`, `gz_adev_rad_s`: gyro Allan deviation (rad/s).
- `ax_avar_m2_s4` … `az_avar_m2_s4`: accel Allan variance (m²/s⁴).
- `gx_avar_rad2_s2` … `gz_avar_rad2_s2`: gyro Allan variance (rad²/s²).

### Derived parameters and plots

Each of `final_full\`, `prebump\`, `full\` and `earlier\snapshot_20261121T214256Z\` contains:
- `extended_summary.txt`: free slopes (τ 0.2–2 s and 1–5 s), ARW/VRW, bias instability
  with upper-bound flags, rate random walk if visible, per-sample std, 4-block stationarity.
- `adev_curves.png`: log-log ADEV plot (gyro in °/h, accel in µg).
- `analysis_stdout.txt`: logger summary (segment, missed slots, repeat screen).

### Final numbers

ARW/VRW = ADEV(τ = 1 s) × 60. BI = min ADEV / 0.664. "≤" = upper bound (minimum not reached).

| Axis | Clean pass: ARW/VRW | Clean: BI | Full record: ARW/VRW | Full: BI | RRW |
|---|---|---|---|---|---|
| gx | 0.436 °/√h | 4.24 °/h @ 818 s | 0.437 °/√h | 3.81 °/h @ 2,298 s | not visible |
| gy | 0.631 °/√h | ≤ 5.08 °/h | 0.630 °/√h | 6.77 °/h @ 169 s | not visible |
| gz | 0.520 °/√h | ≤ 4.22 °/h | 0.890 °/√h (bump) | ≤ 3.49 °/h | not visible |
| ax | 0.0685 m/s/√h | 31.5 µg @ 83 s | 0.0747 m/s/√h | 34.9 µg @ 77 s | full only: K ≈ 1.9e-3 m/s²/√h (unconfirmed) |
| ay | 0.0719 m/s/√h | 49.0 µg @ 30 s | 0.0720 m/s/√h | 48.9 µg @ 27 s | not visible |
| az | 0.1013 m/s/√h | 63.2 µg @ 50 s | 0.1019 m/s/√h | 70.5 µg @ 35 s | not visible |

Use the **clean pass** as the reference.

## 3. Code (copies in `code\`)

`firmware_HoneywellAllan\HoneywellAllan.ino` and `README.md`, `capture_allan.py`,
`test_capture_allan.py`, `sensor_calibration.py` (contains `allan_deviation`).
