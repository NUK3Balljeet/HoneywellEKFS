# One eligible IRA position packet for live identity

Operator requested reducing the live IRA spacecraft-position confirmation count from two to one on November 26, 2026. Both `stationary_windows_live.ini` and `stationary_windows_tx_calibration_first.ini` now explicitly select `ira_position_confirmations=1`.

The application passes that count into the existing `AssociationTable`. One eligible header/spacecraft-position/geometric match therefore confirms the decoded-ID-to-NORAD association immediately. The shared matcher default stays at two; an omitted setting preserves historical behavior. The native Windows executable is rebuilt, so the normal next recording command uses the selected one-packet policy.

This removes the independent repeat-position cross-check. It does not accept arbitrary IRA frames: unusable headers, ground/spot-beam positions, distant/ambiguous orbital matches and stale element matches still fail their existing checks. Later contradictory identity evidence still produces a conflict. Channel 3 still needs three associated points spanning at least 0.5 seconds. No earlier measurements gain an identity retroactively.

The three-satellite calibration startup minimum, additional-satellite enrollment, 30-point/30-second calibration screen, later holdout, 10000 Hz calibration RMS limit, Doppler sigma/NIS and receiver P/Q are unchanged. Antenna/reference positions and sample UTC are unchanged. No new SDR capture was started.

`test_assumptions.txt` logs the selected confirmation count. The navigation-only replay settings omit this live identity option because replay uses the originally exported confirmed IDs. The setting is a validated integer in the application INI, with one as its minimum; no shared orbit-association source or Doppler/EKF equation changes.

## Verification evidence

- Native build completed without compiler warnings/errors. **All 27 Windows CTest suites passed in 67.58 seconds.** The new one-packet fixture, legacy two-packet fixture and complete navigation replay all passed.
- [build.log](build.log): native Windows build output.
- [ctest.log](ctest.log): complete regression results, including the updated one-packet live fixture and exact navigation replay.
- The live fixture supplies exactly one eligible IRA position packet per satellite for three-satellite startup and a later fourth satellite. An earlier unusable header does not confirm identity.
- The fixture verifies that the first two associated Channel 3 points remain radio-unconfirmed, while the third confirms continuity. One IRA packet therefore does not bypass frequency-track confirmation.
- The historical two-packet live fixture remains tested and explicitly stays tentative after the first eligible IRA packet.
- The additional-satellite tests retain immutable corrections, bidirectional IQ-separation guards and exact final-table replay.
- [shared_math_integrity.csv](shared_math_integrity.csv): all 37 shared DSP/orbit/EKF source hashes match the existing baseline, including `OrbitAssociation.h/.cpp` and `Channel3Tracker.h/.cpp`. The 19 nominal / 18 error representation is preserved.

The prior adapters/configurations/tests are saved as `previous_*` files here. Final source/configuration/executable hashes are saved in `deployed_source_and_binary_sha256.csv`. No Linux/Pi build or new real-device accuracy validation was performed; the implementation remains shared portable C++ and configuration.
