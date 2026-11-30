# HWA2 timing profile 8.6.0-draft

Compiled for Uno AVR; **NOT UPLOADED and NOT independently approved**.
The original HWA1/V3/V5 collectors and installed vendor libraries are untouched.

- Default: 20 Hz observation polls, 100 kHz checked Wire, 115200 UART.
- Explicit AMG/nonfusion BNO profile: this changes the V5 operating mode and
  does not reuse NDOF calibration or imply verified sensor units/mounting.
- Per-vector read bounds, cached health age, forced DPS pair command/ready bounds.
- BNO conversion identity/time remains UNKNOWN. No INT_STA clear-on-read polling.
- Fixed 512-byte atomic TX frame, bounded UART pumping, explicit drop counters.
- No EEPROM access. Boot ID is nonpersistent zero; host session/reset evidence
  is required and ambiguous epochs are refused by the HWA2 logger.

Full architecture, tests, benchmark assumptions, release hashes and remaining
review/bench gates: project root `ACQUISITION_TIMING_IMPROVEMENTS.md` and
`docs/stage86_v1`. Successful compilation does not authorize flashing.
