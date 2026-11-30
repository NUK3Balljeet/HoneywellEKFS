# Honeywell GNSS-Denied Navigation: Project Audit

Audit date: November 13, 2026 (America/Chicago). Project: University of Minnesota aerospace engineering senior design, sponsored by Honeywell.

## 1. Scope, evidence, and readiness

This is a pre-implementation audit of the complete local `HoneywellEKFS` directory. Existing files were read without launching sensor acquisition, importing application modules, flashing hardware, installing dependencies, or changing source/data. Only this report was added. The investigation recursively enumerated hidden and ordinary files, inspected project Python and Arduino programs, relevant vendor driver implementations and examples, parsed all CSVs, checked all seven Python files with `ast.parse`, examined library metadata, and listed the bundled visualization ZIP without extracting it. No project-specific AGENTS.md was found in the project or its immediate parent.

**Finding:** this directory contains sensor collection/display software and recorded telemetry, not a navigation implementation. It supports BNO055 and DPS310 interfaces in code. There is no local evidence of an SDR model, satellite signal capture, satellite identification, Doppler extraction, TLE/SGP4 integration, or ES-EKF. The requested 500 m accuracy and <200 ms end-to-end latency are project targets, neither demonstrated nor presently measurable from these files.

Evidence terminology throughout:

- **Observed:** directly in local source, metadata, or datasets.
- **Inferred:** plausible interpretation, explicitly subject to confirmation.
- **Proposed:** a design recommendation, not implemented functionality.
- **Unverified:** requires hardware, provenance, additional files, or experiment.

No hardware was connected or tested during this audit. Parsed historical telemetry supports the existence of a previous acquisition workflow, but does not establish which physical board is currently attached or which firmware produced each log.

## 2. File and directory inventory

There were **91 existing files**: 7 Python, 24 Arduino `.ino`, 17 CSV, 7 C++ `.cpp`, 12 headers, 6 Markdown, 6 `.txt`, 4 `.properties`, and one each `.mk`, `.pde`, `.jpg`, `.obj`, `.mtl`, `.zip`, plus two extensionless license files. No standalone `.c`, requirements/lock file, Python package manifest, automated project test suite, TLE file, IQ recording, project README, wiring diagram, or version-control directory was present. Counts exclude this newly created report and members inside the ZIP.

### 2.1 Project-owned programs and directories

| Path | Role and observed behavior |
|---|---|
| `honeywell_logger.py` | Minimal COM8/115200 serial CSV logger; accepts `DATA,` records with 23 values; stores strings without numeric/physical validation; executes acquisition at module top level. |
| `honeywell_dashboard.py` | Original Tkinter/Matplotlib dashboard and CSV recorder for 23-field telemetry; unbounded inter-thread queue; redraws plots per sample. |
| `honeywell_dashboard_v2.py` | Same 23 fields; bounded queue (800), numeric/range screening, invalid barometer fields replaced by NaN, separate 60 ms queue and 250 ms plot callbacks. |
| `honeywell_dashboard_v3.py` | Same schema and bounded queue; adds stale-data, calibration, mode and frozen-heading warnings and barometer rejection count. A comment references V4 firmware, which is absent. |
| `honeywell_dashboard_v5.py` | 36-field V5 schema; optional trailing `END`; sequence-gap reporting; quaternion/gravity/status fields; lock-protected recording in serial worker before UI queue; 70 ms pump, 300 ms plots; adds `pc_received_utc` to new logs. |
| `honeywell_stationary_capture.py` | Strict V5 `DATA,...,END` parser; timed capture, motion threshold classification, UTC receipt time, quality flags, raw/subset/summary CSVs. |
| `SENSORDATACOLV1/honeywell_stationary_capture.py` | Byte-identical copy of root stationary capture script, SHA256 `16b01ef4a0587fcf5de633d9efe6ff6a5851c44c8b2c2836f80e9f937d7e272e`. Different default output location because output defaults beside the script. |
| `SENSORDATACOLV1/SENSORDATACOLV1.ino` | V1 human-readable BNO055/DPS310 readout, not CSV. Documents UNO R3; 500 ms loop delay; requests DPS310 pressure/temperature 64 Hz, 64-sample oversampling; enables external BNO crystal. |
| `ENOCH/ENOCH.ino` | V3 23-field CSV collector; BNO default fusion mode, DPS310 requests 16 Hz/16-sample oversampling; `millis()` before sequential reads; 100 ms delay plus acquisition/output time; mode diagnostics every 10 samples; first positive pressure baseline. |
| `sketch_nov12a/sketch_nov12a.ino` | I2C address scanner, addresses 1–126, repeat delay 3 s. Address response does not identify sensor type. |
| `Blink/Blink.ino`, `Blink/Blink.txt` | Arduino LED sanity example and one-line description. |
| `HONEYWELLPROJ/` | Present but empty, including recursive/hidden enumeration. |
| `libraries/` | Four bundled third-party Arduino libraries, detailed below. |

**Critical provenance gap:** neither project sensor sketch emits V5 sequence, microsecond, quaternion, gravity, freshness and status fields. No V4/V5 collector firmware exists in this directory. The folder name `SENSORDATACOLV1` is not evidence that its Python V5 consumer is compatible with its V1 sketch. Preserve the logs and recover the actual acquisition firmware before relying on their units, timing, and fusion configuration.

### 2.2 Every CSV

All 17 CSV filenames appear individually in section 4, including the empty capture and four statistics files. There are 11 legacy telemetry CSVs, two V5 telemetry CSVs, and four summary CSVs. No satellite, Doppler, orbit, GNSS ground-truth, or flight truth columns exist in any of them.

### 2.3 Bundled C/C++, Arduino, configuration, and documentation inventory

Paths below are relative to `libraries/`; brace groups enumerate actual individual files rather than speculative files.

**Adafruit_BNO055/** (version 1.6.4):

- Driver: `Adafruit_BNO055.cpp`, `Adafruit_BNO055.h`.
- Math headers: `utility/imumaths.h`, `utility/matrix.h`, `utility/quaternion.h`, `utility/vector.h`.
- Examples: `examples/bunny/bunny.ino`, `examples/position/position.ino`, `examples/rawdata/rawdata.ino`, `examples/read_all_data/read_all_data.ino`, `examples/restore_offsets/restore_offsets.ino`, `examples/sensorapi/sensorapi.ino`, `examples/webserial_3d/webserial_3d.ino`.
- Configuration/docs: `library.properties`, `README.md`, `LICENSE`, `code-of-conduct.md`, `OBJLoader/OBJLoader.txt`, `examples_processing/cuberotate/serialconfig.txt`.
- Visualization assets: `assets/board.jpg`, `examples_processing/cuberotate/cuberotate.pde`, `examples_processing/cuberotate/data/bunny.obj`, `examples_processing/cuberotate/data/bunny.mtl`, `OBJLoader/OBJLoader.zip`.
- The ZIP has 449 entries including Processing/Java visualization examples, JARs and macOS metadata; it was not extracted or executed. It is a vendor visualization resource, not evidence of hidden project navigation code.

**Adafruit_BusIO/** (version 1.17.4):

- Source: `Adafruit_BusIO_Register.cpp`, `Adafruit_GenericDevice.cpp`, `Adafruit_I2CDevice.cpp`, `Adafruit_SPIDevice.cpp`.
- Headers: `Adafruit_BusIO_Register.h`, `Adafruit_GenericDevice.h`, `Adafruit_I2CDevice.h`, `Adafruit_I2CRegister.h`, `Adafruit_SPIDevice.h`.
- Examples: `examples/genericdevice_uartregtest/genericdevice_uartregtest.ino`, `examples/genericdevice_uarttest/genericdevice_uarttest.ino`, `examples/i2c_address_detect/i2c_address_detect.ino`, `examples/i2c_readwrite/i2c_readwrite.ino`, `examples/i2c_registers/i2c_registers.ino`, `examples/i2corspi_register/i2corspi_register.ino`, `examples/spi_modetest/spi_modetest.ino`, `examples/spi_readwrite/spi_readwrite.ino`, `examples/spi_register_bits/spi_register_bits.ino`, `examples/spi_registers/spi_registers.ino`.
- Configuration/docs: `CMakeLists.txt`, `component.mk`, `library.properties`, `README.md`, `LICENSE`.

**Adafruit_DPS310/** (version 1.1.6):

- Driver: `Adafruit_DPS310.cpp`, `Adafruit_DPS310.h`.
- Examples: `examples/dps310_sensortest/dps310_sensortest.ino`, `examples/dps310_simpletest/dps310_simpletest.ino`.
- Configuration/docs: `library.properties`, `README.md`, `license.txt`, `code-of-conduct.md`.

**Adafruit_Unified_Sensor/** (version 1.1.15):

- Source/interface: `Adafruit_Sensor.cpp`, `Adafruit_Sensor.h`.
- Example: `examples/sensortest/sensortest.ino`.
- Configuration/docs: `library.properties`, `README.md`, `LICENSE.txt`.

The vendor examples support driver demonstrations, calibration, and visualization. They are not project acceptance tests. Keep their license notices if reused; the DPS310 license is BSD-style, BNO055/BusIO MIT-style, and Unified Sensor includes Apache 2.0 text.

## 3. Available hardware and software

### 3.1 Hardware supported by source

| Component | Exact evidence | Limits of the conclusion |
|---|---|---|
| IMU | Bosch BNO055 API via Adafruit driver; accelerometer, gyro, magnetometer, fused Euler, linear acceleration; V5 consumers also expect gravity and quaternion. | Physical breakout revision, authenticity, mounting, register configuration, bandwidth and actual internal update rates are unverified. |
| Magnetometer | BNO055 integrated magnetic measurement via `VECTOR_MAGNETOMETER`. | No separate magnetometer supported in project code; generic vendor references to other sensors are not project hardware. |
| Microcontroller | UNO R3 explicitly documented in V1/V3 sketches; `Wire` I2C, Arduino timing, serial. | Actual attached board and uploaded image not inspected. Board/core version and build recipe absent. |
| Barometer | DPS310, `begin_I2C(0x77)`; pressure/temperature and startup-relative altitude. | Hardware is supported in source and logs contain pressure; V5 acquisition configuration unknown. |
| BNO I2C | `Adafruit_BNO055(55, 0x28, &Wire)`; 55 is software sensor ID. | Address and ID do not uniquely identify a physical unit. |
| Host/transport | Python PC serial, default COM8, 115200 baud; Tk desktop UI. | COM8 is a workstation setting, not a portable hardware identity. USB bridge, host CPU and flight compute platform unknown. |
| SDR/RF | None identified. | SDR model, LO stability/reference, antenna(s), receiver bands, sample rates, gain, front-end filtering, power and clocks all missing. |
| Other flight hardware | No flight controller, motor, GNSS truth receiver, PPS, external time source or autopilot interface identified. | Must obtain separately; do not infer physical availability from the project objective. |

V1 enables an external BNO crystal through the API; this does not prove one is fitted. V3 does not explicitly enable it. The sketches use `bno.begin()` whose bundled header defaults to `OPERATION_MODE_NDOF` (0x0C). These are fusion-mode outputs, not necessarily uncalibrated ADC samples. Startup sensor range/filter configuration is not explicitly captured by the project. Do not assign noise densities or sensor specifications from product-family expectations.

### 3.2 Dependencies and execution checks

Existing Python uses pyserial, Matplotlib, Tkinter, and standard-library csv/math/queue/threading/time/datetime/pathlib/statistics/argparse/collections. NumPy/SciPy are not used in existing project programs. Arduino needs its core, Wire, the four bundled libraries, and EEPROM for the vendor offset example. Arduino CLI was not found on PATH; compilation and board access were not attempted.

The inspected `python` interpreter was **3.14.7**. Distribution metadata reports NumPy **2.5.4**, Matplotlib **3.11.2**, pyserial **3.5**. SciPy, sgp4, Astropy and pytest were not installed in that interpreter. This is an environment snapshot, not a complete inventory of all machines, interpreters, or Arduino IDE libraries. AST parsing succeeded for all seven Python files; that proves syntax only, not importability, Tk backend compatibility, live sensor behavior, or correctness.

Proposed dependencies: NumPy, SciPy, Matplotlib, pyserial, sgp4, a verified frame/time library such as Astropy, and pytest. Select mutually compatible versions, pin them, and record environment/Arduino build metadata after review. Existing library copies do not establish which version an Arduino IDE actually compiled.

## 4. Sensor dataset analysis

### 4.1 Legacy 23-column telemetry schema

Exact column order:

```text
time_ms,ax,ay,az,linear_x,linear_y,linear_z,gx,gy,gz,mx,my,mz,
heading_deg,roll_deg,pitch_deg,pressure_hpa,temperature_c,relative_alt_m,
cal_sys,cal_gyro,cal_accel,cal_mag
```

| Fields | Units/meaning established by code | Caveats |
|---|---|---|
| `time_ms` | Arduino milliseconds since boot in saved V3 sketch. | Not UTC or measurement mid-time; no sequence or per-sensor timestamp. |
| `ax,ay,az` | m/s², BNO accelerometer including gravity response. | Sensor-coordinate values; body-axis transform/sign must be measured. |
| `linear_x/y/z` | m/s², BNO fused gravity-compensated acceleration. | Correlated with BNO fused attitude; do not remove gravity again or use as independent evidence of stillness. |
| `gx,gy,gz` | degrees/s for this driver's `getVector(VECTOR_GYROSCOPE)`. | Driver divides register values by 16; convert to rad/s at navigation boundary. Generic Unified Sensor README's rad/s statement does not override this concrete path. |
| `mx,my,mz` | microtesla; driver divides by 16. | Hard/soft iron, frame, calibration and motor interference unknown. |
| heading/roll/pitch | degrees; V3 takes Euler x/z/y respectively. | Fused heading is not independent raw magnetic heading; true-north reference unverified. Euler conventions/mounting must be tested. |
| pressure/temperature | hPa and °C from DPS310 event interface. | Driver internally uses Pa and divides by 100 for pressure event. |
| relative altitude | m, `44330*(1-(p/p_ref)^0.1903)`. | Startup-relative atmospheric approximation, not surveyed or ellipsoid height. V3 baseline is first positive pressure, even if invalid. |
| `cal_*` | Dimensionless integer statuses 0–3. | Not error bars or calibrated noise estimates. |

These units are source-backed for the saved V3 path. Historical file-to-firmware mapping remains unverified, especially V5. The library has commented-out unit-selection code; do not assume another uploaded image uses identical registers.

### 4.2 Every telemetry file: timing and validity

Rates below are `(N-1)/(last timestamp-first timestamp)`; intervals are based on adjacent Arduino timestamps, not nominal sensor ODR. All telemetry rows have the expected CSV field count. No nonfinite numeric values occur in legacy telemetry; physical corruption is still present. `Bad baro` counts rows outside the existing dashboard checks of 300–1100 hPa and −40–85 °C; these checks are heuristics, not a verified deployment envelope.

| CSV filename | Rows | Span (s) | Effective Hz | Adjacent dt min/median/max (ms) | Bad baro |
|---|---:|---:|---:|---|---:|
| `Honeywell_20261112_172731.csv` | 564 | 68.361 | 8.2357 | 112 / 123 / 124 | 2 |
| `Honeywell_20261112_174423.csv` | 212 | 25.547 | 8.2593 | 112 / 121 / 127 | 2 |
| `Honeywell_20261112_174455.csv` | 168 | 20.359 | 8.2028 | 112 / 123 / 127 | 2 |
| `Honeywell_20261112_174523.csv` | 298 | 35.820 | 8.2915 | 112 / 120 / 126 | 2 |
| `Honeywell_20261112_174604.csv` | 0 | — | — | Header only | 0 |
| `Honeywell_20261112_174839.csv` | 4532 | 542.057 | 8.3589 | 117 / 120 / 124 | 2 |
| `Honeywell_20261112_175923.csv` | 5527 | 661.142 | 8.3583* | 117 / 120 / 571834610* | 2 |
| `HoneywellDashboard_20261112_182453.csv` | 549 | 65.572 | 8.3572 | 117 / 120 / 122 | 2 |
| `HoneywellDashboard_20261112_185323.csv` | 248 | 29.551 | 8.3584 | 117 / 120 / 122 | 0 |
| `HoneywellDashboard_20261112_185509.csv` | 1612 | 192.732 | 8.3588 | 117 / 120 / 122 | 0 |
| `HoneywellDashboard_20261112_193640.csv` | 4526 | 553.817 | 8.1706 | 119 / 122 / 126 | 0 |
| `Honeywell_Static_RAW_20261112_223142.csv` | 2444 | 116.402240 | 20.9876 | 39.992 / 40 / 232.904 | 0 |
| `Honeywell_Static_STATIONARY_20261112_223142.csv` | 2444 | 116.402240 | 20.9876 | 39.992 / 40 / 232.904 | 0 |

*The 17:59:23 file contains a corrupt `time_ms` at physical CSV line 4771 (header is line 1): `572286 → 572406896 → 572527`. The forward interval is 571834610 ms and the following interval −571834369 ms. The endpoint-derived average hides this corruption. Do not integrate across it. No other nonincreasing Arduino timestamp was observed in these files. Preserve the source row and flag/split it rather than silently treating its large value as valid elapsed time.

Seven legacy captures have two invalid barometer rows each (14 total), including pressures roughly 1419–1422 hPa and temperatures down to −248.097 °C. Cause is unverified; startup behavior is a candidate, not a proven diagnosis. In the 19:36:40 log, temperature is −2.7746 to 0.2562 °C, markedly different from many other records but within the UI bounds. Confirm environment, sensor identity and firmware rather than assuming room temperature or filtering this away. Its pressure is 986.2361–986.4313 hPa.

Legacy acquisition is roughly 120 ms per row, consistent with a 100 ms delay plus reads/serialization; it is not 10 Hz merely because a comment says so. Logged rows are not evidence of independent fresh measurements on every sensor channel.

### 4.3 V5 schema, timing and stationarity

Exact 36 telemetry columns:

```text
seq,t_us,ax,ay,az,gx,gy,gz,mx,my,mz,linx,liny,linz,gravx,gravy,gravz,
qw,qx,qy,qz,heading_deg,roll_deg,pitch_deg,pressure_hpa,temperature_c,
relative_alt_m,baro_new,cal_sys,cal_gyro,cal_accel,cal_mag,
sys_status,self_test,sys_error,reference_hpa
```

The stationary logger adds `host_utc,stationary_candidate,quality_flags` (39 columns total). Its wire parser requires `DATA,` plus 36 fields plus `END`. The V5 dashboard permits the same fields without `END` and would add `pc_received_utc` instead of those three annotation columns; no `HoneywellV5_*.csv` recording is present.

`seq` is a sequence counter; `t_us` is interpreted as microseconds since Arduino boot. Gravity and linear acceleration are expected m/s², quaternion is dimensionless scalar-first `(w,x,y,z)`, freshness/status fields are integers and `reference_hpa` is hPa. These are consumer/driver interpretations; recover V5 firmware to confirm actual serialization and acquisition timing. `baro_new` is intended as freshness, but whether it denotes a genuinely new conversion and which conversion time it references is unverified.

The two stationary CSVs are **byte-identical**, SHA256 `2b94ecde804eecbadc68c9b203e535aaf8cb8b20cc4d568a9aaa437661dfdde9`. They are one experiment, not independent trials. Sequence is 1–2444 without gaps; `t_us` runs 1935132–118337372. The median period is 40 ms (25 Hz local cadence), but gaps yield only 20.9876 Hz overall. There are 1359 rows with `baro_new=1`, about 11.68 flagged events/s over the timestamp span, not a demonstrated barometer ODR. Cached pressure must not be fused repeatedly as independent observations.

Host receipt times are `2026-11-13T04:31:46.248098+00:00` through `04:33:42.489802+00:00` (November 12, 22:31:46–22:33:42 Central). Host interarrival intervals are 21.779 / 40.577 / 248.607 ms min/median/max. Host UTC is stamped after serial line receipt, not physical sensing time; it cannot establish absolute sensing latency or clock alignment. File naming uses local wall time and has no explicit timezone. The summary's 120.03 s wall duration versus 116.40224 s telemetry span is consistent with additional acquisition startup/wait time; the precise cause is not logged.

There are 36 NaNs each in `relative_alt_m` and `reference_hpa`; pressure and temperature remain finite. Do not reject the otherwise useful IMU rows merely because altitude reference is not ready.

Observed stationary statistics (sample standard deviations, not noise density or accuracy):

| Quantity | Mean | Sample SD | Units |
|---|---|---|---|
| Acceleration x/y/z | −0.029828 / −0.704407 / 9.619980 | 0.010909 / 0.011956 / 0.013762 | m/s² |
| Gyro x/y/z | −0.008210 / −0.000376 / 0.004600 | 0.074957 / 0.102960 / 0.090816 | deg/s, pending firmware confirmation |
| Magnetic x/y/z | −26.805164 / −5.740694 / −82.548686 | 0.517956 / 0.461804 / 0.632644 | µT |
| Pressure | 987.859050 | 0.023071 | hPa |
| Temperature | 22.446622 | 0.008655 | °C |
| Relative altitude, finite rows | −0.214113 | 0.196841 | m |

Mean acceleration norm is 9.645794 m/s², mean magnetic norm 86.984216 µT (range 84.668563–88.998215). This magnetic norm exceeds the V5 dashboard's 20–80 µT heuristic; that is a reason to investigate mounting/interference/local field, not proof of defective hardware. Acceleration deviation from a gravity reference cannot be assigned entirely to bias without verified orientation, scale and gravity model.

Every row is classified `stationary_candidate=1`, with `quality_flags=calibration_below_3`. `cal_sys`, `cal_accel`, `cal_mag` are always 0; gyro status is mostly 3. `sys_status=5`, `self_test=15`, `sys_error=0` are constant diagnostics; they do not validate navigation accuracy. Heading is exactly 359.937°, Euler roll/pitch exactly 4.25°/−0.187°, quaternion exactly `(0.999,-0.037,0.002,0)`, and gravity exactly `(−0.03,−0.73,9.77)` at logged precision. Zero heading scatter is therefore **not a convergence or accuracy result**. Frozen fusion output, mode/configuration, calibration, quantization and firmware behavior need investigation before attitude initialization.

The stationary flag excludes only motion/invalid-IMU/nonincreasing-time or sequence flags. Incomplete calibration, bad barometer and BNO system error can still coexist with `stationary_candidate=1`. It also does not detect positive sequence gaps or excessive positive dt. Thus candidate selection is not a calibration-validity certificate or proof of physical stillness. The vector fields in files named RAW are formatted sensor telemetry, not raw ADC counts or RF IQ.

### 4.4 Summary files and calibration availability

| Filename | Content |
|---|---|
| `Honeywell_Static_SUMMARY_20261112_202615.csv` | Zero rows captured, zero elapsed time, warning: no stationary candidates. |
| `Honeywell_Static_SUMMARY_20261112_202719.csv` | Same zero-capture summary. |
| `Honeywell_Static_SUMMARY_20261112_202750.csv` | Same zero-capture summary. |
| `Honeywell_Static_SUMMARY_20261112_223142.csv` | 120.03 s wall time, 2444 valid/candidate rows, zero malformed rows, 20.988 Hz and channel statistics. |

Summary schema is `metric,value,unit,notes`. Many channel statistics have a blank unit cell; section 4.1/4.3 supplies the interpreted units. The three empty summaries are byte-identical; their cause cannot be established from the summaries. No corresponding raw files are present. The populated summary agrees with recomputed row/rate and selected statistical checks.

No project-specific six-position accelerometer calibration, gyro bias/temperature characterization, Allan deviation analysis, magnetometer ellipsoid fit, lever-arm survey, saved offset export, or calibration configuration exists. Vendor `examples/restore_offsets/restore_offsets.ino` demonstrates waiting for BNO calibration and saving/restoring offset/radius structures with EEPROM and a sensor ID. The BNO driver provides `getSensorOffsets`, `setSensorOffsets`, calibration/status APIs. These are reusable mechanisms, not evidence that the actual project unit has been calibrated or has saved offsets.

## 5. Existing algorithms, status and reuse

| Component | Status supported by evidence | Reuse / limitation |
|---|---|---|
| I2C scanning and sensor drivers | Source available; runtime unverified this audit. | Reuse detection and vendor interfaces; sensor identities/configuration still need validation. |
| V1 human readout / V3 serial collector | Implemented source; historical compatible 23-field logs exist. | Preserve as baseline; no sequence, clock synchronization or freshness metadata in legacy format. V3 halts if either sensor is missing, so barometer is not optional at startup. |
| CSV loggers/dashboard | Implemented; historical recording evidence. | Reuse schemas, diagnostics, serial reader, bounded plotting and V5 worker-side logging patterns. No live test performed. |
| V5 acquisition | Consumers and historical logs exist; producer source missing. | Partially recoverable workflow; cannot reproduce/configure collection from supplied sketches. |
| Stationary candidate/statistics | Implemented and applied to 2444 rows. | Reuse strict parser, flags, finite filtering and circular heading statistics; improve quality logic after review. |
| Barometric altitude | Implemented empirical pressure ratio model. | Relative height only; baseline startup failure risk; no covariance, atmospheric drift or delay model. |
| Inertial navigation | No project mechanization. Vendor position demo only. | Do not use vendor position demo as navigation baseline. |
| Bias estimation, covariance, magnetic/barometric EKF updates | Missing. | Sensor's internal fusion/calibration is separate from a project ES-EKF. |
| RF capture, signal detection, carrier estimation, satellite identification | Missing. | No SDR dependencies, IQ captures, frequency metadata or signal uncertainties. |
| TLE storage, SGP4, frame/time conversion | Missing. | No orbit inputs or code to validate. |
| Doppler measurement model, oscillator states, observability analysis | Missing. | Must establish signal definition/clock architecture first. |
| Full ES-EKF, simulations, Jacobian tests, consistency/performance tests | Missing. | No demonstrated 500 m/<200 ms performance. |

The vendor `examples/position/position.ino` accumulates `0.5*a*dt²` without maintaining velocity, does not implement a complete body-to-navigation transformation, and computes `headingVel = dt*a_x/cos(heading)`, which is singular near 90°. It is a demonstration, not a physically correct inertial estimator. Library quaternion/vector math is useful as a reference but is not a substitute for a documented Python convention and numerical tests.

Legacy V2/V3 UI queues drop old items under load, and recording occurs after queue delivery, so saved CSV may lose samples without sequence evidence. Original UI queues can grow indefinitely. V5 records in the worker before its bounded UI queue, a better preservation pattern, but its displayed gap counters can include UI loss. None has a proven deadline or complete latency instrumentation. The V5 dashboard uses `datetime.utcnow()`; compatibility should be checked when modernizing Python. No changes are made here.

## 6. Missing information and technical risks

### 6.1 Required evidence before real integration

1. Recover exact V4/V5 firmware, build configuration, board/core version, sensor IDs, register dumps, unit selections, axis remap, bandwidth/range, fusion mode, timestamp location and `baro_new` semantics. Identify which firmware/library build produced each dataset.
2. Record wiring, voltage/logic levels, breakout revisions, external crystal availability, mounting/body axes, magnetic environment and IMU-to-antenna/barometer lever arms. Confirm physical hardware rather than relying on comments.
3. Identify SDR(s), antenna(s), usable received Iridium/ORBCOMM signals, channel/burst/hopping structure, nominal carrier definition, tuned-frequency/sample-rate calibration, time and LO references, and whether bands share an oscillator. Do not assume every constellation signal is continuously observable or that a detected carrier identifies a satellite.
4. Supply timestamped IQ or validated carrier estimates with UTC alignment, integration interval, SNR/fit quality, receiver tuning history and satellite-association evidence. Need archived, time-appropriate TLEs and NORAD IDs; constellation membership alone is insufficient.
5. Define initial position region, initial velocity/attitude assumptions, valid external time source and time uncertainty during GNSS denial, mission duration/dynamics, altitude datum, allowable startup time, and offline orbit/Earth-orientation provisioning. No GNSS updates may enter denied-mode navigation; separate truth logging is allowed.
6. Define accuracy metric (horizontal or 3D, percentile/RMS/worst-case, trajectory interval and availability), <200 ms latency measurement endpoints and percentile/deadline policy, target flight compute hardware, and independent truth quality/time alignment.
7. Collect calibrated multi-orientation stationary data, long thermal runs and controlled motion/flight truth datasets. Existing single short run cannot separate tilt, accelerometer bias/scale, magnetic distortion and fusion failures, or identify long-term noise processes.

### 6.2 Engineering risks

- **Timing:** row time is not a synchronized simultaneous sensor epoch. USB buffering, sequential I2C reads, internal sensor filtering and RF integration delays matter. Maximum observed V5 dt already exceeds 200 ms; this is a sampling gap, not a measured end-to-end navigation latency failure, but it threatens freshness. Legacy 120 ms cadence leaves little latency budget and can alias multirotor dynamics.
- **Frames and gravity:** sensor axis/sign ambiguity or degree/radian mistakes cause immediate divergence. BNO fused gravity/attitude and linear acceleration share information and cannot be treated as independent measurements.
- **Clock/geometry ambiguity:** Doppler frequency error can mimic line-of-sight velocity and position. Independent unconstrained transmitter biases may absorb all useful information. A single satellite epoch is not a full position solution.
- **RF/orbits:** carrier/channel ambiguity, burst gaps, multipath, interference, oscillator thermal drift, stale TLEs, wrong association and frame/time mistakes can dominate the error budget. Orbit errors induce correlated measurement errors.
- **Magnetics/barometry:** motors/current and indoor field distortion can invalidate heading; pressure drift, rotor wash, startup reference errors and sensor delay invalidate simplistic altitude noise assumptions.
- **Consistency:** fixed fused attitude in the stationary log could make an estimator appear stable while being wrong. A small covariance, low residual or successful simulation is not experimental accuracy evidence.
- **Compute/deployment:** desktop Tk plotting is not a navigation scheduler. Serial bandwidth, sensor freshness, queue backlog and RF processing windows need measured budgets. No flight processor or safety integration is defined here.

## 7. Recommended ES-EKF architecture (proposed)

### 7.1 State, frames and conventions

Use nominal `x=(r_e, v_e, q_eb, b_a, b_g)` with 16 stored scalars and a 15D error `δx=(δr_e,δv_e,δθ_b,δb_a,δb_g)`. Position is ECEF meters; velocity is the derivative of ECEF position in m/s. Body frame is right-handed UAV forward/right/down after an explicitly measured sensor-to-body rotation. ECEF orientation follows its standard Earth-fixed axes; derive local NED only for display, initialization and local magnetic/height models. This avoids mixing local-flat inertial dynamics with global satellite geometry.

Adopt Hamilton unit quaternions, scalar-first `(w,x,y,z)`, active body-to-ECEF rotation `R_eb`, with `q_true=q_nom ⊗ Exp(δθ_b)` (right multiplicative error). `Exp(δθ)` denotes the unit quaternion of a full rotation vector, approximately `(1,δθ/2)`. Bias errors are true minus nominal. Specify quaternion multiplication, skew matrix `[a]×b=a×b`, and residual `z-h(x)` in one conventions document. SciPy APIs may use different quaternion ordering; adapters must be explicit and tested. BNO quaternion mapping is not assumed to equal this convention.

At the input boundary use seconds, m, m/s, m/s², rad, rad/s, Hz and a single explicit magnetic unit. Keep original fields in immutable records. UTC is an absolute observation label, not the integration clock. Use unwrapped monotonic acquisition time for IMU dt and a calibrated mapping to absolute time, with mapping uncertainty and reset epochs. For a 32-bit microsecond counter the wrap interval is about 71.6 minutes; handling must distinguish wrap, reset and corruption once V5's counter type is confirmed.

Initialize position from an allowed surveyed/mission prior with honest covariance, or a Doppler batch search when geometry/time permit. Initial position is not observable from this IMU/magnetic/barometric dataset alone. Initial zero velocity requires justified stillness; heading requires valid tilt/magnetic reference and calibration. A prior obtained before GNSS denial must be explicitly labeled; ongoing GNSS measurements must not be required.

### 7.2 Inertial prediction and error covariance

For an Earth-fixed mechanization use, schematically:

```text
f_b = calibrated_acceleration - b_a
omega_eb_b = measured_gyro - b_g - R_eb.T * omega_ie_e
dr_e/dt = v_e
dv_e/dt = R_eb*f_b + g_eff_e(r_e) - 2*omega_ie_e × v_e
dq_eb/dt = 0.5*q_eb ⊗ (0,omega_eb_b)
db_a/dt = w_ba; db_g/dt = w_bg
```

Here `g_eff_e` includes centrifugal acceleration; if a gravitational-only model is used, add the centrifugal term explicitly instead. Never count it twice. Verify accelerometer specific-force sign by known orientations: a stationary mapped measurement must cancel modeled effective gravity. Sensor APIs use “acceleration” ambiguously; do not assume a logged positive z maps directly to this force convention. Earth rotation is retained for consistency; any later approximation needs a mission-duration error bound.

Use midpoint or equivalent consistent integration, quaternion normalization and, if indicated by flight rates, coning/sculling compensation. Bias random walks or temperature/Gauss–Markov models must be supported by characterization. Core local linear blocks include `F_rv=I`, `F_vθ=−R_eb[f_b]×`, `F_vba=−R_eb`, `F_θbg=−I`; complete Earth-rate, attitude, gravity-gradient and bias blocks must be derived under the chosen right-error convention before implementation.

Propagate `P` with `Phi=exp(F*dt)` and integrated `Qd=integral exp(F*tau) G Qc G.T exp(F.T*tau) d tau`, initially via a reliable matrix exponential/Van Loan method. Derive `F,G` from these exact nominal dynamics; do not copy a flat-Earth matrix unchanged. Distinguish continuous noise density from sample variance and timestamp jitter. Variable dt and gaps need explicit policies; no integration across resets or corrupt epochs. Preserve bias cross-covariances and PSD/symmetry.

### 7.3 Oscillator and optional nuisance states

Extend with receiver fractional frequency offset `y_r` (dimensionless) and its drift `d_r` (s⁻¹): `dy_r/dt=d_r+w_y`, `dd_r/dt=w_d`. These add two nominal/error components (17D error total). Fractional states allow one physical oscillator error to scale across different carrier frequencies. Determine whether SDR tuning/sample clocks actually share a reference; use separate calibrated states for independent oscillators rather than assuming a common clock.

If absolute time uncertainty materially changes predicted Doppler, add receiver time offset `tau` (seconds) with a clock model consistent with measured clock coupling. A Doppler-only filter does not automatically estimate absolute time or clock phase. SDR LO frequency offset and Arduino/host timestamp offset are distinct unless measurements establish coupling.

Add optional barometric height bias, and carefully constrained constellation/channel/transmitter frequency offsets or drifts only when RF evidence and observability justify them. A single constellation offset is not automatically a valid model for independent satellite transmitters. Independent per-satellite biases need defensible priors/calibration and enough time-varying geometry; otherwise they destroy useful information. Fix a reference or prior to resolve receiver/transmitter common-mode gauge freedom. Do not grow the filter merely to make residuals small.

### 7.4 Magnetic and barometric updates

Prefer calibrated raw magnetic vector measurements with a verified local Earth-field model, e.g. `h_m=R_eb.T*m_e`, including sensor-to-body transform and hard/soft iron correction. Direction-only or tilt-compensated heading updates are alternatives with documented covariance and wrap-aware residuals. Declination and uncertainty depend on position/date. A stationary accelerometer only constrains tilt under a no-motion assumption; heading needs a nondegenerate field/reference and trustworthy mounting. Gate magnetic disturbances using magnitude/direction, temporal behavior and motor conditions. Do not simultaneously fuse BNO attitude and magnetic vectors as independent observations of the same internal fusion process.

Barometer is feasible with this hardware. Use pressure with an atmospheric/reference model or a relative-height residual tied to the recorded baseline, never both as independent observations. Model datum, baseline uncertainty, slowly varying bias, pressure/temperature behavior and delay. Update only for fresh, valid measurements; hold missing barometer channels without halting IMU prediction. Current `relative_alt_m` is not absolute geodetic height. Baseline reference and measurements are statistically correlated and need appropriate handling.

### 7.5 Satellite propagation, identification and Doppler model

Archive satellite ID, TLE contents and epoch, observation epoch, propagation status and software version. SGP4 output uses TEME, not ECEF. Convert position **and velocity** to the same Earth-fixed frame/time convention as the receiver, including the rotation-rate velocity term. Convert km/km/s to m/m/s once at the adapter. Maintain explicit UTC/UT1/TT handling, Earth-orientation/leap-second data provenance and offline availability. Authoritative references: [CelesTrak SGP4 frame discussion](https://celestrak.org/columns/v04n05/) and [Astropy satellite coordinate workflow](https://docs.astropy.org/en/stable/coordinates/satellites.html).

For simultaneous-epoch first-order geometry define `u=(r_s−r_a)/rho`, `rho=||r_s−r_a||`, `rho_dot=u.T*(v_s−v_a)`, with receiver antenna state `(r_a,v_a)` and satellite state `(r_s,v_s)` in the same frame. Define the RF adapter's observable as signed received carrier minus the specified nominal carrier after accounting for tuning/channel commands. A useful starting measurement model is:

```text
z_i [Hz] = -(f0_i/c)*rho_dot_i + f0_i*(y_tx_i - y_rx) + noise_i
```

This defines positive closing-motion Doppler; receiver-state sign is a modeling definition, to be validated against the actual SDR mixer/estimator convention. Do not assume measured IQ CFO already has that sign or nominal frequency. Nominal transmitted carrier/channel and oscillator error must be separated from receiver tuning. For realistic RF windows predict the averaged frequency over the acquisition interval, rather than assigning a long-window estimate to an arbitrary endpoint.

Include antenna lever arm `r_a=r_e+R_eb*l_b` and rotational antenna velocity `R_eb*(omega_eb_b × l_b)` where material. Assess transmit/reception epoch difference, signal light time, Earth rotation during propagation, atmospheric effects and orbit uncertainty against the error budget; a final implementation must quantify any ignored term. The simple formula above is a starting approximation, not a validated full RF model.

For fixed satellite state and zero lever arm, useful analytical checks are:

```text
∂rho_dot/∂r_e = -(v_s-v_e).T * (I-u*u.T) / rho
∂rho_dot/∂v_e = -u.T
∂h/∂y_rx = -f0;  ∂h/∂y_tx = +f0
```

Multiply range-rate derivatives by `−f0/c` for Hz. Add all chosen time, lever-arm, clock and other dependencies; validate against central finite differences on the quaternion manifold over multiple step sizes. Measurement uncertainty must include carrier-estimator quality, temporal averaging/correlation, multipath/interference, residual transmitter frequency uncertainty, clock calibration and propagated orbit uncertainty. Use correlated covariance where shared errors warrant it. Do not assign an arbitrary universal Doppler sigma.

Signal identification must associate channel/burst evidence with a satellite ID and time-consistent orbital predictions. Visibility alone is insufficient. Keep ambiguous associations out of ordinary Gaussian correction or handle them explicitly as hypotheses; test wrong-ID rejection. No verified Iridium/ORBCOMM signal frequencies or hardware capabilities are assumed in this audit.

### 7.6 Correction, observability and consistency

Compute innovation `nu=z-h`, `S=H P H.T+R`, solve linear systems for gain, and use Joseph covariance update. Apply gated, quality-aware corrections, inject position/velocity/bias and right-multiplicative attitude corrections, normalize quaternion, reset error mean, and transform covariance through the error reset Jacobian. Under the chosen local right error its attitude block starts `I−0.5*[δtheta_hat]×`; derive/test the complete reset used. Reference for quaternion/error-state conventions: [Solà, Quaternion kinematics for the error-state Kalman filter](https://arxiv.org/abs/1711.02508). These recommendations are a proposed design under explicit conventions, not proof that an estimator is present.

Check linearized observability over real time-varying trajectories using scaled/whitened stacked `H_k Phi(k,0)` or equivalent information Gramian; inspect singular values/vectors and clock/position/bias coupling, not just nominal matrix rank at one epoch. Validate with nonlinear perturbation experiments and truth-based Monte Carlo. Include geometry, association uncertainty, priors, nuisance-state gauges and measurement dropouts in the analysis.

One Doppler observation is one scalar range-rate/frequency constraint. Several LOS directions can constrain velocity jointly with clock terms, but position information depends on changing geometry over time and uncertain satellite/time states. Arbitrary transmitter offsets can obscure it. Stationary IMU/mag/baro alone cannot determine absolute horizontal position; pressure reference/bias limits absolute altitude; magnetic heading can be weak/unavailable. Magnetics plus gravity can constrain attitude under appropriate independent references and excitation, but the present uncalibrated constant fused outputs do not demonstrate heading observability. No minimum satellite count or convergence guarantee should be claimed without the actual clock model, geometry and measurement history.

Use NIS for innovation checks and NEES only where truth and its uncertainty are available. Use chi-square ensemble coverage with the correct effective dimension, independent trials and residual-correlation checks; a single smooth trajectory is insufficient. Track covariance PSD/symmetry, quaternion norm, innovation whiteness, condition numbers and rejection statistics. Explicitly report unobservable directions rather than forcing covariance collapse through repeated correlated measurements.

### 7.7 Runtime design

Separate acquisition, immutable raw recording, time mapping, calibration, propagation, measurement updates and visualization. Keep navigation independent of Tk callbacks. Carry sensor-time, receipt-time, validity, sequence, freshness, calibration and uncertainty with every observation. Define bounded queues and explicit drop counters. For delayed RF/barometer observations use a bounded state/covariance history and chronological replay (or another mathematically validated delayed-update method), then repropagate to current output time. Do not update a current state with a stale measurement as though it were current.

Instrument sensing/acquisition interval, transport, parsing, queue, orbit lookup, RF extraction, filter and publication times. Report state age separately from CPU time; propagate current output while delayed corrections run within a measured budget. Precompute/cache orbit states with tested interpolation bounds. The present data has neither synchronized acquisition timestamps nor output timestamps sufficient to verify <200 ms latency.

## 8. Proposed Python package structure

This is a future additive layout; existing scripts, sketches, datasets and vendor libraries should remain where they are during initial development.

```text
pyproject.toml                    # pinned compatible runtime/test dependencies
configs/                         # verified sensor, frame, noise, clock and mission settings
src/honeywell_nav/
  types.py                       # typed observations, states, quality/provenance
  frames.py                      # ECEF/NED/body, quaternion adapters
  timebase.py                    # monotonic unwrap, reset epochs, UTC mapping
  calibration.py                 # transforms, bias/scale and calibration provenance
  io/serial.py                   # versioned V3/V5 parsers, no GUI dependency
  io/replay.py                    # immutable CSV adapters and epoch/validity handling
  io/recording.py                 # independent raw recording and metadata
  ins.py                         # nominal Earth-fixed prediction
  eskf.py                        # covariance, injection and reset
  measurements/magnetic.py
  measurements/barometric.py
  measurements/doppler.py
  clocks.py                      # receiver and constrained transmitter models
  orbits/tle.py                   # IDs, archive and stale/error handling
  orbits/sgp4.py                  # propagation adapter
  orbits/transforms.py            # TEME/time conversion and unit checks
  rf/interface.py                # SDR-independent observation contract
  rf/association.py              # evidence-based satellite association
  runtime.py                     # scheduling, history/replay, latency metrics
  diagnostics.py                 # innovations, observability, NIS/NEES
  simulation/                    # independent truth, IMU/RF/clock error generation
tests/                           # unit, Jacobian, covariance, replay and integration tests
experiments/                     # reproducible scenarios/configs, no truth leakage
docs/                            # conventions, sensor protocol, calibration, validation
```

Keep synthetic truth generation independent enough to avoid matching model bugs. Preserve raw data; derived/cleaned outputs belong in new paths with provenance. Separate GNSS truth adapters from navigation measurements so denied-mode replay cannot accidentally feed truth into the filter.

## 9. Progressive implementation and verification plan

Proceed only after audit review. Each stage should retain reproducible inputs, configuration, seeds and explicit limitations.

| Stage | Implementation after approval | Verification / exit evidence |
|---|---|---|
| 0. Recover baseline | Recover V5 firmware; record hardware/configuration, axes, units and clocks; freeze original file hashes; versioned parser and replay interface. | Golden legacy/V5 rows, malformed/nonfinite records, missing `END`, fractional integers, resets/wrap/gaps and the exact corrupt timestamp regression; reject without silently fabricating samples. Hardware packet-to-CSV comparison. |
| 1. Inertial prediction | Nominal 16-scalar state, Earth-fixed gravity/rotation, variable dt, quaternion operations. | Stationary known-orientation cancellation, constant velocity/acceleration and known rotation truth; frame round trips, q/−q equivalence, sign/order and deg/rad tests; integration refinement convergence. |
| 2. Bias/calibration | Stationary gyro estimation; multi-pose acceleration calibration; magnetic hard/soft iron; sensor-to-body mapping and thermal characterization. | Independent holdout poses/rates, uncertainty and repeatability; long static Allan/correlation analysis; separate gravity/tilt from accelerometer bias. Existing short uncalibrated log is diagnostic only. |
| 3. Error covariance | Derive full F/G, process models, discretization and gap policy. | Manifold central-difference dynamics Jacobians, Phi/Qd small-step/semigroup checks, PSD/symmetry, correct dt/noise scaling and Monte Carlo covariance comparison including bias cross terms. |
| 4. Mag/baro updates | Independent raw magnetic model, freshness-aware pressure/height, baseline/bias/delay model and gating. | Numerical measurement Jacobians; heading wrap/field degeneracy, magnetic interference, NaN baseline, cached barometer, pressure drift and missing sensor tests; verify no covariance collapse from duplicate data. |
| 5. Doppler model | Signed Hz observable, geometry, receiver offset/drift and justified transmitter states; latency/lever-arm terms. | Approach/recede/zero-motion checks, clock-only residuals at different carriers, independently generated geometry, finite-difference position/velocity/time/attitude derivatives and rank/gauge experiments. |
| 6. Orbit integration | Archived TLE/ID handling, SGP4, TEME-to-ECEF position/velocity and absolute time adapter. | Published/reference propagation cases, independent frame conversion, unit and velocity-rate checks, stale/invalid TLE and ID mismatch rejection, time perturbation/error budget. No live TLE download dependency during denied operation. |
| 7. Full correction | Quality gating, Joseph update, right-error injection/reset, delayed update history and chronological replay. | Analytical small linear cases, numerical reset Jacobian, batch/sequential equivalence where independent, PSD and cross-covariance checks, delayed-versus-chronological equivalence; explicit outlier/association handling. |
| 8. Stationary simulation | Independent static truth with realistic clocks, orbit/measurement errors, calibration uncertainty and dropouts. | Multi-seed convergence distributions, NIS/NEES confidence coverage, whiteness, gauge/unobservable cases and initial prior sensitivity. No assertion of experimental navigation accuracy. |
| 9. Moving UAV simulation | Representative turns, acceleration, vibration/aliasing, lever arm, RF gaps and disturbed magnetic/pressure conditions. | Error/availability vs time and geometry, observability singular values, consistency, ablations, wrong-ID/outlier recovery and model mismatch; clearly mark simulated results. |
| 10. Real integration | Bench calibration, RF carrier validation, synchronized stationary/outdoor/moving truth experiments, then target-compute integration. | Independent time-aligned truth uncertainty; no truth fed to navigation; evaluate agreed 500 m metric across repeated runs and outages. Measure acquisition-to-output latency and state age, p50/p95/p99/max, queue loss, CPU/memory and >200 ms events under load. |

For numerical derivatives scale perturbations by state units and sweep step sizes; perturb quaternion through Exp rather than individual coordinates. Validate nominal dynamics, measurements, injection/reset and time/frame adapters, not just one Doppler H. Add tests for missing observations, nonpositive dt, unusually long dt, invalid covariance, saturation and repeated sensor records. Full covariance consistency requires stochastic tests and independent truth; unit tests alone cannot establish it.

Before approving substantial development, review the proposed ECEF/right-error conventions, receiver frequency/time model, available initial prior, RF acquisition plan, firmware recovery and hardware identity. The most urgent next engineering action is to establish reproducible, calibrated and time-characterized sensor/RF observations; estimator implementation cannot compensate for missing signal definitions or unknown clocks.

## 10. Audit verification and stop point

CSV statistics were recomputed in memory using Python csv/math/statistics; no recordings were cleaned in place. Python source was syntax-parsed without executing acquisition or creating bytecode. SHA256 comparison established the duplicate scripts and duplicate stationary datasets. External technical references above informed only the proposed mathematical/frame design; hardware and component-status conclusions come from this directory. Sensor datasheet limits and noise specifications were intentionally not assumed.

This report is the first deliverable. No navigation implementation, dependency installation, file reorganization or hardware change was performed. **Stop here for project review before substantial code changes.**
