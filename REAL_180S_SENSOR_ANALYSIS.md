# Stage 8.3 — actual sensor recording analysis

2026-11-16, America/Chicago. **Diagnostic analysis complete; calibrated navigation replay remains blocked.** The exact requested recording was found at the project root. All original samples are retained, with no trimming, interpolation, deduplication, clock repair, calibration correction or EKF injection. The operator confirms an intended 180-second stationary collection, uncertain start/stop timing, and approximate Minneapolis latitude 45° N; physical rest and elevation are unverified.

Final outputs: **[docs/stage83_v2](docs/stage83_v2)**. `stage83_v1` preserves the initial analysis; v2 adds the magnetic-direction/candidate plot. The file name/report title retain the requested “180S” identifier, but **the actual file spans 260.996 seconds**. This report analyzes all of it.

## 1. Exact file, duration and integrity

| Property | Measured/file evidence |
|---|---|
| Filename | `HoneywellDashboard_20261116_005830.csv` |
| Size | 316,100 bytes |
| SHA256 | `626ed0c7277290198f793a51978b5d2134ea74c6878d16b8325c8633c9f5fd3a` |
| Shape | 2,183 data rows, 23 fields, one header |
| Recorded Arduino range | 490,723–751,719 ms since boot as labelled by firmware |
| Span | 260,996 ms / 260.996 s; 80.996 s longer than intended |
| Endpoint-average logging rate | 2,182 / 260.996 = 8.360281 Hz |
| Creation / last-write UTC | 2026-11-16 06:58:30 / 07:02:51 (filesystem metadata, rounded to seconds here) |
| Corresponding Central time | 00:58:30 / 01:02:51 CST, consistent with a roughly 261 s open recording |
| CSV integrity | No wrong-width/nonnumeric rows, nonfinite fields, invalid calibration codes or exact duplicate full records |
| Clock anomalies | No non-increasing timestamps, resets/wraps or obvious missing-cadence gaps in recorded rows |

Fields, in source order:

```text
time_ms, ax, ay, az, linear_x, linear_y, linear_z,
gx, gy, gz, mx, my, mz, heading_deg, roll_deg, pitch_deg,
pressure_hpa, temperature_c, relative_alt_m,
cal_sys, cal_gyro, cal_accel, cal_mag
```

The filename encodes host time when Record opens the file. Reviewed `honeywell_dashboard_v3.py` writes accepted samples until Stop closes it; it has no 180-second auto-stop. File creation/last-write span agrees with device span, so the evidence favors a longer recording window rather than an isolated Arduino timestamp jump. Exact button-click times, host receipt timestamps, GUI queue backlog and synchronized wall-clock markers were not recorded. Filesystem times can be changed by copying/synchronization and are corroboration, not traceable acquisition epochs. No specific operator action, buffering cause or oscillator error is proven. All 2,183 samples are used.

The dashboard has already filtered serial input and can silently evict queued events. It blanks invalid barometer values and omits original rejected lines. Therefore an intact CSV does **not** prove zero wire corruption, queue loss or communication failures. The earlier screenshot's two lifetime Bad baro events cannot be assigned to this file: **this file has zero missing/out-of-screen barometer rows**. No raw serial or per-record diagnostics were supplied alongside it.

## 2. Statistics in nominal producer/dashboard units

Sample standard deviations use N−1; variances are their squares. Linear drift is an ordinary least-squares slope over recorded elapsed time, in native units per minute. These describe the logged output, not calibrated physical bias or independent sample uncertainty. Full precision, variances, first/last-30-second changes, detrended scatter, unique counts and exploratory outliers are in [sensor_statistics.csv](docs/stage83_v2/sensor_statistics.csv) and [analysis.json](docs/stage83_v2/analysis.json).

| Field | Nominal unit | Mean | Sample SD | Min | Max | Linear drift / min |
|---|---|---:|---:|---:|---:|---:|
| ax | m/s² | -0.08005039 | 0.01039315 | -0.12 | -0.05 | 4.626376e-05 |
| ay | m/s² | -0.4993633 | 0.01132421 | -0.54 | -0.46 | 0.0001605508 |
| az | m/s² | 9.622891 | 0.01430743 | 9.58 | 9.67 | -0.0001604225 |
| accel_norm | m/s² | 9.636183 | 0.01429236 | 9.592351 | 9.683171 | -0.0001686371 |
| gx | deg/s | -0.01102268 | 0.06401549 | -0.1875 | 0.25 | -0.0002203341 |
| gy | deg/s | 0.0006012368 | 0.09425751 | -0.3125 | 0.375 | 0.0002619108 |
| gz | deg/s | 0.002691251 | 0.08590217 | -0.25 | 0.25 | -9.26163e-05 |
| gyro_norm | deg/s | 0.1306081 | 0.05851924 | 0 | 0.3952847 | 0.0005938392 |
| mx | µT | 8.833601 | 0.4980452 | 6.875 | 10.5625 | -0.05810343 |
| my | µT | 10.51998 | 0.3757364 | 9 | 11.875 | 0.05141617 |
| mz | µT | -49.88353 | 0.8162385 | -52.0625 | -47.0625 | -0.3421751 |
| mag_norm | µT | 51.74431 | 0.8065642 | 49.06381 | 53.98108 | 0.3303549 |
| pressure_hpa | hPa | 993.549 | 0.03633698 | 993.4884 | 993.6057 | -0.02859623 |
| temperature_c | °C | 23.41187 | 0.009728106 | 23.3863 | 23.4446 | -0.005601689 |

## 3. Accelerometer — gravity response, stability and motion

Mean vector is **(−0.080050, −0.499363, 9.622891) m/s²** in nominal sensor axes. Mean per-row magnitude is **9.636183 m/s²**, sample SD **0.014292 m/s²**, range **9.592351–9.683171**. Magnitude drift is only **−0.000169 m/s²/min**; last-30-second mean minus first-30-second mean is **−0.000775 m/s²**. Individual component SDs are 0.01039, 0.01132 and 0.01431 m/s². Tilt, mounting and calibration are confounded with component means, so the nonzero x/y means are not identified biases.

Using the operator's approximate 45° N latitude, an illustrative sea-level normal-gravity formula gives **9.806200 m/s²**. The expression `9.780327*(1+0.0053024*sin(latitude)^2−0.0000058*sin(2*latitude)^2)` is documented in this [NASA-hosted technical paper](https://ntrs.nasa.gov/api/citations/20060028164/downloads/20060028164.pdf). This is a preliminary comparison, not a surveyed gravity measurement or a change to the filter's existing central-gravity model. Elevation and local gravity anomaly are unknown; no elevation is inferred from the invalid derived altitude.

The measured mean norm is **0.170016 m/s² (1.7338%) below that illustrative reference**. It is a substantial calibration/interpretation discrepancy relative to within-run scatter, not a calibrated accelerometer bias estimate. Unknown scale/internal calibration, pose-dependent effects and actual motion cannot be separated from one unverified static pose. No confidence interval is formed by assuming 2,183 independent observations.

Saved ENOCH source requests `VECTOR_ACCELEROMETER` separately from `VECTOR_LINEARACCEL`; the former includes gravity response and is the intended specific-force candidate, not raw ADC counts. Observed gravity-scale acceleration and mean linear-vector norm **0.158604 m/s²** support that distinction. NDOF vectors may already be internally calibrated; source/build/register correspondence and correction provenance remain unverified, so no double calibration is applied.

The trace is broadly quiet and quantized (8/9/10 unique x/y/z values), with no large excursions under the existing diagnostic motion heuristic. Exploratory spectra show a z/norm feature near **3.33 nominal Hz** and negative adjacent-lag z correlation; this could reflect vibration, aliasing, filtering, quantization or scheduling. Without verified sampling/filter behavior and an independent vibration reference it is **not an identified physical vibration frequency**.

![Accelerometer components and norms](docs/stage83_v2/acceleration.png)

## 4. Gyroscope — apparent offsets, not calibrated bias

Apparent stationary-candidate mean angular rate is **(−0.0110227, 0.00060124, 0.00269125) deg/s**. Under the documented nominal deg/s interpretation, multiplication by π/180 gives **(−1.92382e−4, 1.04936e−5, 4.69712e−5) rad/s**. This is a mathematical SI conversion; it does not verify hardware scale, axis mapping or mounting.

Per-axis SDs are **(0.064015, 0.094258, 0.085902) deg/s**; variances **(0.00409798, 0.00888448, 0.00737918) (deg/s)²**. Corresponding drifts are approximately **(−0.000220, +0.000262, −0.000093) deg/s/min**. Gyro norm mean is 0.130608 deg/s, maximum 0.395285 deg/s. Quantization is evident (8/12/9 unique component values and nominal 0.0625 deg/s steps).

A descriptive `|value−mean| > 4 sample SD` screen flags two gx samples; none on gy/gz. This is an exploratory outlier label, not a Gaussian significance claim or gate. No samples are removed. Low rates support a **candidate** stationary interval, but small motion/vibration cannot be excluded. Internal gyro 3/3 is not an independent reference. Genuine bias needs verified scale, actual rest, mounting/attitude and subtraction of body-projected Earth rotation with uncertainty; no Earth-rate correction is made.

![Gyro components and norm](docs/stage83_v2/gyroscope.png)

## 5. Magnetometer and fused orientation

Mean field vector is **(8.833601, 10.519984, −49.883532) µT**, nominal magnitude mean **51.744314 µT**, SD **0.806564 µT**, range **49.063814–53.981080 µT**. Norm trend is **+0.330355 µT/min**; last-30 versus first-30 mean increases **0.759065 µT**. The z trend is −0.342175 µT/min. This is measurable drift in the logged field; no independent local field/reference/environment data distinguish interference, sensor drift or small physical orientation changes.

Field direction deviation from its full-record mean averages **0.6127°**, reaches **2.2986°** and is not a true-heading error. Magnetometer calibration stays **0/3**. No hard/soft-iron parameters, declination or sensor-to-body rotation can be recovered reliably from this single near-static field cluster. A plausible field norm alone does not validate magnetic heading or rule out interference.

Fused **heading=0.0625°, roll=2.9375°, pitch=−0.4375° in every row**, with zero logged scatter despite varying raw-vector channels. This establishes frozen/quantized **recorded fused outputs**, not a proven root cause. Stillness plus fusion status, stale output, firmware or configuration could contribute; a controlled rotation is needed to discriminate. These outputs are excluded as independent measurements and are not used to validate gyro motion, tilt, heading accuracy or covariance.

![Magnetic components and norm](docs/stage83_v2/magnetic_field.png)
![Direction changes and candidate interval](docs/stage83_v2/direction_and_candidates.png)
![Constant fused output](docs/stage83_v2/fused_orientation.png)

## 6. Barometer, temperature and suspicious altitude reference

All stored pressure and temperature values are finite and pass the existing dashboard plausibility screen; there are **zero stored invalid/blank readings**. Nominal pressure mean **993.549001 hPa**, SD **0.036337 hPa = 3.6337 Pa**, range **993.4884–993.6057 hPa**. Linear trend **−0.028596 hPa/min = −2.8596 Pa/min**; actual final-minus-first **−0.0959 hPa = −9.59 Pa**. Last-30 versus first-30 means differ by **−0.101279 hPa**. Scatter includes substantial slow variation; linearly detrended SD is **0.005401 hPa = 0.5401 Pa**, not an independently calibrated white measurement-noise SD.

Temperature mean **23.411867 °C**, SD **0.009728 °C**, range **23.3863–23.4446 °C**, trend **−0.005602 °C/min**. The data cannot distinguish ambient weather/drafts, actual height changes, thermal effects or sensor compensation drift. Die temperature is not independently measured ambient temperature. No thermal bias correction is fitted.

Recorded `relative_alt_m` is **2764.5820–2765.5148 m**, an unvalidated derived quantity. Inverting the saved ENOCH equation

```text
h = 44330 * (1 - (p / p_reference)^0.1903)
p_reference = p / (1 - h / 44330)^(1/0.1903)
```

gives an almost constant implied reference **1393.699766 hPa**, SD **0.000143 hPa** (rounding/float effects). That reference is far outside the dashboard's accepted pressure screen. ENOCH latches its first positive pressure as the baseline without a plausibility/settling/uncertainty test; the dashboard subsequently screens current pressure/temperature, **not the baseline**. A bad positive startup pressure being latched is therefore a specific, source-supported hypothesis, not an observed startup event. Firmware/build identity still relies on operator provenance, not a recorded hash.

Do not interpret this altitude as absolute height or corrected relative displacement. Pressure remains diagnostically useful, but baseline validity/covariance and independent datum are missing. Derived altitude is not a second independent observation of the same pressure.

![Pressure, temperature and unvalidated altitude](docs/stage83_v2/pressure_temperature.png)

## 7. Timing, calibration and candidate stationary interval

All 2,182 adjacent intervals are **117–122 ms**, mean **119.613199 ms**, median **120 ms**, sample SD **0.723465 ms**, coefficient of variation about **0.605%**. Counts: 117 ms×2, 118×142, 119×717, 120×1159, 121×161, 122×1. Reciprocal median is 8.3333 Hz; endpoint-average rate is 8.3603 Hz. Neither is sensor conversion ODR.

Saved firmware timestamps `millis()` **before sequential sensor reads**, then serializes data/periodic diagnostics and delays 100 ms. The roughly 119.6 ms loop is consistent with that work plus delay, rather than a precise 10 Hz scheduler. Periodic diagnostic work may affect cadence, but messages were discarded by the dashboard CSV and no causal latency attribution is possible. Host receipt/buffering latency is unmeasured. No clock correction or cross-sensor synchronization is manufactured.

There are no logged intervals >1.5×median and no exact repeated complete rows. Adjacent identical vectors occur **25 accelerometer, 103 linear-accel, 17 gyro and 14 magnetic** pairs among 2,182 comparisons. Identical quantized values can be genuine; changing values do not prove freshness. DPS background values may be cached by the firmware when availability checks fail, but this CSV has no per-pair new-conversion flag. A common loop timestamp does not prove simultaneous independent accel/gyro/mag/pressure observations.

All 2,183 rows have **system 0, gyro 3, accel 0, mag 0**, with no transitions or invalid codes. Mode is not a CSV column; the operator/earlier screenshot reports **12 (NDOF)**, and saved source defaults to that mode. There is no saved DIAG_MODE/status/error history for this exact interval. This file is not the Stage 8.1 HWA1 acquisition protocol; do not apply its sequence/CRC/freshness guarantees to V3.

Using the existing Stage 8 *diagnostic* heuristic (`|norm(accel)−9.80665|≤1.2`, gyro norm≤3 deg/s, linear norm≤1.5 m/s²), **all rows form one candidate interval 0–260.996 s**. These broad historical thresholds are not newly tuned to truth and are not SensorContract gates. The quiet traces support absence of large measured motion, not verified physical rest. The operator confirms intent to be stationary but no independent motion reference. No smaller interval is promoted as calibrated rest.

![Sampling interval diagnostics](docs/stage83_v2/sampling.png)
![Calibration status](docs/stage83_v2/calibration.png)

## 8. Noise and stability diagnostics — limits

Histograms show quantized accelerometer/gyro/magnetic channels; no Gaussian noise model is certified. Sample-index autocorrelation is computed on demeaned finite logged values, using the full-record lag-zero normalization; plots extend to 80 logged-sample lags. It is not a sensor conversion-time correlation. Adjacent correlation is about −0.144 for accel norm, 0.038/0.021/0.062 for gyro axes, **0.997 for pressure**, 0.778 for temperature and 0.476 for mz. Strong slow pressure/temperature/magnetic variation makes IID mean-error formulas inappropriate; raw ACF also contains trend.

Exploratory **logged-output Welch PSD** uses mean logged spacing (8.360281 nominal Hz), 256-point Hann windows, 50% overlap, segment linear detrending, density scaling and no interpolation. The software permits this only for ≥256 samples, increasing finite timestamps and maximum interval deviation ≤2.5% of the median; this is a declared descriptive-plot criterion, **not** physical timing admission or calibration. The actual logged grid meets it. Segment length is about 30.6 nominal seconds, frequency-bin spacing about 0.0327 nominal Hz, Nyquist about 4.18 nominal Hz. Aliasing above this band, unknown hardware filters, actual conversions, clock scale and possible cached outputs remain unresolved. No peak is certified as physical vibration, and spectra are not converted into EKF noise densities or nuisance parameters.

Thirty-second block means with ±sample SD show stable acceleration/gyro averages relative to their scatter, increasing magnetic norm and falling pressure; the final block is only about 21 s and is labelled separately. Descriptive slope and detrended SD do not identify bias random walk, temperature dependence or calibrated stability.

**Allan deviation is not calculated**: per-sensor conversion identity/freshness and physical interval support are unverified. Approximately regular loop timestamps alone do not satisfy its assumptions. No empirical covariance is shrunk, no filter gate loosened and no parameter tuned with ground truth.

![Histograms](docs/stage83_v2/histograms.png)
![Sample-index autocorrelation](docs/stage83_v2/autocorrelation.png)
![Exploratory spectra](docs/stage83_v2/psd_exploratory.png)
![Block stability](docs/stage83_v2/stability.png)

## 9. EKF readiness decision

Reviewed REAL_SENSOR_INTEGRATION.md, HARDWARE_ACQUISITION.md, HARDWARE_READINESS.md, saved ENOCH V3/dashboard source and existing adapter/admission constraints. **Not admitted to the 17-state ES-EKF.** No real replay/initialization, synthetic satellite injection, covariance/NEES/NIS claim or absolute horizontal navigation accuracy result is produced.

| Requirement | Evidence and decision |
|---|---|
| Specific-force channel | Saved source and gravity response support ax/ay/az as the candidate, separately from linear acceleration; actual build/register/mode calibration and norm discrepancy unresolved |
| Gyro SI conversion | Nominal degrees/s→rad/s is known mathematically; physical scale/axes and calibrated residual bias/noise remain unverified |
| Sensor-to-body mounting | No independently verified proper rotations/axis/sign evidence. Sensor-axis plots cannot establish body-to-ECEF attitude |
| Independent rest | Intended stationary; one full diagnostic candidate. No external rest reference or Earth-rate pose evidence |
| Magnetic reference/calibration | Mag/system flags zero; no hard/soft iron, mounting, local field/declination covariance; fused heading excluded |
| Pressure reference | Current stored readings plausible, but no calibrated reference uncertainty/epoch, shared baseline covariance or valid startup altitude reference |
| Timing/freshness | Loop timestamps only; no physical conversion IDs/intervals, boot identity, transport CRC/drop accounting or synchronized channel timing |
| IMU noise and calibration uncertainty | Descriptive sample statistics/PSD only; no verified process-noise densities or thermal/cross-axis/shared calibration uncertainty |
| Initialization/covariance | No justified initial ECEF position/velocity, full attitude/bias/oscillator prior/cross-covariance, independent heading/rest or barometric/magnetic nuisance covariance |
| Handoff/measurement reuse | Stage 7.2/Schmidt covariance and consumed-initialization-measurement handling remain mandatory; this dataset is not supplied to those numerical routines |

Suitable uses now: transport-format inspection, source-response comparison, apparent offsets, timestamp cadence, frozen-output diagnosis, pressure-baseline investigation and planning reference experiments. No file is hand-edited to add missing SensorContract evidence. Existing safeguards and navigation implementation are unchanged.

## 10. Identified problems and prioritized next recording

1. **Duration provenance:** intended 180 s, actual roughly 261 s. Next run: retain existing connection; record explicit operator start/stop wall-clock times, filenames and dashboard counters/screenshots. Use a visible independent timer and target a 180 s interval; retain the actual full span even if different. Do not reconnect merely to reset time.
2. **Invalid altitude baseline hypothesis:** archive startup/reference evidence on a separately approved future reset, not now. Review the first-positive-pressure latching design; any later change needs a separately reviewed firmware version, plausibility/settling/reference-uncertainty policy and operator upload approval. Current run cannot recover missing startup bytes. Compare pressure against an independent barometer at fixed measured height before assigning drift to altitude.
3. **Uncalibrated acceleration/magnetic channels and frozen fusion:** next separate recording should use a safely secured fixture and documented axis labels. After baseline review, perform slow positive/negative turns about one known fixture axis per file, with rest holds and independently measured orientation where available. Check vector responses and fused-output changes without treating fusion as truth. Do not strain live wires or perform powered rewiring.
4. **Rest/mounting evidence:** document board/breakout markings, schematics/voltage inspection, mounting photographs and right-handed axes; add an independent motion indicator and fixture/pose uncertainty. Quiet IMU values do not complete these checks. No live wiring changes or automatic upload/reset/EEPROM access is authorized.
5. **Calibration:** collect separate multi-orientation known-force accelerometer and 3D magnetic/reference holdout experiments; gyro known-rate/thermal characterization and Earth-rate-aware rest reference. Keep measured calibration uncertainty and internal NDOF correction provenance explicit. Do not estimate full calibration from this single pose.
6. **Timing/acquisition evidence:** the existing V3 dashboard cannot provide raw serial preservation, physical conversion identity, packet sequence/drop/boot/status or host receipt epochs. Plan the separately approved Stage 8.1/8.2 acquisition/timing investigation after electrical and preservation review. No fabricated polling IDs; BNO DRDY capability depends on actual sensor firmware and requires physical verification. This is a remaining blocker even if flags later reach 3/3.

## 11. Reproducibility, tests and preservation

Analysis implementation: `tools/analyze_real_180s.py`, using existing NumPy/SciPy/Matplotlib dependencies and the read-only V3 parser. The tool creates a new destination and refuses an existing directory; source SHA256 is verified after analysis. A separate preservation artifact checks the original source/recording hashes; firmware and navigation code are unchanged. Figures were visually inspected for labels/layout and correct diagnostic qualifications.

Reproduce in PowerShell with the existing environment:

```powershell
Set-Location -LiteralPath 'C:\Users\vardh\OneDrive\Documents\HoneywellEKFS'
$env:PYTHONPATH = "$PWD\src;$PWD\tools;C:\Users\vardh\AppData\Local\Temp\honeywell-stage2-python-deps;C:\Users\vardh\AppData\Local\Temp\honeywell-stage55-python-deps;C:\Users\vardh\AppData\Local\Temp\honeywell-stage6-python-deps"
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
python tools/analyze_real_180s.py HoneywellDashboard_20261116_005830.csv --output docs/stage83_reproduction_NEW
if ($LASTEXITCODE -ne 0) { throw 'Analysis failed; preserve original CSV' }
python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw 'Regression failed' }
```

**274 tests pass: all 264 Stage 8.2 regressions, six existing V3 diagnostic tests and four new Stage 8.3 tests.** New tests verify drift units, PSD grid refusal for gaps/resets, undefined constant-signal autocorrelation and refusal to repair discontinuous clocks. Full output: [regression_tests.txt](docs/stage83_v2/regression_tests.txt). Existing roundoff-scale covariance warnings are retained without clipping; synthetic test outputs are not results of this physical recording. No device operations were executed.
