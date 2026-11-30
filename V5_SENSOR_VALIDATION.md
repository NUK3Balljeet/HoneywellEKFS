# Stage 8.5 — real V5 sensor validation

2026-11-17, America/Chicago. **The exact 106,467-row V5 dataset has been analyzed. Several diagnostic requirements have improved; calibrated real-data ES-EKF replay is still NOT ADMITTED.** No COM port was opened, firmware uploaded/reset, EEPROM accessed, original file changed or admission safeguard weakened.

Results: [docs/stage85_v1](docs/stage85_v1), with authoritative calculations in **[validated_analysis/analysis.json](docs/stage85_v1/validated_analysis/analysis.json)**, full statistics CSV, timing sidecar, plots, source copies/provenance and [291-test regression log](docs/stage85_v1/regression_tests_verified.txt). Earlier `analysis/` and `final_analysis/` directories are retained intermediates; use `validated_analysis/`. Its timing plots show every point to avoid display-stride aliasing of the periodic status pauses. All original samples are retained.

## 1. Actual package, format and recovered producer

The package was located at `C:/Users/vardh/Downloads/Honeywell_V5_Team_Package.zip`, not initially in the project. It contains exactly:

- `HoneywellV5_20261117_005329.csv`: **26,577,620 bytes**, 106,467 data rows plus one header, 39 fields in every row.
- `Honeywell_V5_Static_Test_Report.pdf`: 237,210 bytes, four pages.
- `Honeywell_V5_Time_Series.png`: 215,192 bytes.

All three and the archive were copied unchanged into `docs/stage85_v1/inputs`. The loose CSV in Downloads is byte-identical to the archive member. CSV SHA256: **`27f8b3c23054b8a6242cc70b0fc437d3db03e052cc70ac9b23ecbb776fd292c5`**. Source/archive hashes and original paths are in `input_provenance.json`.

The collector was recovered separately from `Downloads/Honeywell_Collector_V5/Honeywell_Collector_V5.ino`; it is byte-identical to the sketch inside `Downloads/Honeywell_V5_Complete.zip`, SHA256 **`4ec26f10e5a2011e6b863a9510b2165e143ca1bfd6949355fa9174e02be7d681`**. The newer `Downloads/honeywell_dashboard_v5 (1).py` matches the extended column-generation logic; the older project dashboard lacks the last two columns. Neither filename nor format proves an exact flashed binary or sensor-library version. Recovered source, behavior and timing provide strong producer-family correspondence, with hardware/build binding still missing.

The wire stream is **legacy `DATA,...,END`**, 36 numeric fields, not Stage 8.1 **HWA1**. The dashboard adds `pc_received_utc`, `abs_alt_m` and `sea_level_hpa`:

```text
pc_received_utc,seq,t_us,ax,ay,az,gx,gy,gz,mx,my,mz,
linx,liny,linz,gravx,gravy,gravz,qw,qx,qy,qz,
heading_deg,roll_deg,pitch_deg,pressure_hpa,temperature_c,
relative_alt_m,baro_new,cal_sys,cal_gyro,cal_accel,cal_mag,
sys_status,self_test,sys_error,reference_hpa,abs_alt_m,sea_level_hpa
```

No malformed-width rows, nonnumeric sensor tokens, fractional integer telemetry fields or nonfinite sensor/derived values were found. Host UTC strings parse with timezone; all host intervals are positive. Sequence increases strictly except the documented missing numbers; there are no duplicate sequence records. This is CSV integrity, not proof that no damaged serial bytes were discarded before logging.

The dashboard worker validates `END`/field counts, parses rows, calculates pressure-derived PC altitude, acquires a recording lock, then timestamps/writes the CSV **before** enqueueing GUI updates. GUI queue eviction therefore does not itself explain missing CSV rows in this producer variant. Serial parse/partial-line rejection, pre-record buffer clearing, unlogged INFO messages, unrecorded rejected bytes, record-boundary actions and absent CRC remain limitations. Startup information and exact calibration/configuration history are not in the CSV.

The supplied PDF was rendered/reviewed and its headline counts/statistics checked against raw CSV calculations; its plot uses PC receive time. Its suggestion of Allan analysis is conditional: the actual timing/freshness checks below **do not qualify** this file for ordinary uniform-sampling physical Allan deviation. The report itself does not supply independent hardware calibration or surveyed altitude truth.

## 2. Two clocks, rollover, sequence gap and latency limits

| Quantity | Actual observation |
|---|---|
| Host UTC start/end | 2026-11-17T06:53:29.814Z → 2026-11-17T08:18:03.554Z |
| Host span | **5073.740 s = 84.56233 min** |
| Diagnostic unwrapped MCU span | **5071.831568 s = 84.53053 min** |
| Host / MCU endpoint-average logging rate | **20.983732 / 20.991628 Hz**, respectively |
| Typical loop interval | median **40.000 ms**, 1st/95th percentiles 39.996/40.004 ms |
| Mean interval / sample SD | **47.638040 / 37.417212 ms**, including regular pauses |
| MCU interval extremes / p99 | **39.984–233.288 ms / 231.796 ms** |
| Host interval extremes / p99 | **11–268 ms / 246 ms**, millisecond-resolution stamps |
| Sequence range | 2332–108800 inclusive; 106469 expected identifiers, 106467 saved rows |

The recovered sketch stamps `micros()` **before** sequential accel, gyro, mag, linear, gravity, Euler, quaternion, status and pressure reads. These are observation/loop times, not simultaneous sensor conversion epochs. It schedules the next target at `now+40000` µs, with no catch-up bursts. Nominal 25 Hz is a scheduler target, not achieved overall output rate or sensor ODR.

### Single supported diagnostic rollover

At zero-based row index **87786** (CSV physical line 87788), sequence **90119→90120**, raw `t_us` changes **4294963340→36044**. Adding exactly **2³² µs** to the post-wrap observation epoch yields a **40,000 µs** interval; sequence and host times continue. First post-wrap host UTC is **2026-11-17T08:03:13.356Z**, diagnostic MCU elapsed **4181.967692 s**. This matches a 32-bit microsecond rollover, not a reset.

The read-only analysis permits a negative raw delta only near opposite uint32 boundaries, with increasing sequence, plausible modular interval (<1 s) and agreement with neighboring host elapsed time within one second. This is an explicit **diagnostic** reconstruction rule, not navigation timing acceptance or proof of absolute epoch. Arbitrary negative deltas, repeated ticks, reset sequences and ambiguous boundary events are refused. It does not insert samples, renumber sequences or change CSV timestamps. [timing_sidecar.csv](docs/stage85_v1/validated_analysis/timing_sidecar.csv) retains original raw ticks and original UTC strings beside the reconstructed loop axis. Existing SensorContract clock checks remain unchanged.

### Two absent sequence numbers

Missing identifiers are **23499 and 23500**, between **23498 and 23501**. Corresponding saved host stamps: **07:10:18.351Z→07:10:18.576Z**; host interval **225 ms**, MCU observation interval **120.004 ms**. This is one observed telemetry gap, not two located physical sensor conversions. No placeholder rows or interpolated samples are created. Missing raw serial/reject logs prevent deciding whether serial corruption, reader timeout/rejection or recording activity caused it. It does not establish that only two physical sensor conversions were lost over the whole run.

### Periodic pauses explained by source behavior

There are **4259 intervals >100 ms**: **4258** follow records where the previous sequence satisfies `seq % 25 == 1`, and the remaining interval is the sequence gap above. Every one of the **4258 expected status calls** matches a long interval. The bundled `Adafruit_BNO055::getSystemStatus()` ends with **`delay(200)`**; recovered V5 calls it at those sequences, before transmitting the current row. The source and exact phase relationship strongly explain the periodic acquisition stalls. Exact compiled library hash is not recorded, so source correspondence remains an inference rather than binary attestation.

Status is sampled roughly once per 25 loop records then cached, not rechecked independently in every row. This also delays the **status-call row's host receipt**, while the long timestamp interval follows it. A 25 Hz uniformly sampled IMU model would miss this distinction. Do not silently delete these rows or resample them to manufacture a uniform dataset.

### Relative clock trend and observed receipt jitter, not absolute latency

The newer dashboard records UTC after line receipt/parsing and PC altitude computation while holding its recording lock. It records no host monotonic clock, UART first-byte time or sensor conversion time. UTC can be adjusted by the host clock. A fit `host_elapsed = intercept + b*loop_elapsed` gives **b=1.000376364**, an apparent relative clock trend of **+376.364 ppm**; endpoint host minus MCU elapsed grows **1.908432 s**. This can combine MCU clock scale, host adjustments and changing delay. It is **not** an independently calibrated MCU oscillator error or receiver RF oscillator drift.

After this descriptive affine fit, residuals have SD **40.151 ms**, median **−8.740 ms**, p95 **5.425 ms**, p99 **196.570 ms**, range **−17.434–217.654 ms**. The arbitrary fitted origin permits negative residuals; they are **not negative physical latencies**. Status-call rows have residual mean **195.800 ms** (SD 4.047 ms); other rows **−8.157 ms** (SD 3.859 ms). Their separation agrees with the blocking call. Absolute sensor-to-host latency, channel skew and acquisition support remain unidentifiable from these two unsynchronized clock origins. No affine correction is promoted to SensorContract.

![Timing and relative clock diagnostics](docs/stage85_v1/validated_analysis/timing.png)
![Relative clock trend and receipt-jitter distributions](docs/stage85_v1/validated_analysis/receipt_jitter.png)

## 3. Full-run sensor statistics, drift and quantization

Units are nominal producer/library units: specific-force candidate m/s², gyro **deg/s** (multiply by π/180 for rad/s), magnetic field µT, pressure hPa (×100 for Pa), DPS die temperature °C. Source unit/register behavior is reviewed, but actual installed register values and independent scale verification are still absent. No sensor-to-body rotation is assumed. Statistics use all saved rows, sample SD N−1, and ordinary least-squares drift over the diagnostic loop axis. Repeated/correlated pressure is additionally analyzed on flagged updates only.

| Channel | Nominal unit | Mean | Sample SD | Min | Max | Linear drift/hour |
|---|---|---:|---:|---:|---:|---:|
| ax | m/s² | -0.2134459 | 0.01086958 | -0.55 | 0.21 | -0.004035363 |
| ay | m/s² | 0.1056273 | 0.009906283 | -0.06 | 0.27 | 0.001953142 |
| az | m/s² | 9.825345 | 0.01474414 | 9.72 | 9.99 | -0.00173697 |
| accel_norm | m/s² | 9.828242 | 0.01474603 | 9.722356 | 9.992572 | -0.001628388 |
| gx | deg/s | -0.009028666 | 0.06583347 | -0.312 | 0.312 | 0.0007274713 |
| gy | deg/s | -0.002220162 | 0.09539527 | -0.563 | 0.438 | 0.001670595 |
| gz | deg/s | -0.002601585 | 0.08557317 | -0.438 | 0.438 | 0.00116031 |
| gyro_norm | deg/s | 0.1317766 | 0.0590344 | 0 | 0.628565 | 0.0003252046 |
| mx | µT | 18.9236 | 0.5300905 | 16.562 | 21.562 | -0.1939918 |
| my | µT | 4.671215 | 0.4496186 | 2.875 | 6.5 | 0.2804785 |
| mz | µT | -31.36104 | 0.6256076 | -34.25 | -28.875 | -0.261752 |
| mag_norm | µT | 36.9318 | 0.5952388 | 34.38433 | 39.47657 | 0.1568544 |
| pressure_hpa | hPa | 989.7092 | 0.06233708 | 989.498 | 989.832 | 0.01065111 |
| temperature_c | °C | 24.02665 | 0.1894689 | 23.748 | 24.397 | 0.2026045 |

Detailed per-field mean, SD, range, percentiles, linear drift/hour, first/last-five-minute change, detrended SD, unique count and lag-1 correlation: [sensor_statistics.csv](docs/stage85_v1/validated_analysis/sensor_statistics.csv). One-minute block means/SDs are retained in JSON and plotted; the final block is shorter. These are descriptive statistics, not verified independent-mean confidence intervals or process-noise densities.

### Accelerometer and apparent static offsets

Mean gravity-responsive norm is **9.828242 m/s²**, SD **0.014746 m/s²**. Compared with the same preliminary 45° N sea-level normal-gravity value used in Stage 8.3 (**9.806200 m/s²**, not surveyed gravity), the difference is **+0.022042 m/s²**, about **+0.225%**. Exact site, height, pose and physical gravity are unverified. This is a closer norm than V3, not proof that physical scale or bias is calibrated.

Norm trend is **−0.001628 m/s²/hour**, first/last-five-minute means differ by **−0.002297 m/s²**. Small sensor-axis mean changes can reflect internal correction, pose drift, temperature or true motion. A single near-static pose does not uniquely identify three accelerometer biases, scale or mounting. Mean linear-acceleration norm falls from V3's 0.15860 to V5's **0.04241 m/s²**, but this is a correlated fusion output, not independent confirmation of no acceleration.

Most samples are quiet, but x acceleration ranges **−0.55 to +0.21 m/s²**, y −0.06 to +0.27, z 9.72 to 9.99. An exploratory mean±6 sample-SD screen flags **57/32/7 x/y/z samples**, none on gyro components. Early examples occur near MCU elapsed 1615–1625 s and later around 2072 s; exact sequence/UTC examples are in JSON. These are descriptive flags, not calibrated significance or removal criteria. Possible small motion, vibration, disturbances or readout artifacts are not independently distinguished. “Static test” is an operator label, not verified rest.

### Gyroscope

Apparent mean is **(−0.00902867, −0.00222016, −0.00260159) deg/s**, not intrinsic bias. Per-axis SD **(0.0658335, 0.0953953, 0.0855732) deg/s** is broadly similar to V3, not a large noise reduction. Drifts are +0.000727/+0.001671/+0.001160 deg/s/hour. Gyro norm mean is **0.131777 deg/s**, SD 0.059034. Internal calibration/adaptation, Earth rotation, mounting and independent rest must be considered before identifying residual bias. No Earth-rate subtraction or calibrated bias correction is performed.

### Magnetometer

Mean vector **(18.923604, 4.671215, −31.361040) µT**, norm **36.931803 µT**, SD **0.595239 µT**. Norm trend **+0.156854 µT/hour**, first/last-five-minute change **+0.328957 µT**. Field magnitude/direction differ substantially from V3; changed pose, internal calibration, environment and site/time are confounded. No independent local field/declination, hard/soft-iron holdout or electronics/current experiment accompanies this file. Stable flags do not exclude interference or continuing internal adaptation.

Quantization is visible: acceleration components are on nominal 0.01 m/s² levels; gyro/magnetic driver resolution is nominal 1/16 of deg/s or µT, **rounded again to three decimals by V5** (e.g. 0.062/0.063 differences). Quaternion output is rounded to **0.001**, versus the sensor register's finer format; Euler also receives three-decimal serialization. Small fused changes can disappear in printing. There are **1911/1280/20905** adjacent identical acceleration/gyro/magnetic vectors among 106466 pairs. Repetition alone neither proves nor disproves fresh conversions.

![Inertial channels](docs/stage85_v1/validated_analysis/inertial.png)
![Magnetic channels](docs/stage85_v1/validated_analysis/magnetic.png)
![Histograms and quantization](docs/stage85_v1/validated_analysis/histograms.png)

## 4. Calibration/status semantics and internal corrections

All 106467 rows report **cal_sys/cal_gyro/cal_accel/cal_mag = 3/3/3/3**, `sys_status=5`, `self_test=15`, `sys_error=0`, with no transitions. Bundled driver bit decoding means 3 is the internal fully-calibrated status; 5 denotes fusion running; self-test 15 is all four accel/mag/gyro/MCU test bits set; error 0 reports no system error at the last status read. These are observed device-reported health/calibration indicators, not metrological accuracy, full per-row bus verification, or independent external calibration evidence. Status is cached between the periodic calls discussed above.

The recovered sketch invokes default `bno.begin()`; the bundled driver defaults to **NDOF**, and the reported fusion-running status is consistent with it. There is no recorded operating-mode/register-readback field or binary build hash, so the actual run configuration remains source-supported rather than independently bound.

Crucially, the [Bosch datasheet, §3.6](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bno055-ds000.pdf) distinguishes uncalibrated sensor outputs in non-fusion mode from calibrated/fused outputs in fusion mode. The [Bosch quick-start calibration section](https://www.bosch-sensortec.com/media/boschsensortec/downloads/application_notes_1/bst-bno055-an007.pdf) describes calibration running in the background of fusion software. Thus these **NDOF vector channels must be treated as internally corrected**, even when called “raw” to distinguish them from Euler/quaternion outputs. They are not established uncorrected ADC measurements. Recorded 3/3/3/3 does not expose correction matrices, offsets, uncertainty or adaptation history. Do not reapply the same internal calibration, infer intrinsic sensor bias from corrected means, or assume constant flags freeze all internal coefficients.

Gravity-responsive accel remains distinct from gravity-subtracted linear acceleration: only the former is an IMU input candidate. Characterizing an internally corrected stream can be legitimate if its definition, residual dynamics, shared uncertainty and mode-specific calibration are independently established; this run has not done that. No rule is changed to require or admit a different mode automatically.

## 5. DPS310 `baro_new`, caching and pressure reference

Recovered V5 sets `baroNew=false` each loop, requires both pressure/temperature availability, calls `getEvents`, screens finite 300–1100 hPa / −40–85 °C, then sets true. The bundled DPS driver runs background compensated pressure/temperature, and the sketch requests **16 Hz / 16 samples** for both. This is not Stage 8.1's checked forced-conversion LOW→command→HIGH→read→clear protocol.

| Observed flag behavior | Result |
|---|---:|
| `baro_new=1` rows | **59762** (56.1319%) |
| `baro_new=0` rows | **46705** |
| Flag-zero rows whose pressure/temperature pair changed from preceding row | **0** |
| Flag-one adjacent pressure values numerically identical | **10273** |
| Flag-one adjacent pressure/temperature pairs numerically identical | **1326** |
| Effective flagged-update rate on MCU axis | **11.7831 Hz** |
| Flagged-update median/min/max spacing | **80.000 / 39.992 / 273.292 ms** |

The flag **reliably labels the observed legacy software update/cached-value behavior in this CSV**. Equal new readings can arise from quantization; they are not evidence that every such update is stale. Conversely, a changing value does not certify conversion identity. `getEvents()` in the bundled driver returns true after `_read()` without checking every underlying register-transport result. It reads temperature and pressure registers separately; the sketch has no physical conversion counters, overflow evidence, readiness trace, per-channel epochs or checked failure counters. Long status pauses can skip background conversions, with no recoverable conversion-loss count. **`baro_new` is therefore a useful freshness proxy for software reads, not sufficient verified sensor conversion identity/timestamp.**

Flag-zero rows must not be fused as independent repeated pressure observations. Restricting diagnostics to flagged updates yields pressure SD **0.062392 hPa**, very similar to all-row **0.062337 hPa**, with update-only lag-1 correlation **0.999006**. Both contain environmental/slow sensor variation, not independently calibrated white noise. Neither number is automatically per-update R or a reference covariance.

Pressure reference is **989.656 hPa throughout**, within the software plausibility band, compared with V3's reconstructed **1393.70 hPa**. The recovered V5 code now screens invalid values and averages 20 accepted updates whose range stays ≤0.30 hPa before latching. This source correction addresses the specific first-positive-invalid baseline failure mechanism. However, the CSV starts at sequence 2332 with the reference already set; it does not show startup conversion samples, settling, failure cases or INFO reference emission. Reference accuracy, effective independent sample count and uncertainty remain unverified. No physical verification of the proposed Stage 8.4 reference guard is implied; it is a different, unflashed derivative.

Recorded current pressure is finite/plausible throughout, range **989.498–989.832 hPa**, about 33.4 Pa peak-to-peak. Mean **989.709243 hPa**, SD **6.2337 Pa**; slow nonmonotonic pressure variation dominates. Whole-record line slope is only **+0.010651 hPa/hour**, while first/last-five-minute means differ +0.073746 hPa. A small fitted slope does not mean absence of drift/low-frequency fluctuations.

`relative_alt_m` ranges **−1.506–1.342 m**. PC `abs_alt_m` ranges **288.500–291.329 m**, beginning 289.915 and ending 289.263 m. It is computed from pressure and constant entered/calculated sea-level pressure **1024.38 hPa**, not an independent height observation. The provenance/uncertainty of that external input and any known-height calibration are absent. No phone elevation is used as truth. Relative pressure variation, weather, thermal response and actual motion are not separable here, and no absolute altitude accuracy is established. Pressure baseline/sea-level-reference uncertainty is common across all dependent height values and cannot be treated as independent white noise.

![Pressure, temperature and unvalidated derived height](docs/stage85_v1/validated_analysis/barometer.png)

## 6. Temperature, correlations, stability and Allan eligibility

DPS temperature spans **23.748–24.397 °C** (mean 24.026649, SD 0.189469). It decreases then increases, with the coolest one-minute block starting around MCU elapsed **1980 s**. A line slope +0.202604 °C/hour fails to capture that U-shaped history. It is DPS temperature, **not measured BNO die temperature or independent ambient temperature**, so it cannot establish an IMU thermal model.

Raw correlations with DPS temperature are small for individual accel/gyro channels (approximately |r|≤0.0181 for accel, ≤0.0073 for gyro), modest for mx (−0.099), and **+0.185** for pressure. Removing each variable's linear time trend changes these associations; pressure remains about +0.173, while magnetic coefficients change sign/magnitude. Apparent slopes are descriptive cross-sensor associations, not causal temperature coefficients or corrections. The full raw/time-detrended/minute-block coefficients are retained in JSON; repeated temperature visits do not remove unknown environment/internal-calibration confounding.

Full-record lag-1 correlations are roughly **0.040/−0.007/0.030** for accel components; **0.067/0.076/0.110** for gyro; **0.303/0.301/0.218** for magnetic components; **0.99944** for pressure and **0.99970** for temperature. Raw trends/cached values contribute. Histograms, sample-index detrended ACF and one-minute block means/SDs describe short/long behavior without assuming IID samples. A sample lag spans irregular physical time; the ACF is labelled accordingly.

**Physical uniform-sampling Allan deviation is NOT calculated.** Regular ~232 ms observation gaps, a sequence gap and unverified per-sensor conversion identities/freshness violate its prerequisites. The maximum deviation from a 40 ms median among consecutive sequence records is **483.22%**. Choosing only short intervals, treating the 21 Hz average as uniform, deleting every status row, filling missing rows or interpolation would fabricate a different acquisition model. Longer duration and flags=3 do not cure this. Ordinary uniform-grid Welch PSD/noise-density fitting is likewise withheld; histograms/ACF/block diagnostics remain diagnostic only. No process-noise density, bias instability or random walk is certified from these sample SDs.

![One-minute stability](docs/stage85_v1/validated_analysis/stability.png)
![Temperature associations](docs/stage85_v1/validated_analysis/temperature_associations.png)
![Correlations](docs/stage85_v1/validated_analysis/correlations.png)
![Logged-sample autocorrelation](docs/stage85_v1/validated_analysis/sample_index_acf.png)

## 7. Fused quaternion/Euler behavior

Outputs are **nearly constant, not completely frozen**: qw has 7 unique values, qx 2, qy 3, qz 9. Among 106466 adjacent pairs, **106452 quaternion pairs** and **106446 Euler pairs** are identical. Heading ranges **284.562–285.687°**, pitch −1.125 to −0.813°, while roll is exactly **−0.625°** in every row. The diagnostic normalized-quaternion angle from the first sample reaches **1.1740°**; normalization is used only for that descriptive comparison. Logged quaternion norms range **0.999503–1.000535**, consistent with effects of coarse printing rather than proof of orientation accuracy.

A stationary physical pose, internal fusion filtering/deadband/calibration and 0.001 quaternion serialization are compatible with these observations. They neither establish a firmware failure nor independently verify stationarity or heading. Brief acceleration transients and small quaternion steps cannot be attributed without controlled rotation/independent pose evidence. Continue the separate Stage 8.4 known-axis rotations; compare response, phase timing and sensor axes with external references. Do not use fused output as independent truth, a second magnetic measurement or a body-to-ECEF initialization without convention/mounting/reference evidence. Euler and quaternion come from the same sensor/fusion process as the vectors.

![Fused outputs, diagnostic only](docs/stage85_v1/validated_analysis/fusion.png)

## 8. Direct V3 comparison — measurements, not controlled causal improvement

Reference V3 file: `HoneywellDashboard_20261116_005830.csv`, same exact original used in Stage 8.3 (2183 samples, 260.996 loop seconds, 8.360281 Hz). V5 is ~19.43 times longer on the MCU axis and logs ~2.51 times as many rows per second, but at a different cadence, internal calibration state, precision and possibly physical orientation/environment. Full-run scatter compares different bandwidth/long-term exposure; it cannot isolate hardware-noise improvement. No resampling or assumed common sensor configuration is imposed.

| Channel | V3 mean | V5 mean | V3 sample SD | V5 sample SD | SD ratio V5/V3 |
|---|---:|---:|---:|---:|---:|
| ax | -0.08005039 | -0.2134459 | 0.01039315 | 0.01086958 | 1.04584 |
| ay | -0.4993633 | 0.1056273 | 0.01132421 | 0.009906283 | 0.8747877 |
| az | 9.622891 | 9.825345 | 0.01430743 | 0.01474414 | 1.030524 |
| gx | -0.01102268 | -0.009028666 | 0.06401549 | 0.06583347 | 1.028399 |
| gy | 0.0006012368 | -0.002220162 | 0.09425751 | 0.09539527 | 1.012071 |
| gz | 0.002691251 | -0.002601585 | 0.08590217 | 0.08557317 | 0.9961701 |
| mx | 8.833601 | 18.9236 | 0.4980452 | 0.5300905 | 1.064342 |
| my | 10.51998 | 4.671215 | 0.3757364 | 0.4496186 | 1.196633 |
| mz | -49.88353 | -31.36104 | 0.8162385 | 0.6256076 | 0.766452 |
| pressure_hpa | 993.549 | 989.7092 | 0.03633698 | 0.06233708 | 1.715527 |
| temperature_c | 23.41187 | 24.02665 | 0.009728106 | 0.1894689 | 19.47644 |

Clear progress: all internal calibration flags stay 3 instead of V3's 0/3/0/0; full fusion-reported health is now logged; sequence and raw MCU/host clocks expose a gap and rollover; software pressure-update/caching and plausible stable reference are recorded; producer source was recovered; gravity-responsive norm is closer to the provisional reference. Absolute norm discrepancy falls **0.170016→0.022042 m/s² (about 87% smaller)**, but changes in internal correction, pose and conditions prevent calling that verified accuracy gain.

Not an improvement claim: gyro SD ratios V5/V3 are approximately **1.028/1.012/0.996**, acceleration norm SD rises **0.014292→0.014746 m/s²**, and full-run pressure SD increases **0.036337→0.062337 hPa**. Magnetic norm mean changes **51.7443→36.9318 µT** and field components change markedly; this is not evidence of correct hard/soft-iron calibration without a common independent field/pose reference. PC host UTC in V5 is useful but does not provide physical per-sensor timestamps. V3's false altitude reference is addressed by source logic and a plausible V5 reference, but reference uncertainty remains missing.

## 9. Requirement-by-requirement readiness

| Requirement | Status and evidence |
|---|---|
| Exact real dataset/integrity | **SATISFIED for diagnostic file integrity**: exact package, hash, shape, finite data, source archive preserved |
| Producer interpretation | **PARTIAL**: matching collector/source ZIP and extended dashboard logic recovered; exact flashed binary/core/library/register/calibration snapshot unbound |
| Internal calibration/health indicators | **OBSERVED PASS**: all 3/3/3/3, 5/15/0; not an independent calibrated accuracy or bus-health certificate |
| Raw specific-force meaning / SI units | **PARTIAL**: source requests gravity-responsive accel and nominal deg/s/µT/hPa conversions; NDOF stream internally corrected. Actual scale/remap/mode-specific calibration and uncertainty unresolved |
| Loop sequence/timing diagnosis | **SATISFIED diagnostically**: one rollover supported, two absent IDs located, periodic blocking pattern established; physical clock calibration not established |
| Per-sensor freshness/interval timing | **NOT SATISFIED**: sequential reads, no BNO conversion identities/interval support, no DPS physical IDs/overflow/checked readiness trace; cached/flagged software updates only |
| Mounting and axis signs | **NOT SATISFIED**: no independently verified sensor-to-body rotation, gyro known-rate/sign tests or coordinate-convention evidence supplied |
| Independent rest/motion evidence | **NOT SATISFIED**: static label/quiet traces are not external rest verification; brief acceleration transients retained |
| External calibration / uncertainty | **NOT SATISFIED**: no six-face/oblique holdout, gyro rate/thermal/Earth-rate characterization, magnetic field/mounting holdout or shared parameter covariance |
| Pressure datum/reference covariance | **PARTIAL**: plausible stable reference and software guard; no independent datum/QNH/height uncertainty, baseline sample independence or shared covariance |
| Noise/process model | **NOT SATISFIED**: no eligible uniform fresh Allan/PSD inference, no verified processed-stream residual/correlation model |
| Initial navigation state/full covariance | **NOT SATISFIED**: no justified ECEF position/velocity/attitude/bias prior and full covariance/cross-correlations; receiver oscillator states unobservable from this sensor-only run |
| Existing SensorContract/admission | **REFUSED**: extended 39-field schema is not the older `v5_static39` schema. Actual unchanged loader returns `unrecognized_schema_requires_explicit_mapping_and_provenance`; physical blockers above remain even with an explicit future mapping |

Actual read-only authoritative inventory check is retained in `admission_check.json`; no contract is manufactured, no tick unwrapping is installed in the adapter, and numerical Stage 7.2/ES-EKF initialization is not forced. Internal calibration flags passing is necessary evidence where applicable, not sufficient navigation admission. All ECEF/right-multiplicative conventions, initialization-consumption tracking and Schmidt shared-nuisance covariance requirements remain in force.

## 10. Precise route to first admitted replay

1. Bind the physical asset, wiring/mounting and exact uploaded producer/core/library hashes to a capture; read/archive actual mode, UNIT_SEL, remap, internal offsets/calibration blob, sensor revisions/health and configuration. Preserve original firmware/EEPROM before any separately approved upload/reset. Do not infer this from working telemetry or CSV labels.
2. Remove/avoid the blocking status-call path in a **separately reviewed, versioned future acquisition build**; verify actual register-read latency and bounded error handling. Do not edit installed libraries or existing V5 firmware silently. A nonblocking scheduler alone does not prove conversion timing.
3. Perform the BNO sensor-revision/DRDY and checked DPS conversion-ready experiments from HARDWARE_BRINGUP.md. Establish identifiable conversions, sample support/filter delay, missed-event detection, bounded clock/channel latency and synchronized MCU/host reference. Preserve raw bytes, rejected lines, boot/reset identity, overflow/error counters and host monotonic receipt separately from UTC. No polling-ID substitution.
4. Complete Stage 8.4 six-face and oblique holdouts, independently timed known-axis gyro rotations, 3D magnetic/reference holdouts, fixed-pose electronics A/B tests and independent rest/temperature evidence. Characterize the actual selected mode's **processed** vector residuals and shared calibration uncertainty; avoid double correction.
5. Validate pressure/temperature against an independent reference at known height; retain startup/reference samples and field/current/thermal environment. Establish baseline/QNH/reference uncertainty and common correlations; only genuinely fresh identified pressure updates may contribute independent innovations.
6. Obtain justified initial ECEF position/velocity and heading/rest/reference evidence, with full attitude/bias/oscillator prior/cross-covariance. Coarse Doppler positioning remains an independent future input; no synthetic satellites are added to this real recording.
7. Add an explicit, tested mapping for the new schema **without weakening** existing SensorContract requirements. Bind the source hash and real physical timing/calibration evidence to derived SI inputs. Do not map `seq` to an IMU conversion ID or `t_us` to sensor epochs merely because they are increasing after modulo repair.
8. Run existing admission checks, Stage 7.2 initialization and offline replay with full covariance/Schmidt nuisance handoff and consumed-initialization measurements. Validate covariance symmetry/numerics, innovations and independent reference residuals. No absolute horizontal accuracy/NEES claim without independent truth and justified uncertainty.

## 11. Optional isolated prediction diagnostic — prepared, not run

See `diagnostic_prediction_plan.json`. This is a **separate lab experiment design**, not an alternative admission route. It would illustrate sensitivity of prediction to residual tilt/bias and assumed gap/clock support, not validate navigation. Mounting, initial state, force/bias interpretation, noise and interval assumptions are currently absent; therefore producing a numerical position trajectory now would be dominated by invented choices. **No diagnostic EKF prediction is executed in this stage.**

If later explicitly selected, freeze a source-hash-bound interval, name every assumption and reference uncertainty, use the existing 17-state prediction/covariance functions in a separately labelled results directory, preserve all gaps/measurement consumption and run no magnetic/fused/pressure corrections without their model evidence. Never construct a fake SensorContract, reuse fused quaternion as truth, hide missing physical timing, reset velocity using the same unverified rest assumption, or infer receiver oscillator states from this sensor-only stream. Report state/covariance sensitivity and numerical stability, not position accuracy. This optional diagnostic cannot change authoritative admission status.

## 12. Reproducibility, tests and preservation

New read-only analysis tool: `tools/validate_v5_recording.py`; seven new software tests cover supported modulo rollover, reset/ambiguous-wrap refusal, fractional/duplicate tick refusal, preservation of missing rows, cached-versus-equal-new pressure and unchanged extended-schema refusal. **All 291 tests pass: the previous 284 plus seven new.** Full regression log retains existing roundoff covariance warnings without clipping. The original Stage 8.1 acquisition/Stage 8.4 native guard regressions remain included; their passing is not physical verification of V5.

Reproduce with existing NumPy/SciPy/Matplotlib environment in PowerShell (new output directory required):

```powershell
Set-Location -LiteralPath 'C:\Users\vardh\OneDrive\Documents\HoneywellEKFS'
$env:PYTHONPATH = "$PWD\src;$PWD\tools;C:\Users\vardh\AppData\Local\Temp\honeywell-stage2-python-deps;C:\Users\vardh\AppData\Local\Temp\honeywell-stage55-python-deps;C:\Users\vardh\AppData\Local\Temp\honeywell-stage6-python-deps"
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
python tools/validate_v5_recording.py docs/stage85_v1/inputs/HoneywellV5_20261117_005329.csv --v3 HoneywellDashboard_20261116_005830.csv --output docs/stage85_reproduction_NEW
if ($LASTEXITCODE -ne 0) { throw 'Diagnostic analysis failed; preserve originals' }
python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw 'Regression failed' }
```

Before work, **1083 existing project files** were hashed. Final preservation verification and exact input hashes are saved separately. External package/CSV/firmware/dashboard originals were read/copied only; unchanged project firmware, navigation modules, adapter/admission code, recordings, archives and SDR data are preserved. PNGs decimate only for display; statistics use every original row. No sensor value or physical evidence is invented, and no experimentally validated navigation accuracy is claimed.
