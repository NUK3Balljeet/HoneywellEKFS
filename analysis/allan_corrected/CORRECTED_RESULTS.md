# 24 h IMU run 2: corrected results

Data: the four raw_data parts from Drive (2,160,002 samples, all slots present, 6:39 PM CT 11-22 to 6:40 PM CT 11-23).
Scripts: `tempfit.py` (chooses the temperature model), `correct.py` (applies it, recomputes Allan and drift), `common.py`.
Numbers: `corrected_summary.json`. Plots: `C1` gyro Allan, `C2` accel Allan, `C3` angle drift.

## What was corrected

1. **Temperature.** The BNO055 reports temperature only in whole degrees, so a 1-hour moving average of the
   temperature register is used as a smoother estimate, with a small time lag chosen per axis.
   A correction was kept **only if it also worked on data it was not fitted to**: fit on the first 12 h and
   test on the last 12 h, then the other way round.
   * gy: +28.5 °/h per °C (no lag). Drift of 10-min averages on the held-out half fell by 52%.
   * gz: −9.6 °/h per °C (bias follows temperature by 20 min). Held-out drift fell by 40%.
   * az: +368 µg per °C. Held-out drift fell by 53%.
   * gx, ax, ay: a temperature correction made the held-out half **worse**, so they were left alone.
     Their drift is not temperature-driven, or it is too small to see through the 1 °C steps.
2. **Warm-up.** The first hour was dropped (ay was still settling).
3. **Arduino clock.** Sample time scaled by 1.000373 (373 ppm slow). This changes the numbers by under 0.04%.
4. **Static offsets.** The constant gyro bias was removed (−195, −173, −44 °/h). The accel frame was rotated to level
   (3.7° tilt). The 1.6% gravity shortfall (9.650 vs 9.807 m/s²) **cannot** be split into scale error and bias
   from one orientation: that needs a 6-position tumble test. None of these constant offsets change Allan
   deviation, which only sees changes over time.
5. **Disturbances (quiet-only column).** Seconds with knocks or handling were flagged
   (1-s peak deviation > 0.36 °/s or 0.06 m/s² from a 5-min median) and padded by ±2 min.
   Allan variance was then computed on each of the 5 quiet stretches (18.8 h in total) and averaged, weighted by sample count.

## Results

| Axis | ARW / VRW at τ = 1 s | BI original | BI corrected | BI corrected, quiet only |
|---|---|---|---|---|
| gx | 0.424 °/√h | 3.35 °/h | 3.40 °/h | 3.39 °/h |
| gy | 0.608 °/√h | 5.91 °/h | 5.84 °/h | **4.47 °/h** |
| gz | 0.513 °/√h | 2.56 °/h | **1.76 °/h** | 1.80 °/h |
| ax | 0.076 m/s/√h | 44.8 µg | 37.6 µg | **22.8 µg** |
| ay | 0.062 m/s/√h | 32.2 µg | 27.6 µg | 24.9 µg |
| az | 0.101 m/s/√h | 54.6 µg | 55.2 µg | 56.3 µg |

White noise (ARW/VRW) barely changes. Corrections only help at long averaging times, as expected.

Gyro angle drift over 23 h (constant bias removed):

| Axis | Original | Temperature-corrected | Corrected with a model fitted on the first half only |
|---|---|---|---|
| gx | 31° | 31° (not corrected) | 31° |
| gy | 94° | 71° | 98° (vs 115° uncorrected on the same basis) |
| gz | 19° | 8° | 8° |

## What this means

* **gz is fixed well.** BI improves by about 30% and the angle drift drops from 19° to 8°, even when the model
  only sees half the data.
* **gy is only partly fixed.** The long-τ rise in its Allan curve (the fake "rate random walk") is mostly gone
  (9 → 5 °/h at τ = 20,000 s), but the angle still wanders about 70°. The rest is probably temperature
  behaviour that the 1 °C register can't resolve, plus real bias wander.
* **Accel BI is limited by the room, not the sensor.** On quiet stretches only, ax falls to 23 µg. az does not improve,
  so its floor is set by the 10 Hz machine vibration and slow tilt shifts.
* Quote BI as: gx 3.4, gy 4.5–5.8, gz 1.8 °/h; accel 23–56 µg (environment-limited).
* The real fix is hardware: a gyro with lower temperature sensitivity, a finer temperature readout, and a
  6-position calibration. See the board plan.
