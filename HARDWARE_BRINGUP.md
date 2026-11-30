# Stage 8.2 — hardware bring-up

Status: **prepared, not physically verified** (2026-11-15). No serial port was opened, firmware uploaded, board reset, or EEPROM read/written during this stage. Follow [OPERATOR_GUIDE.md](OPERATOR_GUIDE.md) for commands and [BENCH_TEST_CHECKLIST.md](BENCH_TEST_CHECKLIST.md) for the experiment record. A software pass does not admit a recording.

## 1. Identify the unpowered assembly

1. Photograph both sides of the board and each breakout. Assign an asset ID; record markings, PCB revision, MCU marking, USB bridge, sensor manufacturer/part and breakout revision. Confirm Uno R3/ATmega328P/16 MHz versus another Uno or clone. USB VID/PID alone cannot establish this.
2. Obtain the **actual breakout schematics** and maximum ratings. Record power input, regulator, logic translation, pull-up values and pull-up rail. Do not infer 5 V compatibility from a breakout label. The [official Uno R3 datasheet](https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf) identifies a 5 V board with A4/SDA and A5/SCL; the sensors' own electrical limits still govern.
3. With power disconnected, verify common ground, continuity, absence of shorts, SDA/SCL routing and address straps. Document all supplies and USB/external-power arrangements. Avoid unintended back-powering. Use an appropriate level shifter if required by the verified schematics; measure the resulting logic levels before attaching sensor inputs.
4. Draw a wiring table: board pin, connector pin, signal, voltage, pull-up, evidence. Expected software addresses are BNO055 **0x28** and DPS310 **0x77** (7-bit). Alternate strap addresses require a reviewed source/configuration change and new release, not an undocumented substitution. An address ACK does not identify a chip.
5. Mark sensor +X/+Y/+Z and the chosen right-handed body axes on photographs. Record a proper sensor-to-body rotation for each device, with independent directional checks. The configured BNO axis map 0x24/sign 0 does not establish body mounting. Preserve the body-to-ECEF quaternion and right-multiplicative error convention downstream.
6. Record the BNO INT pin's availability and voltage interface; it is **not currently wired or used by verified evidence**. Do not connect it until the electrical inspection is complete.

All six steps require operator evidence. No actual board, breakout identity, voltage compatibility, mounting or wiring was established by this stage.

## 2. Preserve the existing target before changing it

Recover original sketch sources, binaries, board package versions, calibration offset/configuration records, library versions and any existing EEPROM layout from their owners. Archive read-only copies with hashes; a flash dump cannot recover C++ source. Photograph original behavior and preserve existing logs.

Opening an Uno serial port can toggle DTR, reset the board and execute its existing sketch. Even a read-only bootloader backup can therefore change application-managed EEPROM. Obtain operator approval for **device interaction before backup**. Use the read-only command in the operator guide only after the board and serial bootloader are identified. A bootloader may not support genuine EEPROM reads: two identical dumps do not prove valid EEPROM access. Establish support from the actual bootloader or use an independently approved ISP read procedure. Record signature, exact commands, return codes, sizes, hashes and restore feasibility. Never erase/unlock, override signature, burn a bootloader or write fuses to obtain a backup. If protected or unsupported, stop and obtain a specific preservation decision before upload.

The new firmware reserves the **last 16 EEPROM bytes**, using a two-slot CRC boot journal. For a verified 1,024-byte ATmega328P EEPROM these are 1008–1023. Back up and resolve ownership of that region first. Upload/reset/power cycles can increment the journal; erasure or restoration can reuse boot identities. Bind identity to physical asset, host capture UUID and recorded boot/reset evidence, not the boot integer alone. Application reset flags may already have been altered by the bootloader.

## 3. Review the release and upload gate

The archived build is `docs/stage81_v1/compile_release/build/HoneywellAcquisition.ino.hex`; **do not use the with_bootloader image**. Build ID is `30315e4fc4a27d11`; firmware tag `v8.1.0` resolves to `1ddc6b8355d751e657ba02b4f82cb56f37dc49d9`. The software preflight verifies source/library hashes, tag, clean firmware tree and Intel HEX checksums/address range. Archive the preflight output before each proposed upload. Recompilation is unnecessary and may change build identity.

Configuration reviewed: Uno guard, 100 kHz I²C, 115200 serial, 50,000 µs host polling; BNO AMG 0x07, normal power, internal clock, UNIT_SEL 0, axis map 0x24/sign 0; page-1 ACC_CONFIG 0x0D, MAG_CONFIG 0x0D, gyro config registers 0. DPS310 forced sequential temperature/pressure conversion with oversampling code 3 (8 samples), factory compensation and checked source/shift/FIFO settings. These are **source/build settings**, not measured hardware settings. Archive startup register readback and compare every field.

Upload is blocked until identity, electrical inspection, ownership/backups and restore plan are signed; the exact selected port and release hash must be approved by the operator. The upload command is provided for later operator execution only. This stage stops before that gate. Compilation (15,256 flash bytes, 1,030 static RAM bytes) does not prove stack margin under real faults, correct sensor scaling or hardware operation.

## 4. First approved power-up and telemetry

Use a current-limited supply appropriate to the verified assembly, DMM and logic analyzer if available. Monitor current and rails; stop for abnormal current, heating or incorrect logic levels. Close IDE serial monitors; one logger owns the port. Start acquisition immediately without discarding startup; opening it may reset the board. Record who authorized that reset.

The HWA1 ASCII protocol uses CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF; `123456789` -> 0x29B1) over bytes preceding `*`. M records contain prefix/boot/sequence/device_us/key/value; D records contain prefix plus 45 named fields (50 comma-separated tokens total). See `acquisition_protocol.py` and HARDWARE_ACQUISITION.md for the authoritative order. Metadata and data share one monotonic sequence. Device microseconds describe MCU observations, not automatically sensor epochs. Logger receipt UTC and monotonic time describe host receipt of a chunk completing a line, not physical conversion time.

Preserve raw telemetry, receipts, events, CSV and manifest together. Verify metadata_end, build, all seven BNO ID bytes, 22 offset bytes and 18 DPS coefficient bytes; successful init flags; expected configuration; health and error fields. AMG calibration flags are diagnostic, not proof of external calibration, and fusion-level calibration requirements must not be imposed blindly in AMG. Check bno_ok, self-test, sys_error, status/mode compatibility and all failure counters against the documented operating state. No frozen fused quaternion is used.

Require CRC/parse errors, unexpected gaps/duplicates/resets and unexplained error-counter increments to be zero in a clean qualification interval. Preserve failures as failed experiments. Check timestamp ordering within each boot, read brackets and pending/cached DPS behavior. Analyze nominal output variation only as a diagnostic: repeated numerical values do not prove cached conversions, and changing values do not prove freshness. Raw accelerometer counts include gravity response; verify physical sign/scale using independent orientations. Gyro/magnetic scaling requires measured known-rate/field evidence; no BNO fused quaternion is an independent reference.

## 5. BNO055 conversion identity investigation

The [Bosch BNO055 datasheet, revision 1.8, interrupt section](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bno055-ds000.pdf) specifies data-ready only for sensor software **03.14 and later**, separate non-fusion sensor sources, latched INT, INT_EN/INT_MSK control, and clear-on-read INT_STA. Read sensor software from startup `bno_id_4` (low) and `bno_id_5` (high), e.g. 0x0314. This is distinct from Arduino firmware and library versions. Current hardware revision is unknown.

The following is a **proposed bench investigation**, not verified conversion support:

1. If sensor software predates 03.14, stop this DRDY path. Do not upgrade automatically. Seek a manufacturer-supported, separately approved route or different acquisition interface/hardware.
2. If eligible, verify actual INT routing and levels. Reserve Uno D2 only after pin/wiring review; capture INT, SDA, SCL and a diagnostic MCU marker on a logic analyzer with calibrated timebase. Document probes, bandwidth, thresholds and clock uncertainty.
3. A separately reviewed diagnostic firmware is required. Stage 8.1 does not enable DRDY and reads INT_STA (0x37) in every health snapshot, clearing its bits. Assign one owner to status/acknowledgment; do not run competing status readers. Archive original registers; configure one source at a time using page-1 INT_EN 0x10/INT_MSK 0x0F (accel 0x01, mag 0x02, gyro 0x10). Restore page 0 for vectors. Review every register write against the actual revision before upload.
4. ISR records MCU edge time and bounded queue overflow only; no Wire or serial operations in ISR. Foreground reads status once, reads the corresponding vector and acknowledges latch with SYS_TRIGGER RST_INT (bit 6), preserving clock selection and avoiding reset/self-test bits. Measure event/read/ack races; do not assume this sequence captures all updates.
5. Measure single-source periods, filtering, I²C transaction duration, edge-to-read delay and status-clear behavior at nominal load, serial load and deliberate delayed acknowledgment. Confirm whether latch coalescing, missed events or register changes during reads are detectable. Test byte/vector consistency; a burst across three sensors is not evidence of simultaneous sampling. Archive analyzer traces and raw data, including failed cases.
6. Characterize mapping from availability edge to physical sample support, including filter/group delay, bus/ISR latency, MCU clock drift and analyzer uncertainty. Bound timing error against a declared navigation budget. If a conversion can be missed or cannot be associated unambiguously, mark the interval unknown and reject it from the timing table. A polling counter, ISR edge counter or unchanged value is not by itself a conversion identity.

Current firmware therefore correctly leaves `bno_freshness=-1` and physical timing/counter adapter fields blank. **It cannot presently provide the independent timing table required for replay admission.** Investigating an interrupt does not remove that block.

## 6. DPS310 readiness and timing

Review the [Infineon DPS310 datasheet](https://www.infineon.com/assets/row/public/documents/24/49/infineon-dps310-datasheet-en.pdf?fileId=5546d462576f34750157750826c42242) with the actual part revision. The reviewed driver drains old data, proves ready LOW before a command, waits for HIGH, reads and proves clear, first for temperature then pressure. Command/read-ready brackets bound observations; they do not establish an exact physical conversion epoch or simultaneity of the pair. Verify those transitions with bus traces, actual conversion latency and the installed pressure/temperature settings. Compare the separately timed temperature used for compensation against thermal dynamics.

Only `dps_new=1` commits a successful new pair and increments dps_id. Pending/cached packets are not new pressure measurements; pending command timestamps must not be assigned to old cached pressure. Read failures disable DPS until reset. Confirm bounded Wire timeout (25 ms) and readiness timeout (200 ms) under approved controlled faults. Never interpret missing data as zero pressure or silently reset to hide failures.

## 7. Admission and handoff

Complete all experiments and the evidence gates in HARDWARE_READINESS.md. Retain calibration and mounting covariance, reference uncertainty and common calibration correlations. The existing `promote_capture` bridge demands hash-bound external evidence plus independent timing associations; format correctness alone remains insufficient. No synthetic satellites are added, and no absolute horizontal navigation accuracy is claimed. A successful Stage 7.2 initialization still needs justified position/reference/prior and independent stationary evidence; replay must preserve initialization measurement consumption and existing covariance safeguards.
