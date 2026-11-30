# BNO055 Allan variance session — 21 Nov 2026

Archive created 23:49 UTC (5:49 PM CT) and finalized 01:42 UTC Nov 22 after the run was
stopped. All times are US Central (CT) unless marked UTC. The raw CSVs and logs here are
read-only copies; the originals in `allan_recordings\` were never modified.

**Final record:** 967,968 samples, **10.755 h** (7:04:15 AM – 5:49:50 PM CT), **0 missed
slots**, 0 malformed lines, no partial last line, largest interval 40,012 µs, no 32767 values.
Stopped by Vardhan at 5:49:50 PM (window closed; log ends at "Recorded 10.750 of 24.000 h"
with no EXIT line). The planned 24 h was not reached.

## Setup

- Sensor: Bosch BNO055 at I2C 0x28 on an Arduino Uno (COM8), **AMG non-fusion mode**
  (uncompensated accel and gyro, no background calibration; `calib_stat` stays 0).
- Gyro: ±2000 °/s range, 12 Hz bandwidth, 1/16 °/s per LSB.
- Accel: ±4 g range, 15.63 Hz bandwidth, 0.01 m/s² per LSB.
- Sampling: fixed 40 ms slots (25 Hz) from the Arduino `micros()` clock. Missed
  deadlines or failed I2C reads leave gaps in the slot counter; no interpolation.
- Protocol: HoneywellAllan firmware, ALLAN3 frames with decimal CRC-8 (poly 0x07)
  over the ASCII payload; host logger `tools/capture_allan.py`.
- Launcher: separate console window with stdout/stderr teed to a log, and
  `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` held by the capture
  process (no Windows setting changed for that).

## Timeline (CT)

| Time | Event |
|---|---|
| 3:44 AM | HoneywellAllan uploaded; 2-min smoke test clean (3,002 samples, 0 missed). |
| 4:06 AM | First 24 h launch; stopped and verified end to end; relaunched. |
| 4:16 AM | First 24 h run recording. |
| ~6:16 AM | Table bump (≈2.6 m/s², 24 °/s for 3 samples). |
| 6:31–6:40 AM | Escalating I2C read failures (91 missed slots, ax = 32767 garbage), then silence; logger stopped at 6:40 AM ("No valid IMU data for 5 s"). Cause: loose I2C jumper after the bump. First **2.25 h were clean** (202,407 samples, 0 missed). |
| ~6:45 AM | BNO055 rewired; 5-min check clean. |
| 6:54 AM | Current run launched (600 s warm-up). |
| **7:04 AM** | **Current run recording** (`imu_20261121T125414_924465Z.csv`). |
| 10:54–11:42 AM | Windows Modern Standby (idle timeout) — **zero samples lost**. |
| 11:46 AM | AC "turn off screen" and "sleep" set to **Never** (were **180 min**). |
| 1:05 PM | 6 h minimum segment passed. |
| 1:17 PM | Snapshot 1 (6.22 h), reviewed by ChatGPT. |
| **3:11:13 PM** | **Bump: 0.6 s, up to 42 °/s on gz** (8 °/s gx), ≈0.6° net yaw; gravity and gyro means unchanged afterwards. |
| 3:42 PM | Snapshot 2 (8.64 h). |
| 4:37:49 PM | Light tap (one sample, gz −1.1 °/s). |
| 4:53 PM | Stop requested; blocked by this PC's permission check; run kept going. |
| 4:59, 5:06, 5:13 PM | Brief disturbances (10 s windows with accel std up to 0.07 m/s², gz std 0.12 °/s). |
| 5:44:13 PM | Handling before the stop (accel deviations up to 0.6 m/s², gz to −2.1 °/s). |
| 5:49:38 PM | Archive started from a live copy (967,656 rows). |
| **5:49:50 PM** | **Recording stopped by Vardhan** (967,968 rows, 10.755 h); Arduino unplugged afterwards. |
| 7:42 PM | AC "turn off screen" and "sleep" restored to **180 min** (verified). |

## Results

ARW/VRW = ADEV at τ = 1 s × 60. Bias instability (BI) = min ADEV / 0.664.
"≤" = upper bound (curve still falling at the longest τ; minimum not resolved).
RRW counted only where the curve rises with slope ≥ +0.3 after its minimum.

### Clean pass (`prebump/`, 0–8.113 h, 730,200 samples, τ ≤ 2,921 s) — preferred

Longest clean sub-segment: everything before 3:11:03 PM (bump − 10 s). It also excludes the
4:37 PM tap and all end-of-run disturbances (4:59 PM onward). Its rows are byte-identical to
the first 730,200 rows of the final file.

| Axis | Slope τ 0.2–2 / 1–5 s | ARW / VRW | BI (τ at min) | RRW |
|---|---|---|---|---|
| gx | −0.499 / −0.484 | 0.436 °/√h | 4.24 °/h (818 s) | not visible |
| gy | −0.476 / −0.466 | 0.631 °/√h | ≤ 5.08 °/h (2,921 s) | not visible |
| gz | −0.501 / −0.430 | 0.520 °/√h | ≤ 4.22 °/h (2,921 s) | not visible |
| ax | −0.503 / −0.488 | 0.0685 m/s/√h | 31.5 µg (83 s) | not visible |
| ay | −0.498 / −0.478 | 0.0719 m/s/√h | 49.0 µg (30 s) | not visible |
| az | −0.444 / −0.436 | 0.1013 m/s/√h | 63.2 µg (50 s) | not visible |

### Full final record (`final_full/`, 10.755 h, 967,968 samples, 0 missed, τ ≤ 3,872 s)

| Axis | Slope τ 0.2–2 / 1–5 s | ARW / VRW | BI (τ at min) | RRW |
|---|---|---|---|---|
| gx | −0.512 / −0.511 | 0.437 °/√h | 3.81 °/h (2,298 s) | not visible |
| gy | −0.493 / −0.527 | 0.630 °/√h | 6.77 °/h (169 s) | not visible |
| gz | −0.859 / −0.670 | 0.890 °/√h* | ≤ 3.49 °/h (3,872 s) | not visible |
| ax | −0.517 / −0.479 | 0.0747 m/s/√h | 34.9 µg (77 s) | slope +0.47; K ≈ 1.9e-3 m/s²/√h (tentative) |
| ay | −0.521 / −0.483 | 0.0720 m/s/√h | 48.9 µg (27 s) | borderline (+0.30) |
| az | −0.442 / −0.436 | 0.1019 m/s/√h | 70.5 µg (35 s) | not visible |

\*gz short-τ values are contaminated by the 3:11 PM bump (per-sample gz std 0.097 vs 0.047 °/s clean).
The ax RRW appears only in the full record, which contains the bump and the end-of-run
handling; treat it as unconfirmed. `full/` holds the same analysis on the 5:49:38 PM live
copy (312 fewer rows); its numbers agree to three significant figures.

### Caveats

- 10.76 h, not 24 h: long-τ estimates rest on ~10 nonoverlapping clusters at the longest τ
  (≈ ±30 % uncertainty); gy and gz minima are not resolved in the clean pass.
- AMG output is uncalibrated; accel norm ≈ 9.65 m/s² (≈1.5 % low) does not affect noise terms.
- Temperature fell 28 → 26 °C over the run; part of the long-τ behaviour is thermal drift.

### Snapshot 2 (3:42 PM, 8.64 h, includes the bump)

gx ARW 0.44 °/√h, BI 4.2 °/h; gy 0.63, ≤ 5.9; gz 0.96*, ≤ 4.0; ax VRW 0.075 m/s/√h, BI 32.9 µg;
ay 0.074, 49.3 µg; az 0.102, 65.6 µg. Snapshot 1 (6.22 h, before the bump) gave gz ARW 0.53 °/√h.

### Stationarity (bump-excluded, 4 blocks of 2.03 h)

| Block | Accel mean (m/s²) | Gyro mean (°/s) | Temp |
|---|---|---|---|
| 1 | −0.0113, −0.6701, 9.6288 | −0.0517, −0.0407, −0.0145 | 27.63 °C |
| 2 | −0.0108, −0.6725, 9.6263 | −0.0522, −0.0431, −0.0146 | 26.88 °C |
| 3 | −0.0102, −0.6754, 9.6249 | −0.0494, −0.0444, −0.0139 | 26.36 °C |
| 4 | −0.0094, −0.6755, 9.6243 | −0.0497, −0.0448, −0.0139 | 26.26 °C |

Per-block std is constant (accel ≈ 0.006–0.0085 m/s², gyro 0.041/0.056/0.048 °/s).
Slow drift tracks the 1.4 °C cooling (ay −0.0054 m/s², az −0.0045 m/s², gy −0.0041 °/s).

## ChatGPT review points (as relayed)

- ADEV values were independently reproduced.
- Compare against the datasheet using the √2-corrected figures: about **0.59 °/√h** gyro
  and **0.062 m/s/√h** accel.
- Minima not reached within the record are **upper bounds**, not bias-instability values.
- Sub-LSB gyro quantization (1/16 °/s steps) adds about **0.22 °/√h** to the apparent ARW.
- Add block stationarity and confidence intervals at long τ.

## Final-analysis checklist

- [ ] Full record **and** a bump-excluded pass (exclude ±10 s around 3:11:13 PM, or use
      the longest clean sub-segment; note the 4:37 PM tap).
- [ ] Free-slope fits (τ 0.2–2 s, 1–5 s) per axis.
- [ ] BI with upper-bound flags where the minimum is unresolved.
- [ ] RRW only where a +1/2 slope is actually visible.
- [ ] Confidence intervals at long τ (few nonoverlapping clusters: 9–10 at the longest τ).
- [ ] 4-block stationarity versus temperature.
- [x] Restore AC "turn off screen" and "sleep" to **180 min** after the run (done 7:42 PM, verified).

## Archive contents

See `INDEX.md` for full paths and column definitions.

- `imu_20261121T125414_924465Z_FINAL.csv`, `run24h_20261121T125413Z_FINAL.log`,
  `imu_20261121T125414_924465Z_FINAL.malformed.csv` — final stopped-run copies.
- `final_full/` — analysis of the final file.
- `imu_20261121T125414_924465Z_archive.csv` — live copy at 5:49:38 PM (967,656 rows, 10.752 h).
- `imu_archive_prebump.csv` — rows before 3:11:03 PM (730,200 rows, 8.113 h).
- `run24h_20261121T125413Z_log_copy.log` — live log copy.
- `full/`, `prebump/` — capture_allan output, Allan CSV, `extended_summary.txt`, `adev_curves.png`.
- `earlier/` — snapshots 1 and 2, rewire check, failed first run (log, raw CSV, malformed log),
  smoke-test and 2-min check CSVs with their Allan results.
- `code/` — HoneywellAllan firmware and README, `capture_allan.py`, `test_capture_allan.py`,
  `sensor_calibration.py`.
