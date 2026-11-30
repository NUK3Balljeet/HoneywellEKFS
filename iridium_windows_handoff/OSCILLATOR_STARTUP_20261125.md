# Current oscillator initialization: revision 3

The next live test now uses the separately documented calibration-first mode;
read [TRANSMITTER_CALIBRATION_FIRST.md](TRANSMITTER_CALIBRATION_FIRST.md). The
receiver values below remain its starting reference. Effective satellite
corrections are learned only in the authorized known-site segment, then frozen;
they are not absolute independently measured transmitter biases.

The operator requested replacing the old oscillator values and choosing new
startup uncertainties before another recording. This revision makes the one-hour
HF-relative values the compiled RTL-SDR default as well as the explicitly
selected live profile. The 19 nominal / 18 error state model, shared processing,
Doppler equation and Linux/Pi source support are preserved.

| Quantity | Current value | Meaning |
|---|---:|---|
| epsilon_0 | -5.2484590723438594e-6 | -5.248459 ppm; local final-five-minute fit evaluated at capture end |
| d_0 | -1.0044365484823976e-11 1/s | Local drift estimate; remains free to evolve |
| q_epsilon | 3.1773129388971288e-19 1/s | One-hour relative process-noise envelope |
| q_d | 4.488073817207852e-22 1/s^3 | Conservative envelope of full/half-record fits |
| Initial bias standard deviation | 3e-6 = 3 ppm | Engineering 1-sigma startup prior |
| Initial drift standard deviation | 1e-9 1/s = 0.001 ppm/s | Engineering 1-sigma startup prior |
| P(15,15) | 9e-12 | Bias variance, fractional squared |
| P(16,16) | 1e-18 1/s^2 | Drift variance |
| P(15,16) = P(16,15) | 0 | Initial independence assumption |

These are standard deviations, not bounded uniform ranges. The old assumed
uniform +/-3ppm range had sigma about 1.732ppm; the NEW 3ppm is a standard
deviation. The former drift sigma was 1e-8/s; the new one is ten times smaller
and its variance one hundred times smaller.

## Why these uncertainties

Bias uncertainty deliberately stays broad. The generator's absolute frequency
accuracy is unknown, the HF-to-1.6GHz transfer is operator-authorized but
unverified, and cross-power-cycle repeatability has not been measured. The
within-record regression error cannot bound these effects. A 3ppm sigma gives
the next run room to disagree with the provisional mean, including the sizable
disagreement with earlier reference-conditioned satellite fits. This is an
engineering assumption, not a measured coverage claim or a guarantee that
actual error lies inside any finite interval.

Drift uncertainty is informed by startup behavior rather than only by the last
five minutes. Nonoverlapping regressions of the saved one-second frequency
estimates give the largest ten-second drift deviation from the selected mean
as **2.58161911e-9/s**. The selected sigma 1e-9/s places this inside +/-3 sigma.
The first 30-second and 60-second slopes are -1.83341989e-9/s and
-1.22069821e-9/s. The much smaller final-five-minute slope should not be trusted
with a tiny initialization variance after an unknown restart. Evidence:
`windows_sdr/validation/oscillator_startup_20261125_v3/measured_drift_windows.csv`.
All fitting/statistics were computed in C++.

At 1625.8MHz the engineering sigmas correspond to about 4877.4Hz of initial
frequency uncertainty and 1.6258Hz/s of initial frequency-rate uncertainty. The
bias/drift nominal transfer remains provisional and the covariance excludes an
independently established systematic-error bound. Position, orbit, transmitter
and UTC uncertainties are separate; their settings were not retuned.

## Active paths and next recording

`iridium_pipeline/LEO_INS_EKF/config/RtlSdrV3Oscillator.h` now contains the new
compiled means, PSDs and startup sigmas. `exampleParameters()` and stationary
configurations therefore receive them even without a calibration-file override.
The existing selected `rtl_sdr_hf_provisional_20261125.ini` agrees with those
defaults and carries the suffix `STARTUP_V3` in its logged calibration ID.
An explicit user profile/full covariance remains authoritative under the
existing initialization rules. No parameter is reset during an EKF update.

The next live run using `stationary_windows_live.ini` automatically uses this
revision. No new recording was started as part of this change. There is no
wall-time extrapolation across days or power cycles, hardware PPM change,
resampling or sample/UTC relabeling. Runtime requires no network for this profile.

Both live and replay `stationary_position_estimates.csv` now append:

- `sigma_epsilon`: fractional bias standard deviation;
- `sigma_epsilon_dot_s_inv`: fractional drift-rate standard deviation;
- `covariance_epsilon_epsilon_dot_s_inv`: their covariance.

The existing `epsilon` and `epsilon_dot_s_inv` columns continue to log the actual
evolving EKF estimates. Each run's `test_assumptions.txt` logs initial means,
variances, standard deviations, Q and selected profile provenance. Together they
allow comparison of initialization with the estimates and uncertainty after
measurements. The next function-generator analysis also exports the current
startup covariance defaults instead of reintroducing the older floors.

Original recordings, analysis reports and previous test evidence are preserved.
The old header/live profile/settings are archived under
`windows_sdr/validation/oscillator_startup_20261125_v3/previous_*`.
The earlier one-hour analysis report describes the covariance used at that
earlier integration; this document supersedes its deployment-default discussion.
Because compiled defaults now change even without an override file, reproducible
historical replays must explicitly restore their recorded initialization/noise
parameters. Previously saved positions are not rewritten.

Generator accuracy, RF transfer and navigation accuracy still require subsequent
validation. The new parameters do not prove the earlier position drift is fixed.
Build/test evidence for this revision is in the validation directory above.

Executed checks: native navigation and HF-analysis builds succeeded without
warnings; HF analyzer numerical self-tests passed. The full 25-suite Windows
run passed 24 suites and exposed a repeated-test fixture copy failure in
OscillatorCalibration. Replacing that test-only copy with a stream copy fixed
fixture reuse; the failed suite then passed on rerun. All 25 suites now pass
their latest execution. No production algorithm change was needed for the test
failure. Logs: `build.log`, `analysis_build.log`, `ctest.log`, `ctest_retry.log`.

Both compiled-default and explicitly selected profile paths completed synthetic
180-observation replay checks. The position CSV includes finite evolving
oscillator uncertainties and covariance. A mock live run using the actual live
settings logged the new startup sigmas and STARTUP_V3 ID. Re-fitting copied
derived calibration CSVs in `future_export_check/` confirmed future exports use
the revised covariance defaults. These are numerical/configuration checks, not
real SDR reception or satellite position validation. No new hardware capture
was started. A 37-file manifest check confirms selected shared DSP/orbit/EKF
math sources are unchanged; see `shared_math_integrity.csv`.
