# Stage 8.2 — executable bench checklist

Every box below is **unchecked**. No physical experiment was executed. Copy this checklist into a new immutable evidence directory for each asset/session. Record operator, UTC date, asset/board/sensor IDs, wiring revision, firmware build/hash, capture path/hash, reference instrument IDs/calibration dates, uncertainty, room/motor/magnetic environment, observed values, result and reasons. Use PASS/FAIL/INCONCLUSIVE/NOT_RUN; do not replace observations with expectations.

Before collection, declare allowable angle/rate/pressure residuals and timing/clock/noise budgets from reference uncertainty and intended filter requirements. Numeric durations below are proposed collection plans, not validated noise/calibration parameters. Failed runs are retained. No thresholds are tuned to obtain acceptance.

## E00 — inspection, preservation and approval

- [ ] Photograph Uno MCU/USB bridge and both sensor breakout revisions; obtain schematics and voltage limits.
- [ ] Power off: document continuity, common ground, pull-up rails, level shifting, address straps, sensor axes/body axes and intended INT wiring.
- [ ] Record current firmware/configuration/source/EEPROM ownership; approve any reset caused by opening serial.
- [ ] Identify port by USB enumeration and physical cable association; do not select Bluetooth COM3/COM4 from the recorded inventory.
- [ ] Preserve flash/EEPROM where genuinely supported; verify backup feasibility and bootloader limitations. Resolve last-16-byte EEPROM conflict; approve restore plan or record specific owner-authorized limitation.
- [ ] Run software preflight. Obtain explicit operator approval naming board, port and application HEX hash **before upload**. Stop here until approved.

References/equipment: actual schematics, DMM, suitable supply, camera, original firmware owner, known programmer if required. Evidence: signed wiring/backup/approval records and hashes. No automatic firmware upload is part of Stage 8.2.

## E01 — startup, health and serial integrity

- [ ] After separately approved upload/reset, capture 180 s immediately with the logger; archive all startup metadata and receipts.
- [ ] Verify release build, seven BNO IDs, offsets, DPS coefficients, init flags, readback units/mode/map/sign/configuration, health and counters.
- [ ] Verify every packet CRC/schema; sequence continuity across metadata and data, per-boot device-time monotonicity, no unexplained reset, no partial tail. Separate host receipt jitter from MCU read timing.
- [ ] Require zero unexplained IO/read/timeout/late counters and no corrupt/gap/duplicate events for the clean qualification interval. Treat deliberate fault runs separately.
- [ ] Confirm BNO freshness remains unknown, DPS new-pair flags and counter behavior; do not fill blank physical epoch fields.

Equipment: host, supply/DMM; optional analyzer. Record elapsed time, packet counts, all status words and counter deltas. PASS means acquisition transport is usable for diagnostics, **not** navigation admission.

## E02 — stationary behavior and gyro characterization

- [ ] Clamp on a vibration-isolated rigid fixture; independently establish no rotation/translation with reference inclinometer/optical markers or reference IMU and documented resolution. Quiet-looking sensor data alone is insufficient.
- [ ] Allow measured thermal stabilization; log at least 10 min, note temperature/time, fixture pose and external disturbances. Preserve settling and rejected intervals with labels.
- [ ] Estimate means, block variability and autocorrelation on verified fresh samples only. Report observed gyro mean separately from identifiable bias. Subtract Earth rotation only with independently known pose/location and their uncertainty.
- [ ] Check acceleration gravity response and norm/axis signs. A single pose cannot uniquely recover accelerometer bias or scale. No automatic Stage 7.2 initialization if units, calibration, rest or timing evidence is missing.

Equipment: rigid nonmagnetic fixture, independent motion reference, thermometer/time reference, surveyed pose/location if Earth-rate correction is attempted. Report rest detection false accepts/rejects against that reference, not the same IMU gate.

## E03 — known-axis rotations and mounting

- [ ] Use an indexed rotation fixture with measured axis alignment and angle uncertainty; record at least two nonparallel known body directions and independent holdout directions.
- [ ] Perform positive/negative rotations about each marked axis, including measured 90°/180° moves where fixture supports them; separately measure rates with a calibrated turntable/encoder if scale is assessed.
- [ ] Compare signs, cross-axis response and integrated angular change to the external reference including timing uncertainty. Check gyro nominal deg/s interpretation in actual AMG mode before SI conversion to rad/s.
- [ ] Fit/check a proper sensor-to-body rotation; require determinant +1 and uncertainty. Confirm the existing ECEF/right-error convention with independent directions; do not use BNO fused orientation as truth.

Equipment: indexed fixture/turntable/encoder, level and alignment reference. Manual hand-turns verify qualitative response only, not a calibrated rate scale.

## E04 — accelerometer multi-orientation calibration

- [ ] Independently measure six ±axis gravity poses. Example collection: 10 s settling plus 30 s hold per pose, repeat in reverse order. Record level/alignment errors and independent rest evidence for every hold.
- [ ] Obtain local gravity/reference force and uncertainty; preserve raw count-to-SI provenance. Fit the existing known-pose affine calibration only with sufficient rank/conditioning.
- [ ] Reserve independently measured oblique poses as holdout. Report residuals, parameter uncertainty, temperature and repeatability. Unknown-pose sphere fitting cannot verify full axis/mounting calibration.
- [ ] Reject saturation, movement or missing freshness; do not infer all norm error is bias. Keep shared calibration uncertainty out of fictitious independent per-sample noise.

Equipment: stable indexed fixture/level, gravity/location reference, independent rest indicator. Six unmeasured hand placements do not constitute six verified force vectors.

## E05 — magnetometer 3D calibration and interference

- [ ] Establish an independent field magnitude/direction reference, declination, location/time and uncertainty. Survey fixture/background magnetic disturbances.
- [ ] With the final intended wiring/power arrangement, rotate through broad 3D coverage for 60–120 s; retain an independent holdout collection and separate environment/orientation labels.
- [ ] Use existing SPD hard/soft-iron fit with coverage/rank checks and holdout residuals. Ellipsoid norm fitting does not resolve mounting rotation or independently prove heading.
- [ ] Repeat with representative electronics states under separately approved safe conditions; document interference and reject affected intervals. Do not run UAV propulsion as an implicit bench step.
- [ ] Check poor horizontal field geometry and reference uncertainty before heading initialization; preserve ambiguous/rejected cases.

Equipment: nonmagnetic fixture, independent calibrated magnetometer or defensible field reference, measured orientation reference. BNO internal calibration flags alone are insufficient.

## E06 — pressure, temperature and baseline

- [ ] At fixed measured height, log at least 5 min against an independently calibrated barometer and thermometer, with synchronized references and uncertainty. Shield drafts without blocking the vent.
- [ ] Verify Pa/°C units, factory coefficient provenance, ready LOW→HIGH→clear transitions, forced temperature/pressure ordering, dps_new and dps_id using bus traces.
- [ ] Compare raw compensated pressure and baseline/block noise using distinct verified pairs; distinguish ambient drift from sensor noise. Shared baseline uncertainty is not independent update noise.
- [ ] Optional height test: independently measure vertical displacement and reference pressure change; account for weather/temperature. Do not infer absolute height accuracy from the same pressure model.

Equipment: reference barometer/thermometer, surveyed height reference, analyzer. No blowing into the sensor, uncontrolled heating or pressure beyond verified ratings. BNO and DPS die temperatures are not interchangeable ambient measurements.

## E07 — timing, freshness and communication

- [ ] Read actual BNO software revision; follow the conditional DRDY procedure in HARDWARE_BRINGUP.md. A separate reviewed diagnostic build/upload requires fresh operator approval.
- [ ] Capture INT/SDA/SCL/MCU markers, each DRDY source separately, and simultaneous-source stress. Establish status ownership, latch/ack races, queue overflow, missed conversion detection and register consistency.
- [ ] Measure sensor output/filter behavior, read latency, MCU clock drift, host jitter and cross-sensor offset against analyzer time. Report bounds and failed identifications; no synthetic conversion IDs.
- [ ] After preservation approval, optional >80 min acquisition crosses micros32 rollover; verify the uint64 extension and no hidden reset. Independently approve/reset between sessions and record boot journal effects.
- [ ] Characterize expected rates versus distinct conversions, not serial packet count. Reject intervals outside preregistered uncertainty/latency budgets.

Equipment: calibrated logic analyzer/oscilloscope, safe level-compatible probes, clock reference. The current 20 Hz polling schedule is not a verified BNO conversion rate.

## E08 — controlled faults and recovery

- [ ] Use software simulation first (regression suite). Physical faults require a separate approved plan with safe bus isolation/fault emulator; do not short live lines or hot-unplug unverified hardware.
- [ ] With safely simulated NACK/stuck-bus/readiness failure, record bounded timeouts, counters, NA fields and DPS disabled state; confirm no stale result is marked fresh.
- [ ] Test logger interruption/partial packet and approved reset/recovery; preserve every raw byte, boot boundary and error event. No silent reconnect, counter clearing or deletion to manufacture a clean run.

Equipment: appropriately isolated bus fault fixture, analyzer, approved power-cycle plan. Recovery testing may modify EEPROM and needs the preservation approval from E00.

## E09 — temperature dependence

- [ ] Only within independently verified assembly ratings, use a controlled chamber/reference thermometer and multiple equilibrated temperatures; record condensation precautions and sensor/ambient lag.
- [ ] Repeat stationary/reference measurements at each point with independent bias references and repeat visits. Separate warmup, drift, hysteresis and thermal gradients.
- [ ] Fit only supported temperature behavior; report holdout uncertainty and supported range. No extrapolation or invented bias values; without a chamber/reference, mark this requirement unresolved.

## E10 — admission review

- [ ] Complete every evidence gate in HARDWARE_READINESS.md; bind artifacts to capture/build/boot/asset with hashes.
- [ ] Independently review freshness/timing table, SI scale, calibration, mounting, rest/noise/reference uncertainty and supported environmental range.
- [ ] Run existing promotion/Stage 8 validation without modification; retain rejected runs. Review initialization prerequisites, full covariance/shared nuisance treatment and measurement consumption before replay.
- [ ] Record final decision and reviewer. If any mandatory evidence is missing, retain **NOT ADMITTED**. Transport success, calibration fit success and test counts cannot override missing physical evidence.
