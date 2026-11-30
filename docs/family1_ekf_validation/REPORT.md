# Family 1 EKF validation

The V5 cross-recording test supports the sensor-X correction for offline replay. No Family 1 correction qualifies for production EKF use. The existing inertial and Doppler filters, state definitions, firmware, raw recordings and previous results were preserved.

## V5 measurements

Long and early refer to `HoneywellV5_20261117_085344.csv` and `HoneywellV5_20261117_005329.csv`. The script verifies both raw SHA-256 hashes and reproduces the stored training-window means before using the frozen selections. It uses disjoint training and held-out windows within each run and also applies each run's frozen estimate to the other run's held-out samples. The logged rate is converted once from deg/s to rad/s. These are apparent-zero comparisons on quiet sensor output. There is no simultaneous independently timestamped reference attitude, inertial rate, position or velocity to score real navigation.

| Source → target holdout | Raw mean XYZ (deg/s) | X-only mean XYZ (deg/s) | XYZ-corrected mean XYZ (deg/s) | X sample RMS before → after (deg/s) |
|---|---|---|---|---|
| Long → early | −0.008725, −0.000990, −0.001996 | −0.000919, −0.000990, −0.001996 | −0.000919, −0.001146, −0.005210 | 0.066353 → 0.065783 |
| Early → long | −0.007933, −0.001209, +0.003135 | +0.001305, −0.001209, +0.003135 | +0.001305, +0.001463, +0.005892 | 0.077945 → 0.077551 |

X sample variance is unchanged by subtracting a constant. RMS changes modestly because it includes output noise. The long and early training X means are −0.007807 and −0.009238 deg/s. Their 5th–95th percentile window ranges are [−0.01266, −0.00223] and [−0.01204, −0.00708] deg/s. X mean standard errors from a Bartlett heteroskedasticity-and-autocorrelation consistent covariance at a five-minute lag are 0.000272 and 0.000224 deg/s. The zero- and 15-minute sensitivity gives 0.000263–0.000315 and 0.000224–0.000233 deg/s across all three lag choices. The estimator centers equally weighted 60-second block means, keeps gaps at their original calendar lags and divides the Bartlett-weighted lagged outer-product sum by N(N−1). That conditional within-run covariance excludes absolute rate reference error and transfer uncertainty. The between-run X mean difference is 0.001432 deg/s, several times the within-run standard errors. Both transfer directions and the within-recording holdouts are in JSON. [Window stability and held-out X](v5_gyro_transfer.png) · [Cross-axis transfer](v5_cross_axis_comparison.png)

The training block-mean DPS310 temperatures span 25.25–26.06 °C in the long run and 23.77–24.14 °C in the early run. The long run's later pose differs by roughly four degrees in reported roll and has an apparent X mean of −0.00840 deg/s. That shift can mix pose, thermal history and internal estimation effects. Within-training X correlations with the temperature proxy are +0.14 and −0.15. This proxy is measured at the barometer, and pose, run and temperature are confounded. Earth rotation is 0.00418 deg/s in magnitude and can project differently onto the sensor axes. Independent body-to-ECEF pose is unavailable for subtracting it. Both records report gyro calibration status 3 throughout. That status does not characterize the internal calibration evolution or establish zero residual error.

## Controlled 15-state inertial replay

All trajectory and sensor observations in this experiment are synthetic, from the existing moving trajectory and ideal IMU generator with seeded synthetic white noise. A fixed synthetic gyro bias uses the early-recording estimate as its magnitude and direction fixture. The long-recording estimate is the candidate. A synthetic 35° rotation about Z exercises the sensor-to-body mapping. This is a deliberately selected transfer stress case, with exact initial nominal navigation and declared nonzero navigation prior covariance. It has no aiding observations, so the measurement-derived observability rank is zero. Attitude, velocity, position, bias error and NEES are computed against the synthetic reference.

| Case | Application | Final attitude error (deg) | Velocity error (m/s) | Position error (m) | Gyro bias error norm (µrad/s) | Final NEES (15 DOF) |
|---|---|---:|---:|---:|---:|---:|
| A | Existing prediction, zero bias mean | 0.3161 | 0.6429 | 6.0168 | 174.61 | 7.49 |
| B | Sensor-X subtraction, residual bias state | 0.1512 | 0.1628 | 1.4628 | 71.52 | 7.29 |
| C | XYZ subtraction, residual bias state | 0.2281 | 0.1746 | 1.5277 | 118.00 | 8.23 |
| D | Existing bias state initialized with sensor-X candidate | 0.1512 | 0.1628 | 1.4628 | 71.52 | 7.29 |

For a sensor-frame correction b in rad/s and verified sensor-to-body rotation R, use b_b = R b and C_b = R C Rᵀ. For B/C use omega_used = omega_logged,body − b_b and initialize the residual bias state to zero with C_b in the gyro bias covariance block. For D feed the original body-frame observation and initialize the existing bias state to b_b with the same C_b. B and D produce identical navigation and covariance histories in this replay. An X mask selects sensor X prior to rotation. Untreated Y/Z retain the synthetic baseline prior for B/D. The synthetic stress covariance uses the long run's five-minute-lag covariance plus a diagonal formed from squared observed between-run component differences and the squared Earth rate. This probes calibration and transfer uncertainty and is not a measured total hardware covariance. It enters once as a persistent bias uncertainty, with no per-sample noise inflation. State covariance stays positive definite at every logged step. The smallest diagonal-normalized covariance eigenvalue over A–D is 3.59×10⁻⁴. A single seeded trajectory provides NEES diagnostics and cannot establish statistical consistency or navigation improvement on real recordings. [15-state replay](synthetic_inertial_ekf.png)

## RF replay and synthetic 17-state sensitivity

The archived October five-minute M1 and ten-minute M2 results reproduce held-out RMS of 14.405 and 21.834 Hz with their track nuisance terms, versus 144.419 and 82.168 Hz in the fixed-geometry ablation. Training RMS changes 92.543 → 6.971 and 405.549 → 6.764 Hz. The five-minute track offsets are +48.95 and +240.87 Hz at the training center with a common +0.8847 Hz/s trend. The ten-minute offsets are −601.44, +452.51 and +101.37 Hz with trends +2.3173, −1.2870 and −2.4730 Hz/s. These terms include geometry, epoch, extraction, receiver and transmitter contributions. Stage 9.8's physical identity-correction replay leaves every model's train/held-out score unchanged. The existing reference-tone and sample-anchor tools remain available when independent references are supplied. October RF and November IMU data were used in separate analyses. [Archived RF comparison](../family1/october_frequency.png) · [Stage 9.8 correction](../../STAGE98_FREQUENCY_CORRECTION.md)

The existing 17-state full experiment uses synthetic sensors and archived November orbit geometry. A declared 1625.8 MHz carrier is used solely as a synthetic scale. The measurement equation has the term f_c(y_tx − y_rx). A positive receiver error of 0.10 ppm contributes −162.58 Hz. Positive drift of 2 ppb/s contributes −3.2516 Hz/s. The combined +0.50 ppm, +2 ppb/s fixture contributes −812.90 Hz at the start and −877.93 Hz at 20 s. The identical seeded world is reused with only the synthetic initial offset/drift changed. The filter starts at zero offset/drift in each case. Receiver-state errors below are truth minus estimate.

| Injected receiver offset / drift | Offset prior SD (ppb) | Doppler epochs accepted | Ending offset error (ppb) | Ending drift error (ppb/s) | Mean Doppler NIS per DOF |
|---|---:|---:|---:|---:|---:|
| 0 ppm / 0 ppb/s | 200 | 20/20 | −0.455 | +0.0367 | 0.992 |
| +0.10 ppm / 0 ppb/s | 200 | 20/20 | −0.455 | +0.0367 | 0.995 |
| −0.10 ppm / 0 ppb/s | 200 | 20/20 | −0.455 | +0.0368 | 0.995 |
| 0 ppm / +2 ppb/s | 200 | 20/20 | −0.451 | +0.0382 | 1.030 |
| 0 ppm / −2 ppb/s | 200 | 20/20 | −0.459 | +0.0353 | 1.035 |
| +0.50 ppm / +2 ppb/s | 200 | 20/20 | −0.451 | +0.0382 | 1.093 |
| +0.50 ppm / +2 ppb/s | 5 | 0/20 | +539.227 | +1.9984 | 636.879 |

All attempted Doppler epochs are retained in NIS, including rejected epochs. Final 17-state NEES is 15.46–15.71 for the 200 ppb cases and 9902.28 for the deliberately overconfident case. The smallest diagonal-normalized covariance eigenvalue at logged epochs was 3.42×10⁻⁶. These are single-world diagnostics with deliberate initial clock offsets and deterministic navigation initialization. Neither NIS nor NEES is an ensemble calibration of the physical filter. The synthetic transmitter covariance constrains the gauge statistically. The same solution need not be identifiable with unrestricted transmitters. With known geometry, the local frequency design gives rank 2/2 with known transmitters, 6/7 with free track constants and 10/12 with free track constants and slopes. Adding the same constant to the receiver and every transmitter leaves the model unchanged. Free transmitter slopes introduce the matching drift gauge. The full local acquired-valid design has rank 20/24 at a relative 10⁻⁷ threshold, dropping to 16/24 at 10⁻⁵. The result is conditional on geometry, state scales and available sensor channels. [17-state oscillator sweep](synthetic_oscillator_sensitivity.png)

## Integration readiness

| Family 1 output | Disposition | Validity and minimum evidence needed |
|---|---|---|
| Sensor-X apparent gyro offset | Conditionally usable for offline replay | Use a matching configuration and explicit sensor-axis mapping. Production admission needs repeat independently referenced rest/known-rate runs, verified mounting and temperature/pose coverage. Prefer the D representation if eventually admitted to production. |
| Full XYZ and Y/Z offsets | Diagnostic only | Cross-recording transfer worsens Z. Repeat independent rate and attitude/pose references. |
| Per-axis IMU noise, covariance and stability | Diagnostic only | Logged output chain. Need conversion timing, reference motion and repeated conditions to identify model parameters. |
| Acceleration norm and fused gravity residuals | Diagnostic only | Scalar norm/consistency check for observed pose. Independent multi-pose force reference needed for axis bias/scale. |
| Accelerometer axis bias/scale | Blocked pending independent reference measurements | Known poses and local reference force with mounting verified. |
| Magnetometer consistency | Diagnostic only | Same-pose comparison only. |
| Magnetometer hard/soft iron and heading correction | Blocked pending independent reference measurements | Diverse calibrated orientations and reference magnetic field with interference characterized. |
| MCU intervals and sequence gaps | Conditionally usable for offline replay | Loop epochs and gap flags for the recorded runs. |
| PC–MCU relative rate and receipt jitter | Diagnostic only | Host clock and transport are confounded. |
| Exact IMU conversion epochs | Blocked pending independent reference measurements | Traceable timestamp reference or observed data-ready timing. |
| October combined track offsets and trends | Conditionally usable for offline replay | Apply only to the frozen session/track/geometry hypothesis with its conditional covariance. Never seed receiver-only states with them. |
| LO offset/drift and satellite carrier offsets | Blocked pending independent reference measurements | Traceable RF reference, established nominal transmit carrier and bounded geometry/epoch errors. |
| SDR sampling rate, processing delay, antenna/cable delay | Blocked pending independent reference measurements | Traceable sample markers or known simultaneous tones for rate, common-clock input/output timing and calibrated loopback/path for delay. |

## Reproduce

Run from the repository root. The experiment writes to a new directory.

```powershell
$env:PYTHONPATH = 'src;.audit_dependencies'
$env:OPENBLAS_NUM_THREADS = '1'
python -B tools/validate_family1_ekf.py --output docs/family1_ekf_repeat
python -B -m unittest discover -s tests -q
```

[Machine-readable results](results.json) · [Baseline tests](baseline_tests.txt) · [Final regression tests](regression_tests.txt)
