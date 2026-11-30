# Executed validation

Updated: 2026-11-19 (America/Chicago client date).

Scope: navigation/orbit numerical validation and the new IRA-seeded Channel 3
association stage. Main orchestration now launches the orbit and Channel 3 stages;
the existing DSP/decoder algorithms and old source CSVs are unchanged. Original
recording outputs were replayed into new folders, with source hashes checked.

## Build

- Compiler: existing UCRT64 GNU C++ 13.1.0, C++17, Release build.
- Build system: portable CMake 3.31.6, MinGW Makefiles.
- Matrix library: Eigen 3.4.0, including its matrix-functions module.
- Configured and compiled `leo_navigation`, `leo_ins_ekf`, the offline
  `estimate_sensor_noise` and `calibrate_stationary_v5` analyzers, the new C++
  `orbit_pipeline`/SGP4 and `channel3_pipeline` modules and all eleven
  CTest programs. The real generated calibration header was separately compiled.
- Final changed-source compilation completed successfully without warnings.
- Earlier missing-include/indentation issues and covariance-expression compiler
  warnings were resolved before the final build/test execution.

Exact workstation build/test commands are in `README.md`. CTest's actual final
execution log is `build/Testing/Temporary/LastTest.log`.

## Unit-test results

| CTest executable | Named checks passed | Failures |
|---|---:|---:|
| StatePropagation | 6 | 0 |
| Jacobians | 8 | 0 |
| Covariance | 8 | 0 |
| MeasurementUpdates | 12 | 0 |
| InputTiming | 8 | 0 |
| MeasuredParameters | 9 | 0 |
| NoiseAnalysis | 8 | 0 |
| LongCalibration | 9 | 0 |
| FirstDraftCalibration | 13 | 0 |
| OrbitPipeline | 16 | 0 |
| Channel3Tracker | 22 | 0 |
| Total | **119** | **0** |

Final CTest output: **100% tests passed, 0 tests failed out of 10**.
Final reported CTest elapsed time: 3.61 s. This is workstation test-suite elapsed
time, not a target-hardware real-time performance benchmark.

Tests actually exercised:

- Stationary ECEF attitude under Earth rotation and specific-force/gravity balance.
- Constant body angular-rate quaternion propagation, bias correction, quaternion
  sign/order/norm validation and GM bias decay.
- WGS-84/ECEF and NED round trips, including a pole.
- Full 18x18 F central finite differences using SO(3) perturbations for both RW
  and GM bias models, plus finite differences of the actual nominal propagator.
- Analytic gravitational-plus-centrifugal gradient.
- Doppler receiver position/velocity/frequency-bias and satellite-state derivatives.
- Magnetic attitude/spatial-gradient and ellipsoidal-height/bias derivatives.
- Left attitude error injection and the exact local covariance-reset derivative.
- Van Loan zero dynamics, integrated random walk and scalar GM known solutions.
- Mixed-unit PSD checks, recursive propagation without satellites, noise-matrix
  dimensions/signs, missing configuration and failed-reinitialization rollback.
- Barometric, Doppler and magnetic correction signs, Joseph/reset PSD behavior,
  NIS outlier rejection and missing/invalid measurement prerequisites.
- Missing orbit covariance rejection and validated alternative/total-R handling.
- Calibration/pressure-model guards, including non-finite numerical output.
- Explicit unavailable SGP4 backend.
- Measurements between IMU samples, forward-only IMU use, multiple simultaneous
  observations, UTC rejection, sensor/event mismatch, acquisition gaps, delayed
  data rejection, transactional rollback and input queue wait/end-of-stream behavior.

The original five suites use explicitly synthetic sensor/observation fixtures.
The new `MeasuredParameters` suite uses the actual supplied aggregate covariances
and statistics together with clearly synthetic test poses/observations. All 65
CSV values and units were checked against the compiled profile. Cross-axis
rotation, magnetic covariance fallback/overrides/calibration order, missing-frame
and verification rejection, provisional gyro Earth-rate correction and gap-sized
event scheduling were executed successfully. No real navigation stream was run.

The first sigma-versus-variance consistency check was overly strict at relative
1e-14: independently supplied aggregates differ by up to approximately 3.1e-14.
The check now allows relative 1e-12 arithmetic consistency. Every original CSV
number is still checked exactly in a separate fidelity test; no measured value
was edited to pass a test.

## Guarded application

The later user-selected V5 first-draft calibration is now active. Startup logs
the exact supplied constants and reports only the remaining unrelated navigation,
oscillator, initialization-uncertainty and acquisition-hold prerequisites.
Current execution evidence is in `analysis/first_draft_integration_20261117/`.
The historical measured-statistics startup behavior is recorded below.

`build/leo_ins_ekf.exe` was also executed with the measured-statistics profile and
otherwise unconfigured deployment example.
It printed the missing initial-state, initial-covariance, bias-model, process-noise
and IMU-hold requirements and returned **exit code 2**, as designed. The profile
summary identifies sample statistics rather than continuous PSDs. No real filter
trajectory or artificial live sensor stream was produced.

## Remaining limitations

No real sensor/SDR navigation replay, flight test, Monte Carlo NEES/NIS consistency
study, target-platform timing benchmark, SGP4 backend conformance test or absolute
RF/timestamp calibration was performed. No unprovided orbit/noise calibration was
inferred from a compiling program. Correlated satellite/transmitter errors,
observability, lever arms and precision propagation effects still require the
validation/integration work documented in the README.

## Executed offline noise characterization

The actual 2444-row stationary CSV inside the provided Honeywell handoff ZIP was
located and analyzed separately from navigation. Its extracted SHA-256 is
`2B94ECDE804EECBADC68C9B203E535AAF8CB8B20CC4D568A9AAA437661DFDDE9`.
This updates the earlier availability limitation: the original integration used
the aggregate CSV; the later offline analysis uses the discovered timestamped data.

`NoiseAnalysis` tests ordinary white ML, irregular OU/RW likelihoods against dense
Gaussian covariance calculations, one-sided Hann PSD normalization, exclusion of
gap-crossing windows, recovery of known synthetic OU/RW parameters, invalid-input
guards and spike-screen sensitivity. Eight named checks executed and passed.

The real analysis emitted PSD candidates, all 66 model/trend fits, likelihood
profiles, innovations and barometer sensitivity outputs. Three plots were generated
and visually reviewed. All computations were C++; Python only rendered plots.
No input rows were repeated to pretend the recording was longer and no EKF
deployment parameter was changed. Conditional results and remaining limitations
are in `analysis/static_noise_fit/RESULTS_REVIEW.md`.

Measured-data incorporation decisions and limitations are in
`MEASURED_PARAMETERS_REVIEW.md`. The supplied aggregate snapshot hash is
`DE5CC086F7350650AE4E3D63F36A1F14B6B907615AB11A45034FCED3DE02E4F7`;
the copied snapshot and original Downloads file matched byte-for-byte by SHA-256.

The supplied structural reference was reviewed only for organization, separation
of configuration/constants/input, comments and recursive EKF workflow. No measured
parameters, trajectories, GNSS updates or 15-state model were imported.

## Confirmed-stationary long V5 characterization, 2026-11-17

The entire 106,467-row, 5071.831568-second V5 capture was analyzed with the
operator's confirmed stationary/fixed-pose/fixed-height conditions. All rows
report full BNO calibration and good status. Actual device-clock intervals,
one rollover, two missing IDs and software barometer freshness were preserved.
Input SHA-256 was independently verified before and after analysis.

`LongCalibration` adds nine executed checks: actual clock rollover/missing-ID
handling; rejection of resets/duplicates; OU and RW window-average covariance
kernels; exact averaged GLS likelihood versus dense covariance with quadratic
time/temperature terms; retention of native observations; known OU recovery;
conditional RW driving-PSD intervals at a zero-white-variance boundary; and
candidate/approved configuration separation. All passed.

The real analyzer generated 165 full-record candidate fits, three separate
excursion-sensitivity fits, 198 sub-record fits, 22 rebin fits, conditional
uncertainties, clock/quantization/cross-axis/temperature/PSD/ACF/multiscale
diagnostics, JSON and typed C++ calibration exports. Twelve figures were
generated, including visual review of drift, ACF, averaging dependence, PSD,
innovations and tau profiles. `CheckCalibrationExport.cpp` was separately
compiled against the actual generated header and executed successfully; it
checks finite quantities, interval ordering, GM consistency and the unchanged
unconfigured production contract.

Full results and reproduction commands are in
`analysis/long_stationary_20261117/README_RESULTS.md`; build/run/test/export logs
are retained there. Effective local white-band PSD levels were measured, but
none of the desired slow-bias processes passed all model/identifiability/stability
checks. Conditional model intervals are not claimed as physical calibration
coverage. Production navigation parameters were not promoted or altered.

## Active first-draft V5 integration, 2026-11-17

The user explicitly selected new exact constants and gyro/barometer RW plus
nonzero-mean per-axis accelerometer GM models. `exampleParameters()` now applies
that profile on the normal application path; real EKF initialization uses B_A0
and B_G0. The historical offline candidate bundle/results were not rewritten or
used as substitute constants. Full mapping, equations and scope are documented
in `CALIBRATION_INTEGRATION.md`.

Thirteen new checks pass: exact literal/configuration fidelity; actual initial
bias states; preservation of unrelated covariance/settings; anisotropic GM and
RW predictions; F/G/Qc ordering; exact bias-block Van Loan increments at variable
dt; no duplicate diffusion; force/rate/gravity handling; barometer observation
noise/sign; Doppler updates of evolving biases; raw CSV units/freshness/clock;
missing datum and bad-clock rejection; and model-consistency guards. The complete
F finite-difference regression now also includes unequal tau and nonzero means.
Existing navigation, covariance, measurement, timing and analysis suites pass.

The full real CSV was audited through the production streaming adapter:
106467 rows, 5071.831568 s, one rollover, two missing IDs and 59762 flagged fresh
barometer rows. Without an independent ellipsoidal datum those rows are counted
rather than emitted as falsely absolute height observations. No real trajectory
was claimed. The active-calibration integration tests use explicitly synthetic
external navigation/covariance/oscillator fixtures and log the actual initialized
EKF bias states. Normal guarded startup returns 2 for the still-missing unrelated
deployment settings; it no longer lists the supplied IMU/barometer calibration
as unconfigured. Logs are under `analysis/first_draft_integration_20261117/`.

## Local dependency provenance

The orbit module adds an unmodified MIT-licensed Vallado SGP4 kernel and
published verification data. Per-file source URLs, retrieval dates and SHA-256
hashes are recorded in `satellite_orbits/third_party/sgp4/SOURCE_MANIFEST.csv`.
No Python propagator or global package installation is used.

Portable dependencies are kept under this subproject's `deps/`; no system-wide
installation was made. They retain their upstream licenses.

| Archive | SHA-256 |
|---|---|
| eigen-3.4.0.zip | `EBA3F3D414D2F8CBA2919C78EC6DAAB08FC71BA2BA4AE502B7E5D4D99FC02CDA` |
| cmake-3.31.6-windows-x86_64.zip | `D163CD3AB4959B0A53FA8988F2DDBD2E6C501658201E6A154386BAD9DBE4F836` |

Downloaded respectively from the upstream libeigen GitLab release archive and
Kitware CMake GitHub release. These hashes record the downloaded files, rather
than claiming an independent upstream signature verification.

## Orbit propagation and decoded-ID association

The supplied 80-object GP CSV was moved byte-for-byte from `analysis/tle11_17_26`
to `satellite_orbits/tle_data/tle11_17_26`. Its hash is
`5C5C11C0CF8AAC6E1513585D0FD7C06B7CBD8549EB5FABD75C5136C8FECEBC92`.
The new CLI is active and was executed on both real decoded recordings plus
their existing phase-frequency measurements. It does not alter saved SDR results
or manufacture a receiver-position solution.

`OrbitPipeline` executes 16 checks covering time/calendar/file-date handling,
the real GP file, traditional TLE validation, GP/TLE initialization equivalence,
666 published SGP4 state vectors, the Appendix-C TEME/ITRF reference, full state
covariance transformation, time-differenced velocity/range-rate/Doppler, concrete
strict backend installation, coarse-position matching, ground/header/age/distance
rejections, ambiguity/conflicts, session persistence/replay and injected common
time-offset recovery. Maximum reference differences were 0.004121 m and
1.851e-6 m/s for SGP4, and 0.009674 m / 7.066e-6 m/s for the frame example.
An initially incorrect test assumed a >100 m/s rotation correction even near
the pole; it was replaced with the analytic omega-cross-r check, without changing
production transformations or reference values.

At nominal UTC, the 10-minute recording supports decoded IDs 65/72/99 mapped
to NORAD 43925/43927/42962. The nominal 5-minute positions fail the same 50 km
gate. Separately retained position-fitted timing variants find +42.575/+5.650 s
offsets for the 5/10-minute recordings; these are not independently verified UTC
corrections and may absorb along-track error from the ~17-day element-age gap.
The fitted 5-minute run confirms ID 67 -> NORAD 43931, with ID 71 -> NORAD 42809
remaining tentative on one position observation. TLE covariance/error modeling
was deferred as requested; navigation readiness remains false.

Results, plots, exact assumptions and reproduction commands are documented in
`satellite_orbits/README.md` and
`satellite_orbits/results/review_20261117/README_RESULTS.md`. Build/test evidence
is in `satellite_orbits/results/build.log` and `tests.log`. Numerical conformance
is not a real-orbit accuracy or receiver-navigation validation claim.

## RTL-SDR V3 provisional oscillator integration — 2026-11-23

The operator explicitly selected provisional frequency-error/rate means, prior
variances and continuous PSDs. See `OSCILLATOR_PARAMETERS.md` and
`config/RtlSdrV3Oscillator.h`. These are assumptions pending characterization,
not experimental oscillator measurements or receiver clock-time states.

The Release build completed and **all 12 CTest suites passed, totaling 126 named
checks**. Seven new oscillator checks cover profile/configuration/index fidelity,
actual nominal zero initialization with nonzero P, generic caller/full-P0
preservation, configurable overrides/invalid-prior guards, exact two-noise Van
Loan oscillator covariance for 1 ns through 30 s, recursive substepped covariance
growth and unchanged other dynamics/noise entries. Existing measurement,
Jacobian, timing, sensor, orbit and Channel 3 tests also passed.

Guarded startup prints epsilon_0=d_0=0, P_epsilon=3e-12, P_d=1e-16 and the two
PSDs with explicit PROVISIONAL labeling. It still exits 2 for the initial
navigation state and 13 other standard deviations. No oscillator PSD or
oscillator standard deviation is reported missing. No real navigation solution
or experimental oscillator characterization was claimed or generated.

Evidence: `build/oscillator_update_tests_20261123.log`,
`build/Testing/Temporary/LastTest.log`, and
`build/oscillator_startup_20261123.log`.

## Explicit stationary/no-IMU replay experiment

The opt-in stationary mode keeps the existing state dimensions and Doppler
update, holds physical ECEF velocity at zero, propagates only the oscillator
states between observations and refuses fabricated sensor frames. Default
inertial propagation and its missing-IMU/hold guards remain in force otherwise.
The separate INI/CSV runner logs the exact-orbit, exact-input-UTC and zero-TX-error
assumptions requested for initial experimental results; they are not validated
physical characteristics or claims of real navigation accuracy.

The Release build and all **14 CTest suites** passed, including five new core
stationary checks plus CLI integration checks. The core tests cover absent IMU
requirements, stationary/oscillator propagation, constrained inactive covariance,
transactional sensor/late-frame rejection and displaced-seed recovery with
diverse synthetic Doppler geometry. CLI checks cover output files/row counts,
reception-time ordering, overwrite prevention and explicit assumption/settings
guards. No real RF recording was reprocessed by these tests.

Evidence: `build/stationary_no_imu_tests.log` and
`build/Testing/Temporary/LastTest.log`. Usage, configurable assumptions and output
interpretation are in `STATIONARY_NO_IMU_TEST.md`.

## SDR sample-based UTC integration — 2026-11-23

The uploaded Pi acquisition source and 157/469/469 block timelines were inspected.
Original sidecars/logs remain unchanged; the uploaded source is backed up before
its live timing/DSP integration. Actual raw .cu8 and original UTC-model JSON files
remain on the Pi. The three operator-supplied anchors are regression fixtures
only, never production constants. The actual JSON loader is configurable.

All **18 CTest suites** passed, including requested UTC tests A-I, three real
block-timeline audits, FFT/FIR/phase sample mapping, JSON/CSV/ISO nanosecond
precision, buffer-size-invariant live processing, production frequency CLI and
the original async callback exercised with a synthetic driver. All earlier EKF,
stationary, orbit and association suites remain passing. The existing package
core known-answer checks passed, including five input sample rates, and all eight
connected-main-workflow checks passed. A separate timestamped main-CLI fixture
retained integer UTC and rejected conflicting start UTC before creating output.

No actual Pi hardware capture, absolute-time calibration, new .cu8 processing or
microsecond reception-time accuracy was demonstrated. The existing ESKF state
dimension, oscillator priors/PSDs and Doppler model were preserved. Integer UTC
and raw-sample provenance are metadata; the normal guard does not convert a
heuristic shared anchor range into independent per-observation Gaussian noise.
The optional RF-bias-to-physical-clock mapping is explicitly verified, not assumed.

Review artifacts and input preservation audit:
`../results/utc_timestamp_review_20261123/README_REVIEW.txt`.
