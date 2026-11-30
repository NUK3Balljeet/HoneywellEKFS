# Read this first: fitted variables from the actual recording

Analysis date: 2026-11-16. These are **finite-record estimates and conditional
model fits**, not a claim that the recording was long. No rows were repeated,
no gaps were filled, and no deployment EKF configuration was changed.

## Input and executed verification

- Source: `C:\Users\tpfar\Downloads\Honeywell_Handoff.zip`, entry
  `data/Honeywell_Static_RAW_20261112_223142.csv`.
- Unchanged extracted input: `stationary_input.csv`, SHA-256
  `2B94ECDE804EECBADC68C9B203E535AAF8CB8B20CC4D568A9AAA437661DFDDE9`.
- Actual duration: **116.40224 seconds**, 2444 rows. Gyro fits use 2439 rows with
  `cal_gyro=3`; accel/magnetic data retain their uncalibrated status.
- Fresh observations: pressure 1359, finite relative altitude 1340.
- All computations were performed by the C++ analyzer. Python only plotted CSVs.
- Seven CTest suites executed successfully: **59 named checks, zero failures**.
  New tests verify PSD normalization, gap exclusion, likelihood against dense
  covariance, recovery of known synthetic OU/RW parameters and spike sensitivity.
- All three output PNGs were opened and visually reviewed.

## 1. Preliminary white measurement-noise candidates

These q values use the EKF convention `E[n(t)n(t')]=q delta(t-t')`. They are
**logger-equivalent band estimates**, not independently calibrated intrinsic
continuous sensor PSDs. Band/filter/aliasing assumptions still apply.

| Parameter | Axis | q estimate | Conditional bootstrap range |
|---|---|---:|---:|
| Accelerometer q_a | x | 4.49920e-6 | 4.13437e-6 to 4.90168e-6 |
| Accelerometer q_a | y | 5.88759e-6 | 5.34394e-6 to 6.45977e-6 |
| Accelerometer q_a | z | 8.31136e-6 | 7.63269e-6 to 8.98168e-6 |
| Gyroscope q_g | x | 6.58402e-8 | 6.02698e-8 to 7.10474e-8 |
| Gyroscope q_g | y | 1.29257e-7 | 1.17436e-7 to 1.39200e-7 |
| Gyroscope q_g | z | 9.50115e-8 | 8.67524e-8 to 1.03545e-7 |

Units: q_a is `(m/s^2)^2*s`; q_g is `(rad/s)^2*s`.
The ranges describe run-block resampling uncertainty conditional on the analysis,
not total calibration/model uncertainty. Full precision and sqrt(q) noise-density
values are in `sensor_noise_estimates.csv`.

Method: 16-sample periodic Hann windows, 8-sample hop, no windows crossing gaps.
The candidate average uses approximately 3.125-9.375 Hz. The gyro spectra are
fairly flat in that band. The accelerometer z spectrum has a noticeable peak;
changing to the lower/upper sub-band gives 9.54047e-6 versus 7.09353e-6, a material
model/band sensitivity beyond the tabulated resampling range.

Magnetic logger-equivalent q estimates are x=1.04038e-14, y=6.91792e-15,
z=1.48755e-14 T^2*s. Their frequency dependence is stronger; these are diagnostics,
not additional process-noise states or a magnetic calibration. The existing
measured full magnetic sample covariance remains a separate quantity.

## 2. What the attempted bias fits actually found

The analyzer fits white-only, white+Gauss-Markov, and white+random-walk alternatives
at the actual timestamps. It repeats them with and without a fitted linear trend.
For GM, `q_b=2*A/tau`, with A the fitted stationary colored variance. These are
fits to recorded fluctuations, not proof that the colored component is hardware bias.

- **Accelerometer:** none of the detrended GM fits is preferred to white noise
  under BIC. All three random-walk fits have optimum driving intensity zero.
  This is a likelihood boundary, NOT a measurement proving no long-term drift.
  Accelerometer x/y GM profiles are flat across the full numerical tau search;
  their displayed point tau=0.004 s is arbitrary/unidentified, not usable calibration.
- **Gyro x:** conditional GM tau=0.144637 s, A=1.72194e-7 (rad/s)^2,
  q_bg=2.38105e-6 (rad/s)^2/s. Approximate tau profile range: 0.0683-0.306 s.
- **Gyro z:** conditional GM tau=0.148198 s, A=3.09135e-7 (rad/s)^2,
  q_bg=4.17191e-6 (rad/s)^2/s. Approximate tau profile range: 0.0813-0.277 s.
  These short correlations may be filtering/sample-output effects, not the slow
  gyro-bias state. They were not installed as bias parameters.
- **Gyro y:** GM is not preferred to white noise. Its fast point fit is not an
  established bias time constant. All three gyro random-walk fits have zero at
  the optimum; again, that does not establish zero real long-term bias variation.
- Magnetic fits show colored fluctuations, but some leave significant residual
  correlation and magnetic calibration flags were zero. See all point estimates
  and diagnostics rather than interpreting them as known sensor biases.

The complete alternatives, including unsupported point estimates, are retained
in `bias_model_fits.csv`. GM and RW results are alternative models; never add
their driving intensities together. Per-axis GM fits also do not automatically
map to the current one-correlation-time-per-sensor bias configuration.

## 3. Barometer: quantified sensitivity, not one universal q_h

The primary fits retain every fresh finite measurement. The pressure/height plot
shows abrupt excursions and drift. A separate diagnostic flags large local
interpolation residuals at 10 robust standard deviations. It flags seven rows
per barometric channel (including affected neighbors), without modifying primary data.

For relative altitude with a fitted linear trend:

| Fitted quantity | Full data: 1340 observations | Diagnostic subset: 1333 observations |
|---|---:|---:|
| GM time constant | 0.875779 s | 24.5841 s |
| GM driving intensity | 0.0292285 m^2/s | 0.00116150 m^2/s |
| Random-walk driving intensity | 0.0118539 m^2/s | 0.00112885 m^2/s |
| White observation variance within GM model | 0.000371316 m^2 | 0.000376885 m^2 |

Without removing a fitted trend, the diagnostic subset gives GM tau about
184.589 s, longer than the record. That large dependence on trend/outlier choices
prevents treating a single tau or driving q as established hardware calibration.
Innovations also retain autocorrelation. The white component variance alone must
not replace the total measurement error while ignoring the correlated component.

Pressure has matching behavior (altitude is calculated from pressure, not an
independent second sensor). The full detrended pressure fit is tau=0.940051 s,
q_GM=3.69110 Pa^2/s; the diagnostic subset gives tau=26.4647 s,
q_GM=0.150535 Pa^2/s. See `barometer_sensitivity.csv` for both trend choices.
Atmospheric changes, filtering and sensor effects are not independently separated.
The existing EKF barometer bias is RW; the fitted GM alternative cannot be inserted
as a time constant without changing that model, which was not done.

## 4. Quantities this recording does not establish

No estimate is supplied for SDR oscillator frequency/drift driving PSDs, absolute
accelerometer bias, Earth-rate-corrected gyro bias without known capture pose,
absolute barometer bias/ellipsoidal datum, or magnetic hard/soft-iron calibration.
These missing quantities are explicitly listed in `unavailable_parameters.csv`.
The fitted bias-process numbers above do not remove those limitations.

## Files to review

- `sensor_noise_estimates.csv`: concise per-channel estimates, ranges and flags.
- `bias_model_fits.csv`: all 66 model/trend alternatives.
- `welch_spectra.csv`, `noise_spectra.png`: actual short-window spectra.
- `tau_profiles.csv`, `gm_tau_profiles.png`: parameter-identifiability diagnostics.
- `fitted_series.csv`, `barometer_fit.png`: observed values and conditional fits.
- `barometer_sensitivity.csv`: explicitly labeled spike-screen sensitivity.
- `NOISE_FIT_REPORT.md`: generated method details and numerical tables.

Reproduce from the workspace root (UCRT64 runtime directory on PATH):

```powershell
& '.\iridium_pipeline\LEO_INS_EKF\build\estimate_sensor_noise.exe' `
  '.\iridium_pipeline\LEO_INS_EKF\analysis\static_noise_fit\stationary_input.csv' `
  '.\iridium_pipeline\LEO_INS_EKF\analysis\static_noise_fit' --overwrite
& '.\.venv-plot\Scripts\python.exe' `
  'iridium_pipeline/LEO_INS_EKF/tools/plot_noise_analysis.py' `
  'iridium_pipeline/LEO_INS_EKF/analysis/static_noise_fit'
```

`--overwrite` regenerates analyzer outputs only; it does not change the input or
EKF deployment parameters. Without it, existing analyzer outputs are refused.
