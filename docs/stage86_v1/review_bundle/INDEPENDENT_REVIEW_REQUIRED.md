# Independent review gate — PENDING

No independent human reviewer has signed this firmware. Automated cross-language
tests and the author's local review are software evidence, not an independent
person's approval. Do not request an upload approval until that gate is passed.
No upload/port/EEPROM command is included in this review package.

Reviewer must record name, date, exact source commit/build and findings for:

1. AVR compile/HEX/hash and installed core/compiler provenance; 2 kB SRAM budget,
   call/interrupt stack and pending physical stack watermark.
2. Checked Wire errors/timeouts; synchronous transaction bounds and possible
   deadline overruns under faults. No hard real-time guarantee is implied.
3. The two-phase health snapshot, cached age, mode/calibration interpretation,
   error propagation, and exclusion of clear-on-read INT_STA.
4. Separate BNO read observations versus UNKNOWN conversion identities/epochs;
   actual revision/interrupt wiring still unverified. AMG versus V5 NDOF units,
   corrections and calibration must not be conflated.
5. Forced DPS LOW→command→HIGH→read→LOW checks; sequential temperature/pressure,
   transactional commit, last-good cached pair bounds and retained pending pair.
6. Atomic TX/frame overflow behavior, single-writer UART allowance, fixed memory,
   sequence/missed-poll/TX-drop accounting and receiver-side error detection.
7. Nonpersistent boot identity, reset/replay ambiguity, host epoch lock and raw
   byte preservation. A host UUID is not a persistent hardware boot counter.
8. HWA2 schema/logger source binding, CRC, partial reads, exception evidence,
   numerical repetitions without freshness inference and exact re-export.
9. Unchanged HWA1/SensorContract/17-state EKF; physical timing, mounting,
   calibration/noise/prior/nuisance covariance and initialization-consumption gates.
10. Benchmark scope: synthetic 100 kHz bus, model UART, 1 µs simulation bookkeeping,
    assumed 13 ms DPS readiness, native-host CPU/parse times. Not MCU execution
    timing, physical latency, calibrated ODR or achieved hardware output rate.

Local review corrections already regression-tested: timeout accounting on address
failure; complete startup metadata requirements; bounded float formatting;
transactional pressure commit on failed compensation; epoch lock after identity
conflicts; terminal host-exception retention; numeric repeat labelling.

After independent review, hardware inspection/preservation and separately granted
operator upload approval, run electrical/stack/timing/interrupt/latency verification
as described in the main report. This document grants none of those approvals.
