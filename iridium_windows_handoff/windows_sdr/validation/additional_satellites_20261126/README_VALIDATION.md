# Three-satellite startup with additional satellite enrollment

Implemented November 26, 2026. Both supplied live calibration configurations retain `tx_calibration_min_satellites=3` and `tx_calibration_max_residual_hz=10000`, and now explicitly enable `tx_calibration_add_satellites=true`. The native Windows launcher is rebuilt. The next normal recording command uses it.

Startup still requires three recent independently qualified tracks. Afterwards, unknown satellites can complete their own known-site calibration and later holdout while existing satellites continue navigating. Unfinished startup tracks retain their existing calibration history. Every enrolled satellite's correction and validity are frozen once, and only new satellite rows append to the combined table. Expired entries are not automatically renewed or refitted. The generic bounded capacity remains 128 satellites; there is no three-satellite maximum.

This mode requires the antenna to remain stationary at the configured known calibration site throughout. Effective corrections use that reference and the original capture-relative receiver reference `epsilon0+d0*t`; the estimated receiver position and EKF innovations do not train them. The EKF still starts at the offset guess. No position-reference observation or new filter state is introduced.

All calibration/navigation IQ has bidirectional 10 ms separation, including across satellites. A later calibration observation overlapping prior navigation is rejected. A navigation observation overlapping reserved calibration is rejected. New, confirmed satellites get first reservation within a simultaneous candidate batch; conflicting navigation inputs may be skipped. Initial and later calibration evidence have separate CSVs so the original startup boundary remains unambiguous.

The combined `transmitter_calibration.csv` is append-only. Added rows activate at their qualification UTC and have the existing 600-second validity. The qualification observation itself stays out of navigation; the following observations must also clear the raw-index guard. Replay uses the final combined table with the exported navigation-only settings and observations. Original rows/bytes are preserved, and later rows cannot affect earlier navigation. A partial append or inconsistent external modification is a capture error, not a reason to keep navigating with missing provenance.

## Validation

- Native build completed without compiler warnings/errors: [final_build.log](final_build.log).
- All **27 CTest suites passed in 60.52 s**: [final_ctest.log](final_ctest.log). The saved LastTest log includes the individual synthetic checks.
- The synthetic startup fixture needs three qualified tracks; two cannot start it. Startup freezes at approximately 37.081 s and the offset-seeded EKF first updates at 38.001 s.
- A fourth synthetic satellite appears later and qualifies at approximately 97.121 s with 21 training and 10 holdout points. Its injected +180 Hz effective offset is recovered within numerical tolerance. The three earlier coefficients remain unchanged, and the earlier satellites supply navigation updates during the fourth satellite's calibration.
- Separate probes verify calibration-over-navigation rejection, navigation-over-calibration rejection, and priority reservation for simultaneous new-satellite evidence. All exported calibration/navigation IQ pairs have the 10 ms separation, and no candidate ID is reused across purposes.
- The combined table contains four rows, preserves the initial rows byte-for-byte, rejects attempts to replace an existing satellite, and excludes the fourth satellite before its qualification UTC.
- `TransmitterCalibrationReplay` reproduces the complete synthetic live trajectory, oscillator states and covariances using the final four-entry table. Its replay configuration contains no calibration reference or enrollment option.
- The updated standalone C++ analyzer also reproduces the real historical November 25 recording: maximum position discrepancy 2.92e-9 m, innovation difference 0 Hz, acceptance mismatches zero. Its recorded final horizontal error remains 858.863568 m. Evidence is in [historical_analysis.log](historical_analysis.log). Old recording/results were not edited.
- The plotter renders all eight historical figures successfully into the new validation directory. Satellite IDs/counts and added calibration evidence are now handled dynamically rather than assuming two named satellites.
- All 37 shared DSP/orbit/EKF math source hashes match the existing baseline: [shared_math_integrity.csv](shared_math_integrity.csv). The 19 nominal / 18 error representation, receiver P/Q, Doppler sigma/NIS, radio/identity gates and sample UTC equations are unchanged. Linux/Pi support is retained; no new Linux/Pi build was run.

This is synthetic and software validation. No new SDR recording or field position-accuracy test was started. A recovered synthetic +180 Hz value is a test fixture, not a measured real-satellite correction.

## Changed source/configuration areas

- `TransmitterCalibration.h`: immutable-key lookup and checked append-only table growth.
- `KnownPositionTransmitterCalibration.h`: an unfrozen copy of unfinished tracks; calibration equations and qualification thresholds unchanged.
- `StationarySettings.h`: explicit optional enrollment flag, allowed only in known-position calibration-first mode.
- `LiveStationary.cpp`: separate later-calibration evidence, independent qualification and IQ guards, table activation, batch reservation priority and status counts.
- Both live calibration INIs: enable enrollment; startup minimum three and RMS10000 unchanged.
- `TestTransmitterCalibration.cpp`: three-track startup, later-fourth integration, immutable table, activation-time, IQ-separation and exact replay checks. The old single-freeze fixture remains tested.
- Standalone calibrated-recording analyzer/plotter: added-evidence audit, correct startup/frozen counts and dynamic satellite plots. Historical numerical results remain identical.
- Handoff and calibration workflow documentation updated.

Pre-change application adapters, settings and test source are preserved as `previous_*` files in this directory. `deployed_source_and_binary_sha256.csv` records the final tool/configuration/native binary provenance. The synthetic fixture path is saved in `synthetic_fixture_path.txt`.
