# 24 h Allan variance run: session summary (Sat 2026-11-21)

## Setup
- **Hardware:** BNO055 on an Arduino Uno (COM8), running the HoneywellAllan firmware (ALLAN3 protocol) on Windows PC OASIS.
- **Sensor mode:** AMG (no fusion). Gyro ±2000 dps at 12 Hz bandwidth (LSB 1/16 dps). Accel ±4 g at 15.63 Hz bandwidth (LSB 0.01 m/s²).
- **Sampling:** 25 Hz on a 40 ms slot schedule. Each line has a CRC-8 check. The logger is `tools/capture_allan.py`, which writes the CSV and flushes it every second.
- **Acceptance rules:** fewer than 0.01% missed slots, gaps of at most 1 s, and a minimum segment of 6 h.

## Timeline (all times CT)
- **4:16 AM:** the first 24 h run started. It died at 6:40 AM (2.38 h) when a loose I2C jumper shook free after the table was bumped. The first 2.25 h were clean and kept.
- **~7:00 AM:** Vardhan rewired the sensor and a 5-minute check was clean. The current run started at **7:04 AM** (run24h_20261121T125413Z.log, imu_20261121T125414_924465Z.csv).
- **10:54–11:42 AM:** the PC went into Modern Standby on an idle timeout. The capture kept recording with **zero loss**.
- **11:46 AM:** the screen and sleep timeouts on AC were changed from 180 min to **Never**, with Vardhan's OK. They will be restored after the run.
- **1:05 PM:** the run passed the 6 h minimum.
- **1:17 PM:** read-only snapshot 1 (6.22 h), analyzed and then reviewed by ChatGPT.
- **3:11:13 PM:** a bump of 0.6 s, up to 42 °/s on gz. The sensor returned to the same position.
- **3:42 PM:** read-only snapshot 2 (8.64 h), with extended analysis and an ADEV plot.
- **4:37 PM:** one very light tap (a single sample, gz −1.1 °/s). Negligible.
- **4:53 PM:** Vardhan asked to stop the run to move it, then left it running. It was still recording with 0 missed slots at 5:09 PM (10.09 h).

## Results so far (snapshot 2, 8.64 h, 0 missed slots)
| Gyro | ARW (°/√h) | Bias instability (°/h) |
|---|---|---|
| gx | 0.44 | 4.2 |
| gy | 0.63 | ≤ 5.9 (upper bound; curve still falling) |
| gz | 0.53 (before the bump; 0.96 with it) | ≤ 4.0 (upper bound) |

| Accel | VRW (m/s/√h) | Bias instability (µg) |
|---|---|---|
| ax | 0.075 | 33 |
| ay | 0.074 | 49 |
| az | 0.102 | 66 |

- Rate random walk is not visible yet.
- Datasheet expectation, √2-corrected: gyro ~0.59 °/√h, accel ~0.062 m/s/√h.
- Slow drift tracks about 1.5 °C of cooling.

## ChatGPT review (snapshot 1): NOT CONVERGED on reporting, analysis confirmed
- **Confirmed:** ChatGPT recomputed the ADEV independently and it matched. The snapshot method is valid.
- **Datasheet comparison:** use the √2-corrected values above.
- **Unreached minima:** report these as upper bounds, not final values.
- **Quantization:** gyro noise per sample is below one LSB. Rounding contributes about 0.22 °/√h, so state this limitation.
- **Final analysis:** add a block stationarity check and long-τ confidence intervals.

## Checklist for the final analysis
1. Run `--analyze-only` on the full record.
2. Run a second pass that excludes the 3:11 PM bump, or uses the longest clean sub-segment.
3. Fit free slopes, report bias instability with upper-bound flags, report RRW if it becomes visible, and add confidence intervals.
4. Run the 4-block stationarity check against temperature.
5. Restore the AC screen and sleep timeouts to 180 min.
