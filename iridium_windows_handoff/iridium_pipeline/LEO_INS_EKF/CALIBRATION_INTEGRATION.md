# Active Honeywell V5 first-draft calibration

Implemented 2026-11-17 from the operator's mandatory calibration-integration instructions. The exact supplied decimal constants are C++ double literals in `config/HoneywellV5FirstDraft.h`. No constants were re-estimated, replaced with the earlier analysis candidates or taken from manufacturer defaults.

This is an **active, user-selected preliminary profile**. It is intentionally distinct from the earlier offline `CalibrationBundle` whose candidates were not automatically approved. The new instruction explicitly selects the values and models to use now; it does not retroactively change the earlier statistical findings or certify these values.

## Active execution path

1. `src/main.cpp` calls `exampleParameters()`.
2. `config/EKFParameters.example.h::exampleParameters()` calls `applyHoneywellV5FirstDraft(p.filter)` before returning.
3. Startup prints the actual resulting configuration with 17 significant digits.
4. `NavigationEKF::initialize()` takes the profile's `initial_bias` values into the actual nominal accelerometer and gyro states, including when the caller left those two initial-state fields unset. It preserves position, velocity, attitude and barometer bias. The separately selected 2026-11-23 oscillator profile now supplies explicit frequency-error/rate initialization overrides; generic callers without those overrides retain their supplied values.
5. `propagateNominal()` subtracts the evolving bias states from the incoming raw specific force and angular rate. It predicts accelerometer bias toward its nonzero mean with per-axis time constants, and leaves the gyro/barometer nominal biases constant between measurement corrections.
6. `linearizeDynamics()` loads the exact PSDs into `Qc`, including the preserved receiver-oscillator channels. The existing full Van Loan discretizer propagates covariance and navigation/bias cross-covariances.
7. The existing Joseph measurement update and error injection can correct the IMU biases. No step reapplies a fixed upstream bias subtraction or resets an evolved bias to its initial value.

The generic navigation library remains reusable: scalar GM tau still works for existing callers; per-axis tau is an additional explicit option. A scalar and an axis vector cannot be supplied simultaneously. Generic callers without profile initial-bias overrides retain their own initial biases and zero-mean GM defaults.

## Exact parameter-to-implementation map

All vector entries below are X, Y, Z. Matrix indices are **zero based**. Error ordering remains `[r(3),v(3),theta(3),ba(3),bg(3),epsilon,d,bh]`. Noise ordering remains `[na(3),ng(3),wba(3),wbg(3),wepsilon,wd,wh]`.

| Supplied parameter | Exact supplied value | Active destination / role |
|---|---|---|
| `B_A0` | [−0.2134458564625659, 0.10562728357143532, 0.025344754712728346] m/s² | `accelerometer_bias.initial_bias`; nominal `accel_bias_m_s2`; also `mean_reversion_target` |
| `B_G0` | [−0.00015757995154609496, −3.8749138851560354e−05, −4.540623218510387e−05] rad/s | `gyroscope_bias.initial_bias`; nominal `gyro_bias_rad_s` |
| `Q_A` | [6.2128699544331315e−06, 4.682497229564144e−06, 8.656239113850053e−06] m²/s³ | `noise.accel_psd`; `Qc(0:2,0:2)` diagonal; mapped into velocity through `G` |
| `Q_G` | [8.585017184911433e−08, 1.8459421561297898e−07, 1.8072518736373158e−07] rad²/s | `noise.gyro_psd`; `Qc(3:5,3:5)` diagonal; mapped into attitude through `G` |
| `Q_BG` | [1.0145819295939582e−11, 3.3095684585050996e−11, 4.1039185420696204e−11] rad²/s³ | `noise.gyro_bias_psd`; `Qc(9:11,9:11)` diagonal; gyro error indices 12–14 |
| `Q_BA` | [9.278447305612582e−10, 1.3465088988031553e−09, 1.3190611983515626e−09] m²/s⁵ | `noise.accel_bias_psd`; `Qc(6:8,6:8)` diagonal; accel error indices 9–11 |
| `TAU_A` | [892.4332014244479, 423.46451157028105, 804.9798548684231] s | `accelerometer_bias.correlation_times_s`; nominal exponential and `F(9:11,9:11)` |
| `SIGMA_BA2` | [4.14019721659794e−07, 2.8509936657835755e−07, 5.309088460058046e−07] m²/s⁴ | `accelerometer_bias.stationary_variance`; q/tau consistency check; absent accel-bias initial SDs are set to √variance |
| `Q_H` | 0.0006543339135745086 m²/s | `noise.barometer_bias_psd`; `Qc(14,14)` mapped to error index 17 |
| `R_H` | 0.00028042025769192935 m² | `barometer.measurement_variance_m2`; scalar barometer update `R` when no observation override is supplied |
| `GYRO_BIAS_MODEL` | `random_walk` | `gyroscope_bias.model`; zero decay Jacobian, constant nominal bias prediction |
| `ACCEL_BIAS_MODEL` | `gauss_markov` | `accelerometer_bias.model`; nonzero-mean per-axis GM |
| `BARO_BIAS_MODEL` | `random_walk` | Existing barometer bias state/dynamics remain RW; no additional state needed |
| `TAU_G` | None | Not configured; RW does not use a correlation time |
| `SIGMA_BG2_LATENT` | None | Not configured; no stationary gyro variance is invented |
| `GRAVITY_REFERENCE` | 9.799999999999999 m/s² | Retained as provenance for `B_A0`; not substituted for the existing ECEF gravity model |
| `GYRO_MINUTE_VARIANCE` | [9.319104238134628e−10, 2.590395607055848e−09, 2.42615754060035e−09] rad²/s² | Diagnostics and startup log only; not used as latent bias variance or initial gyro covariance |
| `BARO_GM_ALTERNATIVE.tau_s` | 525.8741160957807 s | Diagnostics only, inactive |
| `BARO_GM_ALTERNATIVE.sigma2_m2` | 0.28251857229258315 m² | Diagnostics only, inactive |
| `BARO_GM_ALTERNATIVE.q_m2_s` | 0.0010744722497090019 m²/s | Diagnostics only, inactive |

The continuous-noise entries for receiver fractional frequency and drift remain `Qc(12,12)` and `Qc(13,13)`. The later 2026-11-23 [oscillator profile](OSCILLATOR_PARAMETERS.md) now supplies provisional values (1e-7)^2/30 and (1e-8)^2/30 respectively. These are independent assumptions, not parameters measured by the V5 sensor calibration.

The source preserves each decimal literal exactly as supplied. The compiler stores the nearest binary double; a 17-digit log may therefore display a final decimal digit differently. Fidelity tests compare against independently written expected literals with zero numerical tolerance. No precision was intentionally rounded away.

## Bias processes and covariance

The symbol `dba = ba − B_A0` below denotes displacement from the GM mean. It is distinct from the estimate-minus-truth bias error in the ESKF.

Accelerometer:

\[
\dot b_{a,i}=-(b_{a,i}-B_{A0,i})/\tau_i+w_{ba,i},\qquad
b_{a,i}^{-}=B_{A0,i}+e^{-\Delta t/\tau_i}(b_{a,i}^{+}-B_{A0,i}).
\]

\[
F_{ba,ba}=-\operatorname{diag}(1/\mathrm{TAU\_A}),\qquad
Q_{ba,d,i}=\mathrm{SIGMA\_BA2}_i[-\operatorname{expm1}(-2\Delta t/\tau_i)].
\]

Gyroscope:

\[
\dot b_g=w_{bg},\quad b_g^-=b_g^+,\quad F_{bg,bg}=0,\quad Q_{bg,d}=\operatorname{diag}(\mathrm{Q\_BG})\Delta t.
\]

Barometer:

\[
\dot b_h=w_h,\quad b_h^-=b_h^+,\quad Q_{h,d}=\mathrm{Q\_H}\Delta t,
\qquad z_h=h_{\mathrm{WGS84}}(r)+b_h+v_h,\quad \operatorname{var}(v_h)=\mathrm{R\_H}.
\]

The supplied GM values satisfy `Q_BA = 2*SIGMA_BA2/TAU_A` to double roundoff. Configuration validation checks this identity without replacing any supplied constant. The continuous `Q_BA` is what enters the existing full covariance discretizer; the standalone formulas above are tested against the resulting bias blocks and are **not added a second time**.

\[
L=GQ_cG^T,\qquad
\Phi=e^{F\Delta t},\qquad
Q_d=\int_0^{\Delta t}e^{Fs}L e^{F^Ts}ds,\qquad
P^-=\Phi P^+\Phi^T+Q_d.
\]

Van Loan computes this integral for the frozen midpoint linearization. The existing numerical substepping, gravity, Earth rotation, quaternion convention, Doppler sensitivities, oscillator model, measurement gates and Joseph/reset update are preserved.

`B_A0` is subtracted from raw specific force once through the evolving state; gravity remains in the corrected IMU vector and is handled once by the existing ECEF mechanization. `linx/liny/linz` are not used. `B_G0` is used exactly as supplied; no additional Earth-rate subtraction is applied to that calibration constant. Its interpretation as a physical bias, and the level/9.8 m/s² assumption used for the apparent acceleration offset, remain first-draft modeling assumptions.

## Initialization and interfaces

`SIGMA_BA2` supplies only absent accel-bias initial standard deviations. Existing explicit initial standard deviations or a full initial covariance are preserved. No gyro covariance is inferred from `GYRO_MINUTE_VARIANCE`. A full `P0` and initial-standard-deviation array are alternative APIs, as before: when supplying a full `P0`, leave/clear all initial SD optionals. The profile does not infer an absolute position, attitude, altitude datum, oscillator noise or barometer initial bias.

`HoneywellV5CsvInput` reads one row at a time and emits the existing `NavigationInputFrame`:

- It interprets the recorded axes as the current first-draft navigation body axes. No extra mounting rotation is invented.
- It reads `ax/ay/az` as m/s²; it does not use linear acceleration or subtract a fixed bias upstream.
- It converts `gx/gy/gz` from degrees/s to rad/s exactly once. The EKF receives SI measurements and subtracts the evolving gyro bias.
- Shared `ArduinoMicrosecondClock` reconstructs actual `t_us` time, handles the documented rollover and counts missing sequence IDs. Missing observations remain elapsed gaps.
- `baro_new == 0` produces no barometer observation. A flagged row produces one altitude observation, never independent pressure/relative/absolute updates.
- The existing barometer model requires WGS-84 ellipsoidal altitude. Supply `recorded_relative_altitude_zero_ellipsoidal_m` to declare the ellipsoidal height corresponding to the CSV's relative-altitude zero. The adapter adds that explicit datum to `relative_alt_m`. It does not reinterpret pressure-derived `abs_alt_m` as independent truth.
- Without that datum the adapter still supplies the IMU, counts fresh barometer rows without a datum and omits their updates. No fake reference height is inserted.
- PC receipt timestamps are not treated as synchronized SDR UTC. Playback starts at elapsed time zero; its externally supplied initial navigation state must use that same time origin.

The raw CSV does not contain the full independent navigation initialization and RF/orbit uncertainty inputs. It therefore cannot alone establish a real satellite-Doppler navigation solution. The CSV mode is an IMU/barometer producer; the existing frame API remains the integration boundary for chronologically merged Doppler/magnetic/live inputs.

## Executed validation

**Nine CTest suites / 81 named checks passed, zero failures**, 3.86 s on this workstation. This is a test-suite duration, not an embedded runtime benchmark.

The new `FirstDraftCalibration` suite contains 13 executed checks covering all exact constants; real EKF nominal bias initialization; preservation of unrelated initial covariance/settings; unequal-tau nonzero-mean GM and gyro/barometer RW dynamics; `F/G/Qc` ordering; analytic bias-block `Qd` at variable intervals including 1 ns; full covariance symmetry/PSD and navigation/bias cross-covariance; no double noise injection; gravity/rate correction; barometer R/sign; Doppler corrections of evolving IMU biases; streaming CSV conversion/freshness/rollover/gaps; missing-datum and invalid-clock behavior; and inconsistent-model rejection.

The existing complete-F finite-difference test was extended to unequal GM time constants and nonzero means. All existing navigation, Doppler, attitude, position, velocity, covariance, scheduling and offline-analysis suites passed. The older measured-statistics test was updated to recognize the newly authorized active V5 profile while retaining its unrelated reference/calibration guards.

The real 106,467-row recording was also streamed through the production CSV adapter. It recovered **5071.831568 s**, one rollover, two missing IDs, actual minimum/maximum intervals 0.039984/0.233288 s and mean 0.047638040012774 s. All 59,762 fresh barometer rows were recognized; without an independent ellipsoidal datum they were counted rather than converted to invented absolute altitude observations. The audit initializes no navigation state.

Evidence under `analysis/first_draft_integration_20261117/`:

- `startup.log`: exact active profile values.
- `startup_missing_configuration.log`: remaining unrelated prerequisites from guarded startup.
- `tests.log`: all test results, profile values and the **actual initialized EKF** bias states used in the synthetic integration tests.
- `real_recording_adapter_audit.log`: whole-record production-adapter timing/freshness audit.
- `build.log`: successful final incremental build.

The integration tests use the actual active sensor calibration and explicitly synthetic, test-only external navigation/oscillator/covariance fixtures. They are not a claimed real trajectory or a re-estimation from the recording. No independent orbit solution or actual satellite-Doppler navigation replay was manufactured.

## Remaining configuration and reproduction

The supplied IMU/barometer calibration is now active. The user subsequently selected `maximum_imu_hold_s = 0.25`: propagation accepts an IMU age of exactly 0.25 s and rejects anything older. This is an acquisition-gap policy, not a claim of dynamic accuracy during the gap.

The guarded normal application still returns exit 2 until the **unrelated** initial navigation state and remaining initial uncertainties are supplied. As of 2026-11-23, the oscillator profile supplies its two uncertainty entries and PSDs; 13 initial standard deviations remain external. Measurement acceptance additionally uses the existing gates, references, synchronized UTC and Doppler/orbit error budget. See OSCILLATOR_PARAMETERS.md; earlier execution logs remain historical snapshots.

PowerShell, from `C:\Users\tpfar\Desktop\Honeywell`:

```powershell
$project = Join-Path (Get-Location) 'iridium_pipeline\LEO_INS_EKF'
$env:Path = 'C:\msys64\ucrt64\bin;' + $env:Path
& "$project\deps\cmake-3.31.6-windows-x86_64\bin\cmake.exe" --build "$project\build" --parallel 2
& "$project\deps\cmake-3.31.6-windows-x86_64\bin\ctest.exe" --test-dir "$project\build" --output-on-failure -V
& "$project\build\leo_ins_ekf.exe"
& "$project\build\leo_ins_ekf.exe" --audit-v5-csv "$project\analysis\long_stationary_20261117\HoneywellV5_20261117_005329.csv"
# After supplying independent initial state/covariance/oscillator/hold settings:
& "$project\build\leo_ins_ekf.exe" --imu-csv "$project\analysis\long_stationary_20261117\HoneywellV5_20261117_005329.csv"
```

## Source changes

| File | Change |
|---|---|
| `config/HoneywellV5FirstDraft.h` | Exact constants, active configuration application, diagnostics/startup printing |
| `config/EKFParameters.example.h` | Activates the V5 profile; retains unrelated explicit settings; optional CSV height datum |
| `include/NavigationConfig.h` | Per-axis GM tau, nonzero mean target, initial bias overrides and optional stationary-variance metadata |
| `src/NavigationEKF.cpp` | Nonzero-mean per-axis prediction/Jacobian, consistency validation, actual bias initialization |
| `include/ArduinoClock.h` | Shared actual-time rollover/missing-ID clock |
| `include/HoneywellV5CsvInput.h`, `src/HoneywellV5CsvInput.cpp` | Minimal streaming CSV-to-existing-frame adapter |
| `src/main.cpp` | Active profile log, optional CSV playback and whole-record adapter audit |
| `tools/LongCalibration.h` | Reuses the same clock; offline fit formulas/results untouched |
| `tests/TestFirstDraftCalibration.cpp` | 13 exact-constant/model/integration checks |
| `tests/TestJacobians.cpp` | Extends independent finite differences to per-axis/nonzero-mean models |
| `tests/TestMeasuredParameters.cpp` | Updates the superseded unconfigured-profile expectation |
| `CMakeLists.txt`, `README.md`, `VALIDATION.md` | Build registration and current behavior/evidence documentation |
