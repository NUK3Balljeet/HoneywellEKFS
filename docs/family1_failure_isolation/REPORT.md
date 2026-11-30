# Family 1 failure isolation and recovery assessment

The long inertial stress failure has two demonstrated causes. A persistent 900 µrad/s gyro transfer error dominates the position drift, and the old baseline prior understates that uncertainty. Matching the covariance improves marginal variance agreement but leaves severe joint NEES undercoverage at large accumulated attitude error. The oscillator rejection is an initialization and acquisition failure: the gate correctly rejects innovations that are incompatible with a 5 ppb prior. Broad synthetic acquisition priors permit recovery while retaining the same measurement gate.

The one-factor suite also exposed a numerical failure in a degenerate gyro-noise-only process covariance at a one-second held-input step. This was captured without altering production validation. All previous reports and raw recordings remain available.

## Foundations audit

The harness uses repository analytic combined-motion truth, including independent angular-rate finite differences, central-plus-centrifugal gravity and Coriolis terms. Sensor samples are midpoint held inputs, and the production nominal integrator uses RK4. Smaller input intervals change both the held-input approximation and the white-noise realizations. They are distinct from an internal RK4 refinement with fixed held inputs.

The prior Monte Carlo accelerometer and gyro white-noise samples are independent Gaussians with density divided by square root of interval. Persistent gyro errors are drawn once per world. RF uses separate RNG substreams, sampled persistent transmitter offsets, integrated oscillator offset/drift diffusion with the Brownian bridge term, and independent Doppler white noise. The existing full harness carries persistent transmitter and barometric reference uncertainty with cross-covariance. Initial navigation errors are sampled independently of those substreams. Covariances use the existing right attitude error convention. An estimated orientation R_true Exp(e) has true local error −e at initialization.

The prior 120 s fixture added 900 µrad/s gyro transfer SD to the nominal bias law but baseline A still assumed 300 µrad/s. That is approximately a factor of nine in added variance. It also retained a 0.5° initial attitude SD and 0.02 m/s² accelerometer bias SD. These are synthetic choices. Quiet-recording means do not establish these physical distributions. Corrections B–D likewise did not include the stress transfer variance. The original development/holdout seed intersection is empty. New source and ancestry hashes, seeds and initial distribution definitions are saved.

Previous ideal chi-square confidence bands are reference intervals whose interpretation requires a correctly centered error law and covariance. Combined stress experiments violate those conditions. The baseline prior also has a nonzero true gyro mean. A second-moment covariance can represent mean-square size while the central chi-square model remains approximate. A–D within one world are paired comparisons and cannot be counted as independent trials. Cluster bootstrap uncertainty must use worlds, not successive correlated time samples.

## Inertial isolation

Each main case has 32 holdout seeds at a 1 s input interval. The 0.5 s development group has eight independent seeds and the 0.25 s refinement group has four. Every world propagates to 120 s, allowing evaluation at 30, 60 and 120 s. The matched-mesh supplement uses eight common initial seeds across 1, 0.5 and 0.25 s for four targeted cases. White-noise paths differ with the sampling interval. The same persistent errors and initial state draws are paired across that supplement.

The ideal case initializes exact navigation and zero covariance. It has no defined NEES. Isolated random cases carry covariance only in the active sources. Their score uses the supported covariance subspace and reports its rank and error outside that support. No covariance floor is introduced. Supported-subspace coverage is incomplete when nonlinear errors extend into null directions, and must be read alongside the exported null-error magnitude. The deterministic gyro-bias case is a fixed perturbation and its rank-one second moment. Its near-unity score is a response check, without an ensemble consistency interpretation.

| Source | Position RMSE at 30 / 60 / 120 s (m) | Attitude RMSE at 120 s | 120 s NEES / supported DOF |
|---|---|---:|---:|
| Ideal | 0.0008 / 0.0030 / 0.0123 | 0.00006° | Undefined |
| Gyro white noise only | 1 s runs stopped by PSD guard | See finer-step results | See finer-step results |
| Constant candidate gyro bias only | 5.99 / 47.47 / 370.56 | 0.974° | 1.001, deterministic rank-one diagnostic |
| Random 900 µrad/s gyro transfer only | 58.99 / 467.04 / 3645.47 | 10.140° | 0.952 in rank-three support |
| Accelerometer white noise only | 1.62 / 4.47 / 12.62 | 0.00006° | 1.010 in rank-six support |
| Accelerometer bias only | 14.13 / 56.08 / 221.24 | 0.00006° | 0.827 in rank-three support |
| Initial attitude only | 62.21 / 248.74 / 993.60 | 0.956° | 1.218 in rank-three support |
| Previous combined truth and old prior | 91.08 / 548.89 / 3786.89 | 10.326° | 502.482 in 15 dimensions |
| Identical combined truth, matched prior | 91.08 / 548.89 / 3786.89 | 10.326° | 500.938 in 15 dimensions |
| Combined with transfer mismatch removed | 63.15 / 257.39 / 1089.99 | 1.508° | 1.319 in 15 dimensions |
| Combined with initial attitude SD reduced tenfold | 59.05 / 455.80 / 3526.67 | 10.185° | 454.149 in 15 dimensions |

The transfer-only fixture accounts for almost the entire scale of the original 3.6 km result. A constant transverse gyro error causes attitude error proportional to time, gravity leakage into acceleration, and leading position error proportional to time cubed. Initial tilt and accelerometer bias produce approximately quadratic position error. Noise-only propagation has a different time dependence. These effects are visible in the isolated growth curves. They cannot be corrected by changing a covariance alone.

Matching the combined prior changes no nominal trajectory. It brings final empirical-to-predicted position-axis variance ratios from approximately 6.0–8.2 to 0.99–1.36. Joint NEES nevertheless stays around 501 and coverage at 120 s stays 1/32. Full-state correlations and the first-order local approximation matter. With ten-degree accumulated attitude errors, nonlinear errors leave the low-dimensional linearized relationships between angle, position and bias, producing excessive quadratic scores even when marginal variances agree. The transfer-only example has a scaled out-of-support error as large as 28.2, despite its rank-three score near unity. This directly demonstrates why a favorable score in a truncated support is insufficient. No independently established production propagation sign or Jacobian defect was found in this bounded study.

## Oscillator acquisition

The full existing 17-state harness was run for 32 paired seeds per prior strategy, with the same +500 ppb offset, +2 ppb/s drift, archived November geometry, synthetic carrier and truth noise. The gate remains at 99% with five available satellites and a threshold 15.086.

| Initialization | Accepted epochs | Zero-acceptance trials | Mean first NIS | Final offset RMSE | Final drift RMSE |
|---|---:|---:|---:|---:|---:|
| 5 ppb offset prior SD | 0/640 | 32/32 | 9580.88 | 540.014 ppb | 2.0003 ppb/s |
| 200 ppb offset prior SD | 636/640 | 0/32 | 9.071 | 0.246 ppb | 0.0285 ppb/s |
| 500 ppb first-acquisition prior SD | 637/640 | 0/32 | 3.779 | 0.248 ppb | 0.0285 ppb/s |

A known-geometry diagnostic gives an initial shared innovation of −812.9 Hz in each track. With the narrow receiver prior, innovation covariance diagonal is 67.19 Hz² and the common-mode uncertainty is too small. The corresponding full-batch NIS is 9966.65. A large shared innovation is a shared parameter error, so independently inflating each measurement variance would discard its correlation. Offset/drift propagate in the existing model as y_next = y + d dt, with drift constant plus configured diffusion. Rejecting observations leaves the narrow mean near its initial value; diffusion over 20 s does not repair a 500 ppb mismatch.

The broader priors are justified only within these declared synthetic acquisition envelopes. The repository has no independently measured receiver prior that would justify promoting either value to hardware use. Transmitter offsets retain their 0.2 ppb synthetic uncertainty. They cannot absorb the injected receiver mismatch under that prior, and unrestricted transmitter constants would restore the known gauge ambiguity.

A bounded buffered retry was evaluated by pairing the complete narrow-prior and first-acquisition runs. After three consecutive rejected epochs, it permits one cold restart from the original buffered measurements with 500 ppb offset SD. All 32 worlds triggered and the replay accepted 637/640 epochs. Replayed epochs are processed in a fresh filter, so they are not double-counted. This is an offline buffer-replay policy evaluation; it does not establish online reacquisition latency or continuity of a published navigation solution.

A separate known-geometry acquisition diagnostic tests a coarse common-offset estimate on all but one track, checks the remaining track, requires at least three tracks, bounds magnitude to 1000 ppb, and requires all track residuals within 5 Hz. It rejects an injected single-track 200 Hz error. A common 800 Hz wrong measurement shift can pass even the original narrow gate because it is indistinguishable from a different receiver offset. This is a failed fault-discrimination test and blocks unconditional recovery admission. The diagnostic is a bounded candidate, distinct from the repository's larger coarse positioning solver. The latter was not rerun here because it also needs a justified navigation/geometry acquisition domain. Recovery needs independent identity/geometry checks and a traceable or bounded clock prior.

## Numerical assessment

The original 838,494 warnings include repeated checking of the same Qd during discretization and propagation, and validation of accumulated Q under the P_next label. Exact zero bias diffusion creates semidefinite matrices with null directions. Warning counts are validation events and cannot be interpreted as independent physical or numerical failures.

The new gyro-noise-only 1 s fixture failed in all 32 seeds. A representative guard failure reports a row-scaled minimum eigenvalue −3.11×10⁻¹⁰. Capturing the original matrix gives absolute minimum −3.74×10⁻²³ and maximum entry 3.21×10⁻⁷. The matrix is stored in numerical_probe.json for independent inspection. This supports a rank-sensitive numerical guard issue in a degenerate model. It does not justify globally relaxing tolerance or silently clipping eigenvalues. The 0.5 s and 0.25 s gyro-only runs completed. A future targeted change should preserve scale-aware detection of truly negative covariance and use a factorized semidefinite discretization or rigorously bounded numerical error. This study leaves production behavior intact and records failed experiments.

## Findings and action

| Finding | Classification | Minimum justified action |
|---|---|---|
| Kilometer drift from persistent unmodeled gyro transfer | Expected unaided drift and incorrect uncertainty assumption | Model transfer evidence and admit independent aiding. Retain the existing bias state. |
| Large NEES after matching marginal bias covariance | Local linearization and joint statistical-model limitation | Keep full covariance and null-support diagnostics. Bound attitude error and test aided operation before using Gaussian consistency claims. |
| Narrow oscillator prior rejects all RF epochs | Initialization and gating incompatibility | Validate acquisition-domain priors. Test buffered restart and identity checks offline. Keep the current gate. |
| Common wrong RF shift passes clock acquisition checks | Unobservable receiver/measurement ambiguity | Require independent satellite identity, geometry and frequency/reference constraints. |
| Degenerate one-second gyro-only Qd guard failure | Reproduced numerical issue | Preserve the reproducer and matrix. Develop a separately reviewed semidefinite numerical fix before changing production. |
| Physical gyro and receiver calibration | Insufficient reference evidence | Obtain independent rate/pose/time and RF references before production admission. |

No new navigation states or covariance tuning were enabled. The strongest next software step is a targeted semidefinite covariance discretization investigation, followed by bounded aided simulations with validated acquisition hypotheses. Family 2 can use these findings as constraints, but should not assume the present failure modes have been solved.

## Step sensitivity, counts and reproducibility

The matched initial-seed supplement separates mesh behavior from the small independent refinement ensembles. With eight common seeds, transfer-only 120 s position RMSE is 3686.420, 3686.418 and 3686.418 m at steps 1, 0.5 and 0.25 s. The old combined-prior case gives 3490.69, 3505.35 and 3490.66 m, with normalized NEES 516.49, 530.57 and 525.51. The matched-prior case has identical position errors and normalized NEES 514.28, 528.36 and 523.30. The kilometer drift and joint undercoverage persist under refinement. Ideal endpoint error decreases from 0.01225 to 0.00306 to 0.000766 m, consistent with midpoint held-input convergence. The gyro-noise-only finer-step groups complete with 120 s position RMSE 55.35 / 65.77 m and supported NEES/DOF 28.71 / 35.68. These small ensembles expose further joint-model sensitivity and cannot certify a noise-density model.

The suite attempted 484 main inertial worlds, 96 matched-mesh inertial worlds and 96 RF worlds. Main inertial counts comprise 352 holdout worlds, 88 development worlds and 44 refinement worlds. All 32 one-second gyro-noise-only holdout worlds failed the covariance guard. The other 644 of the 676 attempted worlds completed. An initial unguarded launch stopped early on the same failure; its partial output is preserved under experiments/. The completed run records each failure under completed_experiments/. Reported statistics exclude failed worlds explicitly; the numerical failure rate for that particular case is 100%, rather than zero.

The successful main inertial worlds recorded 76,426 P, 62,645 P_next and 72,295 Qd warning events. The worst warning eigenvalue was −5.84×10⁻¹⁵ in the existing row scaling. These warnings are separate from the fatal guard exceptions. Logged quaternion norm deviation was at most 3.33×10⁻¹⁶ and absolute covariance asymmetry was zero. The numerical probe changes a Python function binding only during capture, delegates to the original validator and restores the binding in a finally block. It neither changes a matrix nor continues past a guard exception.

From the project root, with the existing runtime available:

```powershell
$env:PYTHONPATH = 'src;.audit_dependencies'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
python -B tools/isolate_family1_failures.py --output docs/family1_isolation_repeat/completed_experiments
python -B tools/isolate_family1_failures.py --mesh-only --trials 8 --output docs/family1_isolation_repeat/matched_mesh
python -B tools/summarize_family1_isolation.py docs/family1_isolation_repeat
python -B tools/probe_family1_covariance.py
python -B -m unittest discover -s tests -q
```

Experiment directories must be new. The numerical probe writes its captured result to the current failure-isolation directory. Results JSON contains the distributions, exact errors, predicted and empirical covariances, scores, support ranks, gating covariances, seed audit and buffered replay outcomes. The ensemble size was bounded to 32 main seeds, with smaller mesh groups. No physical navigation, hardware latency or output-cadence compliance was measured.

[Results](results.json) · [Error growth](inertial_error_sources.png) · [Covariance consistency](covariance_consistency.png) · [Independent step groups](time_step_sensitivity.png) · [Matched step comparison](matched_time_step.png) · [Oscillator gating](oscillator_gating.png) · [Numerical matrix capture](numerical_probe.json) · [Baseline tests](baseline_tests.txt) · [Final tests](regression_tests.txt)

Final verification passed 433 baseline tests and 436 final regression tests. Three new tests cover singular-support scoring, undefined ideal-data NEES, and acquisition fault discrimination including the common-frequency ambiguity. Five generated PNG plots and the results JSON were checked for readability. The larger parameter and trial files contain the complete numerical evidence.
