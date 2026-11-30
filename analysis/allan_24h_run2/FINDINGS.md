# BNO055 24 h static Allan run 2: findings

Recording: `allan_recordings\imu_20261123T002925_625500Z.csv`, 2,160,002 samples at 25 Hz,
6:39:30 PM CT 22 Nov to 6:40:02 PM CT 23 Nov 2026, 0 missed slots, max interval 40.004 ms.
AMG mode, accel 0.01 m/s² LSB, gyro 1/16 °/s LSB, integer °C temperature. No magnetometer channel
was logged. `calib_stat` was 0 for the whole run (expected in AMG mode).

Wall-clock times come from three file-write anchors (snapshots at 8:08 PM and 9:24 AM, and the
final file). The Arduino clock runs 373 ppm slow (32 s per day). Fit residuals are under 0.5 s.

Script: `analyze_run2.py`. Machine-readable results: `summary.json`, `allan_with_ci.csv`.
My overlapping ADEV matches the logger's Allan CSV to within 1% on 5 axes and 3.3% on gy
(different τ grid and interpolation).

## Headline noise parameters (full 24 h)

Conventions: ARW/VRW = ADEV read at τ = 1 s (the convention behind the run 1 numbers).
The value in brackets is the −½-slope line fitted over τ = 1–10 s. BI = min ADEV / 0.664,
with the 68% chi-square interval on the minimum carried through.

| Axis | ARW / VRW | BI | min ADEV at τ | Quiet-window BI (12:50 AM to 1:50 PM) |
|---|---|---|---|---|
| gx | 0.424 °/√h (0.430) | 3.35 °/h (3.12–3.65) | 2.22 °/h at 1268 s | 3.39 °/h |
| gy | 0.611 °/√h (0.639) | 5.90 °/h (5.68–6.15) | 3.92 °/h at 331 s | 4.30 °/h |
| gz | 0.513 °/√h (0.541) | 2.55 °/h (2.30–2.91) | 1.69 °/h at 2732 s | 1.76 °/h |
| ax | 0.077 m/s/√h (0.079) | 44.8 µg (43.8–46.0) | 29.8 µg at 127 s | 22.4 µg |
| ay | 0.065 m/s/√h (0.067) | 32.2 µg (31.5–33.0) | 21.4 µg at 105 s | 25.8 µg |
| az | 0.102 m/s/√h (0.110) | 54.6 µg (53.7–55.6) | 36.3 µg at 71 s | 59.7 µg |

Rate random walk (+½ slope after the minimum): gy 8.0 °/h/√h. gx and gz show no clean +½ region
within 24 h. Accel random walk is 1.67, 1.55 and 1.43 mm/s²/√h for x, y and z.
A five-term weighted NNLS fit (quantization, white, BI, RRW, ramp) is in `summary.json` and drawn on the
Allan plots. Quantization noise is negligible above τ ≈ 0.5 s.

## Comparison with run 1 (21 Nov, reported numbers)

* Gyro ARW repeats to within 3–4% on all axes (0.436/0.631/0.520 vs 0.424/0.611/0.513). ARW is a
  stable property of this part.
* Gyro BI: x and z are better in run 2 (3.35 vs 4.24, 2.55 vs ≤4.22). y is worse (5.90 vs ≤5.08).
  The y-axis difference is driven by temperature (see below), not by a change in the sensor.
* Accel VRW repeats within about 10% (y and z). ax is 12% higher in run 2.
* Accel BI moves around by ±40% between runs (ax 31.5→44.8, ay 49.0→32.2, az 63.2→54.6 µg). In run 2
  the accel BI floor depends strongly on room activity: ax falls to 22 µg in the quiet overnight window.
  The accel BI numbers should be quoted as environment-limited, not as intrinsic.

## Temperature

* The register read 27 °C for 83% of the run, 28 °C for 16% and 26 °C for 2% (warm-up only).
  There were two warm periods: about 8:30–10:45 PM and about 3:00–5:00 PM. The 1 °C quantization limits
  how precise any coefficient can be.
* gy bias tracks temperature clearly: +22 ± 3 °/h per °C (r = 0.58, p < 1e-13 on 10-min blocks).
  gz is −7.0 ± 0.9 °/h/°C (r = −0.56). gx is −5.9 ± 1.2 °/h/°C (r = −0.38). az is +282 ± 32 µg/°C (r = 0.60).
* After removing the linear temperature term, long-τ ADEV at 2.4 h drops from 6.7 to 4.3 °/h on gy and
  from 2.2 to 1.5 °/h on gz, and the gyro ADEV minima move to longer τ. The gy BI value itself barely
  changes. Most of gy's rising ADEV tail (the "RRW") is thermal.
* Integrated over 24 h with the constant bias removed, the gyro angle wanders by up to ~100° (gy).
  The ARW-only 1σ envelope would be about 2.5°, so bias drift dominates dead reckoning, not white noise.

## Disturbances

The screen measures peak 1-s deviation from a 5-min running median, with a 10×MAD threshold
(0.36 °/s gyro, 0.06 m/s² accel). It flagged 664 s in total (0.8% of the run), grouped into
12 activity periods:

| Strongest moment (CT) | Period | Peak gyro | Peak accel | Class |
|---|---|---|---|---|
| 11-22 19:11:46 | 6:58–7:43 PM | 0.70 °/s | 0.38 m/s² | moderate (start of run, people nearby) |
| 11-22 20:19:49 | 8:05–8:26 PM | 1.30 °/s | 0.30 m/s² | **known knock 1** |
| 11-22 21:46:11 | 9:45–10:07 PM | **3.87 °/s** | 0.68 m/s² | **strong, not in the knock log** |
| 11-23 00:07:40 | 12:06–12:10 AM | 0.74 °/s | 0.32 m/s² | moderate, not logged |
| 11-23 14:32:25 | 1:54–2:59 PM | 0.43 °/s | 0.43 m/s² | moderate, an hour of activity |
| 11-23 15:27:29 | 3:25–3:27 PM | 3.75 °/s | 1.19 m/s² | **known knock 2** (strongest accel hit) |
| 11-23 18:13:17 | 6:12–6:37 PM | 0.99 °/s | 0.44 m/s² | **known handling** |
| plus 5 minor periods (≤0.42 °/s, ≤0.13 m/s²) | | | | |

* None of the knocks left a measurable step in the bias. Dropping the final 6:10–6:40 PM handling
  changes every BI by less than 1.5% and every ARW/VRW by less than 0.7%.
* Activity does raise the white-noise level. Hourly VRW for ax and ay jumps from about 0.055–0.075 to
  0.085–0.105 m/s/√h during the active periods (first hour, 2–3 PM), and the overnight values are the
  cleanest. Gyro ARW is almost flat hour to hour (±3%), apart from a gz bump at about 10 PM and 3 PM.
* The accel norm shows slow shifts of 200–450 µg at about 3:00, 3:50 and 6:55 AM with no gyro
  signature. They are probably a small tilt or support shift; they are visible in `01` and `15`.
* The ay accel channel settles by about 1,500 µg over the first hour after warm-up. A longer
  warm-up (≥1 h) would help the next run.

## Spectral content

* The gyro PSD sits flat at the ARW level from about 0.005 Hz to 12 Hz. On top of that there is a
  comb of sharp lines in all three axes: 0.188, 1.32, 1.69, 2.82, 4.32, 4.70, 5.83 and 6.21 Hz, …,
  which is n × 1.504 Hz ± 0.188 Hz. The pattern is the same on every axis and is strongest on gy, so it is
  a deterministic sampling or aliasing artefact of the 40 ms poll against the gyro's internal output
  rate, not motion. The 0.188 Hz line (5.3 s period) causes the bump on gy's ADEV at τ ≈ 2–3 s.
* az has a strong line at 10.07 Hz plus lines near 4.0 and 9.56 Hz. 10 Hz is where 60 Hz mains-driven
  vibration aliases at 25 Hz sampling, so it is consistent with a nearby AC machine.
* Histograms: the gyro is Gaussian to within ±3 LSB (excess kurtosis ≈ 0.1 on x and y). Every heavy
  tail (gz, ax, ay) comes from the disturbance periods.

## Static bias and orientation

Mean gyro bias is −195, −173 and −44 °/h (−0.87, −0.77 and −0.20 LSB) for x, y and z.
The mean accel vector is (−0.246, −0.571, 9.630) m/s², with |a| = 9.650 m/s² (−1.6% vs 9.80665, an
uncalibrated scale/offset). The board is tilted 3.7° from level. Earth rate (≈ 15 °/h × components)
cannot be separated from these offsets with 1 LSB = 225 °/h resolution of the mean.

## Figures

01 time series · 02/03 Allan gyro/accel with CI and noise-term fits · 04 run 1 vs run 2 ·
05 PSD · 06 low-frequency gyro PSD · 07 histograms · 08 bias vs temperature ·
09 temperature-compensated Allan · 10 disturbance screen · 11 event zooms (full rate) ·
12 Allan without final handling · 13 hourly ARW/VRW stationarity · 14 integrated angle/velocity drift ·
15 tilt · 16 full run vs quiet window Allan.
