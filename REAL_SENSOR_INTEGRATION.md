# Stage 8 — Real IMU and barometer integration

November 15, 2026, America/Chicago.

**The read-only adapters and offline replay pipeline are implemented and tested. None of the existing real recordings has sufficient verified timing, calibration, mounting and initialization evidence for a defensible navigation replay. Real initialization is therefore refused, with explicit reasons, rather than supplied with synthetic calibration, an invented initial state, or repaired timestamps.** The real-data results in this report are sensor diagnostics and admission decisions. Software replay results and navigation plots are separately labeled synthetic protocol fixtures. No experimental navigation accuracy, absolute horizontal position, calibrated real-data covariance or live SDR operation is claimed.

All **226 tests pass: the previous 198 plus 28 new tests**, with no failures or skips. Existing CSVs, sketches, navigation modules, ZIPs and SDR recordings remain unchanged.

## 1. Evidence reviewed and firmware recovery

Reviewed `ATTITUDE_INITIALIZATION.md`, `SENSOR_MEASUREMENTS.md`, `PROJECT_AUDIT.md`, all Honeywell CSVs, collection/dashboard programs, project Arduino sketches, relevant bundled driver implementations and the navigation/initialization/covariance/measurement/Schmidt interfaces. The audit's early statement that no navigation code existed describes its November 13 baseline; later stages supply the current ECEF ES-EKF. Its hardware provenance warnings remain relevant. The current user instruction authorizes this additive integration work; the audit's historical review stop is not a new approval requirement.

| Source | Verified from the saved source | What remains unverified |
|---|---|---|
| `ENOCH/ENOCH.ino` | V3, 23-value CSV; BNO055 address 0x28, DPS310 0x77; 115200 baud; `millis()` before sequential reads; 100 ms delay; default `bno.begin()`; pressure/temperature configured 16 Hz / 16 samples | Which exact hardware/build produced each historical CSV; actual conversion epochs, sensor axes/remap, ODR/filter settings and calibrated uncertainty |
| `SENSORDATACOLV1/SENSORDATACOLV1.ino` | V1 human-readable output, not the CSV schema; 500 ms delay; requests DPS310 64 Hz / 64 samples; enables BNO external crystal API | Uploaded image, physical crystal and board configuration |
| `honeywell_logger.py`, dashboards V1–V3 | Matching legacy column order; log serial rows; no sensor conversion IDs or independently synchronized acquisition times | Row loss and actual per-channel freshness; UI queue behavior is not sensor timing |
| `honeywell_stationary_capture.py` and its identical subdirectory copy | V5 consumer expects 36 wire values plus `END`, stores 39 CSV fields; host UTC is recorded after receipt; classifies stationary candidates using motion thresholds | The V5 **producer firmware is missing**; units, `t_us`, sequence, freshness/status semantics cannot be verified from the consumer alone |
| `honeywell_dashboard_v5.py` | V5 consumer, sequence/quality warnings, quaternion/gravity/status display | A display contract does not establish actual measurement definitions |
| Bundled BNO driver 1.6.4 | `getVector`: accelerometer /100 → m/s², gyro /16 → degrees/s, magnetometer /16 → µT; default mode NDOF (0x0C); unit-selection and axis-remap writes shown in commented code | Which driver/register settings were actually compiled and uploaded; internal calibration state and its effect on vectors |
| Bundled DPS310 driver 1.1.6 | Compensated internal pressure divided by 100 in the `sensors_event_t` pressure interface → hPa; availability checks exist | V5 configuration/readiness behavior, actual measurement delay, independent pressure uncertainty |

The two supplied `Honeywell 2026 Fall ...zip` archives were also searched without extraction or modification. Their only `.ino` member is `Notes_NTGN/AllanVariance_Files/ism330_allan_logger.ino`, an **ISM330DHCX** raw-count logger with a different schema and device. It is not a BNO055/DPS310 V5 collector and cannot establish units or noise parameters for these logs. No missing BNO V4/V5 producer was recovered. Scanner/Blink sketches provide no sensor acquisition provenance.

“Raw” below means the accelerometer **specific-force vector including gravity response**, not raw ADC counts and not BNO gravity-subtracted linear acceleration. NDOF-mode vector outputs may already include internal calibration; external corrections must describe the same operating mode and must not be applied twice.

## 2. Assessment of every sensor CSV

All 17 root Honeywell sensor CSVs were parsed read-only. There are 11 legacy telemetry files (one header-only), two V5 telemetry files representing one byte-identical experiment, and four summary files. Every original telemetry row has its expected field count. Full per-field statistics, numeric finiteness, native covariance, adjacent repeated vectors, motion-candidate runs, calibration distributions and line-level timestamp anomalies are retained in `docs/stage8_audit_final/assessment.json`.

Timing below uses **recorded device labels**, not verified simultaneous acquisition times or sensor ODR. Effective rate is `(rows−1)/(last−first)`; the corrupted log demonstrates why this alone is inadequate.

| CSV | Rows | Span s | Endpoint rate Hz | Adjacent dt min / median / max ms | Motion-candidate rows* | UI-invalid barometer rows |
|---|---:|---:|---:|---|---:|---:|
| `Honeywell_20261112_172731.csv` | 564 | 68.361 | 8.2357 | 112 / 123 / 124 | 116 | 2 |
| `Honeywell_20261112_174423.csv` | 212 | 25.547 | 8.2593 | 112 / 121 / 127 | 55 | 2 |
| `Honeywell_20261112_174455.csv` | 168 | 20.359 | 8.2028 | 112 / 123 / 127 | 19 | 2 |
| `Honeywell_20261112_174523.csv` | 298 | 35.820 | 8.2915 | 112 / 120 / 126 | 16 | 2 |
| `Honeywell_20261112_174604.csv` | 0 | — | — | Header only | — | 0 |
| `Honeywell_20261112_174839.csv` | 4532 | 542.057 | 8.3589 | 117 / 120 / 124 | 3655 | 2 |
| `Honeywell_20261112_175923.csv` | 5527 | 661.142 | 8.3583† | −571834369 / 120 / 571834610† | 5222 | 2 |
| `HoneywellDashboard_20261112_182453.csv` | 549 | 65.572 | 8.3572 | 117 / 120 / 122 | 374 | 2 |
| `HoneywellDashboard_20261112_185323.csv` | 248 | 29.551 | 8.3584 | 117 / 120 / 122 | 51 | 0 |
| `HoneywellDashboard_20261112_185509.csv` | 1612 | 192.732 | 8.3588 | 117 / 120 / 122 | 1031 | 0 |
| `HoneywellDashboard_20261112_193640.csv` | 4526 | 553.817 | 8.1706 | 119 / 122 / 126 | 3731 | 0 |
| `Honeywell_Static_RAW_20261112_223142.csv` | 2444 | 116.402240 | 20.9876 | 39.992 / 40 / 232.904 | 2444 | 0 |
| `Honeywell_Static_STATIONARY_20261112_223142.csv` | 2444 | 116.402240 | 20.9876 | 39.992 / 40 / 232.904 | 2444 | 0 |

*These are **diagnostic candidates**, using the existing logger's motion thresholds and nominal unit interpretations: acceleration norm within 1.2 m/s² of 9.80665, gyro norm ≤3 deg/s and linear norm ≤1.5 m/s². They are not calibration checks or independent evidence of physical rest. Every consecutive candidate/noncandidate interval is recorded with its original line/tick range in the JSON. Noncandidate intervals indicate measured motion or a failed heuristic, not independently measured UAV motion. No interval is promoted to verified stationary initialization from these thresholds.

†At physical CSV line **4771** (header is line 1), `time_ms` is `572406896`, between `572286` and `572527`. The forward and backward intervals are corrupt. It is retained unchanged and is not integrated, truncated, unwrapped or interpolated into a plausible epoch. The other real logs have no nonincreasing device labels. Legacy files have no sequence counter, so lost conversions cannot be counted from row cadence alone.

| Summary CSV | CSV rows | Interpretation |
|---|---:|---|
| `Honeywell_Static_SUMMARY_20261112_202615.csv` | 5 | Zero captured sensor rows; warning only |
| `Honeywell_Static_SUMMARY_20261112_202719.csv` | 5 | Byte-identical zero-capture summary |
| `Honeywell_Static_SUMMARY_20261112_202750.csv` | 5 | Byte-identical zero-capture summary |
| `Honeywell_Static_SUMMARY_20261112_223142.csv` | 73 | Derived statistics, not fresh measurements; 120.03 s wall capture and 2444 candidate rows |

The raw/static V5 files share SHA256 `2b94ecde804eecbadc68c9b203e535aaf8cb8b20cc4d568a9aaa437661dfdde9`. They must never be concatenated or counted as two independent runs.

### Verified and unresolved fields

| Fields | Saved V3 meaning / SI conversion | V5 and navigation limitations |
|---|---|---|
| `ax,ay,az` | `VECTOR_ACCELEROMETER`, m/s², includes gravity response | V5 producer definition and sensor-to-body axes unverified; positive static z cannot be assumed body-down |
| `linear_x/y/z` or `linx/y/z` | Gravity-subtracted BNO linear acceleration, m/s² | Never drives the ECEF INS; never substituted for raw specific force |
| `gx,gy,gz` | `getVector(VECTOR_GYROSCOPE)` degrees/s → multiply by π/180 | V5 units unverified; generic sensor-interface documentation does not override the concrete `/16` V3 path |
| `mx,my,mz` | µT → multiply by 10⁻⁶ | Requires independently verified hard/soft iron, mounting, local field and conversion identity |
| `pressure_hpa` | Compensated hPa → multiply by 100 | Per-conversion timing/freshness, uncertainty and baseline provenance missing |
| `temperature_c` | Driver die temperature in °C | Not automatically atmospheric-column temperature |
| `relative_alt_m` | First-reference atmospheric pressure ratio, metres | Not surveyed/geodetic height; not an independent observation in addition to pressure |
| `gravx/y/z`, `qw/qx/qy/qz`, Euler outputs | Fused outputs expected by V5 consumer | Producer, quaternion frame/sign/reference and independence unverified; excluded from adapter inputs |
| `time_ms` / `t_us` | V3 `millis()` / V5 consumer-declared microseconds | No verified interval averages, per-sensor acquisition epochs, clock scale/offset or UTC mapping |
| `seq`, `baro_new` | V5 row sequence and intended freshness flag | Row count is not automatically an IMU/magnetic conversion count; readiness semantics unverified |
| `host_utc` | Host receipt timestamp | Never substituted for a physical acquisition time |
| `cal_*`, status/error fields | Status integers, not uncertainty | Incomplete calibration observed; even status 3 is not independent physical calibration evidence |

Source-backed V3 unit definitions do **not** establish historical file-to-build identity. No existing recording has a complete verified navigation conversion contract.

### V5 timing, repeats and frozen orientation

Sequence runs 1–2444 without gaps. The local median period is 40 ms, but **98 intervals exceed 80 ms**, recurring every 25 rows, with gaps around 230 ms. The overall rate is 20.9876 Hz, not 25 independent measurements per second. Periodic blocking is a possible explanation; its cause is not established without the producer. No missing samples are fabricated.

There are 1359 `baro_new=1` and 1085 `baro_new=0` rows. Pressure never changes while the flag says cached; 227 declared-new rows equal the preceding pressure at logged precision. These observations are compatible with caching/quantization but do not verify conversion-ready semantics. Freshness cannot be inferred from a change in numeric value. Adjacent identical V5 vectors occur 28 times for acceleration, 26 for gyro and 484 for magnetics; these counts are not independently identified duplicate conversions.

Host receipt span is 116.241704 s, versus 116.402240 s in device labels. Host interarrival min/median/max is 21.779/40.577/248.607 ms. The differential span is −0.160536 s; neither oscillator drift nor sensing latency can be uniquely inferred from this buffered receipt series. The receipt times are 2026-11-13 04:31:46.248098–04:33:42.489802 UTC (November 12, 22:31:46–22:33:42 Central). They are not a verified acquisition UTC map.

Every V5 row has `stationary_candidate=1` and `quality_flags=calibration_below_3`. System, accelerometer and magnetic calibration remain **0 throughout**; gyro is 0 for 5 rows and 3 for 2439. Diagnostics are constant (`sys_status=5`, `self_test=15`, `sys_error=0`), which does not certify measurement quality. There are 36 NaNs each in `relative_alt_m` and `reference_hpa`; pressure/temperature remain finite. Missing derived altitude is not grounds to fabricate a baseline or discard unrelated raw IMU diagnostics.

All 2444 rows have exactly the same logged quaternion `(0.999, −0.037, 0.002, 0)`, Euler `(359.937°, 4.25°, −0.187°)`, and gravity `(−0.03, −0.73, 9.77)`. Quaternion norm is approximately 0.999687 at this coarse precision. Normalizing it would not establish its frame, freshness or reliability. Frozen fusion output is an observed condition; sensor failure, firmware caching and operating-mode explanations remain unproven. Zero heading scatter is not heading accuracy.

Seven legacy logs each contain two barometer rows outside the existing UI's 300–1100 hPa / −40–85 °C heuristic (14 rows total), including pressure around 1420 hPa and temperature down to about −248 °C. Cause is unresolved. The 19:36:40 record instead has near-zero/negative temperatures within those UI bounds; it is not silently assumed to be room-temperature data. UI bounds are diagnostic, not newly calibrated deployment limits.

## 3. Stationary statistics and calibration findings

The following are descriptive native-field mean and sample standard deviation over the one V5 capture. Units remain **provisional for V5**, inherited from consumers and analogous V3 code. They are not calibrated sensor accuracy, white-noise densities, independent sample uncertainty or EKF bias estimates.

| Field | Mean x / y / z | Sample SD x / y / z | Nominal native units |
|---|---|---|---|
| Accelerometer | −0.029828 / −0.704407 / 9.619980 | 0.010909 / 0.011956 / 0.013762 | m/s² |
| Gyro | −0.008210 / −0.000376 / 0.004600 | 0.074957 / 0.102960 / 0.090816 | deg/s |
| Magnetic | −26.805164 / −5.740694 / −82.548686 | 0.517956 / 0.461804 / 0.632644 | µT |
| Pressure | 987.859050 | 0.023071 | hPa |
| Temperature | 22.446622 | 0.008655 | °C |
| Derived relative altitude (2408 finite rows) | −0.214113 | 0.196841 | m |

Mean acceleration norm is **9.645794**, versus mean fused gravity norm 9.797280 in nominal m/s². Mean linear-acceleration norm is 0.149344. The RMS component discrepancy in `accelerometer − fused_gravity − linear` is about 0.01301 in native acceleration units. This algebra supports the intended distinction between channels but does not independently verify the physical specific-force definition or calibration.

Mean magnetic norm is **86.9842 µT** under the nominal interpretation (range 84.6686–88.9982). That exceeds the old 20–80 µT synthetic/UI screen. The screen is not enlarged to make the recording initialize; nor is this alone proof of defective hardware or interference without a surveyed local field. Magnetic lag-one correlations are approximately 0.202/0.353/0.205; repeated values, quantization, irregular timing and calibration uncertainty make `sample_SD/sqrt(N)` an unjustified initialization covariance.

The gyro mean is a measured stationary-candidate mean, not uniquely a gyro bias. Estimating bias needs verified units/axes, genuine rest, attitude and the Earth-rate subtraction `mean(gyro)−R.T omega_E`, with uncertainty. Accelerometer bias cannot be recovered uniquely from this one unknown pose; unknown tilt, scale, gravity model and mounting are confounded. No offsets, scale factors, magnetic ellipsoid, Allan/noise density or thermal model are fitted and promoted to hardware calibration. The reference value 987.835 hPa becomes finite after 36 rows, but its collection/averaging uncertainty and correlation with the replay measurements are unknown.

### Real Stage 7.2 initialization result

Every nonempty real recording is refused **before numerical Stage 7.2 fitting**, because prerequisites are missing. `docs/stage8_audit_final/initialization_refusals.json` lists exact reasons for each file; `docs/stage8_real_replay/replay.json` is the actual CLI refusal for the stationary raw capture. No synthetic prior, surveyed site, magnetic reference, mounting, rest flag or covariance was inserted just to call the optimizer.

For the V5 stationary file the missing evidence includes: exact producer/build and units; raw specific-force definition; sensor-to-body mounting; IMU conversion identity and interval timing; magnetic acquisition identity/epoch; barometer freshness/epoch; calibrated IMU process noise; independent rest evidence; ECEF position/velocity prior; magnetic calibration/local reference; pressure uncertainty/independent datum/reference covariance. Incomplete calibration is also directly observed. Fused quaternion convention remains unverified and is excluded regardless.

The legacy files additionally lack per-conversion IDs and have only a loop-start timestamp. Some status values reach 3 temporarily, but that does not fill the mounting, timing, noise, independent rest and initial-condition gaps. The corrupt-timestamp file needs an explicitly validated segment/epoch policy before any later integration. Empty and summary files are not measurement sources.

## 4. Read-only adapter implementation

New `src/honeywell_nav/recorded_sensors.py` separates inspection from admission:

- `load_csv` reads exact original strings into immutable records, preserves field order, physical line identity and SHA256, and records malformed row lengths. No serial/UI module is imported, and original files are never rewritten.
- `assess` in `tools/audit_real_sensors.py` computes **diagnostics** from recognized schemas without asserting calibration. Historical interpretation is not an admitted `ImuSample`.
- `SensorContract` binds a verified external description to the exact dataset SHA256 and boot/reset epoch. It requires firmware, clock, mounting, conversion, interval and calibration evidence; explicit units; a proper sensor-to-body rotation; raw-force fields; and per-row health/calibration requirements. No contract is supplied for the real logs because that evidence is absent.
- `adapt` creates `ImuSample`, `Acquisition` and immutable sensor events only with such a contract. Acceleration stays m/s², gyro becomes rad/s, raw magnetic vectors become T, and compensated pressure becomes Pa. IMU vectors rotate into body axes. Magnetics stay in sensor axes until the **existing magnetic calibration** applies hard/soft iron and sensor-to-body rotation once.
- Optional magnetic/pressure channels require their own recorded conversion counters and common-clock acquisition epochs. There is no row-number conversion ID, host-time substitute, inferred `baro_new` counter, or replacement of missing values. A row counter can be used only after external evidence explicitly establishes its actual conversion semantics.
- Time/counter tokens are parsed with exact integral validation, including values serialized as `123.0`. Fractional integers are rejected, not truncated as in the old stationary consumer. Clock reset, wrap, negative/out-of-order conversions and conflicting reuse of an ID are refused. Separate verified epochs must be processed independently; no automatic wrap repair is enabled.
- Equal-valued measurements with different verified conversion IDs remain fresh. Exact retransmissions retain the same ID and become nonfresh. Changed payloads under a reused ID are errors. Missing/nonfinite values are invalid events; missing optional counters are reported and omitted. Missing IMU coverage stops propagation.

Only `ax/ay/az`, `gx/gy/gz`, `mx/my/mz` and compensated pressure fields are supported for navigation. Linear acceleration, fused gravity/quaternions/Euler angles, relative altitude, raw register counts and unverified units are rejected. IMU internal/static calibration must match the vector mode; remaining additive biases belong to the navigation state. The adapter applies no guessed calibration offsets or scale corrections.

Evidence text is an accountable caller assertion, not proof that hardware was measured correctly. SHA binding prevents accidental use with another file; independent hardware verification remains essential. Source units and covariance must agree: gyro covariance scales by `(π/180)²`, magnetic covariance by `10⁻¹²`, pressure covariance by `10000` when converting their respective native units. Replay configuration takes **SI sensor covariance**, and continuous process-noise densities retain the existing explicit units; sample scatter is never silently converted to a noise density.

## 5. Offline replay architecture and supported limits

New `src/honeywell_nav/sensor_replay.py` implements the offline loop around the unchanged 17-state ES-EKF. `tools/replay_real_sensors.py` loads a CSV, external contract and explicit replay configuration, writes an exclusive-create JSON result, and plots only an admitted solution.

Initialization is either an independently established `ReplaySeed` or a call to the existing Stage 7.2 initializer through `initialize_static`. The latter requires a contiguous valid static IMU window, full externally supplied correlated sample covariance, independent rest evidence and an **actual fresh magnetic vector at the recorded endpoint**. It refuses missing synchronous initialization magnetics instead of inventing their timestamp. Initialization samples are consumed and are not reused in prediction or updates. No BNO fused quaternion is used to manufacture a seed.

The seed carries the ECEF/body-to-ECEF scalar-first state, full 17D covariance or complete 19D navigation/pressure-reference/barometric-bias joint covariance, epoch, consumed IDs, provenance and nuisance means. A correlated Stage 7.2 posterior can shift reference-pressure/bias means; replay recenters the barometric model accordingly and retains all cross-covariances. Magnetic updates use the existing 15→17 Jacobian lift, Joseph correction and right reset. Barometric corrections use the existing Schmidt tracker; every prediction and magnetic correction transports its cross-covariance. A 19D covariance cannot be silently replaced by a 17D marginal when its tracker is disabled.

IMU input must describe a verified held/averaged interval `[start,end]`. Events are sorted offline by validated acquisition epoch after within-sensor monotonicity checks. A magnetic/pressure correction inside an interval splits prediction using that interval's held input; no measurement is relabeled to match a row time. Missing or overlapping intervals, invalid IMU and excessive interval duration stop the run with the last available state and explicit failure. Optional missing pressure/magnetics are skipped without halting valid IMU propagation. Duplicate or consumed events do not shrink covariance. Correction events beyond IMU coverage are reported unused. No post-initialization IMU coverage is reported as stopped, not a successful replay.

This is offline chronological processing, not a live delayed-state buffer, timing calibration, wrap recovery or interpolation model. The continuous-white-noise and held-input approximation is inherited from the existing prediction API. Real bandwidth, interval averaging, timing uncertainty and correlated process/measurement errors need independent validation before this approximation is used operationally. No unknown time offset or systematic calibration uncertainty is hidden in arbitrary independent measurement noise.

The module contains no satellite/RF interface. Clock states remain part of the prior and propagation model but have no direct RF information here. Horizontal position and some bias/attitude directions remain weakly observed. Neither smooth output nor a finite covariance establishes absolute horizontal accuracy.

## 6. Offline results and plots

### Actual recordings

**Admitted real datasets: 0. Real EKF initialization/prediction/correction events: 0.** This is a deliberate refusal result, not a claim that a numerically forced solution converged. State, navigation bias, innovation and state-covariance plots for these files are unavailable. The status figure identifies the missing quantities explicitly rather than drawing fabricated tracks or confidence bands.

Real diagnostic figures use original recorded values with provisional-unit labels. The pressure-change plot subtracts the first observed pressure only as a display reference; it is not an independent baseline, pressure-bias estimate, altitude observation or uncertainty model.

![Real recorded channels and timing](docs/stage8_audit_final/real_static_diagnostics.png)

![Real pressure change without invented datum](docs/stage8_audit_final/real_pressure_change.png)

![Real navigation replay refusal status](docs/stage8_audit_final/real_replay_status.png)

### Separately labeled software-validation fixtures

To verify the full path without misrepresenting the real files, `tools/validate_real_sensor_pipeline.py` writes new files named `SYNTHETIC_PROTOCOL_FIXTURE.csv` under `docs/stage8_protocol_final/`. These contain independently calculated static specific force/Earth rate, known body-to-ECEF rotation, explicit conversion counters/intervals, declared noise and synthetic calibration/reference/prior metadata. They never replace or append to a real log. No satellite observations are used.

| Synthetic protocol validation | External seed, asynchronous magnetic epochs | Stage 7.2 static acquisition |
|---|---:|---:|
| Recorded fixture IMU intervals | 100 × 40 ms | 100 × 40 ms |
| Replay span | 0–4 s | 2–4 s after 0.04–2 s initialization window |
| Stored state samples including seed | 101 | 51 |
| Computed magnetic + pressure updates | 200 | 100 |
| Accepted updates (unchanged 99% gate) | 199 | 98 |
| Repeated complete output exactly identical | Yes | Yes |
| Maximum joint covariance asymmetry | 0 | 0 |
| Minimum diagonally scaled joint eigenvalue | 3.78×10⁻⁸ | 1.49×10⁻⁷ |
| Final displacement relative to seed | 0.03510 m | 0.00382 m |
| Final speed | 0.01748 m/s | 0.00330 m/s |

These are **software exercise values, not BNO055/DPS310 measurements or claimed hardware performance**. The short fixtures do not validate long-horizon statistics or real sensor consistency. All valid innovations, including the one/two gated updates, remain in replay JSON. No gate was relaxed and no covariance was repaired to pass them. NEES is not computed for the real data because no independent truth is available.

The following navigation/bias/innovation and uncertainty figures belong only to the synthetic Stage 7.2 protocol fixture. Shaded navigation/bias bands show model-conditional marginal ±1.96σ; the uncertainty figure shows 1σ. Positions are ECEF displacement from the initial nominal prior, not surveyed horizontal positions. The attitude panel is a right relative rotation and the uncertainty panel uses the existing right tangent, not BNO Euler angles.

![Synthetic protocol fixture navigation and innovations](docs/stage8_protocol_final/stage72_static/navigation_bias_innovations.png)

![Synthetic protocol fixture uncertainty](docs/stage8_protocol_final/stage72_static/uncertainty.png)

## 7. Reproducibility and complete verification

Authoritative evidence:

| Artifact | Content |
|---|---|
| `docs/stage8_audit_final/assessment.json` | Every original CSV, hashes, fields, stats, repeats, timing anomalies, calibration and motion-candidate intervals |
| `docs/stage8_audit_final/initialization_refusals.json` | Per-file refusal reasons before Stage 7.2 numeric fitting |
| `docs/stage8_real_replay/replay.json` | Actual stationary-file CLI refusal with no invented state/history |
| `docs/stage8_protocol_final/` | Explicitly synthetic CSVs, bound contracts/configurations, complete replay histories and plots |
| `docs/stage8_protocol_final/summary.json` | Software replay repeatability and covariance diagnostics |
| `stage8_regression_tests.txt` | All 226 tests, **68.773 s**, zero failures/skips |
| `docs/stage8_v1/preservation_before.json`, `preservation_after.json` | Before/after full SHA256 verification of 100 original inputs/sources plus final new-source hashes |

**All 198 existing tests and 28 new Stage 8 tests pass.** New tests cover unit conversions, strict integer parsing, explicit mounting and immutable inputs, raw-versus-linear/fused-field rejection, hash/column binding, malformed CSV, fractional status/time, resets/wrap refusal, missing data and conversion IDs, repeated/equal-valued observations, conflicting ID reuse, calibration/health failures, asynchronous epochs, IMU-gap stops, optional barometer loss, no-coverage reporting, real-data admission refusals, exact corrupt timestamp detection, frozen fusion detection, reproducible replay, covariance symmetry/PSD, quaternion normalization, Stage 7.2 consumption/handoff and plot generation. Original frame, covariance, reset, magnetic/barometric, Doppler, orbit, recording and Stage 7.1/7.2 tests remain intact.

The full real-data audit was repeated in `docs/stage8_audit_repeat/`; its assessment is **byte-identical**, SHA256 `ad21117afff30f69df8d90cacadda0126b296b427a47946deb1e7fbd76617297`. The original 100-file snapshot includes all 17 sensor CSVs, Arduino sketches, existing navigation modules/root sensor programs/reports, both original ZIPs and the IQ recording. Every before/after hash matches; no existing navigation source was changed. Earlier intermediate diagnostic/fixture directories and the 25-test intermediate targeted log are retained. `stage8_audit_final`, `stage8_protocol_final`, and the 226-test log are authoritative.

Reproduce with the existing scientific environment (`requirements-navigation-validation.txt`) and `src;tools` on `PYTHONPATH`; use new output directories because writers refuse overwrite:

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
python tools/audit_real_sensors.py --output docs/stage8_audit_new
python tools/replay_real_sensors.py Honeywell_Static_RAW_20261112_223142.csv --output docs/stage8_real_refusal_new
python tools/validate_real_sensor_pipeline.py --output docs/stage8_protocol_new
python -m unittest discover -s tests -v
```

For a **future verified recording**, the same CLI takes `--contract <file.json> --configuration <file.json>`. No usable real-hardware configuration is invented here. The fully worked synthetic files under `docs/stage8_protocol_final/` demonstrate the serialization shape and are explicitly hash-bound to their synthetic CSVs.

The contract serializes `SensorContract` fields: dataset hash/epoch/evidence, integer clock unit, actual IMU counter/start/end columns, raw vector fields/units, sensor-to-body matrix, row health requirements and maximum justified interval. Optional magnetic mapping is `[counter,time,mx,my,mz,unit,evidence]`; pressure mapping is `[counter,time,compensated_pressure,unit,evidence]`. The replay configuration separately binds its dataset hash and scenario kind, independent initialization/full covariance, unit-tagged process/clock diffusion and noise evidence, integration substep, magnetic calibration/reference/checks/SI covariance and barometric reference/checks/SI variance/bias diffusion. Stage 7.2 additionally requires its full window covariance, policy, consumed-ID set, endpoint and independent-rest evidence. These are external measured inputs, not tunable defaults filled from this report.

## 8. Rejected datasets and remaining hardware requirements

All existing real CSVs are unsupported as calibrated navigation streams in their current provenance state. They remain useful diagnostic evidence. Header-only capture and summaries are not time-series input. V5 RAW/STATIONARY are a single experiment. Legacy timestamps cannot be treated as simultaneous independent channel epochs, and the corrupt row cannot be silently repaired. Fused outputs never substitute for the missing independent initialization evidence.

The next hardware work is specific:

1. Recover the actual BNO/DPS V5 producer and archive source/build/core/library versions, board/sensor identities, register units/remap, operating modes, ODR/filter/oversampling settings and health/status meanings. Bind each new log to that configuration. The ISM330 archive does not replace it.
2. Verify IMU and magnetic sensor-to-body axes with controlled poses/rates, including signs, right-handed body forward/right/down and the body-to-ECEF convention. Test any BNO quaternion separately for diagnosis; do not fuse it independently with its raw vectors.
3. Record per-sensor conversion-ready/counter evidence, acquisition interval/epoch, boot/reset identity, overflow/drop/error counts and host receipt time separately. Explain the every-25-row V5 gaps and bound clock scale, timing jitter and channel delays. A verified mapping is needed before automatic reset/wrap or UTC alignment support.
4. Collect independent multi-orientation accelerometer calibration and gyro thermal/rate/stability data. Characterize residual internal calibration and temperature dependence, noise PSD/correlation and bias random walks. A single gravity vector cannot identify accelerometer bias. Remove Earth rotation only with justified attitude/rest and uncertainty.
5. Calibrate magnetic hard/soft iron and mounting in the exact device mode; verify true-north field/reference at the actual site/date, motors/current-dependent interference and systematic field uncertainty. Investigate the observed ~87 nominal µT field and frozen fusion without treating a generic threshold as a diagnosis.
6. Characterize compensated DPS310 pressure noise, latency, readiness and temperature behavior. Establish an independent pressure reference/datum with covariance and shared baseline correlations; assess weather, rotor wash and lever arms. Do not reuse derived altitude as a second observation of the same pressure.
7. Supply an allowed initial ECEF position/velocity prior and independent rest/heading evidence. Keep independent surveyed/GNSS truth outside the estimator for later validation. Absolute horizontal position and real NEES/coverage cannot be claimed from IMU/magnetic/barometric logs alone.
8. Validate longer independently measured stationary and moving datasets, nonlinear uncertainty, timing/process correlation and missing-data behavior before live use. Physical acquisition-to-output latency remains unmeasured. No SDR acquisition, synthetic RF injection into real replay, firmware flashing or experimental navigation accuracy claim occurred in Stage 8.
