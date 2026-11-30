# Stage 7 — End-to-end navigation validation

Prepared 2026-11-14, America/Chicago. This is a **synthetic navigation benchmark**, not a flight, SDR replay, calibrated hardware model, or experimental accuracy demonstration. Orbital geometry uses the archived **November 14, 2026** SGP4 inputs. All accelerometer, gyro, magnetic, pressure and RF observations are generated. No historical October measurements, guessed associations or received-frequency logs enter the filter.

The 52-run matrix finds recovery for 100 m–1 km initialization in full fusion, non-recovery for the fixed-prior 5 km/20 km cases and restricted geometry, and important covariance-consistency failures in magnetic/barometric-only aiding and IMU mismatch. All 160 numerical/integration tests pass, but that does not make every configuration statistically consistent. On-demand five-satellite orbit batches also average above 200 ms in this environment.

## Architecture and reproducibility

The standalone orchestration under `src/honeywell_nav/simulation/` reuses the existing 17-dimensional ES-EKF, covariance discretization, magnetic/barometric models, receiver clock model, Schmidt transmitter/reference-pressure nuisances and validated SGP4 service. Earlier navigation implementations, raw recordings, ZIPs, parsed logs, CSVs and dashboards are preserved.

- [config.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/src/honeywell_nav/simulation/config.py): frozen declared synthetic parameters and profiles.
- [truth.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/src/honeywell_nav/simulation/truth.py): analytic multirotor paths, independent inverse-dynamics IMU, independent synthetic sensor generation and diffusion.
- [orbits.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/src/honeywell_nav/simulation/orbits.py): offline exact-epoch November geometry with input hash checks.
- [experiment.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/src/honeywell_nav/simulation/experiment.py): filter orchestration, diagnostic metrics and performance timing.
- [run_navigation_validation.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/tools/run_navigation_validation.py): full declared matrix, versioned outputs and plots.
- [summarize_navigation_validation.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/tools/summarize_navigation_validation.py): postprocessing of completed runs, without changing estimates.
- [profile_navigation_validation.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/tools/profile_navigation_validation.py): separate preloaded-input compute benchmark.

Each 0.1 s filter interval performs existing nominal RK4 and midpoint/Van Loan covariance propagation, then transports **all** Schmidt cross-covariances. Fresh magnetic and pressure corrections occur at 2 Hz and RF at 1 Hz. Magnetic injection/reset transports navigation/nuisance cross-covariance; pressure and RF share the same nuisance bank. Nothing reinitializes covariance after sensor outages or rejects troublesome runs from the report.

The nominal quaternion remains scalar-first Hamilton body-to-ECEF, with right-error injection. Position/velocity are ECEF; reported North/East/Down components use the fixed launch-site tangent frame. Ground truth is used only to synthesize observations and score results; it is never passed as a receiver-position/velocity measurement, update, reset, tuning input or convergence intervention.

### Synthetic truth

The origin is 45° N, 93° W, 250 m ellipsoidal height. Stationary truth holds this ECEF position. Moving truth uses the analytic local path:

```text
N(t) = 150 sin(t/45) m
E(t) = 100 [1 − cos(t/55)] m
D(t) = −5 sin(t/30) m
yaw(t) = 0.008t + 0.3 sin(t/40) rad
```

Velocity/acceleration are analytic derivatives. The vehicle's body down axis opposes the thrust-specific-force vector; yaw supplies the remaining orientation degree of freedom. IMU truth is derived independently:

```text
f_b = R_ebᵀ [a_e − g_effective(r_e) + 2 omega_E × v_e]
omega_ib_b = omega_eb_b + R_ebᵀ omega_E
```

Independent SciPy SO(3) differences supply body-relative angular rate. Truth uses the same declared central-gravity/constant-Earth-rate physical approximation as the navigation model, without invoking production INS prediction. This is a matched-model benchmark with independently computed trajectories, not a test of real gravity anomalies, wind, vibrations or motor dynamics.

Ideal 100 Hz IMU samples are averaged in groups of ten into **10 Hz** filter inputs. White-noise amplitudes follow the Stage 2 convention `E[w(t)w(t')ᵀ]=Qc delta(t−t')`; averaged-sample standard deviation is density/sqrt(0.1 s). Raw white-noise averaging is represented by its equivalent Gaussian distribution. Bias diffusion is sampled at filter endpoints and averaged within each interval. This is an explicit sampling/aggregation approximation, not evidence that existing hardware produces these rates, that unmodelled high-frequency motion is harmless, or that navigation acquisition latency is 0.1 s.

### Real orbital geometry, synthetic RF

The exact-epoch geometry starts **2026-11-14T12:00:00Z**, lasts 180 s, and uses the original Stage 6 CelesTrak archives and explicit archived EOP/leap inputs. Predictive EOP are explicitly allowed and recorded. A 5° geometric elevation mask and a 30 s pool-selection sweep select the available candidates; each RF epoch is screened again against the synthetic receiver path. Here the pool is four Iridium candidates **42959, 42963, 43571, 56729**, plus ORBCOMM candidate **40086**. Constellation/catalog labels describe propagated geometry; actual RF identification is not demonstrated.

Synthetic associations and antenna co-location are assumed perfect. The antenna lever arm is explicitly zero. Every candidate uses the same **hypothetical 1,000,000,000 Hz carrier**; it is **not an asserted Iridium or ORBCOMM allocation**. One shared receiver oscillator is assumed. Constant transmitter frequency errors are drawn once per run, with explicit matching Schmidt priors, rather than resampled as white measurement noise.

RF truth is computed from centered differences of propagated satellite-to-analytic-receiver ranges (±0.03 s), then clock/transmitter offsets and independent noise are added. It does not call `DopplerModel.predict`. The estimator uses the existing instantaneous LOS/velocity model. Thus frame/trajectory consistency is exercised independently, but the same archived orbit fits act as conditional truth and prediction: **actual TLE errors, misidentification, carrier ambiguity and RF frequency-estimator errors are not validated**.

## Synthetic parameters and assumptions

The values below were declared before the matrix ran and remain fixed across the initial-error sweep. They are illustrative engineering scenarios, not specifications inferred from BNO055/DPS310/ISM330, stationary CSVs, actual SDR clocks or the archived 9 Hz fitted plot. The full snapshot and runtime source hashes are in `docs/navigation_validation_v2/parameters.json`.

| Quantity | Synthetic baseline |
|---|---|
| Duration / filter interval / ideal IMU rate | 180 s / 0.1 s / 100 Hz before averaging |
| Magnetic / pressure / RF conversion rates | 2 / 2 / 1 Hz; fresh unique IDs and perfect synchronization |
| Accelerometer white-noise amplitude | 0.01 m/s²/sqrt(Hz), under the Qc convention above |
| Gyro white-noise amplitude | 1e−4 rad/s/sqrt(Hz) |
| Accelerometer bias random walk | 1e−4 m/s²/sqrt(s) |
| Gyro bias random walk | 2e−6 rad/s/sqrt(s) |
| True initial bias draws | Per-axis σ 0.015 m/s² and 1.5e−4 rad/s |
| Magnetic field | Constant synthetic NED [20, 2, 45] µT; zero spatial gradient |
| Magnetic noise / calibration | Independent per-axis σ 0.5 µT; exact synthetic identity mounting/soft iron, zero hard iron |
| Magnetic checks | 20–80 µT magnitude; maximum norm mismatch 8 µT; NIS gating |
| Pressure law | Existing dry approximation, 44330 m scale, exponent 0.1903 |
| Nominal reference pressure / uncertainty | 100000 Pa / σ 10 Pa shared persistent error |
| Pressure independent noise | σ 2 Pa per fresh conversion |
| Barometric bias prior / drift | σ 1 m / random walk 0.01 m/sqrt(s) |
| RF independent noise | σ 1 Hz per available candidate, diagonal independent-noise covariance |
| Persistent transmitter offsets | Independent fractional σ 2e−10 per candidate (0.2 Hz at hypothetical carrier) |
| Receiver initial frequency offset / drift | Zero-mean truth draws with σ 2e−7 and 1e−9 s⁻¹, matching filter priors |
| Receiver offset / drift diffusion | 1e−10 s⁻¹/² and 1e−12 s⁻³/² |
| NIS gate | 99% chi-square threshold with actual measurement dimension |

The magnetic field has zero spatial gradient, so no magnetic horizontal-position information is invented. Pressure uses the existing **local tangent-height** model with an explicitly synthetic reference. Both local model domains are configured to 100 km to admit the 20 km initialization trial. That is a mathematical simulation domain, not physical validation of a planar height/constant field over 100 km; ellipsoid curvature at a 20 km lateral displacement is about 31 m. Real field/datum/geometric errors require separate treatment.

Initial covariance is independent of the injected position error:

- Horizontal position σ **1 km**, vertical σ **30 m**; initial error is `offset × (0.6 North + 0.8 East)`.
- Velocity σ **0.5 m/s**, with fixed initial NED velocity error [0.2, −0.1, −0.1] m/s.
- Body roll/pitch/yaw prior σ **[5°, 5°, 20°]**, with the same fixed [2°, −1°, 10°] right attitude perturbation in every trial.
- Accelerometer/gyro bias prior σ **0.03 m/s²**, **3e−4 rad/s** per axis; nominal bias means zero.
- Nominal receiver offset/drift means zero; profile-specific clock priors are declared below.

Consequently the 5 km/20 km cases deliberately violate the declared 1 km horizontal prior support. Their behavior tests initialization robustness of this fixed filter, not a correctly Gaussian initialized Monte Carlo population. No covariance inflation, truth reset, gating disablement, batch initial-position fit or retuning was used to make those cases converge.

## Test matrix

The complete matrix has **52 runs**:

1. 30 primary cases: stationary/moving × 100 m, 500 m, 1 km, 5 km, 20 km × IMU-only, IMU+magnetic/barometric, full fusion.
2. 12 focused stress cases: both trajectories, full fusion, fixed 500 m initialization, six profiles below.
3. Eight additional full-fusion baseline repetitions: both trajectories at 500 m, seeds 7008–7011, supplementing primary seed 7007 to give five independent noise seeds per trajectory.
4. Two numerical-substep checks: both trajectories at 500 m, same baseline world, numerical substep 0.05 s instead of 0.1 s; measurements/rates/priors unchanged.

| Focused profile | Declared change |
|---|---|
| RF dropout | 30% independent link loss plus complete RF outage 60≤t<120 s |
| Poor geometry | Track only the two initially visible Iridium candidates with smallest LOS angular separation; actual propagated vectors/elevation screening unchanged |
| Clock uncertainty | Initial true/prior σ increased to 5e−6 fractional offset and 2e−8 s⁻¹ drift; position prior unchanged |
| Transmitter uncertainty | Persistent true/prior σ increased to 1e−8 fractional (10 Hz at hypothetical carrier); nuisance means still not estimated |
| IMU mismatch | Actual initial bias amplitudes and IMU white/bias diffusion amplitudes multiplied by five; filter retains baseline inertial noise/prior model |
| Magnetic interference | Add body vector [35, −20, 20] µT for 80≤t<120 s; existing magnitude/NIS checks handle it; no truth flag bypass |

These profiles demonstrate realistic failure mechanisms in simplified synthetic form; they are not measured distributions of the project hardware. All configurations and offsets in a world use exactly the same pre-generated truth/noise. Independent RNG substreams keep link dropout selection from changing IMU noise. No random seed was selected after seeing outcomes.

## Metrics and interpretation

Errors include full 3D and horizontal position, velocity magnitude and NED components, wrapped geodetic heading, receiver fractional offset/drift, and full 15D/17D navigation-error NEES. Attitude error is `Log(R_estᵀ R_true)`, matching the right-error covariance convention. NEES uses scaled Cholesky solves without explicit inversion, jitter or repaired eigenvalues.

The reported horizontal 95% bound is the **major semi-axis of the 2D covariance ellipse**, not a guaranteed circular error radius. Actual ellipse inclusion is checked by the horizontal covariance quadratic form. Heading bands are ±1.96 marginal sigma from a numerical right-attitude heading Jacobian. These are model-conditional uncertainties, not calibrated flight confidence bounds.

Convergence reporting distinguishes first entry sustained for 30 s from success throughout the **final** 30 s. The principal position target is 3D error <500 m. A stricter criterion requires 3D error <100 m and speed error <1 m/s for 30 s. An early entry followed by later drift is not counted as terminal success. A dash means no such sustained entry within 180 s. “Growing error” is descriptive within this horizon; it does not prove infinite-time divergence or global non-observability.

NIS includes every numerical innovation **before** NIS rejection; magnitude-invalid magnetic readings have no numerical NIS and are counted separately. Reported ratios divide NIS by actual measurement dimension. Rejected points are retained. NEES plots include every scored sample. The fixed initial errors, correlated time samples, conditioning on nuisance priors, gating and small five-seed sample mean this is **not a formal experimental covariance-consistency claim** or a statistically independent time-series Monte Carlo test.

Local observability uses the existing whitened/scaled stack `R_k^(-1/2) H_k Phi(k,0) diag(scales)`, with deterministic prediction and attitude reset coordinate changes along estimated trajectories. It includes persistent pressure-reference/barometric-bias/transmitter nuisance columns, and no prior covariance as measurement information. Structurally valid acquired measurements enter even if NIS gating rejects them. Relative thresholds 1e−5, 1e−7 and 1e−9 are all reported; rank is scale/threshold dependent and local. Stochastic process noise and nonlinear/global ambiguities are not resolved by this rank diagnostic.

The augmented dimension for full fusion is **24**: 17 navigation/receiver-clock errors, two barometer nuisances and five transmitter offsets. One unconstrained instantaneous Doppler row cannot independently resolve position, velocity and clock; the two-link stress case has instantaneous velocity-plus-clock rank at most two. Success with informative priors is not proof that every augmented state is observable from these measurements alone.

## Findings and unresolved failures

- Full fusion recovered the 100 m, 500 m and 1 km primary initializations in both trajectories, ending at approximately 36–37 m with this seed and these favorable synthetic assumptions. Across five noise seeds at 500 m, final errors span approximately 8–38 m. Fast recovery depends on near-true initial velocity (0.245 m/s error with 0.5 m/s prior sigma), moderate attitude error, known hypothetical carriers and exact shared orbit truth. Large velocity/heading initialization errors were not swept. These are conditional simulation outcomes.
- The 5 km and 20 km primary full-fusion cases rejected all 180 RF batches and did not recover within 180 s. The fixed 1 km prior does not support those errors. Their final errors match magnetic/barometric-only runs; no truth reset, gate relaxation or covariance inflation rescued them.
- Magnetic/barometric-only aiding is not merely inaccurate here: its final NEES15 is approximately **463–510**, heading error approximately **9.2–9.6°** versus marginal heading sigma **2.4–2.6°**, and horizontal ellipse inclusion only **56% of scored times**. Its magnetic/pressure normalized NIS remains near one. Missing horizontal information should yield uncertainty; these results therefore expose an **unresolved long-horizon consistency issue**, not something justified by weak observability alone. Nonlinear/null-space behavior and initialization/prior treatment need isolated follow-up. Passing local Jacobian tests or plausible innovations does not establish coupled-filter consistency.
- The restricted pair is NORAD **42963/56729**, initially separated by **9.2168°**. All RF batches are accepted, yet final position errors are 2.85–3.29 km. Acceptance and good heading do not establish usable position observability.
- Higher transmitter uncertainty ends at 371–407 m but fails the final-30-second 500 m criterion and the stricter velocity criterion. Its horizontal 95% ellipse major semi-axis is approximately **2.04 km**, so a sub-500 m endpoint is not a demonstrated 500 m confidence guarantee.
- IMU mismatch ends near 59–60 m, yet final NEES17 is **122–129** and pressure mean NIS/DOF is approximately **18.7**. Small position error does not make this run consistent. Strong magnetic interference triggers **80 magnitude rejections** per trajectory; this tests an easily separable norm disturbance, not all possible norm-preserving magnetic errors.
- Baseline local rank is **21/24 at relative threshold 1e−7**, or 23/24 at 1e−9. A receiver/transmitter common-frequency gauge and other weak directions remain; priors contribute materially to the reported solution. No complete augmented-state observability claim is made.

[Full per-run summaries and innovations](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/navigation_validation_v2/summary.json), [CSV comparison](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/navigation_validation_v2/summary.csv), and [derived metrics](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/navigation_validation_v2/derived_metrics.json) retain every success and failure.

## Numerical results from the complete matrix

Primary baseline: seed 7007; terminal success requires 3D error <500 m throughout the final 30 s. Values below are synthetic results, not measured UAV accuracy.

| Trajectory | Initial horizontal error [m] | IMU final 3D [m] | Mag/baro final 3D [m] | Full final 3D [m] | Full final speed error [m/s] | Full final heading error [deg] | Full terminal target |
|---|---:|---:|---:|---:|---:|---:|---|
| stationary | 100 | 5537.05 | 9058.18 | 36.31 | 0.093 | 0.414 | yes |
| stationary | 500 | 5913.71 | 9321.07 | 36.34 | 0.093 | 0.414 | yes |
| stationary | 1000 | 6386.79 | 9661.75 | 36.37 | 0.093 | 0.414 | yes |
| stationary | 5000 | 10220.65 | 12735.20 | 12735.20 | 103.707 | 9.187 | no |
| stationary | 20000 | 24783.99 | 26293.23 | 26293.23 | 100.835 | 9.140 | no |
| moving | 100 | 5878.97 | 8783.96 | 36.88 | 0.117 | 0.295 | yes |
| moving | 500 | 6261.38 | 9058.86 | 36.91 | 0.117 | 0.295 | yes |
| moving | 1000 | 6740.63 | 9414.05 | 36.94 | 0.117 | 0.295 | yes |
| moving | 5000 | 10602.00 | 12582.75 | 12582.75 | 103.018 | 9.623 | no |
| moving | 20000 | 25190.20 | 26316.10 | 26316.10 | 100.900 | 9.649 | no |

### Full-fusion stress and convergence results

All rows below use the fixed 500 m initialization and seed 7007. A dash means the criterion was never sustained for 30 s during this run, not an inferred infinite convergence time.

| Trajectory | Profile | Final 3D [m] | Speed error [m/s] | Heading error [deg] | <500m entry sustained 30s [s] | <100m and <1m/s entry sustained 30s [s] | Final-30s <500m | RF accepted/rejected/missing epochs |
|---|---|---:|---:|---:|---:|---:|---|---|
| stationary | baseline | 36.34 | 0.093 | 0.414 | 1 | 9 | yes | 179/1/0 |
| stationary | dropout | 31.13 | 0.084 | 0.433 | 1 | 16 | yes | 119/0/61 |
| stationary | poor_geometry | 2853.39 | 11.405 | -0.752 | — | — | no | 180/0/0 |
| stationary | clock_uncertainty | 36.35 | 0.093 | 0.414 | 1 | 9 | yes | 179/1/0 |
| stationary | transmitter_uncertainty | 370.67 | 2.501 | 0.272 | 1 | — | no | 180/0/0 |
| stationary | imu_mismatch | 60.37 | 0.361 | 1.310 | 1 | 9 | yes | 176/4/0 |
| stationary | magnetic_interference | 36.34 | 0.099 | 0.427 | 1 | 9 | yes | 179/1/0 |
| moving | baseline | 36.91 | 0.117 | 0.295 | 1 | 9 | yes | 178/2/0 |
| moving | dropout | 33.40 | 0.110 | 0.390 | 1 | 16 | yes | 119/0/61 |
| moving | poor_geometry | 3294.02 | 26.675 | 2.537 | — | — | no | 180/0/0 |
| moving | clock_uncertainty | 36.91 | 0.117 | 0.296 | 1 | 9 | yes | 178/2/0 |
| moving | transmitter_uncertainty | 406.59 | 2.431 | 0.292 | 1 | — | no | 180/0/0 |
| moving | imu_mismatch | 59.02 | 0.467 | 0.681 | 1 | 9 | yes | 175/5/0 |
| moving | magnetic_interference | 36.84 | 0.123 | 0.403 | 1 | 9 | yes | 178/2/0 |

### Fixed-offset five-seed diagnostics

Seeds 7007–7011; full fusion, 500 m initialization. Time samples are correlated and initialization is conditional, so these are descriptive diagnostics rather than a formal Monte Carlo covariance-consistency claim.

- stationary: final 3D error mean/range 25.77 / 8.13–38.03 m; final NEES17 mean/range 14.47 / 9.89–19.35.
- moving: final 3D error mean/range 25.88 / 8.28–37.82 m; final NEES17 mean/range 14.32 / 10.77–17.16.

### Local observability and covariance diagnostics

| Trajectory | Profile | Augmented dimension | Rank at relative thresholds 1e-5 / 1e-7 / 1e-9 | Final horizontal 95% ellipse major [m] | Final NEES17 |
|---|---|---:|---|---:|---:|
| stationary | baseline | 24 | 18 / 21 / 23 | 68.77 | 9.89 |
| stationary | dropout | 24 | 17 / 21 / 23 | 81.37 | 9.00 |
| stationary | poor_geometry | 24 | 13 / 18 / 20 | 2750.85 | 38.76 |
| stationary | clock_uncertainty | 24 | 18 / 21 / 23 | 68.77 | 9.89 |
| stationary | transmitter_uncertainty | 24 | 18 / 21 / 23 | 2043.55 | 9.43 |
| stationary | imu_mismatch | 24 | 18 / 21 / 23 | 69.96 | 129.37 |
| stationary | magnetic_interference | 24 | 18 / 21 / 23 | 68.77 | 9.64 |
| moving | baseline | 24 | 19 / 21 / 23 | 68.81 | 10.77 |
| moving | dropout | 24 | 18 / 21 / 23 | 81.33 | 10.45 |
| moving | poor_geometry | 24 | 14 / 17 / 20 | 3185.61 | 37.33 |
| moving | clock_uncertainty | 24 | 19 / 21 / 23 | 68.81 | 10.77 |
| moving | transmitter_uncertainty | 24 | 19 / 21 / 23 | 2040.34 | 9.30 |
| moving | imu_mismatch | 24 | 19 / 21 / 23 | 70.10 | 122.36 |
| moving | magnetic_interference | 24 | 19 / 21 / 23 | 68.81 | 11.20 |

### Innovation statistics before NIS gating

Mean NIS is divided by measurement dimension, using all computed innovations including rejected ones. Magnitude-invalid magnetic samples are counted separately in run files. Pointwise coverage is descriptive; samples are correlated.

| Trajectory | Profile | Sensor | Accepted / numerical attempts | Mean NIS per DOF | Fraction in pointwise 95% chi-square interval |
|---|---|---|---|---:|---:|
| stationary | baseline | magnetic | 358/360 | 0.949 | 0.961 |
| stationary | baseline | pressure | 358/360 | 1.069 | 0.947 |
| stationary | baseline | doppler | 179/180 | 0.906 | 0.956 |
| stationary | imu_mismatch | magnetic | 357/360 | 0.983 | 0.956 |
| stationary | imu_mismatch | pressure | 102/360 | 18.794 | 0.253 |
| stationary | imu_mismatch | doppler | 176/180 | 1.117 | 0.939 |
| moving | baseline | magnetic | 358/360 | 0.946 | 0.953 |
| moving | baseline | pressure | 358/360 | 1.070 | 0.944 |
| moving | baseline | doppler | 178/180 | 0.912 | 0.950 |
| moving | imu_mismatch | magnetic | 358/360 | 0.974 | 0.953 |
| moving | imu_mismatch | pressure | 103/360 | 18.685 | 0.253 |
| moving | imu_mismatch | doppler | 175/180 | 1.156 | 0.894 |

### Configuration comparison at 500 m initialization

The acquired-measurement local ranks at relative threshold 1e−7 are 0/19 for IMU-only (no observations), 11/19 for magnetic/barometric aiding, and 21/24 for full fusion, for both trajectories. These dimensions include inactive clock and relevant nuisance directions; ranks do not include prior information.

| Trajectory | Configuration | Final speed error [m/s] | Final heading error [deg] | Final NEES15 |
|---|---|---:|---:|---:|
| stationary | imu | 58.502 | 11.227 | 18.59 |
| stationary | mag_baro | 104.627 | 9.203 | 462.88 |
| stationary | full | 0.093 | 0.414 | 8.78 |
| moving | imu | 67.324 | 11.261 | 32.97 |
| moving | mag_baro | 103.720 | 9.618 | 510.07 |
| moving | full | 0.117 | 0.295 | 9.41 |

### Full-fusion convergence across initialization errors

| Trajectory | Initial horizontal error [m] | First <500 m entry sustained 30s [s] | First <100 m and <1 m/s entry sustained 30s [s] |
|---|---:|---:|---:|
| stationary | 100 | 0 | 9 |
| stationary | 500 | 1 | 9 |
| stationary | 1000 | 1 | 9 |
| stationary | 5000 | — | — |
| stationary | 20000 | — | — |
| moving | 100 | 0 | 9 |
| moving | 500 | 1 | 9 |
| moving | 1000 | 1 | 9 |
| moving | 5000 | — | — |
| moving | 20000 | — | — |

### Integration substep check

- stationary, unchanged 0.1 s averaged measurements, 0.1 versus 0.05 s numerical substeps: final position estimates differ by 2.44026e-08 m.
- moving, unchanged 0.1 s averaged measurements, 0.1 versus 0.05 s numerical substeps: final position estimates differ by 2.92998e-06 m.

### Receiver oscillator estimates

Baseline seed 7007, full fusion, 500 m initialization. Values are dimensionless fractional offset scaled by 1e9, and fractional drift per second scaled by 1e12. They do not calibrate an actual RF receiver.

| Trajectory | Final offset error ×1e9 | Marginal offset sigma ×1e9 | Final drift error ×1e12 [s⁻¹] |
|---|---:|---:|---:|
| stationary | 0.0540 | 0.2723 | -8.6821 |
| moving | 0.0203 | 0.2723 | -9.0669 |

Numerical/structural termination failures: none.

## Plots

All plotted observations and truth are synthetic. November geometry is shared across cases.

![Initial-condition matrix](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/navigation_validation_v2/initialization_matrix.png)

![Trajectory, uncertainty and heading](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/navigation_validation_v2/trajectory_uncertainty_heading.png)

Stationary analytic truth is the origin point. Initial long segments of the estimated track are correction jumps from the injected initial error, not physical UAV motion.

![Stress, geometry and local observability](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/navigation_validation_v2/stress_geometry_observability.png)

![NEES, NIS and receiver clock](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/navigation_validation_v2/nees_nis_clock.png)

![Consistency failures retained](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/navigation_validation_v2/consistency_failures.png)

![Receiver oscillator detail after five seconds](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/navigation_validation_v2/receiver_clock_detail.png)

## Computational performance versus acquisition latency

The matrix records wall compute time and per-operation prediction/magnetic/pressure/RF timings. Those scopes include covariance validation and Schmidt transport, and selected diagnostics. They exclude physical ADC sampling, SDR channelization, RF integration, decoding, serial transport, timestamp establishment, scheduling and output transmission. Matrix execution overlapped regression tests during some early runs; a separate preloaded-input benchmark is run after the matrix/tests finish for cleaner compute profiling. Ordinary OS background load remains uncontrolled.

The first exact-epoch geometry preparation took **142.54 s offline** for universe screening and RF/finite-difference epochs. It was saved and reused. This total is not a per-navigation-output runtime, and a precomputed lookup is not evidence of a real-time orbit-update scheduler. The failed preliminary v1 reporting run is retained; v2 is the complete result directory. Its serialization-only failure did not trigger changes to noise, priors, gates or filter physics.

The separate profile uses three repetitions per configuration, each with 20 s of preloaded stationary synthetic data (200 prediction calls per repetition). It runs after matrix/test processes have finished, with one BLAS/OpenMP thread. Hardware processor string: `Intel64 Family 6 Model 204 Stepping 2, GenuineIntel`. No SGP4 generation, SDR or acquisition I/O is included.

| Configuration | Operation | Total calls | Weighted mean [ms] | Per-repetition p95 range [ms] | Maximum observed [ms] |
|---|---|---:|---:|---:|---:|
| imu | prediction | 600 | 7.564 | 8.992–11.295 | 18.497 |
| mag_baro | prediction | 600 | 6.868 | 8.291–11.900 | 18.896 |
| mag_baro | magnetic | 120 | 4.295 | 5.401–5.732 | 14.384 |
| mag_baro | pressure | 120 | 2.823 | 4.128–5.283 | 5.740 |
| full | prediction | 600 | 6.866 | 8.271–8.327 | 10.445 |
| full | magnetic | 120 | 4.350 | 5.231–5.626 | 7.210 |
| full | pressure | 120 | 2.867 | 3.962–4.280 | 6.212 |
| full | doppler | 60 | 6.133 | 6.778–7.627 | 8.847 |

Per-operation p95 values are reported as a range across repetitions, not incorrectly pooled from summary quantiles. Observed maxima are not worst-case execution-time guarantees. The full-fusion 20 s benchmark's wall compute times were 1.861, 1.836, 1.867 s, including scoring/observability overhead. See [isolated_compute_profile.json](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/navigation_validation_v2/isolated_compute_profile.json).

A separate **on-demand orbit compute** probe retained all existing SGP4, EOP, age and frame checks for the five candidates over 12 epochs. New-epoch batches averaged **264.37 ms**, p95 **395.83 ms**, maximum observed **492.76 ms**. Exact-epoch cache-hit batches averaged **79.70 ms**, p95 **130.15 ms**, maximum **166.04 ms**. These are small-sample observations under ordinary OS load, not worst-case guarantees. In this environment the new-epoch orbit batch alone exceeds 200 ms on average. Thus precomputed-geometry filter timings do not demonstrate a viable synchronous real-time orbit-plus-navigation path. Shared epoch/frame work, safe batching or independently validated asynchronous prediction/interpolation require further design and benchmarking. [Orbit compute profile](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/navigation_validation_v2/orbit_compute_profile.json).

**The 200 ms physical acquisition-to-navigation-output requirement has not been demonstrated.** Synthetic synchronous 10 Hz prediction and 1 Hz instantaneous RF observations do not model real RF integration latency. Compute timings cannot be substituted for that requirement.

## Verification and reproduction

All **160 regression tests passed**: the previous 151 plus nine new truth/integration tests. [Full test log](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/stage7_regression_tests.txt), [new tests](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/tests/test_navigation_validation.py).

New tests verify analytic trajectory derivatives, independent IMU/frame physics, valid sampling configuration, actual archived orbit families/provenance, seed reproducibility and nonmutation, all three integrated configurations with retained Schmidt covariance, fixed position priors across initialization errors, missing RF and poor geometry, declared drift/clock scenarios, and JSON report serialization. Existing Jacobian, reset, covariance/Monte Carlo, freshness, satellite-frame/time and RF nuisance tests remain intact. Tests do not assert that every scenario converges.

The implementation keeps substantial covariance errors fatal and records small numerical negative-eigenvalue warnings without clipping. Run outputs retain all warning counts, reasons, failed updates and any structural termination. Code/parameter snapshots, the geometry cache, full run histories/innovations, a flat CSV and derived metrics are available in the versioned output directory. Original files are compared with complete SHA-256 hashes from the immutable Stage 5.5 snapshot using bounded streaming reads.

```powershell
# Select the existing scientific environment. Thread settings are for reproducible
# small-matrix CPU profiling, not a hardware real-time guarantee.
python -m pip install -r requirements-navigation-validation.txt
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
python tools/run_navigation_validation.py --output docs/navigation_validation_new
python tools/summarize_navigation_validation.py docs/navigation_validation_new
python tools/profile_navigation_validation.py docs/navigation_validation_new
python -m unittest discover -s tests -v
```

Existing output directories are not overwritten by the runner. A new run may explicitly reuse `--geometry-cache <previous november_geometry.npz>`; epoch, time grid, archived EOP/leap and per-catalog TLE hashes are checked. No interpolation or October substitution occurs.

## Remaining requirements for real SDR integration

1. Obtain contemporaneous October TLEs before any historical reconstruction, or acquire a new fully time-tagged RF dataset with its original element/EOP provenance. This stage does not remove the historical blocker.
2. Verify raw IQ encoding/order, actual sample rate, RF sign/tuner shifts, UTC/clock mapping, overflow history, nominal channels and internal-ID/NORAD association. Resolve competing hypotheses before constructing Doppler values.
3. Calibrate and validate actual IMU noise/bias/temperature behavior, magnetic mounting/hard/soft iron and interference, barometer freshness/pressure datum/weather/rotor effects, receiver/ transmitter clocks and frequency-estimator covariance/correlation. The synthetic numbers above supply none of that evidence.
4. Model orbit uncertainty, association errors, light-time/higher-order effects, common RF errors and process/measurement correlation where relevant. Current simulation assumes exact shared orbit truth, perfect associations, zero lever arm and ideal synchronization; these are favorable assumptions.
5. Isolate the magnetic/barometric-only long-horizon covariance inconsistency, including nonlinear/null-space behavior and prior treatment, before treating that configuration as validated. Exercise longer trajectories/horizons, stronger/varied excitation, other dates/sites/visibility patterns, clock/channel architectures, delays/out-of-sequence data, large-initialization strategies and a substantially larger independent Monte Carlo design. Preserve rejected runs. A 180 s non-recovery is not a universal capture-basin bound.
6. Validate realistic geographic magnetic and barometric height models. The constant field/local height law cannot demonstrate global localization, and the synthetic dry atmosphere is not a DPS310 environmental model.
7. Collect synchronized IMU/magnetic/pressure/RF and independently surveyed/GNSS ground truth for testing. GNSS must remain outside the denied-mode estimator. Measure acquisition-to-output latency on the actual compute/SDR/Arduino hardware, including worst-case queuing and dropouts.

No simulation position error, coverage fraction or CPU timing in this document demonstrates actual 500 m navigation accuracy, calibrated covariance consistency or compliance with the 200 ms latency requirement.
