# Confirmed-stationary Honeywell V5 calibration review

Analysis date: 2026-11-17. All numerical processing is C++; Python only renders the C++ result tables. The production navigation equations, noise configuration, old short-record analysis and SDR processing results were not changed.

## What the recording establishes

**The recording supports useful effective output-noise measurements. It does not identify a stable complete set of EKF bias-process parameters.** A longer duration and confirmed rest remove major ambiguities, but do not separate internal NDOF correction, filtering, thermal effects, quantization and stochastic physical bias. A fitted number is not automatically a validated sensor parameter.

The operator confirms pre-calibration, stationary operation throughout, fixed orientation, positive accelerometer Z upward and fixed physical barometer height. All 106,467 rows also report calibration 3/3/3/3, system status 5, self-test 15 and error 0. Fixed orientation is accepted; it is not inferred from the fused quaternion. X and Y are not assumed horizontal.

Source: `Honeywell_IMU_Group_Package_2026-11-17.zip/data/HoneywellV5_20261117_005329.csv`, copied byte-for-byte into this directory. The original archive is untouched. Extracted CSV SHA-256:

`27f8b3c23054b8a6242cc70b0fc437d3db03e052cc70ac9b23ecbb776fd292c5`

The complete observation span is **5071.831568 seconds = 84.53 minutes**. Native accelerometer, gyro and magnetic analyses use all 106,467 observations, including excursions. Barometer analyses use the 59,762 rows with `baro_new == 1`, avoiding repeated cached rows as independent observations. A software freshness flag is not proof of a separate physical conversion: 1,326 flagged updates have the same printed pressure/temperature pair as the preceding row. No pressure/temperature pair changes on a flag-zero row.

Nominal producer units are accelerometer m/s², gyro degrees/s converted to rad/s, magnetometer µT converted to T, pressure hPa converted to Pa, altitude m. This interpretation follows the supplied V5 source and recorded fields; the flashed sensor registers and effective sensor bandwidth were not independently read back during this recording.

## Actual clock, gaps and acquisition support

- `t_us` is unwrapped as a uint32 microsecond counter, subtracting the first unwrapped tick for elapsed time. Host receipt timestamps are retained only for auditing.
- One rollover: raw 4,294,963,340 → 36,044 µs, giving an actual interval of 40,000 µs, not a negative time jump. It occurs at elapsed 4181.967692 s.
- Missing sequence IDs: 23,499 and 23,500. The associated 0.120004-second gap remains in the timeline. Values are not fabricated for missing samples.
- Median interval is approximately 0.040000 s, mean approximately 0.047638 s, minimum 0.039984 s and maximum 0.233288 s. Periodic longer intervals are real acquisition gaps. The analysis does not replace them with 1/25 s.
- The models use each recorded observation time. The timestamps identify acquisition-loop timing; an unknown sensor-internal conversion delay or inter-channel read skew is not measured by this file.

`timing.csv` and `recording_diagnostics.json` preserve these checks. The native local FFT diagnostic uses 12,774 short windows from 4,260 nearly uniform runs, maximum 25 samples per run. It covers 106,466 of 106,467 IMU observations; the isolated final unsupported observation is still used in means, multiscale and model analyses. All time bins retain every observation in their channel without interpolation.

## Measurement model and conventions

Each output axis is compared with the candidate effective model

\[
y_i=m(t_i,T_i)+b(t_i)+\epsilon_i,
\qquad \epsilon_i\sim\mathcal N(0,R).
\]

Here `m` is an apparent constant plus candidate deterministic time/temperature terms. It includes a fixed gravity component for an accelerometer axis and is not automatically a calibrated physical bias. `R` is a native-observation independent-white variance component conditional on this simplified model. Quantized/correlated output is not assumed to be exactly Gaussian iid in reality; the diagnostics test that approximation.

Competing stochastic terms:

\[
\text{white only: }b=0;
\qquad
\text{random walk: }db=\sqrt{q_b}\,dW;
\qquad
\text{GM/OU: }db=-b\,dt/\tau+\sqrt{q_b}\,dW.
\]

For GM, with stationary variance A,

\[
A=\sigma_b^2=\frac{q_b\tau}{2},\quad
\phi=e^{-\Delta t/\tau},\quad
\operatorname{var}(b_{k+1}\mid b_k)=A(1-\phi^2).
\]

For RW the increment variance is `q_b * actual_dt`; there is no finite stationary variance or correlation time. Missing such quantities means undefined or unidentifiable, not zero.

Continuous noise convention matches `NavigationConfig.h`: `E[w(t)w(t')]=q δ(t−t')`. White measurement q units are (signal unit)²·s; bias-driving q units are (signal unit)²/s. The native FFT exports a one-sided PSD; the white-band q candidate is half its interior-bin level. This must not be confused with a PSD amplitude/noise density √q. Continuous/discrete conversions depend on the acquisition filter, a limitation also stated in the [Kalibr noise model documentation](https://github.com/ethz-asl/kalibr/wiki/IMU-Noise-Model).

The primary stochastic fit uses arithmetic observed-sample averages in actual 4-second windows to expose slow processes. A window average is **not** treated as a point observation at its center. For OU, its covariance is calculated from sums of `A exp(−|t_i−t_j|/τ)` over the actual observations. RW uses `q_b min(t_i−t_0,t_j−t_0)`. Independent-white contribution to a window mean is `R/n`. A correlated end-state/window-observation Kalman likelihood preserves the process/observation-noise cross covariance. Dense covariance tests verify these calculations.

Five deterministic alternatives are fitted: constant; linear time; DPS temperature proxy; linear time plus temperature; quadratic time plus temperature. Each is fitted with white-only, white+RW and white+GM: **165 primary fits** over 11 channels. BIC ranks these specified candidates; it does not prove that the winning model is true. There are also 198 sub-record fits, 22 rebin fits and three excursion-sensitivity fits.

## Effective white measurement PSD candidates

These are measured local output-spectrum levels, not separately identified intrinsic sensor electronics noise. The local band is approximately **3.125–9.375 Hz**, using 16-sample periodic-Hann windows wholly within near-uniform runs. Windows spanning acquisition gaps are rejected. PSD normalization uses window energy, a one-sided spectrum and the observed local median interval.

The intervals below are approximate 95% block-bootstrap intervals from 600 resamples of 60-second window groups, retaining short-scale dependence within each group. They describe sampling variation of this band statistic, conditional on its definition. They do not cover unknown bandwidth, aliasing, nonstationarity or future mounting/temperature changes.

| Quantity | Estimate | Conditional interval | Units |
|---|---:|---:|---|
| q_a,x | 4.26882e−6 | [4.02123e−6, 4.62029e−6] | (m/s²)²·s |
| q_a,y | 3.78442e−6 | [3.69717e−6, 3.88654e−6] | (m/s²)²·s |
| q_a,z | 9.58382e−6 | [9.41945e−6, 9.78199e−6] | (m/s²)²·s |
| q_g,x | 5.00488e−8 | [4.94315e−8, 5.05869e−8] | (rad/s)²·s |
| q_g,y | 1.05766e−7 | [1.03936e−7, 1.07325e−7] | (rad/s)²·s |
| q_g,z | 8.10257e−8 | [8.01713e−8, 8.19779e−8] | (rad/s)²·s |

X/Y acceleration and the gyro band are comparatively flat: lower/upper overlapping-subband power ratios are about 1.026, 1.014 and 1.018/1.043/1.033. Accelerometer Z's ratio is 1.310 and band log-slope −0.194, so extrapolation as globally white is less justified. These are **preliminary effective band estimates**, not production-approved continuous EKF settings.

For illustration of acquisition dependence, if every recorded noise sample were independent with variance `R=q_band/median_dt`, and then held across the next recorded interval, a diffusion-equivalent average is

\[
q_{\mathrm{ZOH,iid}}=R\frac{\sum_i\Delta t_i^2}{\sum_i\Delta t_i}.
\]

This gives accel [8.22037e−6, 7.28757e−6, 1.84553e−5] and gyro [9.63777e−8, 2.03671e−7, 1.56029e−7], about 1.926 times the local-band q values. **This is an alternative conditional hold-model calculation, not an automatic correction.** Unknown temporal correlation and acquisition filtering prevent choosing one universal mapping. Filling every gap with fictitious 25 Hz independent data would hide this difference.

## Stationary apparent means and variation

| Channel | Full-record apparent mean | Native sample SD | Units |
|---|---:|---:|---|
| accel X | −0.213445856 | 0.010869579 | m/s² |
| accel Y | +0.105627284 | 0.009906283 | m/s² |
| accel Z | +9.825344755 | 0.014744144 | m/s² |
| gyro X | −1.57579952e−4 | 1.14901089e−3 | rad/s |
| gyro Y | −3.87491389e−5 | 1.66496159e−3 | rad/s |
| gyro Z | −4.54062322e−5 | 1.49353359e−3 | rad/s |

These characterize the recorded outputs. Accelerometer X/Y include actual fixed tilt/gravity projection; positive Z upward does not determine those projections exactly. The gyro apparent mean can include residual sensor effects and Earth rotation projected onto unknown accurately surveyed sensor axes. Neither table is an independently established physical bias correction.

`subrecord_statistics.csv` supplies six segment means and SDs, and `drift.csv` provides actual-time 1-second means. No unjustified `SD/√106467` confidence interval is attached to a physical bias: correlations, deterministic drift, internal adaptation and missing independent attitude/reference input invalidate that interpretation. The exact descriptive full-record means need no sampling-confidence claim; their future/repeatability uncertainty is not established.

Accelerometer X/Y/Z contain 57/32/7 observations beyond six full-record SDs from their respective means. These are excursions in a confirmed stationary recording, not proof of motion or a specified hardware failure. Primary analyses retain them. `excursion_sensitivity.csv` shows the separate threshold-exclusion diagnostic with actual remaining timestamps and gap-aware spectra. The threshold is a sensitivity tool, not an automatic rejection rule or proof that points are invalid.

In that diagnostic, accelerometer X's local-band q changes from 4.26882e−6 to 4.00883e−6 (about −6.1%), but its slow-process q changes from 1.12715e−8 to 2.18594e−9 and tau from 28.13 to 81.90 s. The slow fit is much less robust than the local-band estimate. Y's local q becomes 3.71712e−6 and Z's 9.53152e−6. None replaces the primary all-observation estimate. Six-segment accel mean ranges are X [−0.215196, −0.210372], Y [0.103989, 0.106930], Z [9.824350, 9.827206] m/s²; these are empirical drift ranges, not confidence intervals for an absolute bias.

## Slow bias-process results and identifiability

Intervals for GM tau are approximate conditional profile-likelihood regions (Δnegative-log-likelihood ≤1.920729, evaluated on a finite logarithmic grid). Other interior GM intervals use a conditional observed Hessian with log-scale transformation. RW q at a zero-white-variance boundary uses direct q profiling with the white variance optimized subject to nonnegativity. These intervals condition on the chosen model and deterministic terms; residual/model failure means they are **not a coverage guarantee for physical sensor parameters**.

| Desired quantity | Full-record candidate and conditional interval | Assessment |
|---|---|---|
| q_ba,x | 1.12715e−8 [9.03244e−10, 1.40656e−7] (m/s²)²/s | Exploratory GM after linear-time + DPS-temperature terms; weak, strongly unstable decomposition. |
| tau_a,x | 28.1272 [6.82145, 126.941] s | Not a validated reusable correlation time. |
| sigma_ba,x² | 1.58518e−7 [6.14578e−8, 4.08865e−7] (m/s²)² | Conditional on that same GM decomposition. |
| q_ba,y | 1.05904e−9 [5.41255e−10, 2.07217e−9] (m/s²)²/s | Exploratory constant+GM; finite q precision does not validate tau or stationarity. |
| tau_a,y | 1978.28 [616.042, 96514.0] s | Only ~2.56 fitted correlation times observed; effectively very long correlation cannot be resolved reliably. |
| sigma_ba,y² | 1.04754e−6 [2.17229e−7, 5.05155e−6] (m/s²)² | Weak stationary-variance interpretation; requires stable GM assumptions absent here. |
| q_ba,z, tau_a,z, sigma_ba,z² | Not established | White+linear-time+temperature ranked best. A separate slow process is not required by BIC. |
| q_bg,x/y/z | Not established | White+constant ranked best on every gyro axis. No identifiable independent slow-bias component in the tested models. |
| tau_g,x/y/z | Not established | Best-GM profile regions span the numerical search approximately 0.004–506801 s, including fast-white-like and effectively unbounded regimes. |
| sigma_bg,x/y/z² | Not established | No validated stationary GM process to assign these variances to. |
| Effective altitude q_h | 2.78405e−4 [2.57813e−4, 3.01250e−4] m²/s | Exploratory RW+temperature; combined atmosphere+sensor error, not a separately calibrated barometer bias PSD. |

The full GM alternative for accelerometer Z is retained: q=1.76434e−8 [3.96983e−9, 7.84139e−8], tau=21.5512 [7.29435, 63.6734] s. Its finite conditional interval is **not evidence that GM should be selected**: its BIC is worse than the simpler white+deterministic model. All other GM alternatives, including their conditional variances, are in `parameter_estimates.csv` and `model_fits.csv`.

The model comparison is sensitive to deterministic assumptions:

- Accelerometer X: best GM BIC −13124.02 versus best white −13119.22 and best RW −13112.07. Constant+GM gives q≈1.55635e−9 and tau≈1183 s; adding time+temperature changes q to 1.12715e−8 and tau to 28.1 s. That large change rules out claiming a uniquely measured physical bias time scale.
- Accelerometer Y: constant+GM BIC −13547.89 versus best RW −13543.41. Linear-time+GM has almost the same BIC (−13547.58) but tau≈475 s instead of 1978 s. This near tie is further evidence of deterministic/stochastic confounding.
- Accelerometer Z: white+time+temperature BIC −12711.28 versus best GM −12709.09. This is modest preference, not proof of zero slow bias.
- Gyro X/Y/Z: best GM BIC exceeds best white by approximately 14.20/13.32/14.12. Rejected GM alternatives can trade a fast correlation against the white component, or tolerate enormous tau when the colored component is tiny.
- Altitude: best RW BIC −5595.54 versus best GM −5582.43. A finite GM optimum does not establish mean reversion; RW is preferred among these candidates.

Stability diagnostics prevent promotion:

- Accelerometer X sub-record fitted q and tau max/min ratios are about 190,697 and 218. Those ratios are inflated by near-zero/boundary fits in some segments; they indicate weak identification, not a literal measured five-order physical noise change. The full-record 1/4/8-second q ratio is 2.14.
- Accelerometer Y sub-record q/tau ratios are about 12,944/590; 1/4/8-second q ratio is 1.088. Similar q under rebinning does not rescue unstable tau and deterministic confounding.
- The altitude q varies by about 5.61 across six segments. Its maximum absolute standardized-innovation ACF over the first 20 four-second lags is 0.254. The simple RW model leaves substantial serial structure. Its full-record rebin q ratio is 1.217.
- Gyro Z innovations also retain correlation (maximum 0.0988). Failure to select a slow bias is not proof that every gyro sample is independent white Gaussian noise.

The quality rules in the C++ source flag numerical profile boundaries, fewer than ten fitted correlation times, residual ACF, segment instability, averaging sensitivity and deterministic confounding. The numerical thresholds are explicit diagnostic heuristics, not calibrated hypothesis-test probabilities. **No desired slow-bias model passed all quality requirements.** There is no defensible universal tau_g or tau_a vector to enter as a measured fact.

## Barometer: combined fixed-height error

The observed relative-altitude mean is −0.459593 m, SD 0.532843 m, range −1.506 to +1.342 m. These are changes against a pressure-derived reference at a fixed true physical height. They are not errors against an independently surveyed altitude datum.

The corresponding pressure mean is 98970.9261 Pa, SD 6.23920 Pa, range 98949.8–98983.2 Pa. Its exploratory RW+temperature q is 0.0381026 [0.0352843, 0.0412291] Pa²/s. Pressure and relative altitude are derived from the same sensor stream; they are not independent calibration evidence.

No separate native-white barometer q is reported: software-fresh rows have irregular/repeated conversion support, and the selected slow model pushes its independent-white term to a boundary. A zero fitted white component does not establish a noiseless barometer. The atmosphere/sensor decomposition, a stationary GM time constant, and an independent absolute height bias remain unidentified. A known site height would constrain the datum at that time; it would not separate weather drift from sensor drift throughout the recording.

## Quantization, filtering, temperature and fusion checks

- Acceleration steps are 0.01 m/s². Gyro register-scale steps are nominally 1/16 degree/s (0.00109083 rad/s), with three-decimal printed degree/s values producing slightly alternating intervals. There are only 11/16/15 distinct gyro-axis values in this file. Pressure printing steps are 0.1 Pa. Printed altitude resolution does not create independent physical pressure precision.
- Quantization is included in the effective error estimates. No automatic subtraction of Δ²/12 is made: that formula requires an approximately independent, uniformly distributed quantization error that is not established here. The coarse levels and Gaussian model mismatch are visible in the residual distributions.
- Native correlations, local spectral shape, discrepancies across averaging supports and cross-axis covariance are measured. The acquisition filter/alias transfer function and internal BNO correction bandwidth are not uniquely reconstructible from a single output stream. A GM component may approximate filtered/adapted output rather than an independent physical bias state.
- The temperature channel is **DPS310 die temperature**, range 23.748–24.397°C, not the BNO die temperature. Its decline and recovery provide a useful but narrow proxy. Native accel raw/linear-time-partial temperature correlations are approximately X −0.018/+0.054, Y +0.018/−0.019, Z +0.018/+0.043. Gyro correlations are similarly small. Small native correlations do not exclude association of tiny slow components after averaging. These are descriptive correlations, not independent-sample significance tests.
- Time/temperature fits and before/after-temperature-minimum hysteresis are provided. Similar DPS temperature at different times is not a controlled IMU thermal experiment. No physical temperature coefficient or causal separation from sensor adaptation is claimed.
- `fusion_consistency.csv` compares acceleration and recorded gravity, quaternion norm and internal orientation change. Quaternion/gravity are from the same internally fused sensor. Their differences are consistency diagnostics; they do not establish independent attitude error, prove physical rotation, or supply truth for physical accelerometer bias subtraction.
- Full three-axis native covariances and local cross-PSD candidates are retained in `cross_axis_covariances.csv`. Gyro local cross-axis correlations reach about 0.19 in magnitude; diagonal-only noise is an approximation. No independent magnetic-field or attitude truth is supplied. Magnetic fits are supplementary effective-output diagnostics, not a hard/soft-iron calibration.

The multiscale diagnostic uses actual occupied windows from 0.08 through 655.36 s. It computes half the mean squared difference of adjacent occupied-window means, alongside exact iid averaging weights and pair counts. At long scales there are very few independent intervals. This is labeled **Allan-style**, not the conventional uniformly sampled overlapping Allan estimator. The standard estimator's uniform sampling requirements are described in the [MathWorks Allan-variance example](https://www.mathworks.com/help/nav/ug/inertial-sensor-noise-analysis-using-allan-variance.html). No unsupported Allan minimum is converted into a unique GM tau or physical bias PSD.

## Machine-readable result and navigation compatibility

- `parameter_estimates.csv`: one row per desired quantity/alternative with estimate, units, lower/upper uncertainty, model, method, quality, limitations and `production_applied=0`. Blank cells mean unavailable/undefined; see the limitations field.
- `calibration.json`: structured result with source identity, conditional intervals, model/quality and explicit `production_approved:false`; approved EKF fields remain null.
- `HoneywellV5Calibration.h`: generated C++ result. Include it and call `leo::honeywellV5Calibration()`. It returns the typed `CalibrationBundle` defined in `include/CalibrationBundle.h`, with per-axis candidates and an intentionally unconfigured `EKFConfiguration`.
- The real generated header is separately compiled and checked against the existing configuration API. It is not merely a JSON document with a claimed compatibility label. The existing navigation program has not acquired a new automatic JSON loader or approval path.

The EKF currently represents diagonal continuous process-noise vectors and one scalar GM tau per three-axis sensor. Independent axis fits and measured correlations do not map automatically onto that contract. It also requires a verified sensor-to-body mapping and an acquisition/hold convention. None is silently inferred from these results.

Still missing or not established: validated stable slow-bias PSD/tau/variance vectors; independent absolute acceleration/gyro bias and repeatability; actual sensor filter/alias response and conversion timing; verified mounting; independent barometric datum and atmospheric reference; initial navigation state/covariance; SDR oscillator/frequency-process noise. The latter navigation/radio quantities cannot be obtained from a stationary IMU/barometer CSV.

## Files and plots

The `plots/` folder contains:

1. `01_drift_and_temperature.png`: slow observed variability during confirmed rest, alongside the DPS proxy.
2. `02_actual_time_autocorrelation.png`: raw and deterministic-residual correlations at actual elapsed lags.
3. `03_multiscale_averaging.png`: averaging-time dependence and conditional white reference.
4. `04_output_spectra.png`: separate native local and 1-second-window-statistic PSDs. The latter are not relabeled native sensor spectra.
5. `05_model_innovations.png`: selected model residual time series.
6. `06_model_predictions.png`: observed and one-step-predicted 4-second averages.
7. `07_GM_tau_profiles.png`: whether GM tau is constrained or effectively flat/unbounded.
8. `08_temperature_hysteresis.png`: matched-temperature descriptive comparison before/after the temperature minimum.
9. `09_bias_model_stability.png`: segment and averaging-support sensitivity.
10. `10_clock_and_internal_fusion.png`: actual timing, rollover/gaps and internal fusion consistency.
11. `11_innovation_distributions.png`: model residual shape against a standard Gaussian reference.
12. `12_local_white_band_stability.png`: temporal stability and excursion sensitivity of local-band noise.

`model_fits.csv`, `tau_profiles.csv`, `subrecord_fits.csv`, `rebin_fits.csv` and `model_residuals.csv` retain the underlying model comparisons. `spectra.csv`, `multiscale_averaging.csv`, `autocorrelation.csv`, `temperature_associations.csv`, `temperature_hysteresis.csv`, `channel_statistics.csv`, `subrecord_statistics.csv`, `white_noise_by_minute.csv` and `excursion_sensitivity.csv` retain diagnostic statistics. No fitted model fabricates additional data or removes points from the primary result.

## Reproduce on this workstation

From `C:\Users\tpfar\Desktop\Honeywell`, after the existing CMake configuration described in the project README:

```powershell
$project = Join-Path (Get-Location) 'iridium_pipeline\LEO_INS_EKF'
$result = Join-Path $project 'analysis\long_stationary_20261117'
$env:Path = 'C:\msys64\ucrt64\bin;' + $env:Path
& "$project\deps\cmake-3.31.6-windows-x86_64\bin\cmake.exe" --build "$project\build" --parallel 2
& "$project\deps\cmake-3.31.6-windows-x86_64\bin\ctest.exe" --test-dir "$project\build" --output-on-failure -V
& "$project\build\calibrate_stationary_v5.exe" "$result\HoneywellV5_20261117_005329.csv" $result '27f8b3c23054b8a6242cc70b0fc437d3db03e052cc70ac9b23ecbb776fd292c5'
$env:MPLCONFIGDIR = Join-Path $result 'matplotlib-cache'
& .\.venv-plot\Scripts\python.exe "$project\tools\plot_long_calibration.py" $result
& 'C:\msys64\ucrt64\bin\g++.exe' -std=c++17 -O2 -Wall -Wextra -Wpedantic `
    "-I$project\include" "-I$project\deps\eigen-3.4.0" "-I$result" `
    "$project\tests\CheckCalibrationExport.cpp" -o "$result\check_calibration_export.exe"
& "$result\check_calibration_export.exe"
```

The analyzer overwrites its own diagnostic outputs in the specified result folder. Keep source CSV names distinct from output filenames. It does not modify production configuration. The source CSV hash is verified independently before supplying it as the provenance argument.

Eight CTest suites / 68 named checks passed, including exact averaged OU/RW likelihood comparisons with dense covariance, actual rollover/gap handling, known-process recovery, RW boundary uncertainty and separation of candidates from deployment configuration. Synthetic tests verify implementation equations, not real-sensor model truth. Logs and the generated-header compatibility check are retained in this directory.
