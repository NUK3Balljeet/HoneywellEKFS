# Measured stationary sensor parameter integration

Date: 2026-11-16. Scope: `LEO_INS_EKF` only. No new navigation states, estimation
methods, sensor drivers or SDR changes. Existing F/G, propagation, Van Loan,
Joseph update and quaternion conventions are preserved.

## Source and provenance

`config/Honeywell_Static_EKF_Statistics.csv` is an unchanged copy of the supplied
Downloads file. SHA-256:
`DE5CC086F7350650AE4E3D63F36A1F14B6B907615AB11A45034FCED3DE02E4F7`.
The original file was not modified. `config/MeasuredSensorParameters.h` contains
all 65 numerical CSV entries, in SI where applicable. Every value and original
unit is compared against the snapshot in the new test suite. This is a compiled
snapshot: changing the CSV alone does not update the executable. Update the
profile, rebuild and pass the fidelity test after a future measured-data change.

Calibration flags and approximate barometer lag-one correlation come from the
accompanying report, not the aggregate CSV. No raw 2444-sample recording was
available to independently verify these, estimate PSDs/Allan deviation or recover
the 2443 individual timestamp intervals.

## What was incorporated, and where

| Measurement | Use / decision |
|---|---|
| Gyro mean | Stored as a provisional stationary reference. `provisionalStationaryGyroBiasBody()` in `NavigationInput.cpp` can calculate a body-frame bias candidate from known mounting and capture attitude, removing Earth rotation. It does not automatically change the state or pre-correct measurements. |
| Full gyro covariance and sigma | Retained in sensor axes in `MeasuredSensorParameters.h`, including all cross-axis terms. Not assigned to continuous PSD, Qd, bias-driving noise or initial-bias covariance. |
| Raw accelerometer mean | Stored as specific force including the gravity response. Not identified as bias, gravity, attitude or a new zero-velocity measurement. |
| Full accelerometer covariance and sigma | Retained with full cross terms. Not relabeled as continuous process noise. |
| Full magnetic covariance | Converted uT^2 to T^2 and supplied as a sensor-frame candidate in `exampleParameters()`. `NavigationEKF::updateMagnetometer()` can use it with verified applicability and an explicit mounting rotation. Calibration/reference/gating requirements remain. |
| Magnetic mean and sigma | Stored in tesla. Mean is not hard iron, soft iron, the ECEF reference field or a heading measurement. |
| Raw/detrended altitude variance/std | Stored separately as alternative statistical descriptions. Neither automatically configures white independent barometer R. |
| Altitude/pressure trends | Stored as diagnostics, not hardware-only drift, a random-walk intensity or a permanent deterministic correction. |
| Mean pressure and pressure variance | Stored in Pa/Pa^2; not assigned as reference pressure, known height or initial barometer bias. |
| Timing statistics / counts | Stored and reported by `main.cpp`. Actual-time propagation is preserved and tested with a gap-sized artificial event. No nominal 25 Hz overwrite or inferred maximum hold policy. |
| Calibration flags | Recorded as context. Zero accel/mag/system flags do not assert verified calibration. |

The accompanying request assumed an existing sensor-to-body transformation. The
actual package contained a body-frame input contract, but no implemented BNO055
driver or configured mounting transformation. No identity mapping was assumed.

## Units and covariance frame conversion

For a verified right-handed rotation C_s_b, with `v_body = C_s_b v_sensor`:

```text
mean_body = C_s_b mean_sensor
R_body = C_s_b R_sensor C_s_b^T
```

`requireProperRotation()` rejects nonfinite, nonorthonormal and reflection
matrices. `sensorCovarianceToBody()` validates covariance and preserves cross-axis
terms. Rotation does not change a sample covariance into a PSD.

Magnetic values use `m_T = 1e-6 m_uT`, `R_T2 = 1e-12 R_uT2`. Sensor-frame
variance diagonals are approximately `[2.682786224e-13, 2.132632915e-13,
4.002389368e-13] T^2`; full precision and off-diagonals are in the profile.

The measured magnetic matrix is a measurement-variability component, not a total
heading/error budget. The existing soft-iron covariance correction is applied
once, after mounting rotation, for raw body-field input. Reference uncertainty
remains separate unless a validated total R explicitly includes it.
Per-observation R, then configured body R, retain priority over the sensor-frame
candidate; alternative sensor covariances are never added together.

The example now supplies the measured sensor-frame candidate but leaves:

```text
sensor_to_body_rotation = unconfigured
sensor_covariance_applicability_verified = false
supplied_calibration_verified = false
hard_iron / soft_iron = unconfigured
```

Verify mounting, tesla units, matching sensor/filtering/calibration mode and update
noise/correlation behavior before authorizing that covariance. Do not merely set
verification flags to true. Indoor stationary repeatability and zero calibration
flags do not establish absolute heading accuracy. A changed calibration/filtering
mode can require a new covariance characterization.

Pressure conversions are `P_Pa = 100 P_hPa`, `variance_Pa2 = 10000 variance_hPa2`;
pressure trends multiply by 100 with their original s/min time units preserved.
These are unit conversions, not a pressure-to-altitude calibration.

## Gyro bias and Earth rotation

For a stationary Earth-fixed IMU under the existing rate model:

```text
mean_gyro_body = C_e_b(capture) Omega_ie_e + bias_body
bias_candidate = C_s_b mean_gyro_sensor - C_e_b(capture) Omega_ie_e
```

The measured mean is approximately `[-1.432898e-4, -6.569979e-6, 8.028943e-5] rad/s`.
Earth-rate magnitude is `7.292115e-5 rad/s`, material relative to these means.
The helper requires the independently supported body-to-ECEF attitude DURING
the capture, not a later flight attitude or unvalidated fused BNO055 heading.
It is provisional: temperature, finite-sample effects and remaining calibration
uncertainty are not removed by this arithmetic.

If an operator explicitly initializes the gyro-bias state from a justified
candidate, keep feeding un-precorrected body gyro readings. The EKF subtracts its
bias state and Earth rate itself. Pre-subtracting the same candidate again would
double-correct. No initial uncertainty is inferred as `sample_sigma/sqrt(N)`:
independence and systematic error have not been established.

## Why sample Ra/Rg do not configure Q

The EKF's white IMU entries are continuous covariance intensities in Qc, with
Van Loan integrating `G Qc G^T` over actual elapsed time. Supplied Ra/Rg have
units `(m/s^2)^2` and `(rad/s)^2`; continuous PSD units include an additional
second. They cannot be equated directly.

Only with a validated ideal interval-averaged independent-white-noise model is
`R_sample = Qc/dt`, hence `Qc = R_sample dt`. Internal filtering, bandwidth,
repeated observations and temporal correlation must support this interpretation.
Neither median/mean dt nor a nominal 25 Hz establishes it. The summary cannot
validate those assumptions. The current per-axis continuous-noise configuration
also does not accept full cross-axis PSD matrices; measured sample cross terms
were retained rather than silently discarded or reinterpreted.

Accelerometer/gyro bias-driving PSDs, GM correlation times, SDR oscillator noise,
initial covariance and other unmeasured parameters remain unconfigured. No
arbitrary design values were added to make initialization succeed.

## Barometer and timing limitations

- Raw altitude variance is `0.038691690120160958 m^2`; detrended variance is
  `0.013017413091703066 m^2`. Reported residual lag-one correlation is about
  `0.886`. Neither variance validates independent white per-update errors.
  Bias random walk alone is not a demonstrated fit to that residual correlation;
  a single lag is not a complete stochastic model.
- The measurements are relative altitude, but the EKF predicts WGS-84 ellipsoidal
  altitude plus bias. No independently known height/datum transfer was supplied.
  No unknown datum offset was silently inserted as the initial bias.
- Altitude trend `-0.0048278473023772089 m/s` and pressure trend
  `0.00055894605961501415 hPa/s` do not separate atmosphere from sensor effects.
  They do not define a bias random-walk PSD or universal drift correction.
- Submit fresh barometer observations only (`baro_new=1`). Repeated stale values
  are not new independent measurements. The adapter is still absent; no update
  sequence was invented from aggregate counts.
- The capture has 2444 samples in 116.40224 s. Mean dt is 0.047647253376995491 s
  (about 20.98757 Hz), median 0.04 s, maximum 0.232904 s, with 98 gaps over 0.2 s.
  Continuous sequence numbers do not prove uniform sampling or recover unobserved
  motion. Actual `t_us` differences must drive the existing scheduler.
- Maximum allowed IMU hold remains a separate operational decision: observing a
  0.232904 s gap does not demonstrate that extrapolating through it is safe.

## Remaining data limitations

Reported accel/mag/system calibration flags stayed zero, despite the operator's
calibrated/stabilized description. Gyro was fully calibrated in 2439/2444 samples.
This limits bias/alignment confidence; it does not erase measured stationary
variability. The raw accelerometer mean has norm about 9.64578 m/s^2. Without
verified local gravity, pose, scale and calibration, its components cannot separate
tilt, bias and scale error. No such separation was attempted.

Next data needed: raw timestamped measurements plus mode/bandwidth/update settings,
verified mapping/calibration, multiple orientations/temperature coverage, noise
correlation/PSD analysis, supported capture attitude and a datum-consistent
barometer noise/reference model. SDR and satellite errors were not measured here.

The continuous/discrete distinction was checked against the primary
[Kalibr IMU noise-model documentation](https://github.com/ethz-asl/kalibr/wiki/IMU-Noise-Model).
The restriction on naive uncertainty-of-the-mean calculations with correlation is
supported by [NIST's autocorrelated-measurement study](https://www.nist.gov/publications/calculation-uncertainty-mean-autocorrelated-measurements).

## Verification

The new suite checks all 65 original values/units, covariance PSD/sigma consistency,
full cross-axis rotation, Earth-rate-aware gyro arithmetic, actual magnetic fallback
use, missing-mount/applicability rejection, existing R overrides, single soft-iron
transformation, preservation of missing PSD/datum/bias parameters, and actual-time
propagation through gap-sized synthetic events. Original suites are rerun too;
executed final results are in `VALIDATION.md`. Test geometry/observations remain
synthetic, not a replay or proof of calibration/navigation accuracy.
