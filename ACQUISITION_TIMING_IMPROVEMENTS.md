# Stage 8.6 — acquisition timing improvements

2026-11-17. **Implemented and AVR-compiled; NOT uploaded, physically verified, independently approved, or admitted to navigation.** The original V3/V5/HWA1 firmware, installed vendor libraries, recordings, SensorContract and 17-state ES-EKF are unchanged. No COM8/other port, sensor, reset or EEPROM operation was performed.

New firmware: `firmware/HoneywellTiming86/`, branch `codex/stage86-timing`, tag `v8.6.0-review2`, commit `aa463b9b6fcf7d515a4683cdbd9386ea0deee4d6`. Build ID **`6cff3ef892f671e4`**, protocol **HWA2**. The tag means review candidate, not upload approval. [Independent human review is PENDING](docs/stage86_v1/INDEPENDENT_REVIEW_REQUIRED.md); no upload permission is requested. All **318 Stage 8.6 tests pass: 291 previous + 27 new**. The final shared-workspace suite also includes 13 concurrently added archive tests: **331 tests pass in total**.

Authoritative results: [docs/stage86_v1](docs/stage86_v1), particularly `avr_reviewed`, `benchmark_isolated_cases`, `current_logger_capture`, `regression_tests_all.txt`, schema/source manifests and preservation proof. Earlier compile/benchmark directories are retained intermediates. No real post-change sensor data exist.

## 1. Root cause and what was already working

Reviewed V5_SENSOR_VALIDATION.md, HARDWARE_ACQUISITION.md, HARDWARE_BRINGUP.md, the recovered V5 collector/newer dashboard, bundled BNO/DPS drivers, installed AVR core Wire/HardwareSerial sources, and Stage 8.1 firmware/protocol/logger/admission/replay code before implementing.

The V5 sketch calls `getSystemStatus()` when `sequence % 25 == 1`. The bundled BNO library appends **`delay(200)`** to that method. All 4,258 expected calls in the real V5 recording align with ~232 ms observation intervals; another 120.004 ms interval spans two missing telemetry rows. The V5 nominal 25 Hz target achieved 20.9837 host rows/s. This is actual prior-recording evidence, not a new experiment. Status values were cached between calls and the same call delayed host receipt of its current packet.

Stage 8.1 already avoids that API, implements extended MCU microseconds and checked register transport, and has a forced DPS state machine. It does **not** have the V5 200 ms health delay. Its remaining architectural limitations include synchronous streamed serial formatting, health/configuration reads in each sampling pass, DPS servicing only at the poll cadence, and pending conversion bounds that must not be confused with cached values. The new revision builds on those checked-register/math concepts rather than rebuilding the EKF or claiming the whole architecture is new.

## 2. Firmware architecture and bounded work

| Component | New behavior |
|---|---|
| Poll scheduler | Default **50,000 µs / 20 Hz**, no catch-up bursts; count skipped scheduled slots |
| BNO acquisition | Separate checked six-byte accel/mag/gyro reads, per-channel validity masks and individual read-observation offsets/durations |
| Health | Two short state-machine phases, about once/second, only when nominal schedule slack≥12 ms; no 200 ms status API |
| DPS | Separate ~1 ms readiness service, forced temperature then pressure, one pending pair retained through UART congestion |
| UART | One **512-byte** frame buffer, completely built/CRC-checked for capacity before any byte is transmitted; pump at most 32 currently available bytes per loop |
| Faults | IO/read/timeout, missed-poll, dropped-TX, frame-overflow and health-deferral counters; bad reads become NA, never zero/stale vectors marked successful |
| Storage | No dynamic firmware heap/String use, EEPROM journal, stored offsets write or host command interface |
| Existing code | No vendor-library edits, no V3/V5/HWA1 replacement, no navigation code changes |

The installed core's `availableForWrite()` plus a single application writer prevents entering the UART-full wait for the bounded pump: the ISR drains rather than adds queued application bytes. Overflow rejects a **whole unsent frame**; a busy frame causes a whole observation-packet attempt to be dropped, increments `tx_drops`, and leaves a sequence gap. Sampling is not held waiting for an unsent prior packet. This is loss detection, not lossless buffering of every sensor conversion. Uno RAM cannot hold an indefinite stream.

“Nonblocking health” means **cooperative, non-sleeping scheduling with short checked register transactions**, not interrupt-driven/asynchronous I²C or a hard real-time guarantee. Wire operations are synchronous and use a **5 ms timeout** with checked status. A multi-transaction failure can exceed the nominal slack and cause counted late/missed polls. The 12 ms scheduling allowance is an engineering budget, not a verified worst-case hardware latency. `health_deferrals` counts postponed service attempts, not physically missed sensor conversions.

Startup/configuration has deliberate settling waits and blocking metadata transmission **before sampling begins**. Readiness waits are bounded; startup UART failure can prevent completing metadata rather than silently create a valid recording. The stream explicitly marks metadata completion, and the logger requires all applicable startup keys, identities, offsets and coefficients—not merely the final marker. No meaningful sample-rate claim includes startup time.

### Profile and configuration

Uno AVR only, 100 kHz Wire, 115200 baud; BNO address 0x28, DPS 0x77. BNO **AMG/non-fusion mode 7**, normal power, internal clock selection, UNIT_SEL=0, map=0x24/sign=0; ACC/MAG config 0x0D, gyro configs 0/0. DPS forced command mode, OS code 3 (8 samples), factory temperature-source bit, shift/FIFO disabled. Settings are checked/read back. Sensor identity/revision, BNO offsets, DPS coefficients, configuration, version/build and reset flags are archived in startup telemetry.

This is a **different mode/configuration from V5 NDOF**. V5 internal calibration, vector corrections or noise assumptions cannot be silently transferred. The new host adapter preserves counts and emits no guessed SI/body measurements. Nominal count factors are documented only; actual scale, mounting and external calibration remain physical requirements. AMG calibration bits need interpretation appropriate to that mode; lack of NDOF-style all-3 status is not automatically a raw-mode transport failure.

## 3. Timestamp, health and freshness semantics

### MCU and per-vector observations

`ExtendedClock` observes `micros()` in every main loop, extends each low-word rollover to uint64, and continues during TX pumping/startup. It requires at least one observation per **2³² µs (~71.58 min)**; it cannot recover multiple unseen wraps after a hung device. Core clock scale, interrupt effects and physical latency still require bench verification. The native actual-sketch run crosses a rollover without changing original sensor values or inventing sensor epochs.

`poll_id` is explicitly an **acquisition-poll identifier**, never a sensor conversion ID. The packet prefix's `device_us` is a MCU packet-construction observation. `bno_start_us` plus sequential accel duration, mag offset/duration and gyro offset/duration reconstruct independent **read-observation bounds**. They do not establish simultaneous accel/gyro samples, a physical integration interval, sensor output-filter delay or register-update identity. Failed channels carry NA with their mask cleared; other successful channels remain diagnostic.

### Cached health with age

Health phase one reads temperature/calibration/self-test at 0x34–0x36. Phase two reads clock/configuration/status at 0x38–0x42. **INT_STA 0x37 is deliberately excluded** because reading it clears status bits. Fields include self-test, system status/error, clock status, operating/power mode, trigger/temp-source settings, units and axis remap. The snapshot commits only after both phases succeed, with `health_us` and `health_ok`. The fields are cached and are not simultaneous health measurements.

The logger flags failed or >2 s old health **at the MCU packet epoch**, configuration mismatch, self-test/system errors and unexpected non-fusion status. That age limit is a declared diagnostic policy, not relaxed EKF gating. A packet can arrive late; its MCU-relative health age does not prove current host-time health. Sensor-to-navigation latency needs independently calibrated clock mapping and physical acquisition support.

### BNO data-ready investigation: still not physically verified

The **actual sensor software revision and INT wiring remain unknown**; V5 contains no revision readback. The new startup emits `bno_id_4/5` for future inspection, but native simulator values are synthetic fixtures. No hardware ID was read during this stage.

Follow HARDWARE_BRINGUP.md's conditional DRDY procedure: verify actual software revision (the documented data-ready capability is conditional on revision 03.14+), electrical INT interface, sole status ownership and a logic-analyzer trace of INT/SDA/SCL/MCU markers. Test each source, latch clearing, delayed service/coalescing, register consistency, missed events, read/filter delay and uncertainty. Do not enable/wire INT or change sensor firmware without separately reviewed hardware actions. This firmware does **not** claim active DRDY support and leaves BNO conversion identities/timestamps unknown. Numerical repeated vectors are flagged descriptively; equal or changing numbers cannot establish freshness.

### DPS command identity and coherent cached pairs

Each forced cycle drains old output, proves ready LOW, commands a temperature conversion, observes HIGH, reads and proves clear, then repeats for pressure. Original raw counts and compensated Pa/°C are retained. `dps_id` identifies a **successfully checked commanded temperature/pressure pair**, conditional on the hardware obeying verified register semantics; it is not a simultaneous pair of physical sample epochs. Command-start and observed-ready times bound software observations; exact sample support/filter delay remain unverified.

Crucially, staging and committed values/bounds are separate. A new conversion does not overwrite the old cached pair's timestamps. Failed/nonpositive/nonfinite compensation preserves the **entire last good pair** and disables further DPS service, instead of assigning changed values to an old ID. A pending good pair is retained until queued in a successful frame; no automatic re-zero/reset hides a failure.

`dps_new=0` never becomes an independent pressure update. Host checks refuse conflicting cached values/bounds, repeated “new” pair IDs and counter reversals; pair gaps are recorded. `pressure_candidate_new=1` only identifies a software candidate for later verification. It is **not** permission for an EKF update. Physical readiness transitions/command ownership, bus failures, source calibration, pressure uncertainty and latency still need bench evidence. No barometric baseline or altitude is fabricated by this collector.

### Reset/boot identity tradeoff

To avoid EEPROM writes, the device's boot field is nonpersistent zero. Host session UUID, reset flags and observed sequence/time conflicts preserve evidence, but are not a persistent physical boot identity; the bootloader can alter reset flags. A detected sequence/time or pair-identity conflict **locks the epoch** until a separately established new capture, even if counters later catch up. Raw bytes continue to be retained. Identical replay versus an identically timed reset may remain ambiguous; this profile never certifies unique boot identity. A future independently reviewed host-nonce/RAM handshake could improve it without EEPROM, but is not silently implemented here.

## 4. HWA2 protocol and logger

HWA2 is deliberately separate from HWA1: the new adapter is `src/honeywell_nav/acquisition_hwa2.py`, CLI `tools/log_hwa2_acquisition.py`. Existing HWA1 tools and promotion remain unchanged and do not accept HWA2 accidentally. The exact ordered schema is in `protocol_schema.json` and the module's `FIELDS`: **52 data fields plus five prefix tokens**, metadata key/value frames, CRC-16/CCITT-FALSE (initial 0xFFFF) over ASCII before `*`, newline termination, **512 bytes maximum including framing**.

Fields preserve poll/read offsets, signed original counts, cached health/configuration with age, DPS staged-state diagnostics and committed pair bounds, and all error/drop counters. They contain **no physical BNO conversion IDs or inferred measurement epochs**. Physical adapter columns (`imu_counter`, `imu_start_us/end_us`, `mag_counter/mag_us`, `pressure_counter/pressure_us`) are deliberately blank.

The final draft has **52 D fields** (57 comma-separated tokens including the prefix), or two M fields (seven tokens). `protocol_schema.json` is the machine-readable field order; HWA1/V5 parsers must not infer compatibility from a similar-looking CSV.

The raw-first logger stores:

- `telemetry.bin`: every byte received, including corrupt/oversized/partial frames;
- `receipts.jsonl`: original byte offset/length, host UTC and monotonic nanoseconds for each received chunk;
- `events.jsonl`: CRC/schema/counter/semantic failures, repeated packets, gaps, stale health, numeric vector repetitions, terminal host/serial exceptions and incomplete tails;
- `telemetry.csv`: original tokens, receipt stamps, explicit flags and blank physical-epoch columns;
- `manifest.json`: source/protocol version, source hash, operator asset description, host UUID, metadata, counters, epoch-lock state and artifact hashes; **navigation_admitted=false**.

Receipt time is the chunk completing a packet, not a physical sample or UART first-bit epoch. UTC and monotonic time remain separate; no absolute latency is obtained by subtracting an unaligned MCU counter. A terminal read/open/host exception is recorded and stops the capture; no automatic reconnect/reset is attempted. `--reexport` checks hashes and the exact logger version/source, reproducing CSV/raw/event/receipt outputs. Pre-release intermediate captures lacking that identity are not silently treated as current-version re-exports.

There is no host GUI/application queue to silently evict rows. Firmware has one bounded TX frame, explicit overflow/drop counts and sequence gaps. OS/USB/driver buffers may still overrun or delay data; raw/sequence evidence detects many losses but cannot locate every lost physical sensor conversion. A UART-stall simulator is **not** proof that Uno USB has host flow control. The Uno transmits UART independently of whether the host application keeps up.

## 5. Reproducible benchmarks: separate evidence classes

Tool: `tools/benchmark_timing86.py`; it compiles and runs the **actual sketch** against a host-only synthetic Wire/UART fixture. `tests/fixtures/stage86` never enters the AVR build. Model assumptions are explicit: idealized 100 kHz register bus (90 µs per addressed byte), 115200 baud/10 UART bits per byte, 64-byte model UART ring, 1 µs bookkeeping increments, and **assumed 13 ms** forced DPS readiness. Synthetic coefficients/values are test inputs, not calibrated hardware parameters. AVR CPU cost, oscillator drift, clock stretching, USB latency and real sensors are not reproduced by that model.

| Before/after item | Result and scope |
|---|---|
| V5 prior real run | 20.9837 host Hz, MCU median 40 ms, 4258 source-linked ~232 ms status pauses; actual pre-change evidence |
| HWA1 prior architecture | Already avoids the 200 ms API; no new physical benchmark is attributed to it |
| New default model | **600 frames in the 30 s sampling window**, no missed polls/TX drops/IO errors; no status pause |
| New default modeled poll intervals | **50.007–50.077 ms**; fixture timing, not measured Uno jitter |
| New fault model | **596 polls, 576 queued frames, 20 TX drops, three missed slots, 18 IO errors, five timeouts**, zero frame overflows; DPS disabled on fault |
| Requested 25 Hz model variant | **749 frames/30 s = 24.9667 Hz**, zero TX drops |
| Requested 50 Hz model variant | **1034 frames/30 s = 34.4667 Hz**, 462 TX drops |
| Requested 100 Hz model variant | **1197 frames/30 s = 39.9000 Hz**, 1793 TX drops |

All rate-sweep variants are **synthetic compile-time overrides**, not new verified hardware profiles or release binaries. Nonmonotonic delivered throughput under overload reflects whole-frame admission and interaction with scheduling/frame length; do not extrapolate a guaranteed maximum from one stream. The conservative **20 Hz default is not a claim to beat V5's average rate**: it avoids unnecessary pauses while fitting worst-frame UART capacity. A higher profile requires its own compiled identity, workload/resource review and physical benchmark.

The combined fault run deliberately injects BNO NACKs, Wire timeouts, irregular scheduling including a 180 ms external stall, delayed health service and a one-second model UART stall. Its earlier bus fault can disable DPS before later readiness injection, so a **separate `noready` scenario** isolates the conversion-ready timeout: 600 data frames, **zero IO errors, exactly one readiness timeout**, and DPS disabled while retaining the last committed pair. Tests separately inject bad compensation, CRC damage, lost startup metadata, duplicate/replayed/conflicting packets, missing vectors and partial tails. Every condition is labelled synthetic; no favorable covariance/gates/noise parameters are tuned.

### Serial and RAM budget

Measured modeled data frames range **178–241 bytes** in the healthy run, mean **240.488 bytes**; modeled fault frames reach 254. At 20 Hz, the healthy average consumes about **41.75%** of 115200 baud with 10 bits/byte. A maximum **512-byte** frame at 20 Hz uses **88.89%**, before other runtime traffic (none is scheduled outside D frames). At 25 Hz, that worst case would exceed line capacity (**111.11%**), explaining why a typical-payload success is not a general 25 Hz guarantee. Metadata is transmitted before sampling. Oversize frames are counted and discarded atomically, never truncated into plausible observations.

Final Uno compile: **17,446 / 32,256 bytes flash**, **1,374 / 2,048 bytes static RAM**, leaving **674 bytes** for stack/local/interrupt runtime. Arduino serial/Wire buffers and the 512-byte frame are included in linked static usage. This is not a physical stack watermark, heap/stack collision test or deadline proof. Formatting buffers are bounded; no application heap allocation is used. Long real captures and injected faults must measure stack margin and timing before release.

Compared with Stage 8.1's archived 1,030-byte static usage, this adds **344 bytes** and reduces available stack/local space. That memory tradeoff is explicit rather than hidden by the host simulator.

### Computational runtime is not latency

The native host executable spent about **7.77 ms** executing the healthy 30 s **simulated** workload, including modeled setup and output-file write. This is neither 30 s of real sensor acquisition nor AVR execution time. Host parsing measured about **18.9 µs/frame** healthy and 17.7 µs/frame on the fault stream (ten passes, elapsed host timer); these are host processing benchmarks, not sensor-to-navigation latency. Actual values/versioned logs are retained in `benchmark_isolated_cases/before_after_simulation.json`.

A separate **synthetic CPU-only benchmark calls the unchanged 17-state `predict_with_covariance`**: 50 timed predictions after five warmups, 50 ms synthetic input intervals, default 10 ms internal steps, single BLAS/OpenMP thread. Mean **5.713 ms**, median **5.602 ms**, p95 **6.295 ms**, maximum **6.826 ms** on this host. It includes nominal prediction and covariance propagation, not initialization, measurement corrections or I/O. Its numerical state, identity covariance and noise values are labelled synthetic workload inputs, not real priors/calibration. No real recording enters this benchmark and no navigation accuracy is evaluated. Reproducer: `tools/benchmark_ekf_compute86.py --output NEW_JSON`; detailed assumptions/results: `ekf_compute_only.json`. These processing measurements must not be added to unsynchronized clock differences and called measured end-to-end latency.

Physical MCU computation time and sensor→read→queue→UART→host→navigation latency are **not measured**. Future verification needs calibrated timing markers/logic analyzer, actual byte serialization, host monotonic receipt and processing-complete stamps plus a verified MCU/host clock relation. Capture read bounds and packet epochs now preserve observations needed for that study, but do not close the missing physical timing chain. No artificial conversion timestamps or clock corrections are fitted into navigation.

## 6. AVR build, versioning and independent review gate

Compile-only tool: `tools/build_timing86_firmware.py`. It hashes new sketch/header sources, generates the build ID, writes a new isolated build directory and invokes `arduino-cli compile --fqbn arduino:avr:uno`; it has **no upload/port discovery/EEPROM or installed-library modification path**. Compile log, command, source manifest, ELF and application HEX are under `avr_reviewed`. No binary is an approved upload simply because it exists.

Installed Arduino AVR core 1.8.8/GCC 7.3.0 compile successfully. The previous Windows “Illegal System DLL Relocation” occurs when launching the AVR compiler inside the sandbox; the same installed compiler runs/compiles outside it. This stage used approved **compile-only** execution outside that sandbox; no installed binary, vendor source, system mitigation or library was patched.

Independent human review is **still PENDING**. Local review and cross-language/native test oracles found/fixed timeout accounting, startup completeness, float formatting bounds, cached-pair transactional commit, epoch locking and terminal exception retention. They do not substitute for an independent reviewer. The review checklist binds the exact commit/build and requires MCU stack/deadline, sensor revision/units, readiness and interface assessment. **No upload approval is requested until compilation and that independent review have both passed**, followed by operator hardware/preservation approval.

## 7. Documented interface to the unchanged ES-EKF

| Boundary | Required verified information / action |
|---|---|
| HWA2 wire→archive | CRC/schema/sequence, exact build/configuration, raw/receipt provenance; reject ambiguous epochs; preserve all failures |
| Archive→physical measurement evidence | Actual sensor identity/revision, per-sensor conversion/interval support, unit scale, mounting, calibration/correlation and bounded latency; current blank columns cannot be filled with poll IDs/read times |
| Evidence→derived SI data | New hash-bound artifact applying independently supported scale/affine correction exactly once; sensor→body proper rotation and shared parameter covariance retained; original counts untouched |
| SI data→SensorContract | Explicit file SHA/epoch, real unique conversion IDs and intervals, status/calibration provenance and physical maximum interval; optional magnetic/pressure mappings only with equivalent evidence |
| Contract→events | Existing `recorded_sensors.adapt(recording, contract)` creates `SensorEvent`/`ImuSample`; without a valid contract HWA2 raw CSV is refused |
| Initialization | Existing `sensor_replay.initialize_static` / Stage 7.2 only with independent rest, proper position/attitude/reference priors and window covariance; synchrony/interval requirements remain unchanged |
| Handoff→prediction/corrections | Existing 17-state ECEF/right-multiplicative prediction/covariance plus verified fresh mag/barometer models; retain full cross-covariance and Schmidt nuisance tracking |

No new EKF, attitude convention, oscillator estimator or live SDR path is introduced. Receiver oscillator states need independent priors/measurements; sensor-only data cannot identify them. Stage 7.1 coarse Doppler position may supply a separately justified prior with its covariance and correlations. Stage 7.2 can consume IMU/magnetic initialization observations once; `ReplaySeed.consumed_ids` and existing replay guards prevent independent reuse afterward.

The attitude initializer currently requires supported contiguous IMU intervals and a fresh magnetic endpoint. Separate snapshot reads do not automatically satisfy those conditions; physical sample support/filter timing must justify any derived interval model. Asynchronous reads must not be assigned a convenient common epoch to make initialization pass. Missing samples/late packets need existing maximum-step/gap checks, not looser gates or silent interpolation.

Magnetic calibration/declination/reference/mounting and barometric datum/baseline covariance remain separate shared nuisance evidence. A forced DPS software candidate is not independent R; correlated baseline/calibration uncertainty cannot disappear into a smaller diagonal covariance. The new module never creates a SensorContract, navigation seed, process-noise density, body vector, calibrated bias or accepted replay. Existing HWA1 `promote_capture` is not silently repurposed for HWA2.

## 8. Integration and reproducibility instructions

These commands are **software/file-only**. Existing dependency locations are retained; output destinations must be new.

```powershell
Set-Location -LiteralPath 'C:\Users\vardh\OneDrive\Documents\HoneywellEKFS'
$env:PYTHONPATH = "$PWD\src;$PWD\tools;$PWD\docs\stage86_v1\runtime;C:\Users\vardh\AppData\Local\Temp\honeywell-stage2-python-deps;C:\Users\vardh\AppData\Local\Temp\honeywell-stage55-python-deps;C:\Users\vardh\AppData\Local\Temp\honeywell-stage6-python-deps"
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
python tools/benchmark_timing86.py --output docs/stage86_benchmark_NEW
if ($LASTEXITCODE -ne 0) { throw 'Synthetic benchmark failed' }
python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw 'Regression failed' }
```

The native benchmark uses installed MSVC/VC environment paths recorded by the helper; these are host tests, not MCU execution. Compile the default AVR profile separately:

```powershell
python tools/build_timing86_firmware.py --cli 'C:\Users\vardh\AppData\Local\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe' --data-dir 'C:\Users\vardh\AppData\Local\Arduino15' --output docs/stage86_avr_NEW
if ($LASTEXITCODE -ne 0) { throw 'AVR compile failed; do not upload' }
```

File-only logger exercise against the **synthetic** wire archive:

```powershell
python tools/log_hwa2_acquisition.py --input-bytes docs/stage86_v1/benchmark_isolated_cases/healthy.bin --asset SYNTHETIC_NOT_HARDWARE --output docs/stage86_logger_NEW
if ($LASTEXITCODE -ne 0) { throw 'HWA2 file decode failed' }
python tools/log_hwa2_acquisition.py --reexport docs/stage86_logger_NEW --output docs/stage86_reexport_NEW
if ($LASTEXITCODE -ne 0) { throw 'HWA2 re-export failed' }
```

For a future **separately approved** live capture, the new logger requires explicit `--port`, positive `--seconds`, asset and new output. Opening/closing Uno serial can reset it; neither import nor the commands above open a port. Do not run HWA2 logging against current V5/HWA1 telemetry, attach the old dashboard as a second reader, or connect merely to test the CLI. No live/upload command is proposed at this gate.

## 9. Remaining physical verification

1. Independent source/build review sign-off, exact board/MCU/bootloader/breakout/voltage/pull-up inspection, ownership/backups and operator approval **before** firmware upload/reset. Original firmware/data remain recoverable; this profile itself does not write EEPROM.
2. Boot/metadata/reset identity behavior and ambiguous replay handling; BNO actual software revision, configuration, AMG vector scale and sensor→body mounting. Archive calibration evidence appropriate to AMG rather than reuse V5 NDOF corrections.
3. Logic-analyzer measurements of clock scale, read latency, INT feasibility, register consistency, missed conversions, DPS ready transitions/commands and asynchronous temperature/pressure support. Confirm none of the nominal 1 ms service budget is being advertised as physical sample-time accuracy.
4. Actual UART/USB throughput, host raw capture, fault/drop accounting, sustained output/jitter and source-to-navigation latency with independent timing reference. Stress actual Wire timeouts/clock stretching and delayed health service with safely approved fault methods, not live shorts/hot rewiring.
5. Static RAM/stack watermark under interrupts, floating-point formatting, maximum frames and faults; long >80 min rollover run with calibrated clock/reference. Compilation's 674 bytes is not a measured safety margin.
6. Independent stationary/moving calibration/holdouts, reference uncertainty/noise and full initial-state/covariance evidence before any real navigation handoff. Keep all current captures diagnostic-only.

## 10. Complete tests and preservation

**318 Stage 8.6 tests passed: all 291 previous regressions plus 27 new tests**, no physical tests. During final testing, a separate archive-recovery module was added concurrently to the shared workspace. It was not edited or excluded: after supplying an isolated copy of bundled pure-Python pypdf, the **full current workspace suite passes 331 tests (318 + 13 archive tests)**. The dependency-discovery failure and successful final logs are retained; no installed packages were changed. Final complete log: `docs/stage86_v1/regression_tests_workspace.txt`. New tests execute the actual sketch against synthetic Wire/UART, cross-check C++ frames with an independently implemented Python CRC/schema parser, and exercise core/full-sketch rollover, irregular/no-catch-up scheduling, failed channel NA behavior, bounded frame overflow, UART drops, stale health, missing DPS completion, bad compensation transactionality, cached bounds/ID conflicts, reset epoch lock, CRC/partial/oversize bytes, missing startup metadata, terminal host exceptions, numeric repetitions, exact re-export and unchanged navigation-admission refusal. Existing covariance roundoff warnings are retained without clipping.

Before work, **1157 pre-existing project files** were hashed. Final verification is in `preservation_after.json`; original firmware, recordings, archives, SDR data, navigation modules and validation safeguards remain unchanged. Native fixtures, their synthetic constants and timing assumptions are explicitly separate from hardware calibration. Artifact/source/compiler hashes, final schema and review status are archived. No achieved physical rate, physical latency, calibrated covariance or navigation accuracy is claimed.
