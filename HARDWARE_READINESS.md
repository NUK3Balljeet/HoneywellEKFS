# Stage 8.2 — readiness decision

## Physical observation update — 2026-11-16

The operator reports an Arduino Uno on **COM8**, with the existing Honeywell V3 dashboard receiving live telemetry. The original November 15 inventory below remains historical, not the current connectivity conclusion. No agent opened a port or changed firmware. This is not evidence that the Stage 8.1 AMG acquisition firmware is installed: the dashboard reports mode **12 (NDOF)**; exact flashed source/build remains unverified.

| Observation | Evidence/status |
|---|---|
| Live parsed telemetry | **PASS, narrowly scoped to displayed reception**: operator reports 221 samples/0 invalid rows; supplied screenshot separately shows 793 samples/0 invalid rows. These are distinct counter snapshots, not measured sample rates |
| Calibration display | Observed system 0/3, gyro 3/3, accel 0/3, mag 0/3. External sensor calibration/heading accuracy **INCONCLUSIVE**; gyro flag 3 is not a calibrated bias estimate |
| Acceleration | Operator reports magnitude approximately 9.64 m/s²; screenshot shows gravity-scale response. Physical specific-force definition, scale, bias, mounting and independent rest remain **INCONCLUSIVE** |
| Pressure | Operator reports approximately 993.7 hPa; screenshot shows two Bad baro events. Clean pressure qualification **INCONCLUSIVE**; invalid values/times/causes not supplied |
| Recording | Screenshot says Not recording. Separate stationary/motion CSVs **NOT_RUN** until actual saved artifacts and operator observations are supplied |
| Identity/electrical/preservation | Board markings, breakout revisions, voltage compatibility, mounting and backup review remain unresolved; a functioning feed does not complete E00 |
| Navigation admission | **BLOCKED / diagnostic-only**. No calibrated replay, mode-history/freshness claim, independent timing table or bypass of existing admission guards |

Evidence and status history are retained in `docs/stage82_v1/physical_session_20261115T210023540955Z/bringup_record.json`, with the supplied screenshot and the prior record preserved alongside it. Follow [V3_DIAGNOSTIC_COLLECTION.md](V3_DIAGNOSTIC_COLLECTION.md) using the existing dashboard connection. Recording does not require a reconnect/upload; do not launch the HWA1 logger against this V3 stream.

As of 2026-11-15: **software preparation complete; physical bring-up pending; recording admission blocked.** No port opened, target reset, upload, EEPROM access, sensor read or physical experiment was performed. No experimental navigation accuracy is claimed.

## Confirmed by local software evidence

| Item | Evidence/result |
|---|---|
| Release identity | Build `30315e4fc4a27d11`; tag v8.1.0/commit `1ddc6b8355d751e657ba02b4f82cb56f37dc49d9`; clean nested firmware repository |
| Build provenance | Archived compile succeeded; source/library hashes match; application HEX record checksums, EOF, non-overlap and Uno application address range pass |
| Size | 15,256 flash bytes; archived compile reports 1,030 static RAM bytes; real stack/fault margin unmeasured |
| Tools | Local CLI 1.6.0, AVR core 1.8.8, avrdude 8.0-arduino.1; command help captured without accessing a device |
| OS enumeration | COM3/COM4 Bluetooth only; no USB serial candidate in this snapshot; board connectivity itself is not established |
| Existing safeguards | Logger defaults unverified/not admitted; physical epoch/counter columns remain blank; promotion requires external evidence and existing Stage 8 checks |
| New software | Read-only `tools/bench_preflight.py`; five software-only tests for release/hash/HEX/no-device-access behavior |

Detailed machine-readable inventory: `docs/stage82_v1/preflight.json`. Inventory never selects a port or opens one. Absence of a candidate can reflect cable/driver/power/enumeration issues; it is not a diagnosis.

## Pending manual evidence and blocked actions

| Pending item | Required evidence | Consequence while missing |
|---|---|---|
| Board/MCU/bootloader | Markings, photographs, actual bootloader capabilities and physical port association | No target selection/upload |
| Breakout electrical compatibility | Actual schematics/ratings, measured rails/pull-ups, wiring inspection | No powered sensor interaction |
| Existing firmware/EEPROM ownership | Source/config archive, valid backup or explicit owner preservation decision, restore plan, last-16-byte review | No reset/read/upload approval inferred |
| Actual sensor identities/addresses/config | Startup IDs/registers plus physical asset evidence and approved bus observations | No verified measurement interpretation |
| BNO firmware/INT capability | Internal SW revision and conditional DRDY experiment, appropriate wiring and sole status owner | BNO conversion identity/time unknown |
| DPS freshness | LOW/command/HIGH/read/clear trace, failure behavior and bracket uncertainty | Pressure epochs unverified |
| Units, scale and mounting | Independent rotations/poses/field/pressure references, axis diagram and uncertainty | No calibrated SI/body measurements |
| Calibration and environment | Independent holdouts, temperature range, magnetic interference, pressure baseline and shared uncertainty | No justified initialization/noise models |
| Independent rest | External motion reference with stated resolution synchronized to intervals | No stationary initialization |
| Timing/synchronization | Clock drift, filtering/sample support, latency, missed-event behavior, independent associations | No SensorContract timing table |

## Objective recording-admission criteria

Every mandatory row must pass; a software check is necessary but cannot certify the physical truth of an uploaded evidence file. Budgets must be chosen and signed **before** collecting qualification/holdout data, using intended filter requirements and independent reference uncertainty. Missing budgets yield INCONCLUSIVE, not PASS.

| Gate | Automatic check | Independent hardware evidence |
|---|---|---|
| Provenance/integrity | All capture files/manifests/evidence SHA256 match; unique asset/session/build/boot association, complete startup metadata | Photographed assembly/firmware/configuration matches that capture |
| Transport | Valid HWA1 schema/CRC, complete rows, monotonic sequence/time per boot; no unexplained corrupt/gap/duplicate/reset/partial tail in selected clean interval | Explain resets and delimit independently justified intervals; preserve failed runs |
| Sensor health | Successful reads/init/config matches, expected self-test/status, zero unexplained error-counter increments | Measured power/bus stability and actual sensor revision/health interpretation |
| Specific force/units | Explicit allowed raw fields, finite conversion, corrections applied once; no linear-accel/fused-quaternion substitution | Gravity response, known-rate gyro scale, magnetic/pressure scales and reference uncertainties |
| Freshness/time | Unique independent timing associations, valid read/command bounds; new DPS pairs only; adapter timestamp/counter validation | Demonstrated physical conversion identification, timing support/filter delay/clock bounds within preregistered budget; ambiguity rejected |
| Calibration/mounting | Valid affine matrices, proper rotation, finite covariance, sufficient rank/coverage and holdout checks | Traceable known poses/rates/field, measured mounting and supported temperature/environment; holdout residuals within declared uncertainty budget |
| Rest and noise | Existing stationarity gates, diagnostic statistics and noise/covariance validation | Independent rest labels and measured false-accept performance; justified PSD/correlation/shared-calibration treatment |
| References/priors | Required magnetic/pressure/location/prior fields and existing SensorContract checks | Independent field/declination/pressure baseline and location/attitude prerequisites with uncertainty |
| Replay | Existing Stage 7.2 acceptance and Stage 8 replay checks, finite/symmetric stable covariance, measurement-consumption tracking | Interpretation limited to demonstrated observability; no absolute horizontal accuracy without external reference |

The promotion bridge requires hash-bound `hardware_identity`, `units_and_scale`, `mounting`, `IMU_calibration`, `magnetic_calibration`, `independent_rest`, `noise_characterization`, `magnetic_reference`, `pressure_reference`, and `physical_timing_and_freshness` artifacts. It also requires a separate timing CSV associating packet seq with `imu_counter`, `imu_start_us`, `imu_end_us`, `mag_counter`, `mag_us`, `pressure_counter`, `pressure_us`. **Polling sequences and host receipt times cannot fill those fields.** Explicit IMU calibration and uncertainty treatment are mandatory; the bridge applies them once. Calibration, reference and nuisance correlations must survive initialization/replay, not disappear into reduced diagonal covariance.

Current Stage 8.1 firmware has unknown BNO freshness and no physical BNO epoch. Consequently even an otherwise perfect new HWA1 capture is **not currently eligible for calibrated EKF replay**. Interrupt investigation may require a separately reviewed instrumentation release and operator approval; do not change existing firmware or bypass admission in this stage.

## Verification and preservation

Full regression: **264 tests passed (259 existing + 5 new), 73.521 s**; detailed output in `docs/stage82_v1/regression_tests.txt`. Existing numerical diagnostics include roundoff-scale negative covariance eigenvalue warnings (not clipped); these are retained in the log, not interpreted as physical validation. PowerShell guide blocks were parsed without execution; device-command flag syntax was checked against installed tool help, not a connected target. Original-file hashes are checked against the 186-file pre-stage snapshot in `preservation_before.json`; `preservation_after.json` confirms **186 unchanged, zero mismatches**. Existing firmware/logger/adapters and original recordings remain unchanged.

Physical tests E00–E10: **NOT RUN**. All acquisition, calibration, timing and integration acceptance evidence remains pending. Stop before any physical firmware upload or destructive operation; future operator approval is specific to the inspected target and action.
