# Stage 8.1 — Reproducible sensor acquisition and calibration

November 15, 2026, America/Chicago.

**Implemented:** version-controlled Uno acquisition firmware, matching lossless Python logger, calibration/characterization tools, an explicit evidence bridge to the unchanged Stage 8 adapter, and synthetic verification. **Not performed:** connecting/testing a physical device, uploading firmware, collecting calibration data, certifying conversion times or admitting a real recording. Existing recordings remain unqualified for calibrated EKF replay. This stage supplies the workflow and records the physical work still needed; a correct packet format cannot resolve unknown hardware behavior.

All **259 tests pass: the previous 226 plus 33 new tests**. The release firmware compiles for `arduino:avr:uno`: **15,256 bytes flash and 1,030 bytes static RAM**, leaving 1,018 bytes for stack/local runtime use. This is compilation evidence, not a measured stack watermark or physical test.

## 1. Hardware inspection before implementation

Reviewed `REAL_SENSOR_INTEGRATION.md`, `ATTITUDE_INITIALIZATION.md`, `PROJECT_AUDIT.md`, the saved sketches, bundled drivers and Stage 8 adapters before writing firmware. The initial findings are frozen in `docs/stage81_v1/hardware_before_code.json`; original source/data hashes were captured first.

| Item | Evidence available | Verification limit |
|---|---|---|
| Board | Existing V1/V3 comments specify Arduino Uno R3; installed Arduino AVR core 1.8.8 and AVR GCC 7.3.0 toolchain were found | Actual attached board/MCU, USB bridge, bootloader and wiring are unverified; no serial port was opened |
| BNO055 | Existing address 0x28; bundled Adafruit library 1.6.4 and register definitions | Breakout revision, physical identity, crystal, mounting, native sensor scale/rate/latency and interrupt wiring need bench verification |
| DPS310 | Existing address 0x77; bundled Adafruit library 1.1.6, factory-coefficient layout and compensation implementation | Physical unit, pressure reference/accuracy, temperature environment and readiness behavior are unverified |
| Bus and serial | Existing sketches use Wire and 115200 baud | New profile requests 100 kHz I²C; actual bus waveforms, levels and serial capacity are unmeasured |
| Historical V5 | Consumers and logs exist; producer is absent | New firmware is a new acquisition implementation, not a reconstruction or certification of old logs |

The old high-level BNO `getVector` discards its low-level read result; DPS `getEvents` calls private reads then returns true. DPS initialization also contains unbounded readiness loops. Therefore the new implementation uses **checked Wire register transactions**, the existing sensor-header definitions and the documented compensation equation rather than treating those public return values as reliable transport health. Original libraries are untouched. Their hashes are archived in the build manifest; the referenced Adafruit DPS license is retained beside the new firmware.

The BNO AMG mode supplies accelerometer/magnetic/gyro vectors without fused attitude. No fused quaternion, Euler attitude, gravity estimate or linear-acceleration output is acquired. The mode distinction is documented in the [Bosch BNO055 datasheet](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bno055-ds000.pdf). DPS command-mode completion is screened using pressure/temperature-ready bits, which the specification says clear when the corresponding data is read. See [Infineon DPS310, MEAS_CFG description](https://www.infineon.com/assets/row/public/documents/24/49/infineon-dps310-datasheet-en.pdf?fileId=5546d462576f34750157750826c42242). These are source/specification semantics, still requiring verification on the actual device.

## 2. Firmware design and source control

New source: `firmware/HoneywellAcquisition/`. It has an independent local Git repository on branch `codex/stage81`, tag **`v8.1.0`**, commit **`1ddc6b8355d751e657ba02b4f82cb56f37dc49d9`**. No original workspace file was added to that repository or changed. LF line endings are pinned. Python sources and documentation are separately hashed in the Stage 8.1 preservation manifest.

Release build ID: **`30315e4fc4a27d11`**, generated from the configuration, firmware and sensor-math source hashes. `docs/stage81_v1/compile_release/build_manifest.json` records source/library hashes, command and compile outcome; the corresponding HEX and compile log are retained. `BuildIdentity.h` is generated before compilation, not a physical sensor ID. Rebuilding after an intentional configuration/asset change requires a new source commit/build manifest and recording that new build identity.

### Explicit acquisition profile

| Setting | New source value / behavior |
|---|---|
| Build target | Only Uno AVR profile accepted by preprocessor guard |
| BNO | Address 0x28; CONFIG before programming, normal power, explicit internal clock request, AMG `OPR_MODE=0x07` |
| BNO units/remap | `UNIT_SEL=0x00`, `AXIS_MAP_CONFIG=0x24`, sign `0x00`; readbacks recorded |
| BNO page-1 bytes | ACC_CONFIG `0x0D`, MAG_CONFIG `0x0D`, GYR_CONFIG0/1 `0x00/0x00`; writes checked and bytes archived |
| BNO startup provenance | Chip/revision bytes and 22 offset/radius-register bytes archived without pretending they are an external calibration |
| DPS | Address 0x77, product-ID check, factory coefficient-ready/sensor-ready wait, 18 coefficient bytes archived |
| DPS measurement configuration | Command mode, oversampling code 3 (8 samples), correct factory temperature-source bit, shift/FIFO configuration zero; configuration writes checked |
| MCU scheduling | Requested 50,000 µs poll period; missed target periods counted; no claim of physical sensor ODR |
| Timeouts | Wire timeout 25 ms; readiness wait bound 200 ms; failures reported instead of an infinite application wait |
| Serial | 115200 baud, HWA1 CRC-protected ASCII records |

Register byte choices are declared acquisition assumptions, not measured bandwidth/noise specifications. Especially for BNO non-fusion gyro output, the nominal `/16` driver convention must be verified against actual configured scale/rate and independent rates. Original integer counts are always retained so interpretation can be revisited without modifying telemetry.

Accelerometer input is the acceleration-register vector **including gravity response**, not gravity-compensated linear acceleration. All BNO vectors remain in the configured sensor register axes, **not UAV body axes**. A separately verified proper rotation maps sensor axes to right-handed body forward/right/down in the Stage 8 contract. No mounting identity is silently assumed.

### Freshness, timing and failures

**BNO:** one checked 18-byte ACC/MAG/GYRO register read plus health/configuration reads is bracketed by MCU times. This is a snapshot of the latest registers; the three sensors need not be simultaneous and values may repeat. `bno_freshness=-1` always. The implementation does not enable or physically validate BNO data-ready interrupts. `INT_STA` is recorded diagnostically; its bits are not promoted into reliable conversion IDs. Poll sequence numbers are never used as IMU/magnetic conversion counters. Equal values are not proof of caching, and changed values are not proof of a uniquely timed conversion.

**DPS:** the state machine drains the old output, confirms the relevant ready bit is low, commands one temperature conversion, polls until ready, reads the result and confirms ready clears. It then does the same for pressure, using that temperature result for factory compensation. Only a completely successful pair increments `dps_id` and sets `dps_new=1`. Waiting/cached/no-result packets have `dps_new=0`; initial missing values are `NA`, not zero. Temperature and pressure are **not simultaneous**. Pending-cycle timestamps must not be associated with old cached pressure; only a `dps_new=1` packet describes a completed pair.

Each command time and first ready observation is recorded. They bound the commanded operation at MCU observation resolution; they are not exact physical conversion epochs, interval-average endpoints or sensor filter group delay. Neither sensor has a certified acquisition-time mapping in this release. Cross-sensor synchronization remains unverified.

`io_errors` counts failed/short/timed-out Wire operations. `read_failures` counts failed read cycles or inconsistent readiness; `timeouts` counts bounded readiness failures. `late_polls` counts missed **software scheduling periods**, not missing ADC conversions. Initialization result/status and per-packet validity are recorded. A failed DPS state disables further conversion claims until reboot; it does not repeatedly label the last good pressure as new. Unknown BNO conversion losses cannot be counted exactly. Host CRC/sequence checks detect observable transport loss/corruption.

The MCU extends `micros()` into 64-bit microsecond **observations**, assuming the loop keeps servicing the clock within one 32-bit wrap. Its 32-bit message sequence is shared across metadata/data; it stops rather than emits a wrapped sequence. The DPS result counter also refuses wrap. A two-slot CRC/commit-byte EEPROM boot counter occupies the **last 16 EEPROM bytes**. Back up EEPROM and reserve this region before a future upload. It is not an immutable silicon identity: erasure, torn writes or reused hardware can invalidate uniqueness. Host session UUID, boot ID and validated segment identity remain necessary. The application records MCUSR; a bootloader may already have changed reset flags, so reset-cause interpretation requires verification.

## 3. Machine-readable telemetry protocol

ASCII lines, no header mixing or free-form diagnostics:

```text
HWA1,M,boot,seq,device_us,key,value*CCCC\n
HWA1,D,boot,seq,device_us,<45 fixed data fields>*CCCC\n
```

`CCCC` is four hexadecimal digits of CRC16-CCITT-FALSE: initial `FFFF`, polynomial `1021`, no reflection/final XOR, over every ASCII byte **before** `*`. The newline is excluded. Standard check string `123456789` produces `29B1`. Metadata has 7 tokens and data has 50, before the CRC. Strings cannot contain comma, star or newline. Metadata identifies firmware/build/asset/profile/configuration/factory registers/reset flags and ends with `metadata_end,1`.

Exact data-field order after `device_us`:

```text
bno_start_us,bno_end_us,bno_ok,
ax_count,ay_count,az_count,mx_count,my_count,mz_count,gx_count,gy_count,gz_count,
bno_temp_raw,calibration,self_test,int_status,clock_status,
sys_status,sys_error,unit_sel,reserved_3c,mode,power_mode,sys_trigger,temp_source,axis_map,axis_sign,
bno_freshness,dps_enabled,dps_state,dps_status,dps_new,dps_id,
raw_temperature,raw_pressure,temperature_c,pressure_pa,
t_cmd_us,t_ready_us,p_cmd_us,p_ready_us,
io_errors,read_failures,timeouts,late_polls
```

The actual BNO register block is ACC, MAG, GYRO; the protocol/parser preserves that order explicitly. Counts are signed integers, health/configuration registers are unsigned bytes, and `bno_temp_raw` preserves the original byte. Software decodes the signed temperature only under the expected unit configuration. The calibration byte contains system/gyro/accel/magnetic 2-bit status fields. AMG status need not mean the same thing as completed NDOF fusion calibration; external calibration is still required.

`NA` is permitted only for designated unavailable measurements/status reads. A successful BNO read cannot omit its fields. `bno_freshness` other than −1 is invalid for this profile. A new DPS result requires finite values, positive pressure, enabled sensor, result ID and ordered command/ready bounds with pressure-ready evidence. Original DPS raw 24-bit counts and factory coefficients permit compensation cross-checks; compensated wire pressure is Pa and temperature is °C, printed to six decimal places. CSV is lossless relative to **received telemetry tokens**, not an assertion of six-decimal physical accuracy or preservation of an untransmitted float bit pattern.

Schema reference: `src/honeywell_nav/acquisition_protocol.py` and `docs/stage81_workflow_release/protocol_fields.json`.

## 4. Matching Python logger

`src/honeywell_nav/acquisition_logger.py` and `tools/log_acquisition.py` provide an explicit serial or raw-byte input path. Importing the module never opens a port. No device was opened while implementing this stage.

Each new output directory contains:

| File | Meaning |
|---|---|
| `telemetry.bin` | Every received byte, including CRC failures, malformed/oversized lines, retransmissions and partial tail |
| `receipts.jsonl` | Raw byte offset/length, host UTC receipt and host monotonic nanoseconds for each received chunk |
| `events.jsonl` | CRC/schema/sequence/reset/repetition/configuration errors and acceptance decisions |
| `telemetry.csv` | Original parsed tokens, boot/sequence/host-receipt provenance and documented nominal diagnostic conversions |
| `manifest.json` | File hashes, session UUID, operator asset description, boot metadata/counts and explicit `navigation_admitted=false` |

Raw bytes are written/flushed **before parsing**. Receipt times belong to the chunk completing the line, not to physical sensing or the first serial byte. The parser resynchronizes at newline with bounded line memory; oversized or corrupt bytes remain in the raw file. Exact repeated packets do not create a second CSV observation. Reused sequence with changed payload, out-of-order packets, retired/reused boot IDs and nonmonotonic time are errors. Firmware-extended `micros()` rollover is recognized; the host does not manufacture an unwrap from a decreasing timestamp. Valid boot changes form new segments; ambiguous resets remain unadmitted.

Counters/gaps do not silently fill missing data. Raw integer values are never replaced by zeros after a failed read. Under matching readback, CSV diagnostic values use the nominal driver conventions: acceleration `/100` m/s², gyro `/16` deg/s, magnetics `/16` µT. SI conversion at the existing adapter then uses π/180, 10⁻⁶ and pressure Pa unchanged. If the recorded mode/units/remap differ, diagnostic vector conversions are blank and raw counts remain available. Even matching register values are **not bench verification of scale**.

The CSV deliberately leaves `imu_counter`, `imu_start_us`, `imu_end_us`, `mag_counter`, `mag_us`, `pressure_counter`, and `pressure_us` blank when physical identity/timing is unknown. `dps_id`, poll identity and command/read brackets remain separate. It therefore does **not** automatically satisfy `SensorContract` merely by parsing correctly.

`--reexport` verifies hashes and regenerates CSV from original raw bytes **and saved receipt records**, reproducing those timestamps instead of assigning new receipt times. A second live capture naturally has different host receipt times; that is not a reproducibility failure. Data are flushed to application/OS file streams, but sudden power loss still requires storage durability planning; a controlled close writes the final manifest.

## 5. Calibration procedures and supporting tools

All calibration is mode/range/remap/configuration/asset specific. Preserve raw captures, physical pose/environment annotations, measured references and uncertainties, train/holdout selections and hashes. Calibration tools emit **candidates**, with `navigation_admitted=false`; numerical acceptance does not certify physical calibration.

### 5.1 Stationary gyro bias and stability

1. Rigidly secure the assembly and record independent evidence of rest (fixture ID, timed video/contact record, vibration/motor conditions). Do not derive this evidence from the same accelerometer/gyro threshold being characterized.
2. Record multiple stationary sessions after documented warmup, at different independently known orientations and temperatures. Separate resets and configuration changes. Collect long enough data to examine drift rather than declaring stability from a short mean.
3. Verify units/scale with independent known-rate motion. Without a known attitude/reference, report only the observed stationary mean. With independent `R_eb` and Earth rate, use `bias = mean(gyro) − R_eb.T omega_E`; propagate reference/mounting uncertainty separately. Never use the BNO fused quaternion as that independent reference.
4. `characterize_gyro` reports means, sample covariance, block-mean covariance and a conditional bias only when pose/Earth-rate information is supplied. Splitting data into blocks does not itself establish their independence. Temperature/quantization/cached-value effects must be checked.
5. `allan_deviation` computes overlapping Allan deviation only with verified, nearly uniform increasing epochs and an explicit jitter tolerance. It refuses gaps/irregular sampling rather than resampling. It does not automatically fit white-noise density, bias instability or random walks. BNO poll times alone do not establish intrinsic sensor sampling; additional timing evidence may be required before using this analysis to set EKF noise.

Existing hardware can observe stationary output means/scatter and die temperature. Independent attitude/rate references, a stable fixture and possibly a turntable/optical reference are needed for defensible gyro calibration. Earth-rate subtraction requires site/frame knowledge. A timing analyzer or validated conversion-ready interface is needed to settle sample identity/latency.

### 5.2 Multi-orientation accelerometer calibration

Use at least six diverse orientations, preferably repeated positive/negative faces plus independent oblique holdouts. Secure the assembly during each pose, document settling and independently establish gravity magnitude and orientation uncertainty. Do not assume a local gravity magnitude just to obtain convenient fitted bias values.

With known force vectors in sensor coordinates, `affine_accelerometer` fits `measured = D true + b`, returning offset, inverse correction matrix, conditional parameter covariance, fit statistic and a shared-parameter-aware independent holdout statistic. It refuses insufficient rank/diversity, reflections and ill-conditioned calibration. Supplied pose uncertainty must include reference errors where justified; material correlated reference errors require a richer model. Small residuals do not prove the reference is correct.

For unknown static orientations with independently known gravity, the existing Stage 7.2 sphere fitter can estimate an additive-bias candidate using diverse poses. It does **not** identify scale, full misalignment or body mounting from one pose. A single stationary vector never uniquely identifies 3D accelerometer bias. Precision fixtures, a level/inclinometer/optical reference and a defensible gravity reference are needed for a full affine calibration; existing hardware alone supplies only the observations.

### 5.3 Magnetometer hard/soft iron

Collect spatially fixed, broad 3D orientation coverage in the exact AMG configuration, away from uncontrolled moving magnetic sources. Repeat at different positions and motor/current states to distinguish a stable device distortion from a varying environmental field. Reserve independent orientations/runs for holdout; do not tune calibration on them.

`magnetic_ellipsoid` fits hard iron and an SPD soft-iron correction using an **independently supplied field magnitude** and sensor-noise uncertainty. It propagates sensor noise through the radial equation, which makes radial variance direction dependent after soft-iron correction. The local covariance/holdout model includes shared calibration-parameter uncertainty. It refuses deficient rank, planar/insufficient directional coverage and poor fit/holdout. Its assumed reference magnitude is not derived from the distorted data.

An ellipsoid does not identify an arbitrary mounting rotation or true north. The symmetric correction is one representation of the norm calibration, not proof of heading. Independent local field magnitude/direction, nonmagnetic mounting/heading references and motor testing are needed. Norm-preserving interference can remain undetected; do not fit changing environmental interference away and call it calibration. Calibration/field uncertainty shared across a replay cannot be repeatedly added as independent white measurement noise.

### 5.4 Sensor-to-body mounting

Mark sensor-package and UAV body axes physically, verify all signs through controlled translations/rotations and archive photographs/fixture dimensions. Body is forward/right/down; sensor readback axes remain separate. `verify_mounting` solves a proper-rotation vector alignment against independently known body vectors, reports RMS angular residual and refuses a single-direction ambiguity. Use independent holdout axes/motions too. Gravity alone cannot establish heading; paired accelerometer/gyro axes and surveyed/optical heading references are preferable to an uncalibrated magnetometer. Lever arms and mounting flexibility need separate measurement.

### 5.5 DPS pressure, freshness and baseline

Use only successful `dps_new=1` result pairs for fresh-conversion statistics; retain all cached/failure packets diagnostically. Bench-check ready-low → command → ready-high → read → ready-clear behavior with I²C traces, including NACK/short read/disconnect/recovery and failed-read clearing behavior. Equal pressure values with distinct verified operations are still possible new conversions.

Hold elevation fixed with independent rest/height evidence, control airflow/thermal transients, and record reference pressure simultaneously where possible. `pressure_characterization` requires distinct conversion IDs and returns scatter, lag-one correlation, block-based baseline variance candidate and explicit shared-reference limitation. Use an independent baseline segment/reference and uncertainty; preserve its cross-correlation with navigation where relevant. Do not derive an absolute height or pressure bias without an independent pressure/height reference. A calibrated barometer/manometer, thermometer and environmental controls are additional equipment. The DPS die-temperature reading is not an atmospheric-column temperature profile.

### 5.6 Timing, jitter, loss and synchronization

`analyze_acquisition.py` reports MCU poll intervals, BNO read brackets, DPS command/ready bounds, temperature/pressure separation, transport counts and MCU error counters separately by boot. These are **observations of acquisition software**, not measured sensor ODR, physical conversion phases, clock drift, exact lost ADC samples or cross-sensor synchronization.

Use a logic analyzer/scope and an independent calibrated time/reference signal to test MCU clock scale, wrap/reset handling, I²C/serial duration, conversion-ready semantics and channel delays. Explore the exact BNO revision/mode's interrupt behavior and wiring before relying on it. If reliable BNO conversion identity/epochs cannot be established, keep freshness unknown and do not construct Stage 8 conversion fields. A differently timed/buffered acquisition interface or additional suitable sensor may be necessary. No software counter can create information the hardware interface does not expose.

### 5.7 Temperature dependence

Record BNO and DPS temperatures separately, ambient/reference temperatures where available, warmup, supply/load and heating/cooling direction. Use stationary, independently referenced bias sessions and multiple thermal equilibria. `temperature_model` fits a candidate bias intercept/slope and residual covariance only over an explicitly covered temperature span; it does not extrapolate or validate hysteresis. Use holdout temperatures and repeated heat/cool cycles. Environmental chamber/control and an independent thermometer are needed for controlled characterization. Do not substitute DPS die temperature for BNO die temperature without verifying that relationship.

### 5.8 Independent stationary verification

For every static segment, preserve the fixture/contact/camera/reference evidence, asset/configuration, interval, vibration and motor/current conditions. Review translational/rotational motion independently from the measured IMU; constant velocity and some accelerations can defeat inertial stationarity heuristics. Such evidence is an explicit Stage 7.2 prerequisite, not another independent zero-velocity measurement to double-count. When it cannot be established, keep the interval diagnostic and refuse initialization.

## 6. Collection and analysis instructions

These are future bench procedures, not actions performed in this stage:

1. Identify the actual board, sensor breakouts, power/logic levels, addresses, crystal and wiring; photograph and inventory the assembly. Reserve/back up the EEPROM journal region and archive any existing offsets first. Assign a unique physical asset label; default `UNASSIGNED` is not identification.
2. Review `Config.h` against the actual unit and compile using the installed verified core/library sources. Archive Git commit, generated build ID, toolchain, build manifest and HEX hash. Upload only after this hardware review using the operator's normal Arduino procedure; the supplied tooling has no upload command.
3. Start a new logger directory with the correct port and asset annotation. Opening an Uno serial port may reset it through DTR. Capture immediately, including boot metadata; do not discard startup rows or clear apparent failures to make the data look calibrated.
4. Collect independent physical annotations/reference captures alongside each calibration run. Separate every reset/mode/range/remap/thermal change. Include failure-injection bench runs as separate experiments, not calibration training data.
5. Close cleanly, retain the raw binary, receipt index, CSV, events and manifest together, then reexport/check hashes. Do not edit original CSVs or raw telemetry.

Commands, from workspace root with existing scientific dependencies and `src;tools` on `PYTHONPATH`:

```powershell
# Compilation only. Use a NEW output folder.
python tools/build_acquisition_firmware.py --cli <arduino-cli.exe> --data-dir <Arduino15> --output <new-build-folder>

# FUTURE explicit live capture; not run during Stage 8.1.
python tools/log_acquisition.py --port <verified-port> --seconds 180 --asset <physical-asset-and-configuration> --output <new-capture-folder>

python tools/log_acquisition.py --reexport <capture-folder> --output <new-reexport-folder>
python tools/analyze_acquisition.py <capture-folder> --output <new-analysis.json>
python tools/calibrate_acquisition.py <explicit-request.json> --output <new-candidate.json>
```

Calibration requests use `procedure` and `inputs`, matching named functions in `sensor_calibration.py`: `characterize_gyro`, `allan_deviation`, `affine_accelerometer`, `magnetic_ellipsoid`, `verify_mounting`, `pressure_characterization`, or `temperature_model`. A CSV-valued input descriptor has `csv`, `sha256`, `physical_lines` (header is line 1), `columns`, `unit`, `target_unit`, `unit_verification`, and optional `scalar`. Rows from different boots are refused. Other inputs supply independently measured references, uncertainty, holdouts and rest/configuration provenance explicitly. The tool never chooses a stationary interval, assumes units or creates missing reference measurements automatically. Review disjoint training/holdout selections and their physical independence.

## 7. Bridge to Stage 8 and ES-EKF

Intended chain, with an explicit verification boundary:

```text
Arduino → raw logger capture → independent physical timing/calibration review
        → explicit verified derived CSV + SensorContract
        → Stage 7.2 initialization → existing ES-EKF offline replay
```

`acquisition_admission.py` / `verify_acquisition_contract.py` is **not format-only admission**. It requires:

- Exact capture-manifest hash, chosen boot/build, complete boot metadata and unchanged captured artifacts. Corrupt captures require separately verified segmentation rather than automatic promotion.
- Hash-bound external evidence artifacts for hardware identity, units/scale, mounting, IMU calibration, magnetic calibration, independent rest, noise, magnetic reference, pressure reference and physical timing/freshness. Verification descriptions are accountable operator assertions; the software cannot certify their physical truth.
- An independent timing/identity CSV with `seq,imu_counter,imu_start_us,imu_end_us,mag_counter,mag_us,pressure_counter,pressure_us`, explicitly associated with received packets. Unknown fields cannot be filled from receipt times, previous rows or read brackets. Pressure time must be consistent with a successful commanded conversion; BNO times must not occur after the corresponding read. A table cannot be invented to bypass the BNO limitation.
- A hash-bound verified IMU affine calibration artifact with `accel` and `gyro` records, each containing `correction` and `offset`, plus `uncertainty_handling`. Accelerometer offset is in m/s² and gyro offset in deg/s in sensor axes. There are **no default identity matrices or zero offsets** in the promotion path. Calibration is applied once to a new derived CSV as `correction @ (source − offset)`. Raw counts/source telemetry remain unchanged. Residual bias priors and shared calibration uncertainty must be handled in the independently supplied seed/model, without subtracting offsets twice or averaging fixed errors away.
- Independently verified sensor-to-body rotation, row health/status requirements and a justified maximum interval. AMG external calibration may require different status requirements than NDOF; merely demanding all BNO status fields be 3 is not a substitute for verification.

The bridge writes a **new** `verified.csv`, `SensorContract.json` and provenance report, then runs the unchanged Stage 8 `adapt` checks. Magnetic vectors remain in sensor axes for the existing magnetic hard/soft-iron/mounting model, not corrected twice. No navigation seed, covariance, noise/reference values or prior is fabricated. A successful bridge still has `EKF_initialized=false`; Stage 7.2 and replay need their original independent prior, covariance, rest, field and pressure requirements. Original real datasets remain refused. No new real SensorContract or calibration values have been issued in this stage.

Future explicit promotion command:

```powershell
python tools/verify_acquisition_contract.py <capture-folder> <reviewed-evidence.json> --output <new-verified-folder>
python tools/replay_real_sensors.py <verified.csv> --contract <SensorContract.json> --configuration <independently-verified-replay-config.json> --output <new-replay-folder>
```

## 8. Verification results and retained evidence

Release verification: **259 passing tests = all 226 preserved + 33 new**; no failures or skips. Authoritative log: `stage81_regression_tests_complete.txt`. Earlier targeted/intermediate logs remain identifiable by filename. New tests cover:

- CRC/check vector, exact packet shape, malformed/non-ASCII/incomplete/missing fields, integer overflow/fraction rejection and resynchronization;
- sequence gaps, exact retransmissions, conflicting identities, boot changes/reused boot refusal and firmware-extended rollover;
- simulated BNO failed reads, unknown freshness, bad configuration without guessed unit export, invalid calibration diagnostics;
- simulated DPS ready/cached/failure responses, signed factory coefficients, raw-count compensation and ordering of command/ready evidence;
- lossless corrupt/oversized/partial raw retention, separate receipt time, byte-identical CSV reexport, tampering and overwrite refusal;
- explicit synthetic evidence bridge through the actual Stage 8 adapter, including one-time IMU affine calibration and deg/s→rad/s conversion;
- gyro mean versus conditional bias/Earth rate, rest-evidence refusal, guarded Allan analysis, accelerometer diversity/independent holdout failure, magnetic rank/coverage/hard-soft iron, mounting ambiguity, pressure cache/reference handling and temperature range limits.

`docs/stage81_workflow_release/` contains a **synthetic** serial/sensor-response exercise. It injects one missing message, one CRC-corrupt frame, one exact retransmission and an incomplete tail. All **19,245 bytes** are preserved; 99 data rows are exported, the corrupt frame/retransmission remain recorded and reexported CSV is byte-identical. Diagnostic software sees 49 completed DPS pairs and 50 cached/no-new packets; it makes no physical freshness/synchronization claim for BNO. Synthetic known-pose accelerometer and magnetic fits are retained only as numerical verification, not measured calibration values. No physical sensor response or firmware runtime was simulated sufficiently to certify the device.

Release firmware compile log/manifests/HEX are under `docs/stage81_v1/compile_release/`. Earlier compilation attempts are retained: initial sandbox paths lacked installed cores; the installed 32-bit AVR compiler then needed execution outside the sandbox. The final compile used existing installed tools/core with workspace output, **without uploading or opening a serial port**. A successful compile does not validate EEPROM, bus timing, readiness clearing, numerical factory compensation on the actual unit, UART throughput or stack margin.

`docs/stage81_v1/preservation_before.json` and `preservation_after.json` compare full hashes of **160 original code/data files**, including all original CSVs/sketches/libraries/navigation modules, tests/tools/reports, ZIP archives and IQ recording. All match. Final firmware commit/build/source matching and new-source hashes are retained. No original code, measurements or navigation adapter was modified. No SDR work occurred.

Reproduction (fresh output paths, existing scientific dependencies):

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
python tools/validate_acquisition_workflow.py --output <new-synthetic-workflow-folder>
python -m unittest discover -s tests -v
```

## 9. Remaining physical verification tasks

The following are unresolved, not silently checked off by the implementation:

1. Identify/inspect the actual assembly, supply levels, pullups, address selection, crystal, wiring, mounting and EEPROM allocation. Confirm the chosen Uno profile is correct before a future upload.
2. Run the release on the actual device and archive startup readbacks, factory coefficients, health, offsets, firmware/build and asset identity. Test power interruption, boot-journal recovery/reuse, bootloader reset flags and long-runtime rollover. Measure stack watermark and serial/bus load.
3. Verify accelerometer support-force signs/units, gyro scale/rate and magnetic scale/axes with independent references. Check BNO mode-dependent calibration behavior rather than transferring old NDOF assumptions to AMG.
4. Establish whether reliable BNO per-sensor ready/identity/epoch information is obtainable on the actual revision/interface. Verify any interrupt wiring, mode, latch/clear behavior and coherent-register behavior. Until then BNO freshness remains unknown and replay admission remains blocked.
5. Verify DPS command/ready/clear semantics and factory compensation numerically against an independent implementation and physical pressure/temperature references. Test failures without accidentally reusing cleared or cached results.
6. Characterize clock scale, sensing/read latency, cross-sensor timing, actual observed loss and reset epochs with appropriate external instrumentation. Do not reinterpret MCU observation brackets as exact physical timestamps.
7. Perform independently referenced gyro, multi-pose accelerometer, magnetic, mounting, pressure, thermal and stationary-evidence collection with separate holdouts and defensible shared uncertainty.
8. Build a reviewed real calibration/timing evidence bundle and SensorContract only when those results support it; then run Stage 7.2 and the existing offline EKF without synthetic satellites. Assess real navigation only with independent truth and stated uncertainty. No physical or experimental navigation accuracy has been demonstrated here.
