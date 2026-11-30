# Stage 7.1 — Estimator consistency and robust initialization

Completed November 15, 2026. All measurements in this report are **synthetic**. Satellite geometry is the previously archived November 14, 2026 SGP4 geometry. No October received-frequency records, real RF corrections, hardware calibration, or experimental navigation accuracy are claimed.

## 1. Findings and scope

The Stage 7 magnetic/barometric failure is reproducible without changing its configuration: final NEES15 is **462.883839 stationary / 510.067147 moving**, with exactly zero difference from the archived results. The largest joint inconsistency lies in **correlated accelerometer-bias, velocity and attitude directions**, rather than an exceptionally large marginal accelerometer-bias error. Isolated experiments and independently sampled initial-condition Monte Carlo identify nonlinear attitude/force coupling and weakly observed directions as major causes. A smaller integration step does not resolve it. No demonstrated sign, quaternion-reset, gravity, or Schmidt-transport implementation error justified changing the existing filter equations.

A separate, opt-in multi-epoch Doppler/height MAP initializer now estimates receiver frequency offset/drift and transmitter nuisance errors. In the fixed-seed matrix, both single-start and nine-start optimization succeed for all five tested offsets under the five-satellite geometry, including 5 km and 20 km. Both refuse poor geometry. Enlarged transmitter uncertainty also prevents handoff. These results establish a useful tested local acquisition procedure, **not global convergence**.

An opt-in shared-epoch orbital API reduces paired mean five-satellite propagation time from **49.94 ms to 12.72 ms (3.93×)** while producing identical components in the benchmark and retaining the archived time/EOP checks. The previous 264 ms result was not reproduced under this isolated run; it must not be used as the denominator for an algorithm-only speedup claim.

The complete suite passes **177 tests: 160 preserved + 17 new**. Original ZIP/IQ hashes match, and 78 previously manifested Stage 7 artifacts/sources remain byte-identical. The only changed source covered by that old manifest is the authorized simulation driver. Earlier reports and trial outputs remain intact.

## 2. Evidence, reproduction and implementation

Read `NAVIGATION_VALIDATION.md`, `ERROR_DYNAMICS.md`, `MEASUREMENT_UPDATE.md`, `SENSOR_MEASUREMENTS.md`, `DOPPLER_MODEL.md` and `SATELLITE_PROPAGATION.md` together with this report. Retained results are in `docs/stage71_v1/`; JSON histories include nominal states, full navigation covariance, true-minus-nominal error vectors, NIS, refusals and failure reasons. Derived plots/statistics can be regenerated. Trial writers use exclusive creation so rerunning an experiment cannot overwrite its evidence.

Changes:

| File | Purpose |
| --- | --- |
| `src/honeywell_nav/simulation/experiment.py` | Optional diagnostic histories, isolated sensor switches, prior-sampled initial errors and explicit posterior handoff. Default Stage 7 configuration, process noise, gate probabilities and correction equations retained. |
| `src/honeywell_nav/simulation/consistency.py` | Scaled NEES solves, correlated block decomposition and independent nonlinear rotation Monte Carlo. |
| `src/honeywell_nav/coarse_initialization.py` | Sensor-independent batch data/prior contract, polynomial receiver path, analytic Jacobians, temporally correlated noise, multistart MAP, withheld-epoch gate and current-state posterior. No truth callbacks. |
| `src/honeywell_nav/simulation/coarse_cases.py` | Clearly synthetic adapter and covariance-preserving handoff to the existing navigation/Schmidt trackers. |
| `src/honeywell_nav/orbits/time_frames.py` | Array TEME/ITRS differential transformation and per-call sharing of validated leap-calendar invariants. Existing scalar methods preserved. |
| `src/honeywell_nav/orbits/propagation.py` | Opt-in `propagate_many_shared`; existing `propagate`/`propagate_many` unchanged. |
| `tests/test_stage71.py` | 17 independent numerical/physical/transport/initialization tests. |

Experiment commands, with `src` and `tools` on `PYTHONPATH` and project scientific dependencies available:

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
python tools/analyze_stage71_consistency.py
python tools/evaluate_stage71_initialization.py
python tools/evaluate_stage71_transmitters.py
python tools/evaluate_stage71_handoff_mc.py
python -m unittest discover -s tests -v
# Run separately, without the above CPU jobs competing:
python tools/profile_stage71_orbits.py
python tools/summarize_stage71.py
python tools/verify_stage71_preservation.py
```

Use a new results directory to repeat exclusive-create experiments. Run artifact verification before trusting a copied result directory. Python 3.14.7, NumPy 2.5.4, SciPy 1.18.1, Astropy 8.0.2, sgp4 2.27 and Matplotlib 3.11.2 were used. Dependencies were already available in the session's temporary dependency directories; no raw-data installation or reorganization was performed.

## 3. Covariance inconsistency diagnosis

### Error convention and meaningful block attribution

The existing ECEF, body-to-ECEF Hamilton quaternion convention is unchanged:

\[
q_{true}=q_{nom}\otimes\operatorname{Exp}(\delta\theta),\quad
e_{15}=[\delta r,\delta v,\delta\theta,\delta b_a,\delta b_g],\quad
\epsilon=e^TP^{-1}e.
\]

The diagnostic attitude error is `Log(R_nom.T @ R_true)`, not a difference of quaternion components or Euler angles. Frequency offset/drift form the separate final two navigation errors; NEES15 uses the 15×15 navigation marginal, not a Schur complement conditioning on perfectly known clock states.

Marginal block NEES values do **not** add when states are correlated. To separate contributions without dropping cross-covariances, calculate the NEES of every subset of the five 3D blocks and average each block's conditional increment over all block orders (Shapley allocation). If `J(A)=e_A.T solve(P_AA,e_A)`, then

\[
\phi_i=\sum_{A\subseteq B\setminus i}
\frac{|A|!(5-|A|-1)!}{5!}\,[J(A\cup i)-J(A)],\qquad \sum_i\phi_i=J(B).
\]

These allocations describe statistical coupling; they are not unique physical blame assigned to one sensor.

| Block | Stationary marginal NEES | Moving marginal NEES | Stationary additive allocation | Moving additive allocation |
| --- | ---: | ---: | ---: | ---: |
| Position | 10.14 | 9.28 | 8.95 | 8.90 |
| Velocity | 11.30 | 12.29 | 99.34 | 108.05 |
| Attitude | 15.57 | 14.22 | 72.49 | 83.83 |
| Accelerometer bias | 2.74 | 2.18 | **259.42** | **279.90** |
| Gyroscope bias | 11.75 | 18.87 | 22.69 | 29.38 |
| Joint NEES15 | — | — | **462.88** | **510.07** |

The modest bias marginal NEES and very large conditional allocation show why checking diagonal error bars alone misses this failure. Final heading errors are 9.20°/9.62°, against reported 1σ heading uncertainties 2.44°/2.56°.

### Controlled isolation experiments

All rows below use seed 7007, the same synthetic stationary world, 500 m initial horizontal error, the original broad attitude covariance, and unchanged filter noise/gates unless explicitly stated. Moving replay is an additional reference. Changing the fixed initial error in these isolation trials changes the error, **not the reported prior covariance**.

| Experiment | Final NEES15 | Final position error (m) |
| --- | ---: | ---: |
| Original magnetic + barometric | 462.884 | 9,321.1 |
| Moving magnetic + barometric replay | 510.067 | 9,058.9 |
| IMU only | 18.586 | 5,913.7 |
| Magnetic only | 233.866 | 11,759.3 |
| Barometric only | 260.643 | 10,223.8 |
| Zero initial attitude error | 5.658 | 740.1 |
| Small fixed initial attitude error (0.2°, −0.1°, 1°) | 6.042 | 1,420.4 |
| Yaw error only (10°) | 289.558 | 8,122.7 |
| Roll/pitch error only (2°, −1°, 0°) | 36.579 | 4,638.2 |
| Original error; halve maximum integration step to 0.05 s | 462.884 | 9,321.1 |

Full-precision half-step NEES differs by 0.000090; the position difference is 0.00029 m. Integration-step refinement is therefore not a remedy for this case. Magnetic-only inconsistency occurs with **no barometric measurements**, so a barometer-specific nuisance defect cannot explain the whole effect.

![NEES allocation](docs/stage71_v1/nees_isolations.png)

![Isolation histories](docs/stage71_v1/isolation_histories.png)

### Physical mechanism and observability

Inertial acceleration contains `R f_b`. For a right attitude perturbation,

\[
R\operatorname{Exp}([\theta]_\times)f
\approx Rf-R[f]_\times\theta+\tfrac12R[\theta]_\times^2 f.
\]

For zero-mean attitude uncertainty with covariance `Σ`, the omitted second-order mean is approximately

\[
\tfrac12 R\{\Sigma-\operatorname{tr}(\Sigma)I\}f.
\]

The first-order EKF has no term representing this mean or its nonlinear correlations. Independent SciPy rotations of 100,000 samples demonstrate it without using the navigation propagation implementation: broad 1σ angles (5°, 5°, 20°) produce nonlinear force-remainder RMS components 0.148/0.128/0.128 m/s². Reducing the **actual sampled distribution and its matched prior** to (0.5°, 0.5°, 2°) reduces them to 0.00149/0.00129/0.00129 m/s². The actual-minus-linear mean differs by approximately (0.00268, 0.05215, −0.05213) m/s² in the experiment's ECEF components. These are synthetic uncertainty effects, not measured IMU biases.

The magnetic model uses a spatially uniform, known ECEF vector. A single vector has only two independent attitude constraints and no direct horizontal-position sensitivity. Rotation about the field is unobservable from that observation alone. The barometer constrains one local height direction with uncertain reference pressure and bias. Horizontal motion, heading, tilt and inertial biases remain weakly separated; Earth rotation/gravity-gradient information over this interval does not supply strong practical horizontal anchoring. The acquired magnetic/barometric history has scaled rank 11/24 at relative threshold 10⁻⁷ and 14/24 at 10⁻⁹, not full observability.

Aiding can consequently shrink particular linearized correlated directions while leaving substantial nonlinear error there. Corrections can project a partially observed heading/tilt error into velocity and bias estimates; subsequent propagation reinforces the error. IMU-only uncertainty remains much larger in these particular fixed-seed runs. Its smaller NEES is not evidence that unaided navigation is accurate or broadly consistent: its position error is still kilometres, and the broad-prior IMU Monte Carlo below also fails joint consistency.

This evidence identifies a major failure mechanism and rejects integration error and barometer-only explanations. It does not establish that every possible source of EKF inconsistency has been excluded, or that broad-angle operation has been repaired.

### Quaternion reset, Schmidt transport and truth-model checks

The reset derivative remains the existing exact SO(3) right Jacobian:

\[
\operatorname{Log}\{\operatorname{Exp}(-\hat\theta)
\operatorname{Exp}(\hat\theta+\epsilon)\}
=J_r(\hat\theta)\epsilon+O(\|\epsilon\|^2).
\]

An independent 50,000-sample SciPy rotation experiment validates reset covariance with a finite correction (0.12, −0.08, 0.15) rad and small residual uncertainty. Existing finite-difference reset tests also pass. This local validity is **not** a guarantee for broad, non-Gaussian residuals.

The barometric tracker uses joint `[navigation, reference-pressure error, barometric bias, transmitter nuisances]` covariance. Prediction transports `C_next=Phi C`; independent navigation updates transport `C_next=J_reset (I−KH) C`. Barometric/Doppler corrections use the full joint Joseph form with zero nuisance gain, then reset navigation rows **and their cross-covariances**. Code inspection and the existing scalar Schmidt recurrence, Doppler cross-transport and reset tests agree. A new 100,000-sample independent joint Gaussian experiment exercises 20 successive external corrections with nonzero navigation/nuisance correlations and finite attitude resets; empirical and tracked joint covariance agree at the predeclared normalized 0.035 maximum-component tolerance. No cross-covariance removal was introduced.

The truth generator uses analytic trajectories and independently generated IMU/frequency noise, not the EKF's prediction as truth. Existing tests reconstruct ECEF acceleration and rotation from those analytic inputs. Truth and estimator deliberately share the central gravity/Earth-rate parameters, uniform magnetic field, pressure law and conditional exact orbit geometry. Bias random walks, receiver integrated frequency noise and persistent transmitter/reference uncertainties are explicitly represented. Pressure-to-height Gaussianization is a small-noise approximation. Real temperature/atmospheric errors, magnetic gradients, orbit error, lever-arm uncertainty and hardware timing are absent. Thus the baseline failure occurs even under substantially matched physical models; it cannot be dismissed as a measured sensor-calibration problem.

The mismatch experiment multiplies actual IMU noise and bias processes by five without changing the estimator's assumptions. That is a documented stress test, not a proposed calibrated setting.

### Independent prior-sampled Monte Carlo

200 trials: 50 per group, stationary 30 s, independent noise seeds 710000–710049 and independently sampled initial 17-state errors from seeds 711000–711049. All state components are drawn from their stated priors; these trials are distinct from fixed-error Stage 7 repeats. Broad/narrow labels describe both the sampled attitude distribution and its matched covariance. Initial horizontal/vertical σ are 1,000/30 m; other baseline parameters remain unchanged. No run terminated numerically.

For 50 independent, correctly calibrated 15D Gaussian errors, the aggregate χ² reference interval for mean NEES15 is **[13.520, 16.556]**. The reference is a diagnostic: nonlinear EKFs, gating and model mismatch can violate its assumptions.

| Group | Mean NEES15 | Horizontal 95% coverage | Vertical 95% coverage |
| --- | ---: | ---: | ---: |
| Broad attitude, IMU only | **167.23** | 48/50 (96%) | 49/50 (98%) |
| Broad attitude, magnetic/barometric | **324.09** | 47/50 (94%) | 48/50 (96%) |
| Narrow matched attitude, magnetic/barometric | **14.55** | 48/50 (96%) | 49/50 (98%) |
| Narrow attitude, fivefold actual IMU mismatch | **63.80** | 48/50 (96%) | **43/50 (86%)** |

Narrow matched mean additive allocations are 2.94/2.86/2.92/2.96/2.87 across position/velocity/attitude/accelerometer bias/gyro bias. Broad aided allocations are 5.61/85.46/66.38/133.82/32.83. This independently reproduces the correlated-direction failure and shows that marginal position coverage can look reasonable while joint consistency fails badly.

Exact 95% binomial coverage intervals are retained in `consistency_mc_summary.json`; for example 48/50 gives [86.29%, 99.51%], while mismatch vertical 43/50 gives [73.26%, 94.18%]. Fifty trials and 30 s are a limited test, not a universal operating envelope.

![Consistency Monte Carlo](docs/stage71_v1/consistency_mc.png)

**Implemented correction decision:** no arbitrary covariance inflation, gate relaxation, process-noise retuning, reset-sign change or Schmidt rewrite. The demonstrated issue is outside the well-tested small-error regime of this first-order estimator. A future broad-attitude acquisition stage should establish attitude/bias uncertainty from independent calibration or evaluate a nonlinear/multiple-hypothesis attitude estimator with matched Monte Carlo. Merely replacing a broad covariance by a small one is invalid.

## 4. Coarse Doppler initialization

### Inputs, separation from truth and model

`BatchData` contains explicitly supplied relative epochs, satellite ECEF position/velocity, **signed frequency residual relative to an independently known nominal carrier in Hz**, availability flags, carrier Hz, relative height observations/noise and reference-pressure sensitivities. It is not an adapter for unverified gr-iridium burst frequencies. UTC associations/carriers/orbits must already be validated upstream. Inputs are copied read-only with nonfinite/shape checks and mandatory provenance.

`CoarsePrior` explicitly supplies approximate receiver position/velocity, local frame and scalar height plane, clock prior, transmitter covariance and noise densities. The optimizer receives no truth object, trajectory type, true position, true oscillator, true transmitter errors or scoring callback. Only the driver scores a returned candidate against truth **after its acceptance decision**. Its local frame and scalar pressure datum are the declared Stage 7 site reference, not an additional measured horizontal fix; only `up·r − datum` enters the height likelihood. This is a local-area synthetic height-plane model, not a globally accurate geodetic altitude model.

Fit a quadratic receiver path, with optional cubic support:

\[
r(t)=r_0+v_0t+\tfrac12 a_0t^2\;[+\tfrac16 j_0t^3],\quad
v(t)=v_0+a_0t\;[+\tfrac12 j_0t^2],\quad
y(t)=y_0+d_0t+w_y(t).
\]

The fixed evaluation protocol uses training observations at 1–30 s, withheld RF epochs at 31–35 s and handoff at 35 s. It was selected as a local short-window procedure; it is not a motion model valid for arbitrary flight dynamics. All five initial offsets use the same protocol, nine starts and **30 km horizontal prior σ**. Vertical prior σ is 30 m, velocity σ 0.5 m/s, acceleration σ 1 m/s²; cubic jerk σ, when used, is 0.05 m/s³. The 0.5 m/s initial velocity belief is the same declared available prior as Stage 7. It is a substantial assumption that needs independent support in actual flight.

This is a distinct acquisition prior, not an inflation applied to repair the old EKF. The original fixed-prior comparison remains at horizontal σ 1 km and the original gate settings. The new posterior, rather than an arbitrary chosen small covariance, determines the handoff uncertainty.

For `u=(r_sat−r)/rho`, `w=v_sat−v`, `k=f/c`, use

\[
h=-k u^T w+f(y_{tx}−y),\quad
h_r=\frac{k}{\rho}w^T(I−uu^T),\quad h_v=k u^T.
\]

Batch parameter Jacobian blocks are `h_r`, `t h_r+h_v`, `t² h_r/2+t h_v`, optionally `t³ h_r/6+t² h_v/2`, `−f`, `−ft` and `+f` in that transmitter's column. Height is the known plane evaluated along the polynomial, minus reference-pressure sensitivity times reference error, plus barometric bias. Its corresponding polynomial blocks are `up.T`, `t up.T`, `t² up.T/2` and optional `t³ up.T/6`; nuisance derivatives are `−dh/dp0` and `1`.

All scaled residual/Jacobian columns pass central differences at unchanged absolute/relative tolerance 2×10⁻⁵. A step-convergence check gave maximum discrepancies 1.86×10⁻⁵ at scaled step 10⁻² and 3.91×10⁻⁶ at 10⁻³. Step 10⁻⁵ loses precision subtracting ECEF heights near 6×10⁶ m (maximum discrepancy 3.02×10⁻⁴); the test uses 10⁻³, rather than weakening its tolerance.

### Receiver diffusion, transmitter uncertainty and MAP covariance

Nominal receiver parameters are fractional offset `y0` (dimensionless) and drift `d0` (s⁻¹). Noise densities are offset diffusion 10⁻¹⁰/√s and drift diffusion 10⁻¹²/(s√s), as in Stage 7. For `m=min(t,s)`, integrated clock covariance is

\[
K_y(t,s)=q_y m+q_d\{tsm-(t+s)m^2/2+m^3/3\}.
\]

RF noise covariance includes `f_i f_j K_y(t_i,t_j)`, not independent per-epoch clock errors. Barometric bias diffusion 0.01 m/√s gives `q_b min(t,s)` between height rows. Static receiver initial offset/drift, transmitter offsets, reference-pressure error and initial barometric bias are fitted with their Gaussian priors, so they are not counted twice in per-measurement R. A separate quadrature test verifies the clock kernel.

Baseline synthetic carrier is **1 GHz**, measurement σ 1 Hz, transmitter fractional σ 2×10⁻¹⁰, receiver initial σ 2×10⁻⁷ and drift σ 10⁻⁹/s. The clock-uncertainty profile uses 5×10⁻⁶ and 2×10⁻⁸/s. The transmitter-uncertainty profile uses 10⁻⁸. These are documented synthetic choices, not Iridium/ORBCOMM RF assignments or measured oscillator specifications. Pressure σ is 2 Pa, reference σ 10 Pa and initial barometric bias σ 1 m. All other IMU/magnetic parameters retain `simulation/config.py` and `NAVIGATION_VALIDATION.md` values.

Optimization minimizes whitened correlated residuals plus the standardized Gaussian prior. Cholesky scaling makes physical units explicit and avoids tuning state scales to the true trajectory. Posterior parameter covariance is the local Gauss–Newton inverse information, mapped to physical units using linear solves; it is **not** multiplied by fitted residual variance. Nine starts use north/east displacements from {−20 km, 0, +20 km}; single-start uses the supplied prior mean.

The posterior current clock and barometric diffusion are conditioned on the training observations. For current latent process `w_tau`, training process/measurement noise covariance `C` and `K=Cov(w_tau,noise_train)`,

\[
E[w_\tau|data,x]=KC^{-1}(z-h(x)),\quad
Q_{cond}=Q_\tau-KC^{-1}K^T.
\]

If current-state deterministic mapping is `A x` and process selection is `L`, the mapped covariance is

\[
P_\tau=(A-LKC^{-1}H)P_x(A-LKC^{-1}H)^T+LQ_{cond}L^T.
\]

This retains clock/kinematic/transmitter and pressure/bias cross terms instead of appending an independent clock covariance after fitting.

### Acceptance, observability and handoff

Acceptance requires optimizer success, a withheld-epoch **joint** NIS within χ²ₘ(0.99), horizontal 95% major radius ≤500 m, and no discovered alternative more than 1 km away within a Δcost χ²₂(0.95) comparison. The alternative-mode check is a heuristic local ambiguity screen, not a certified exhaustive search or a formal global confidence region.

Withheld predictions account for training/test clock correlation: conditional predicted mean is `h_test + C_test,train C_train⁻¹(z_train−h_train)`, derivative is `H_test−C_test,train C_train⁻¹H_train`, and innovation covariance includes the conditional process noise plus mapped posterior uncertainty. The fixed 500 m **uncertainty** screen is declared before scoring and never compares a candidate to truth. It does not by itself guarantee 500 m actual accuracy.

Data-only scaled singular values are retained separately from priors. The moving baseline quadratic problem is 18-dimensional and has rank 15 at relative threshold 10⁻⁷; the poor pair gives rank 9. Threshold-dependent ranks must not be read as a complete nonlinear observability proof. There is an exact frequency gauge: adding the same fractional offset to receiver `y0` and every transmitter offset leaves all RF predictions unchanged. An independent null-vector test verifies `H g=0`. Proper priors anchor this gauge; data do not determine absolute receiver/transmitter oscillator errors separately.

Handoff uses `[r,v,y,d,p0_error,baro_bias,transmitter_errors]` posterior, including all dense cross-covariances. Independent IMU-only propagation supplies the retained attitude/accelerometer-bias/gyro-bias marginal through 35 s. Its attitude/gyro-bias marginal is autonomous with respect to position in the implemented model; the discarded inertial position/velocity estimate is not used as a coarse position fix. This independent block combination assumes independent initial attitude/bias priors and batch observation errors. A general operational initializer with correlated priors must propagate those additional correlations rather than use this helper unchanged.

The full 24×24 joint matrix is placed into the navigation and existing Schmidt tracker blocks. Estimated nuisance means recenter the reference pressure, barometric bias and transmitter predictions. No consumed RF or pressure observation is replayed: the EKF begins with measurements **after** 35 s. Withheld observations determine acceptance only; they are not assimilated into the posterior or replayed later. A handoff test verifies pressure/transmitter cross terms, PSD and first-used epochs.

## 5. Updated convergence matrix and unsuccessful trials

Seed 7007, 180 s duration. Original fixed-prior EKF results come from the unchanged Stage 7 artifacts. New columns are nine-start acquisition followed by the same EKF, with first fix at 35 s. Single-start produced the same acceptance pattern and nearly identical estimates in every tested matrix case; multistart demonstrated **no additional recovery benefit** here.

| Initial horizontal offset | Original stationary final error (m) | Original moving final error (m) | Coarse + EKF stationary (m) | Coarse + EKF moving (m) |
| --- | ---: | ---: | ---: | ---: |
| 100 m | 36.31 | 36.88 | 39.51 | 38.95 |
| 500 m | 36.34 | 36.91 | 39.51 | 38.95 |
| 1 km | 36.37 | 36.94 | 39.51 | 38.95 |
| 5 km | **12,735.20** | **12,582.75** | 39.51 | 38.95 |
| 20 km | **26,293.23** | **26,316.10** | 39.51 | 38.96 |

Original large-offset filters rejected all 180 acquired Doppler vector updates and never escaped the initialization/gating trap. The batch search fits multiple epochs before entering that gate; the EKF gate itself remains unchanged. At 100 m–1 km the original filter already worked, and the new approach does not improve its final error or first-fix availability.

New handoff 95% horizontal major radii are about 227.6 m stationary / 227.5 m moving. Handoff actual position errors in this seed are about 25.8/23.7 m; this truth score is not used by the algorithm. All accepted baseline runs satisfy both the 500 m sustained-30-s metric and the 100 m + 1 m/s sustained-30-s metric from their **first available output at 35 s**. No claim is made for the unreported acquisition interval. Final velocity errors are 0.082/0.104 m/s, heading errors 0.311°/0.260°, horizontal 95% radii about 69 m, and NEES17 9.46/10.15.

| Additional profile | Offsets/trajectories | Acquisition outcome |
| --- | --- | --- |
| Clock σ 5 ppm, drift σ 2×10⁻⁸/s | All five offsets, stationary and moving | 10/10 accepted; final position about 39.52/38.97 m |
| Poor satellite pair | All five offsets, stationary and moving | **0/10 accepted**; horizontal 95% radius 42.6–43.1 km |
| Transmitter σ 10⁻⁸ | All five offsets, stationary and moving | **0/10 accepted**; uncertainty screen prevents handoff |

The poor-pair 20 km moving candidate happens to score only 291 m error in the fixed seed, but its 95% radius is 42.9 km and it is correctly refused. A lucky truth score cannot certify a weakly constrained fit.

![Initialization comparison](docs/stage71_v1/initialization_comparison.png)

### Independent coarse-estimation repeats

Thirty moving, 20 km-offset trials per profile use seeds 712000–712029. Independent random observations, oscillator processes and transmitter/reference errors are generated; initial velocity/attitude errors remain fixed as in Stage 7. Reusing seeds across profiles supports paired comparison; those profiles are not independent replications of each other.

| Profile | Accepted | Explicit refusals | Accepted H/V 95% coverage |
| --- | ---: | --- | ---: |
| Baseline | 28/30 | 2 withheld-NIS rejects | 26/28, 26/28 |
| Clock uncertainty | 28/30 | 2 withheld-NIS rejects | 26/28, 26/28 |
| Fivefold IMU mismatch, coarse fit only | 28/30 | 2 withheld-NIS rejects | 26/28, 26/28 |
| Poor pair | **0/30** | 29 uncertainty, 1 withheld-NIS reject | No handoffs |
| Transmitter σ 10⁻⁸ | **0/30** | Uncertainty/withheld checks; every candidate retained | No handoffs |

Baseline and clock-uncertain accepted clock normalized-error RMS are 0.802/0.803. Accepted horizontal and vertical coverage of 92.86% has exact 95% interval **[76.50%, 99.12%]**, too wide to establish precise calibration. Baseline all-candidate position error median/max are 56.1/262.2 m; poor-pair median/max are 7.65/22.95 km. Enlarged-transmitter cases, including the matrix, have a minimum radius **1,089 m**. Failed trials are included in the JSON and plots.

Baseline withheld rejects are seeds 12 and 25: NIS 46.745 and 47.408 versus threshold 44.314. They were not reclassified, retuned away or passed to the EKF. Two rejections out of 30 are not evidence of a well-calibrated nominal 1% gate. More ensembles and motion/prior-mismatch studies are needed. The IMU-mismatch coarse result is identical because the batch fit uses no IMU; it does not demonstrate robustness of the subsequent inertial filter to that mismatch.

![Coarse trial results including refusals](docs/stage71_v1/coarse_mc.png)

### Conditional end-to-end repeats after acquisition

All 28 accepted baseline coarse trials were continued through the existing EKF to 180 s; two refused trials remain without a navigation handoff. All 28 completed. Final position error median/max are **25.31/63.84 m**; final mean NEES15/17 are **15.01/17.03**. Horizontal coverage is 26/28 and vertical coverage 27/28. These are descriptive, acceptance-conditioned results with fixed initial attitude/velocity errors, **not** a prior-drawn χ² consistency certification. The separate 200-trial prior-sampled experiment is the appropriate test of broad-angle failure.

NIS statistics include **all valid innovations, including rejected ones**, rather than truncating to accepted residuals:

| Sensor | Sum(NIS)/sum(DOF) | Rejected / valid vector updates |
| --- | ---: | ---: |
| Magnetic | 0.9971 | 85 / 8,120 |
| Pressure | 1.0428 | 107 / 8,120 |
| Doppler | 1.0063 | 37 / 4,060 |

Repeated innovation statistics are temporally dependent, and acceptance selection matters. Near-unit averages do not prove whiteness or a general correctly calibrated filter. A separate +1,000 Hz withheld-frequency corruption test is rejected with no handoff.

## 6. Orbital propagation bottlenecks and optimization

The original scalar batch path repeatedly constructs identical epoch/frame objects and checks/interpolates the same EOP and leap-calendar information once per satellite. A five-batch cProfile run attributes 0.388/0.599 s cumulative time to scalar transformations; 50 diagnostic calls consume 0.197 s, and IERS interpolation consumes 0.212 s. These nested cumulative times overlap and must not be added. SGP4 arithmetic is not the dominant cost. Profiling overhead means these figures are for attribution, not timing benchmarks.

`propagate_many_shared(records, epoch)` now performs:

1. Validation of every TLE record, distinct NORAD identity, exact UTC label, signed TLE age and future/stale policy.
2. Per-call archived leap coverage checks for every exact label, sharing only insertion-day/TAI−UTC invariants of identical calendar dates. No persistent unchecked time-policy cache.
3. Request UT1/polar-motion coverage and prediction policy checks, including frame-derivative ±1 s support, **even on exact-cache hits**.
4. Existing SGP4 calculations for misses, with the same status handling, then one array TEME→ITRS `CartesianDifferential` transformation at a common scalar epoch. This retains the frame-derivative velocity term; it is not a simple velocity rotation.
5. Existing exact-epoch LRU/provenance keys (TLE/name/source/epoch/EOP/leap hashes) and immutable orbital predictions. The API is opt-in; existing callers remain compatible.

The shared profile reduces top-level differential transforms from 25 to 5 and diagnostics from 50 to 10 over five five-satellite batches. Every unique TLE still gets its own SGP4 propagation and age check. No TLE-age allowance, leap policy, UT1 fidelity or EOP prediction requirement was relaxed.

Twenty paired new-epoch batches after an explicit warmup, alternating call order, single numerical-library threads, no competing experiment jobs:

| Five-satellite batch | Mean ms | p95 ms | Maximum ms |
| --- | ---: | ---: | ---: |
| Original exact propagation | 49.94 | 57.54 | 63.53 |
| Shared exact propagation | **12.72** | **14.76** | 47.72 |

Exact-epoch cache-hit means are 18.66 ms original / 3.96 ms shared. The benchmark maximum scalar/shared component discrepancy is **0 m / 0 m/s** at the 21 compared epochs. Independent tests compare coordinates/velocities, transformed-position finite differences, cache-policy changes, missing EOP, stale/future TLEs, leap handling and malformed arrays. The original Vallado and frame-reference tests still pass.

The earlier Stage 7 mean 264 ms was collected in a different execution context. This run demonstrates the reproducible paired improvement above, not the cause of every part of the previous timing. OS scheduling and dependency/runtime warmup remain uncontrolled outside the stated protocol. CPU: Intel64 Family 6 Model 204 Stepping 2; Python 3.14.7. Profiling/statistics and every timing sample are retained.

![Paired orbit computation times](docs/stage71_v1/orbit_performance.png)

### Interpolation and asynchronous options

Exploratory cubic Hermite interpolation used exact endpoint positions/velocities for the five satellites, checking quarter/mid/three-quarter epochs of 1/5/10 s intervals. Maximum sampled position discrepancies were 0.000855/0.004297/0.008694 m; velocity discrepancies 0.013662/0.013684/0.013712 m/s. The near-constant velocity discrepancy is compatible with the already documented small SGP4 position/velocity finite-difference discrepancy; shrinking an interpolation interval does not remove all model/frame numerical effects.

These sparse sample errors are **not guaranteed bounds**, do not include orbit prediction uncertainty and were not enabled in the filter. Production interpolation would need interval-wide independently validated error bounds propagated to RF measurement uncertainty, plus time/EOP coverage checks for every requested epoch.

Exact asynchronous prefetch is a future option when acquisition epochs are actually known: cache exact predicted states by epoch and archive hashes, retain validation at use, and reject unavailable/stale results. Astropy archived-table context is shared and protected by locks in the existing code; naive threaded transforms are not assumed safe or faster. No approximate timestamp substitution or asynchronous policy bypass was added.

The batch initialization's measured paired single+nine-start optimization cost is 24–102 ms for the fixed matrix, separate from its **35 s observation-collection delay**, orbital precomputation and IMU propagation. These are computational measurements only. Neither the optimized orbit path nor the simulation demonstrates the 200 ms physical acquisition-to-output requirement.

## 7. Verification, preserved evidence and limitations

Complete regression command: `python -m unittest discover -s tests -v`; **177 tests passed in 18.670 s**, with no failures or skips. Exact output: `docs/stage71_v1/regression_tests_complete.txt`. Earlier intermediate 174/176-test logs are retained and identified by their filenames; the 177-test log is authoritative.

The 17 new tests cover scalar/shared frame agreement and numerical velocity; unchanged TLE/leap/EOP/cache policy; correlated NEES attribution; independent finite-rotation reset covariance; 20-step joint Schmidt covariance Monte Carlo; nonlinear force moments; exact clock-kernel quadrature; all scaled batch Jacobians; receiver/transmitter null gauge; 20 km multistart acquisition; poor geometry and transmitter-uncertainty refusal; corrupted withheld Doppler gating; dense nuisance-covariance handoff with no observation reuse; and invalid/missing inputs. The existing 160 tests are preserved, including the propagation, sensor, reset, covariance, Doppler and Stage 7 regressions.

Retained experiments: 10 isolation runs, 200 prior-sampled filter trials, 30 fixed-seed acquisition matrix cases (each single + nine starts), 120 initial coarse repeats, 40 additional high-transmitter cases, and 28 completed end-to-end repeats plus their 2 explicit acquisition refusals. Failed fits, uncertain solutions, NIS rejects and gating counts are never omitted. Cross-profile paired seeds are not counted as independent evidence for a common statistical claim.

`preservation.json` verifies full-file SHA-256 of both ZIPs and the 2.88 GB IQ recording using read-only 1 MiB streaming blocks, all matching the prior manifest. Existing Stage 7 report/results/plots and manifested unchanged sources match 78 previous hashes. New source/result/document hashes are recorded separately in `artifact_manifest.json`; the old manifest was not rewritten.

Remaining engineering risks and required next work:

- Broad-angle magnetic/barometric EKF consistency remains unresolved operationally. Independent attitude/bias acquisition, nonlinear attitude uncertainty treatment, longer prior-sampled trials and weak-direction observability studies are required; the new position initializer does not solve broad-attitude acquisition.
- Acquisition is conditional on supplied correct carrier definitions, satellite associations, UTC mapping, calibrated noise and good prior velocity/height information. Those conditions remain incomplete for the October recordings. No recent TLE substitution or unverified RF-to-EKF path was introduced.
- Poor geometry and uncertain transmitters can make position unidentifiable at useful accuracy. Refusal must remain a supported outcome; multiple initial guesses do not create information.
- The quadratic path and short withheld interval need testing against abrupt manoeuvres, mismatched velocity priors, non-Gaussian RF errors, mixed carriers, independent orbit errors and misidentifications. The current multistart grid is local and finite.
- Height-plane and uniform-field models are deliberately synthetic. Real multi-kilometre acquisition needs a consistent geodetic/atmospheric datum and field model, with correlated reference/model errors. Known local frame metadata must not become an undeclared horizontal fix.
- Batch covariance is local Gauss–Newton with explicit Gaussian nuisance priors. Gauge resolution comes from priors. Accepted-only, small-sample coverage does not certify global uncertainty, correct gate calibration or all post-selection effects.
- Coarse IMU-mismatch repeats test the IMU-independent batch fit only. The separate matched/narrow mismatch experiment shows clear post-prediction inconsistency; no adaptive noise cure is claimed.
- On-demand shared exact propagation improves CPU cost without changing physical orbit uncertainty. Predictive EOP use is explicit; archival EOP/leap expiry and TLE-age failures remain hard errors.
- Physical sensor timestamp alignment, SDR processing, acquisition latency, oscillator calibration and experimental navigation accuracy remain untested. Hardware integration should wait for these initialization/model requirements and the broad-attitude failure handling to be reviewed.
