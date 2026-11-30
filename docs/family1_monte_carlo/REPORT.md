# Family 1 Monte Carlo and EKF readiness

This is software-only validation. The production 15- and 17-error-state filters, receiver oscillator state, raw data, firmware and prior Family 1 reports were preserved. The recordings supply a gyro-offset fixture and a conditional fit covariance. All Monte Carlo truth, IMU, aiding and RF measurements are synthetic. The RF geometry comes from the existing November orbit archive. No October RF and November IMU data were fused.

## Audit and experimental design

The existing Family 1 calibration report identifies a repeatable sensor-X apparent offset and poor Z transfer. The previous EKF validation shows matching B/D coordinates give the same propagated solution, and finds a receiver/transmitter gauge and complete RF rejection under a narrow oscillator prior. This work reuses the prior frozen estimates, existing inertial propagation and covariance API, independently generated repository moving trajectory, 17-state synthetic-world and Schmidt Doppler harness, archived orbit fixture, and production Doppler Jacobians. The run checked the current regression baseline before adding evaluation tests. No filter gains or gate settings were tuned on holdout data.

The holdout uses 200 independent worlds per scenario. A–D share each inertial world's measurements and initialization errors. A separate four-world-per-scenario development pass uses distinct seed namespaces and a finer 0.5 s inertial step. The development pass is a smoke and mesh-sensitivity probe with limited power. The holdout uses 1 s inertial sample/propagation intervals and 0.5 s RF-harness IMU intervals. These intervals serve the simulation and carry no throughput implication. Seed ranges, complete per-world outputs, scenario parameters and ancestry hashes are saved in the run artifacts.

### Inertial distributions

There are six synthetic trajectories or regimes. The 30-second cases are stationary, constant north velocity (4 m/s), constant north acceleration (0.15 m/s²), turning in place (0.025 rad/s), and the repository's coupled moving trajectory. A sixth case extends the combined trajectory to 120 seconds with deliberately large gyro transfer mismatch. The additional fixtures use analytic ECEF position, velocity, acceleration and orientation with gravity, Coriolis and Earth rate consistent with the repository truth model.

Independent centered Gaussian initial errors use per-axis SDs of 1 m, 0.05 m/s, 0.5° and 0.02 m/s² for position, velocity, local attitude and accelerometer bias. The Gaussian accelerometer and gyro sample draws use configured densities 0.01 m/s²/√Hz and 0.0001 rad/s/√Hz divided by √dt. Gyro bias is a persistent draw centered on the frozen long-run candidate with the five-minute HAC covariance plus Earth-rate-squared on the diagonal. The long stress case adds independent 900 µrad/s SD per axis as an unmodeled transfer perturbation. Biases remain fixed during propagation. These are declared scenario distributions, with no hardware calibration interpretation.

A uses zero baseline gyro mean and 300 µrad/s per-axis prior SD. B and D use the sensor-X candidate, retaining the baseline Y/Z variance. C uses the full candidate and declared fit-plus-Earth-rate covariance. The same synthetic 35° mounting rotation maps both the correction and the covariance into body axes. The filter sees the residual bias after pre-correction B/C, or the original sample and the initialized bias D. The same persistent uncertainty enters the gyro bias block exactly once. Nominally, B and D evaluate the same corrected angular rate, omega − Rb; their residual-state coordinates differ by a constant translation. Their implementation can diverge if applied with different epochs or mounts, if a bias is applied twice, or if a future nonlinear bias model acts on absolute bias rather than the corresponding residual coordinate. There are no aiding observations in these tests, so there is no bias convergence or measurement-derived observability.

### RF distributions

Initial navigation errors in the 17-state experiments are independent centered Gaussians, with ECEF position SD 100 m per axis, velocity 0.5 m/s, attitude (2°, 2°, 5°), acceleration bias 0.015 m/s² and gyro bias 150 µrad/s. The existing harness generates IMU, magnetic, pressure, clock diffusion, transmitter and Doppler disturbances. Oscillator truth and filter diffusion use the scenario multiplier on the base amplitudes 0.1 ppb/√s and 0.001 (ppb/s)/√s. The filter starts with zero clock offset and drift. Receiver initial draws, oscillator filter prior, assumed independent transmitter offsets, Doppler white measurement noise and RF availability are declared below. Persistent transmitter uncertainty is transported by the existing Schmidt tracker.

| Scenario | Receiver offset truth mean ± SD (ppb) | Drift truth mean ± SD (ppb/s) | Prior SD offset / drift | Doppler SD (Hz) | Tx SD (ppb) | Diffusion multiplier | Availability |
|---|---:|---:|---|---:|---:|---:|---|
| Matched | 0 ± 200 | 0 ± 1 | 200 ppb / 1 ppb/s | 1 | 0.2 | 1 | All visible |
| Offset prior mismatch | 500 ± 50 | 2 ± 0.5 | 200 ppb / 1 ppb/s | 1 | 0.2 | 1 | All visible |
| Overconfident 500 ppb | 500 fixed | 2 fixed | 5 ppb / 1 ppb/s | 1 | 0.2 | 1 | All visible |
| Dropout and poor geometry | 0 ± 200 | 0 ± 2 | 200 ppb / 2 ppb/s | 5 | 5 | 5 | Poor visible pair, independent 50% link dropout |

The matched case is the nominal synthetic benchmark. The other cases are sensitivity and deliberate stress cases. The last case bundles adverse effects and cannot isolate their individual contributions. The assumed synthetic carrier is 1625.8 MHz, so positive receiver offset produces a negative frequency term. A +500 ppb receiver offset contributes −812.9 Hz and +2 ppb/s drift changes that term by −3.2516 Hz/s. The earlier single fixture rejected all updates; the ensemble tests how often that outcome recurs when other synthetic inputs vary.

### Statistics

Final-state NEES uses the entire local error vector and matching 15- or 17-component covariance, including persistent uncertainty. Reported mean NEES and NIS are normalized by their degrees of freedom. The bootstrap uses independent worlds as clusters, preserving repeated-epoch dependence and variable Doppler DOF. The report compares final-state NEES against an ideal chi-square interval, and offers the analogous first-available-epoch NIS comparison under correct conditional models. Later NIS values are reported with a world-cluster bootstrap interval, because prior gating and dropout change the sequence of states and observations. Rejected attempts remain in NIS. Missing epochs contribute neither successes nor NIS DOF. Joint 95% ellipsoid coverage uses a binomial Wilson interval. Full empirical covariance, predicted mean covariance, mean error and variance ratios are exported. Bias in the mean can produce excessive NEES even when covariance ratios appear reasonable.

## Reproduce

From the project root using the project runtime:

```powershell
$env:PYTHONPATH = 'src;.audit_dependencies'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
python -B tools/run_family1_monte_carlo.py --development --trials 4 --workers 4 --dt .5 --output docs/family1_mc_repeat/development
python -B tools/run_family1_monte_carlo.py --trials 200 --workers 8 --output docs/family1_mc_repeat/holdout
python -B tools/summarize_family1_monte_carlo.py --output docs/family1_mc_repeat
python -B -m unittest discover -s tests -q
```

The individual run directories must be new. Each run additionally saves endpoint state error, predicted covariance, quadratic scores, diagnostics and seed in its JSON Lines file.

## Readiness and remaining tests

| Component or requirement | Readiness | Evidence and remaining work |
|---|---|---|
| Bias-coordinate conversion and one-time application | Software validated | Matching priors in B/D and existing sign and mounting regressions. For future adoption, verify the physical mounting, acquisition configuration and bias transfer before using the existing bias state. |
| 15-state inertial propagation and covariance | Conditionally validated in simulation | Stable tested meshes and state dimensions. Long unaided propagation with large transfer mismatch is grossly inconsistent. Add independent aiding, validate alignment, and test the actual deployed sampling and noise model. |
| 17-state oscillator and Doppler tracker | Conditionally validated in simulation | Recovers many broad-prior mismatches. Narrow offset prior can prevent any updates. A real prior and persistent transmitter model need independently referenced RF and controlled acquisition. |
| Missing and duplicate observations | Software validated for covered cases | The existing regressions exercise rejection of duplicates, missing links and malformed observations. The holdout additionally exercises random missing links and retained covariance. |
| Gyro calibration and noise admission | Blocked by missing physical reference measurements | Independently measured rest/rate, pose, mounting and conversion epochs across temperatures and repeat sessions. Retain current sensor-X value for offline diagnostic replay. |
| Absolute receiver offset/drift, SDR rate and delay | Blocked by missing physical reference measurements | Traceable RF reference and sample markers, characterized path or common-clock loopback latency, known transmit carrier and bounded orbit/epoch errors. |
| 500 m position accuracy | Requires additional validation | The JSON reports scenario counts below 500 m for synthetic endpoint distributions. A representative time-synchronized integrated run against independently surveyed or truth-tracked position is required to assess the requirement. |
| End-to-end latency <200 ms | Requires additional validation | Instrument sensor acquisition, SDR integration, host transport, processing and output publication on a common timebase. CPU timing and simulation cadence alone cannot establish latency. |
| Navigation update rate >1 Hz | Requires additional validation | Instrument sustained timestamped output on the deployed processor under representative sensor load, including dropouts and stale observations. Distinguish propagation publication cadence from fresh aiding and report both. |

Proceeding to Family 2 software analysis can reuse the preserved filter and observability tools. Production Family 1 admission remains gated on those physical references and integrated requirements tests.

## Holdout results

All 2,000 holdout and 40 development worlds completed. The holdout comprises 1,200 paired inertial worlds and 800 RF worlds, totaling 5,600 filter runs because each inertial world runs A–D. The development pass adds 112 filter runs. There were no numerical failures or existing 17-state divergence-limit terminations. Long unaided position drift and complete RF rejection still constitute performance failures in their respective stress cases.

### 15 states

Entries are final attitude RMSE in degrees, velocity RMSE in m/s, and position RMSE in m. The JSON also includes trajectory-wide RMSE, final position percentiles, gyro bias RMSE, mean errors, covariance and coverage by case.

| Trajectory | A | B | C | D |
|---|---|---|---|---|
| Stationary, 30 s | 0.943 / 3.862 / 57.23 | 0.901 / 3.774 / 56.51 | 0.899 / 3.775 / 56.52 | 0.901 / 3.774 / 56.51 |
| Constant velocity, 30 s | 0.914 / 3.869 / 57.43 | 0.889 / 3.835 / 57.26 | 0.886 / 3.834 / 57.26 | 0.889 / 3.835 / 57.26 |
| Accelerating, 30 s | 0.926 / 3.797 / 56.26 | 0.894 / 3.747 / 55.93 | 0.891 / 3.747 / 55.93 | 0.894 / 3.747 / 55.93 |
| Turning, 30 s | 0.929 / 3.826 / 56.61 | 0.893 / 3.765 / 56.17 | 0.892 / 3.766 / 56.18 | 0.893 / 3.765 / 56.17 |
| Combined, 30 s | 0.955 / 3.820 / 56.40 | 0.903 / 3.716 / 55.51 | 0.896 / 3.716 / 55.51 | 0.903 / 3.716 / 55.51 |
| Combined mismatch stress, 120 s | 10.785 / 88.576 / 3614 | 10.680 / 87.247 / 3562 | 10.678 / 87.286 / 3563 | 10.680 / 87.247 / 3562 |

The combined 30 s gyro-bias error RMSE was 202, 144, 130 and 144 µrad/s. These are prior centering effects in prediction-only runs. In that case NEES/15 was 0.822, 0.866, 1.000 and 0.866, with 95% joint coverage 98.0%, 97.0%, 93.5% and 97.0%. The ideal pooled NEES/15 band with 200 independent worlds is approximately [0.950, 1.051]. C is closest to unity on that fixture, whose truth was deliberately centered on the full candidate. The independent V5 cross-recording evidence still limits XYZ correction to diagnostic use. Across all holdout epochs, B and D matched exactly in propagated navigation and covariance. The synthetic 120 s mismatch caused 410–430 mean NEES/DOF with only 0.5–3% joint coverage. Only 4/200 endpoints per configuration were within 500 m, and final position p95 was approximately 6.36–6.39 km. This experiment combines longer propagation and transfer mismatch, so it does not isolate either factor. [Inertial distributions](inertial_distributions.png) · [Consistency](consistency.png)

### 17 states

| Scenario | Accepted / available Doppler epochs | Offset / drift RMSE (ppb / ppb/s) | NIS/DOF, all attempted | NEES/17 | Joint 95% coverage |
|---|---:|---:|---:|---:|---:|
| Matched | 3941/4000 | 1.39 / 0.082 | 1.017 [0.989, 1.054] | 0.997 | 95.5% |
| Offset prior mismatch | 3889/4000 | 46.51 / 0.239 | 1.145 [1.096, 1.209] | 1.071 | 91.0% |
| Overconfident 500 ppb | 0/4000 | 540.02 / 2.000 | 642.13 [641.99, 642.27] | 584.84 | 0% |
| Dropout and poor geometry | 2914/3004 | 49.29 / 0.557 | 1.157 [1.028, 1.308] | 1.320 | 78.0% |

Bracketed NIS intervals use the cluster bootstrap. First-available NIS/DOF is 0.973, 2.020, 1916.41 and 0.886. In the broad mismatched case, one trial saw no accepted updates, so the aggregate clock RMSE includes a failure tail. The tight-prior case reproduced complete rejection in all 200 trials yet stayed below 500 m at the 20 s endpoint in all 200 synthetic worlds. The low short-horizon position error does not validate oscillator or filter consistency. The dropout case had 996 unavailable epochs and one world with zero accepted updates. Prefit per-link innovation RMS was 74.3, 209.9, 847.4 and 123.1 Hz, including initial acquisition transients. [Oscillator sensitivity](oscillator_sensitivity.png)

### Observability

The diagnostic stacks actual Doppler prediction Jacobians, including transmitter derivatives from the production model, multiplied by accumulated production propagation transitions. The priors contribute no information rows. The drift columns represent persistent transmitter slopes by multiplying the transmitter offset Jacobian by elapsed time. The units and two tested state scale vectors are in JSON. Full-column condition numbers are undefined within the retained-rank threshold when the design is rank deficient. The table reports the largest-to-smallest retained singular ratio.

| Doppler-only geometry | Dimension | Rank at 10⁻⁵ / 10⁻⁷ / 10⁻⁹ | Rescaled rank at 10⁻⁷ | Retained condition at 10⁻⁷ |
|---|---:|---:|---:|---:|
| Moving, multiple known transmitters | 17 | 12 / 15 / 17 | 14 | 4.46×10⁶ |
| Moving, free transmitter constants | 22 | 14 / 19 / 21 | 16 | 9.11×10⁶ |
| Moving, free constants and slopes | 27 | 15 / 20 / 24 | 16 | 4.97×10⁶ |
| Moving, single known transmitter | 17 | 4 / 5 / 6 | 4 | 1.58×10⁶ |
| Moving, intermittent multiple known transmitters | 17 | 12 / 15 / 17 | 13 | 7.48×10⁶ |
| Stationary, multiple known transmitters | 17 | 12 / 13 / 14 | 13 | 1.24×10⁵ |

The common receiver/transmitter constant perturbation gives a maximum response below 8×10⁻¹⁷ Hz per ppb and the common slope perturbation gives zero to reported precision. Reduced rank and high retained condition numbers leave additional weak combinations of navigation and clock errors. Right-null vectors in scaled coordinates and the singular spectra are exported. The stationary and single-link results quantify why local numerical estimates do not by themselves establish separate observability. [Singular spectra](observability.png)

### Numerical checks and limits

The minimum reported diagonal-normalized filter covariance eigenvalue was 9.65×10⁻⁶ for the 15-state holdout and 2.67×10⁻⁵ for the 17-state holdout. Maximum logged absolute covariance asymmetry was zero and quaternion norm error was at most 3.33×10⁻¹⁶. The inertial holdout recorded 622,886 Qd and 215,608 P_next roundoff warnings. Repeated validations of the same matrix contribute multiple counts. The worst row-scaled warning eigenvalue was −2.77×10⁻¹⁵. The zero bias diffusion leaves exact nulls in the discrete process covariance. Existing prediction also uses the propagation validator to accumulate Q, so a P_next warning label can refer to that intermediate semidefinite matrix. Every inspected returned state covariance was positive definite. The warnings were captured and tallied with examples and extremal values, with no clipping or change to production checks. No covariance warnings were reported by the 17-state holdout tracker. Existing regression warnings include roundoff-scale Qd, a degenerate sensor fit and an unavailable filename timestamp.

The scenario suite is bounded to selected 30/120 s inertial trajectories and 20 s RF cases with one November orbit geometry, one carrier scale and fixed synthetic noise families. The small development run provides no independent accuracy certification. Bundled RF stresses, oscillator process-noise sensitivity and coarse-mesh behavior warrant further one-factor or longer-horizon trials if they affect later design decisions. Hardware latency, cadence and positioning remain unmeasured.

Baseline **431/431** and final **433/433** tests passed. Two new tests cover variable-DOF aggregation and the distinct inertial truth fixtures. Existing production regressions cover the measurement sign, units, rotations, missing/duplicate handling, and covariance guards. [Baseline log](baseline_tests.txt) · [Final log](regression_tests.txt) · [Statistics and scenario definitions](results.json) · [Holdout trials](holdout/trials.jsonl) · [Development trials](development/trials.jsonl)
