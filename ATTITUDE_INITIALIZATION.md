# Stage 7.2 — Robust attitude and inertial-bias acquisition

November 15, 2026, America/Chicago. **All validation measurements are synthetic.**

The new opt-in static acquisition path reduces 60–170° starting attitude errors to a mean 1.21° in the matched 50-trial group. It estimates gyro bias with Earth rotation removed, retains single-pose accelerometer-bias/tilt ambiguity, and provides a full covariance to the existing 17-state ES-EKF. It does not repair unmodeled mounting errors, norm-preserving magnetic disturbances, or false independent evidence of rest. Those failures are retained below. Acquisition during flight is refused; a moving UAV can use a previously acquired static solution.

The existing prediction, correction, noise, gates, raw data, and Stage 7/7.1 evidence are preserved. The only modification to an existing module seeds the simulation's magnetic and Schmidt duplicate histories from handoff consumption IDs. No live SDR work was undertaken.

## 1. Architecture and physical assumptions

Reviewed `STAGE7_FAILURE_ANALYSIS.md`, `NAVIGATION_VALIDATION.md`, the state/quaternion/frame/Earth/INS/error-dynamics/covariance/process-noise modules, correction/reset engine, magnetic/barometric models and Schmidt transport, Doppler/clock/observability modules, coarse initializer and simulation handoff before implementation. Stage 7.1 showed that narrow **matched** attitude uncertainty can avoid major first-order consistency failures; it did not justify simply assigning narrow covariance to a poorly aligned platform.

New source:

| File | Responsibility |
|---|---|
| `src/honeywell_nav/attitude_initialization.py` | Static-window GLS, stationarity screening, tilt diagnostics, TRIAD, manifold MAP, hypothesis checks, multi-pose accelerometer calibration and full handoff |
| `tests/test_attitude_initialization.py` | 21 physical, numerical, observability, ownership, rejection and handoff tests |
| `tools/evaluate_stage72_initialization.py` | 600 independent acquisition trials and first-order comparison |
| `tools/evaluate_stage72_methods.py` | 50 paired single/multiple-start trials and 100 multi-pose calibration trials |
| `tools/evaluate_stage72_handoff.py` | 40 combined coarse/acquisition/navigation trials |
| `tools/verify_stage72_preservation.py` | Original recording hashes and Stage 7.1 artifact/source comparison |

`StaticWindow` accepts raw **specific force**, including support force, in m/s² and inertial gyro rate in rad/s, already transformed into body axes by a verified IMU calibration. It never accepts BNO055 gravity-subtracted linear acceleration or a fused attitude quaternion. It requires increasing timestamps, finite measurements, distinct conversion IDs, provenance, and the complete covariance of stacked `[accelerometer, gyro]` samples. Samples and covariance are owned read-only copies.

Over the acquisition interval, assume a fixed ECEF position/orientation, negligible bias evolution, synchronized axes/epochs, and the existing central-plus-centrifugal gravity model. The gyro senses Earth rotation even when the body is stationary in ECEF. Long windows with bias drift require a different correlated noise/dynamic model; increasing sample count cannot remove systematic bias.

`AttitudeInitializer` requires an `OscillatorState`, its complete joint prior, a window, the existing `MagnetometerModel`, and a **prepared body-vector** magnetic `Measurement` at the window endpoint. Use `MagnetometerModel.prepare(..., unit='T')` upstream, with its existing calibration, validity/domain checks and interference flag. `calibration_valid=False` explicitly refuses acquisition. A verification string or status flag is an external assertion, not proof that a real calibration is correct.

The prior attitude is uninformative: its marginal is unused. Every prior cross-covariance involving attitude must be zero. Nonzero attitude cross-covariances cause an explicit refusal by exception, not silent deletion. This is an initial-acquisition API, not a general reinitializer for a running correlated EKF. All remaining prior correlations must be supplied and are retained; their marginal must be positive definite. No truth callback is accepted.

## 2. Stationary initialization and equations

For sample vector `y` stacked in time, `D = [I6; ...; I6]`, and supplied full sensor-noise covariance `C`, generalized least squares gives

\[
\bar z=(D^TC^{-1}D)^{-1}D^TC^{-1}y,\quad
R_{\bar z}=(D^TC^{-1}D)^{-1},\quad
T_s=(y-D\bar z)^TC^{-1}(y-D\bar z).
\]

Under a truly constant Gaussian vector, `T_s` has `6N−6` degrees of freedom. Temporal and accel/gyro noise correlations are retained. A test verifies that a common noise component does not average away.

The stationary observation equations are

\[
\bar a_b=-R_{eb}^Tg_{eff}(r_e)+b_a+n_a,\qquad
\bar\omega_{ib}^b=R_{eb}^T\omega_{ie}^e+b_g+n_g,\qquad
m_b=R_{eb}^TB_e(r_e,t)+n_m.
\]

Here `g_eff` is exactly the existing ECEF effective gravity, including centrifugal acceleration. Thus the gyro-bias estimate is conditional on attitude:

\[
\hat b_g=\bar\omega_{ib}^b-\hat R_{eb}^T\omega_{ie}^e.
\]

The MAP implementation combines this equation with the bias prior rather than replacing bias covariance with sample variance. Earth-rate/attitude uncertainty and their cross-correlation enter the joint posterior. A noiseless physical test distinguishes the recovered bias from the uncorrected stationary gyro mean.

For corrected force `f_b = mean(a)−prior(b_a)`, the measured gravity-up direction is `u_b=f_b/||f_b||`. The gravity-only diagnostics provide

\[
\phi=\operatorname{atan2}(-f_y,-f_z),\quad
\theta=\operatorname{atan2}(f_x,\sqrt{f_y^2+f_z^2}),\quad
J_u=(I-u_bu_b^T)/\|f_b\|.
\]

The returned direction covariance is `J_u (R_mean,a + P_ba) J_u.T`. These are effective-gravity vertical diagnostics, not exact geodetic-NED Euler angles at an arbitrary site. The full solver uses ECEF vectors without that approximation. Without a second vector it returns tilt diagnostics and `heading_unresolved`; it does not hand a fabricated confident yaw to the EKF.

Stationarity screening requires sufficient duration, acceptable `T_s`, force norm near modeled gravity, and a small bias-corrected gyro mean. **Independent evidence of rest is also mandatory** (`rest_evidence`, such as validated fixture/contact/motion monitoring). IMU statistics cannot prove zero velocity or exclude a constant acceleration, unknown rotation hidden in bias, or smooth motion with similar specific force. Absence of this evidence refuses handoff. This release uses the evidence as a validity condition, not an additional zero-velocity observation, so it does not double-count an existing velocity prior.

Synthetic policy, supplied explicitly by the experiments: duration ≥1.5 s, force norm discrepancy ≤0.3 m/s², corrected gyro norm ≤0.003 rad/s, stationarity and fit tests at 99%, vector separation sine ≥0.1, largest posterior attitude standard deviation ≤8°. These are experimental assumptions, **not calibrated BNO055 limits**. The EKF's existing gates/noise are unchanged.

## 3. Bias observability and multiple orientations

One static accelerometer vector supplies three numbers for attitude and three bias components. Locally

\[
\delta a=[-R^Tg]_{\times}\delta\theta+\delta b_a
                -R^T(\partial g/\partial r)\delta r.
\]

Tilt changes can be canceled by accelerometer bias. Gravity alone leaves yaw free; adding one magnetic vector still does not independently identify every attitude/bias component without prior calibration information. The result therefore retains bias priors and attitude/bias cross-covariance. A test confirms that substantial bias variance remains along weak directions. Averaging more samples never makes single-pose bias uniquely observable.

`calibrate_accelerometer` supports multiple **unknown** static orientations with a common additive bias and independently known gravity magnitude:

\[
\min_b\sum_i\{\|\bar a_i-b\|-g\}^2_{R_{radial}^{-1}},\qquad
R_{radial}=U C_{poses} U^T.
\]

Each row of `U` projects its pose's 3D mean noise onto its fitted radial direction. It iterates the radial covariance, returns inverse local information for bias, and checks fit and directional diversity. At least six poses are required. Repeated or insufficiently diverse orientations are refused. This calibrates **additive bias only**; scale, cross-axis terms, gravity uncertainty, temperature dependence, and pose-dependent errors are not estimated. Use the accepted result as a bias mean/covariance only with **independent** navigation observations. A gravity-scale error is not an independently known `g`.

In 100 independent 24-pose trials, using 0.002 m/s² pose-mean noise and randomly drawn biases, 100/100 calibrations passed. Mean bias error was **0.001126 m/s²**, mean NEES3 **2.740**, and 95% ellipsoid coverage **95/100**. The aggregate mean-NEES3 reference interval is [2.539, 3.499]. Single-pose and repeated-pose rejection are separately tested. This does not establish physical hardware calibration accuracy.

## 4. Magnetic heading, mounting and nonlinear acquisition

The existing calibration applies `m_b = C_bs S (m_sensor−h)` and transforms its full covariance. `C_bs` must be a proper sensor-to-body rotation; soft-iron correction must be conditioned, nonsingular and orientation preserving. The existing reference supplies true-ECEF `B_e` and its gradient with spatial/time validity bounds. True-north declination is already encoded by the reference's NED north/east components: `declination = atan2(B_E,B_N)`. It is not subtracted a second time.

TRIAD forms an orthonormal basis from gravity-up and the magnetic vector, in both frames, then `R_eb=T_e T_b.T`. This is a tilt-compensated magnetic heading seed valid without an initial small-angle attitude. The quaternion remains scalar-first, active body-to-ECEF. No BNO055 internally fused quaternion is used as an independent raw observation.

Magnetic magnitude bounds, reference magnitude agreement, domain/epoch checks and an external interference flag come from the existing adapter. Explicit invalid calibration is refused. Nearly parallel gravity and magnetic vectors leave heading poorly constrained; this is refused as `ambiguous_field_geometry`. Near-vertical **body forward** also makes Euler heading a poor coordinate even when vector attitude is identifiable.

After TRIAD, optimize `R = R_seed Exp(theta)` on SO(3), together with all non-attitude variables. Let `A` select `[r,v,ba,bg,y,d,nuisances...]`, with prior covariance `P_AA=L_A L_A.T`; write their additive displacement as `L_A z_A`. Minimize

\[
\|L_{obs}^{-1}(h(R,x_A)-z_{obs})\|^2+\|z_A\|^2.
\]

`L_obs` contains the full 6D GLS mean covariance and the magnetic covariance. Cross-noise between magnetic and IMU measurements is assumed absent; correlated magnetic/IMU estimation outputs are unsupported. Reference/calibration/mounting systematic uncertainty must be calibrated negligible for this conditional model or represented by a proper shared-state model before repeated use. It must not be added afresh as white noise at every future magnetic update.

Analytic local attitude rows are `[f_b]x`, `[omega_b]x`, `[B_b]x`. Position uses the existing gravity gradient and magnetic gradient. The optimizer includes the exact SO(3) right Jacobian for its finite exponential coordinates. Final covariance is evaluated at zero coordinates about the fitted rotation, avoiding a coordinate singularity at an equivalent 2π rotation.

Three starts (TRIAD and ±120° about measured vertical) are tested. Separated converged modes within the 95% three-dimensional cost difference are retained in `hypotheses` and cause `ambiguous_modes`; no single Gaussian is forced. Poor geometry or missing heading is refused earlier. Posterior rank and largest attitude uncertainty are also checked. This is a local Laplace method, not a globally certified multimodal posterior or an in-flight dynamic attitude estimator.

Paired comparison over the 50 large-error trials found **50/50 accepted** with either TRIAD single-start or three starts. Maximum fitted-rotation difference was **4.32×10⁻⁸ rad**. Thus multistart showed no extra robustness in this well-separated geometry; the nonlinear vector seed supplied the benefit. The existing first-order correction engine, given the same raw-vector sufficient statistics and its original broad local attitude covariance, accepted **50/50 small-error** trials (mean attitude error 1.23°), but **0/50 large-error** trials at its unchanged 99% gate. These are acquisition/error comparisons, not matched-prior NEES claims for that first-order baseline. One first-order poor-field trial accepted with 111.6° residual error, illustrating that gate acceptance is not a reliability certificate.

## 5. Covariance construction and EKF/Schmidt handoff

The existing convention is unchanged:

\[
q_{true}=q_{nom}\otimes\operatorname{Exp}(\delta\theta_b),\quad
e_{17}=[\delta r_e,\delta v_e,\delta\theta_b,\delta b_a,\delta b_g,\delta y,\delta d].
\]

For the whitened residual Jacobian `J` and mapping `T` from scaled optimizer variables to final local errors, the posterior is

\[
P_{joint}=T(J^TJ)^{-1}T^T.
\]

Implementation uses the SVD of `J`, refuses deficient rank, and performs no clipping, covariance shrinkage, jitter or gate relaxation. This is a local Gaussian approximation whose adequacy must be validated. A separate test reconstructs information from independently finite-differenced ECEF/vector equations and agrees with the returned covariance, including attitude/bias coupling. Correlated sample-noise and full clock/nuisance transport tests also pass.

Heading uncertainty must use the local coordinate derivative, not simply `P_theta[2,2]`. For `u=NED.T R e1`,

\[
H_\psi={[-u_E,u_N,0]\over u_N^2+u_E^2}
               NED^T(-R[e_1]_\times),\quad
\sigma_\psi^2=H_\psi P_{\theta\theta}H_\psi^T.
\]

The MC uses independent numerical right perturbations of heading to evaluate this derivative. Covariance is in the body right tangent, not Euler-angle coordinates.

The full joint order is `[17 navigation errors, pressure-reference error, barometer bias, transmitter errors...]`. Acquisition optimizes this complete prior; correlations can change nuisance/clock means as well as covariance. `apply_to_handoff` updates those means and returns every covariance block. It checks acceptance, epoch, nuisance dimension and the exact original state/covariance; applying a result to a different coarse prior is refused. The existing simulation then installs navigation, cross, and nuisance covariance into the existing barometric/Doppler Schmidt trackers without rebuilding independent blocks. Subsequent prediction, corrections and reset use their unchanged transport equations.

**Timing and independence contract:** the joint prior must be valid at the window endpoint without having propagated or updated using that window's samples. Prior observation IDs can be supplied to detect reuse. The acquisition returns consumed IMU/magnetic IDs; handoff unions them with existing consumed IDs. The simulation starts strictly after handoff, does not replay the acquisition IMU, and seeds both correction histories. A duplicate-observation test confirms refusal. The generic API cannot infer undocumented prior data lineage; callers must preserve it.

The combined experiment performs coarse RF/pressure fitting at 1–30 s, withheld RF testing at 31–35 s, and disjoint static IMU/magnetic acquisition at 33–35 s. The coarse fit uses no IMU/magnetic data. The platform is static through 35 s, so its constant-pose window is valid. No prior inertial propagation consumes it. All future fusion starts after 35 s. Receiver offset/drift, reference pressure, barometer bias and transmitters remain in the coarse joint posterior. For motion already present during coarse acquisition, do not substitute a past static solution at a new epoch or discard its propagated cross-covariances; that general smoothing/propagation combination remains outside this static handoff protocol.

## 6. Independent Monte Carlo results

Primary acquisition evidence: `docs/stage72_v3/`, 12 groups × 50 independent trials, seeds `720000 + 1000*group + trial`. Each uses 21 samples over two seconds, per-sample accelerometer sigma 0.02 m/s², gyro sigma 0.0002 rad/s, one magnetic vector with sigma 0.5 µT, bias priors/draws 0.03 m/s² and 0.0003 rad/s, position sigma 30 m, velocity sigma 0.5 m/s and clock priors 2×10⁻⁷ / 10⁻⁹ s⁻¹. The prior nominal velocity error is independently drawn while true velocity is zero. True attitudes cover ±40° roll/pitch and all headings. Small starting errors are fixed (0.2°,−0.1°,1°); large starting rotation errors have random axes and magnitudes 60–170°.

Truth uses independent SciPy rotations and explicit central-gravity/Earth-rate equations, not the production INS or sensor prediction functions. True states/biases and measurement noise use seeded independent draws. Estimators receive observations and beliefs only. Each accepted solution is scored on an independent held-out 9D vector mean; these samples are never fitted or used to select acceptance. The magnetic reference and gravity are conditionally exact synthetic assumptions. Held-out nominal-field measurements deliberately exclude acquisition-only magnetic interference, so they are diagnostic of that disturbance, not an assertion that real interference clears.

| Matched group | Accepted / trials | Mean attitude error | Heading RMS | Mean accel-bias norm error | Mean gyro-bias norm error | Mean NEES17 | Mean held-out NIS9 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Small starting error | 50/50 | 1.258° | 1.433° | 0.03462 m/s² | 6.79×10⁻⁵ rad/s | 16.851 | 9.216 |
| Large starting error | 50/50 | 1.205° | 1.493° | 0.03619 m/s² | 6.81×10⁻⁵ rad/s | 18.281 | 9.248 |

Both groups acquired within the retrospective 5° attitude scoring threshold in 50/50 cases. This threshold is used only for reporting, never by acquisition. Initial accel-bias norm error expected from the zero mean is about 0.048 m/s²; residual bias uncertainty remains substantial rather than being falsely calibrated away.

For 50 matched independent 17D Gaussian errors, the aggregate 95% interval for mean NEES17 is **[15.422,18.654]**. Both matched means lie inside. Attitude NEES3 means are 2.735/2.855. Joint 95% ellipsoid coverage is **46/50 in each group**; exact binomial 95% interval [80.77%,97.78%]. Attitude and heading coverage are **49/50 small**, **48/50 large**; intervals [89.35%,99.95%] and [86.29%,99.51%]. Fifty trials do not tightly estimate tail probabilities. Gating and nonlinear approximations also limit exact chi-square interpretation.

Every refusal and accepted failure is saved, not excluded from initialization-rate denominators:

| Stress group | Accepted / 50 | Result |
|---|---:|---|
| Moving/varying IMU | 0 | All rejected by stationarity variation test |
| Missing independent rest evidence | 0 | 49 rest-evidence refusals, 1 variation refusal |
| Almost parallel gravity/field | 0 | 49 ambiguous geometry, 1 variation refusal |
| Double field magnitude | 0 | All rejected by existing magnetic bounds |
| Externally flagged interference | 0 | 49 magnetic-invalid, 1 variation refusal |
| Wrong mounting, 25° about vertical | 49 | **All 49 wrong**: mean attitude 24.67°, NEES17 319.49, joint coverage 0%, held-out NIS9 162.64 |
| Norm-preserving 25° field rotation | 49 | **All 49 wrong**: mean attitude 24.98°, NEES17 323.53, joint coverage 0%, held-out NIS9 166.79 |
| False rest assertion, 0.8 m/s² acceleration | 0 | All rejected by vector/prior fit test |
| False rest assertion, 0.06 m/s² acceleration | 49 | Mean attitude 1.13° but **NEES17 209.11**, joint coverage 0%, held-out NIS9 106.51 |
| Fivefold actual bias spread, unchanged priors | 3 | 47 refused; accepted mean bias error 0.2365 m/s², **NEES17 86.94**, joint coverage 0% |

The subtle false-rest cases satisfy a 5° attitude scoring threshold but fail joint consistency. They must not be described as successful navigation initialization. Known assumptions, calibration validity and angle accuracy alone are insufficient. No covariance or gate was retuned to hide these failures. The known mounting/field-yaw ambiguity cannot be resolved by adding optimization starts.

## 7. Combined coarse position, attitude and navigation

`docs/stage72_handoff_v2/`: 20 stationary and 20 static-then-moving trials, independent seeds 730000–730019 / 731000–731019. The coarse nominal starts 20 km away (12 km north, 16 km east) with the unchanged Stage 7.1 30 km horizontal acquisition prior, fixed velocity offset and existing withheld gate. Static attitude acquisition has about 73.5° nominal rotation error. At 35 s the moving group begins an analytic constant-acceleration path (NED acceleration 0.2,0.1,−0.02 m/s²), continuous in position and velocity, with fixed attitude and independently constructed IMU/RF truth. Duration is 65 s; the EKF operates for 30 s after acquisition.

These combined trials retain Stage 7.1's fixed coarse-prior offsets, not a fully prior-drawn coarse ensemble. Their NEES and coverage are **descriptive conditional diagnostics**, not a formal matched-prior consistency proof. Actual initial inertial biases are independently drawn from the stated acquisition priors, then evolve with the existing random walks. Independent static-window samples have constant endpoint bias over their two-second acquisition, an explicit favorable synthetic assumption.

| Metric (ensemble mean unless count) | Stationary | Static then moving |
|---|---:|---:|
| Coarse accepted / attitude accepted / completed | 20/20 / 20/20 / 20/20 | 20/20 / 20/20 / 20/20 |
| Position error at 35 s → 65 s | 52.77 → 49.52 m | 61.09 → 54.45 m |
| Velocity error at 35 s → 65 s | 0.257 → 0.162 m/s | 0.189 → 0.158 m/s |
| Attitude error at 35 s → 65 s | 0.785 → 0.455° | 1.099 → 0.372° |
| Signed heading error at 65 s | 0.038° | 0.055° |
| Accel-bias error at 35 s → 65 s | 0.03980 → 0.03149 m/s² | 0.03087 → 0.02223 m/s² |
| Gyro-bias error at 35 s → 65 s | 7.16×10⁻⁵ → 6.29×10⁻⁵ rad/s | 5.52×10⁻⁵ → 5.52×10⁻⁵ rad/s |
| NEES17 at 35 s → 65 s | 15.99 → 18.07 | 15.20 → 17.07 |
| Joint 95% coverage at 35 s → 65 s | 19/20 → 18/20 | 20/20 → 19/20 |
| Horizontal 95% coverage at endpoint | 20/20 | 20/20 |
| <100 m and <1 m/s sustained for 30 s | 15/20 | 13/20 |
| Magnetic NIS / DOF | 1.010 | 1.004 |
| Pressure NIS / DOF | 1.041 | 1.077 |
| Doppler NIS / DOF | 1.029 | 0.977 |

Position is already acquired by coarse Doppler before this stage's handoff; the short continuation does not constitute a separate global-position convergence demonstration. Histories retain signed full 17D errors/covariance, position/velocity convergence, uncertainty, innovations, failures and full initial joint covariance. Sustained convergence counts include all trials, not just favorable endpoints. There are no numerical terminations. Long-horizon magnetic/barometric-only behavior from Stage 7 remains outside these full-fusion, short-duration claims.

## 8. Verification, evidence and remaining hardware requirements

**198 tests pass: all 177 existing tests plus 21 new; zero failures or skips.** Complete final log: `stage72_regression_tests_final.txt`. Earlier `stage72_regression_tests.txt` retains the intermediate 196-test run. New checks cover Earth-rate removal, large-angle acquisition, independent covariance finite differences, bias/tilt coupling, unresolved heading, motion/geometry/calibration refusals, correlated sample covariance, mounting/declination invariance, consumed-observation refusal, complete clock/nuisance handoff and accelerometer diversity/identifiability.

Primary result directories are `docs/stage72_v3/` and `docs/stage72_handoff_v2/`; method/calibration trials are `docs/stage72_methods.json`. Earlier outputs are preserved: acquisition v1 was a preliminary conditional-zero-velocity ensemble whose reference label assumed 17 random error dimensions; v2 corrects velocity sampling, and v3 repeats the final recentered-SVD covariance implementation and adds coverage intervals. Do not use v1 as a matched NEES17 experiment. Handoff v1 predates equivalent covariance-recentering and strict prior-identity checks; v2 reruns the final path. The preliminary preservation report correctly found intact raw data but its first checker incorrectly compared Windows backslashes against forward slashes; `docs/stage72_preservation_final.json` uses normalized paths.

Final preservation verification compares complete original ZIP/IQ hashes and the Stage 7.1 manifest. **All original recording hashes match; 179 manifested artifacts/sources are unchanged.** The sole changed manifested source is the authorized simulation driver. No dataset was edited. Final source hashes are retained with that verification. Existing roundoff-scale covariance warnings remain unclipped; substantial covariance defects remain fatal.

Reproduce with the existing scientific dependencies (`requirements-navigation-validation.txt`), `src` and `tools` on `PYTHONPATH`, and one BLAS/OpenMP thread. Use new output paths; evidence writers refuse overwrites:

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
python tools/evaluate_stage72_initialization.py --output docs/stage72_repeat --trials 50
python tools/evaluate_stage72_handoff.py --output docs/stage72_handoff_repeat --trials 20
python -m unittest discover -s tests -v
# Method/preservation writers also use exclusive-create fixed output files.
```

Before hardware use, independently establish:

1. IMU units, axis signs, mounting, acquisition freshness/timestamps, sampling correlation, bias stability/temperature dependence and white-noise covariance. Characterize gravity-model mismatch and real window drift.
2. Diverse static accelerometer data and a defensible gravity magnitude; separately calibrate scale, nonorthogonality and cross-axis terms. Single-orientation data cannot supply a unique 3D bias calibration.
3. BNO055 hard/soft iron and sensor-to-body rotation, calibration-status validity, field magnitude/inclination/declination at the actual site/epoch, spatial variation, motors/current-dependent interference, and common reference/calibration uncertainty. Fused quaternion reuse remains prohibited.
4. A reliable independent rest monitor and its false-positive rates. Inertial gates alone cannot certify rest; the subtle false-rest experiment demonstrates severe correlated covariance failure.
5. Independent heading evidence or a validated ambiguity model for norm-preserving field/mounting errors. Static vectors cannot detect every erroneous magnetic north. If uncertain, refuse acquisition or retain an external hypothesis distribution instead of claiming a calibrated small Gaussian.
6. Full data lineage and cross-covariances when combining prelaunch acquisition, motion, coarse Doppler and pressure. A running EKF with existing attitude correlations requires joint smoothing or a different acquisition API, not resetting those correlations.
7. Synchronized surveyed/GNSS truth for independent validation, longer and more varied trajectories, other field/orbit geometries and realistic clock/orbit/lever-arm uncertainty. The existing RF timing/association/calibration blockers and unmeasured physical latency remain unchanged.

This stage establishes a tested conditional static-acquisition path and records its failures. It does not establish calibrated hardware performance, universal robust initialization, global nonlinear convergence, in-flight recovery, or a real-time SDR navigation demonstration.
