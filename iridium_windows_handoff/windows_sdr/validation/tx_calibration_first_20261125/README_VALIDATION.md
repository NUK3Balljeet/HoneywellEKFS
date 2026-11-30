# Calibration-first implementation validation, 2026-11-25

Native Windows build succeeded without warnings (`final_build.log`). All
**27/27 CTest suites passed**, zero failures, **62.91s** (`ctest.log` and
`ctest_LastTest.log`). Original suites remain enabled; two added suites cover
the calibration adapter and exact frozen-table replay.

Synthetic checks establish:

- Receiver epsilon / common satellite-offset gauge invariance: adding delta
  to epsilon and subtracting f0*delta from TX offsets preserves predictions.
- Two recent satellite tracks must qualify before freezing. No first-track-only
  navigation, no stale-track substitution, and changing/noisy offsets fail the
  constant-offset checks.
- Positive and negative injected offsets recover with correct sign. Those
  injected numbers are SYNTHETIC, not measured satellite transmitter biases.
- Frozen coefficients cannot train on later navigation data. Tests exercise
  unknown satellite IDs, expired validity and double correction. The production
  table also matches the nominal carrier before applying an offset.
- End-to-end live adapter with synthetic IRA/Channel3 inputs and real shared
  orbit propagation waits through calibration, recovers injected coefficients,
  freezes, then starts from the offset guess. The first updated position is not
  set to the known calibration location.
- Calibration candidate IDs and original IQ sample intervals do not appear in
  navigation. A near-boundary confirmed measurement specifically reaches and
  is rejected by the added 10ms transition guard.
- Original RF values, exact UTC nanoseconds and sample audit survive export.
  Frozen navigation settings contain the offset initial guess and no
  calibration-site fields.
- The ordinary replay executable consumes exported navigation-only observations,
  frozen TX table/settings and startup profile. Its positions, oscillator means,
  uncertainties and covariance match the live adapter within the stated
  numerical tolerances.

A separate 0.1s MOCK acquisition using the actual active live settings shows
`CALIBRATING_EFFECTIVE_OFFSETS qualified=0/2`, the correct calibration and guess
coordinates, and oscillator revision3. It returns expected exit1 for no Doppler,
without fabricating a position. This check did not access the connected SDR.
See `mock_actual_config.log` and its adjacent output folder.

Manifest check: 37/37 selected shared DSP/radio, navigation-math and orbit source
files unchanged (`shared_math_integrity.csv`). The application calibration,
observation export, table wiring, configuration and tests changed. Core EKF,
Jacobian, Doppler equation and state representation did not change.

Active settings match `stationary_windows_tx_calibration_first.ini`. The prior
active config is archived here and preserved as
`config/stationary_windows_live_receiver_only.ini` for a control experiment.
No original raw recording or result was rewritten. No hardware/time service/
driver changes were made, and no real field capture was started.

The next RF run must learn actual effective coefficients from fresh known-site
data. No numerical real-satellite TX calibration is claimed by these tests.
Generator accuracy, RF transfer, UTC/orbits, frozen-coefficient uncertainty,
holdout extrapolation, independent unknown-site accuracy and Linux/Pi execution
remain unvalidated. See the root transmitter-calibration guide for the explicit
conditional/exact-for-test model assumptions and operational thresholds.
