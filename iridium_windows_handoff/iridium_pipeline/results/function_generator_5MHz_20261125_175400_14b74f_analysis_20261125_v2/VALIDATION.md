# Executed validation, 2026-11-25

- Native streaming analyzer built with bundled GCC, C++20, `-O2 -Wall -Wextra`.
  Final build emitted no warnings. It uses portable C++/Eigen, not Windows APIs.
- Analyzer self-tests passed: phase unwrap/sign/fractional scale/drift,
  positive process covariance, synthetic two-driving-noise recovery. These are
  numerical checks, not frequency-reference or RF-transfer validation.
- The complete 17.28GB raw file was analyzed. Final additional diagnostics
  locate the phase step, retain all frequency rows, exclude five explicitly
  listed phase seconds and fit the continuous-phase model with segment resets.
- Seven static PNG plots generated from C++ CSVs and visually checked for
  readable axes, the measured frequency trend, held-out failure and phase step.
- Native Windows navigation application, replay application, new profile test
  and existing targets rebuilt successfully using the existing CMake build.
- Full CTest: **25/25 suites passed, zero failures**, 72.94 seconds. This includes
  `OscillatorCalibration`, all previous oscillator/math/radio/orbit tests, and
  the Windows console cancellation test. CTest ran outside the sandbox because
  the console process test had previously failed under sandbox restrictions.
  Full evidence is copied to `ctest_LastTest.log`.
- New `TestOscillatorCalibration`: actual filter initialization/propagation with
  correct fractional units, unchanged position variance, retained engineering
  covariance floors, PSD covariance, relative settings-path resolution,
  legacy opt-out, malformed/missing/non-PSD/conflicting-profile rejection.
- End-to-end stationary replay of a SYNTHETIC fixture accepted 180/180
  observations, exit 0. Its `test_assumptions.txt` confirms the exact selected
  means, Q, P0 and profile provenance. Files: `synthetic_profile_cli/`.
  Synthetic coordinates are unrelated to the antenna site and are not accuracy
  evidence.
- The rebuilt live application's `--help` executed successfully. A separate
  0.1-second MOCK device run using the actual `stationary_windows_live.ini`
  loaded its relative profile path and wrote the expected active values and
  provenance. Expected exit 1 reflects no Doppler/navigation in mock noise.
  Files: `synthetic_mock_profile_cli/` and `.log`. This check did NOT access the
  attached SDR or make a new RF recording.
- Hash comparison against the original package manifest: **37/37 selected core
  DSP/radio, navigation-math and orbit source files unchanged**. Selection and
  hashes are in `shared_math_integrity.csv`. Application configuration/loading,
  provenance, tests and documentation changed; shared algorithm files did not.
- Raw length and SHA256 recorded, input sidecar hashes retained. Input data were
  opened for reading only; original raw/metadata/index/UTC files were not edited.
- Deployment profile SHA matches its generated analysis copy. Future live runs
  using `stationary_windows_live.ini` select the profile automatically. The old
  numeric default profile remains available to configs without the new key.

Not established: independently calibrated generator accuracy, HF-to-L-band
transfer, cross-power-cycle reproducibility, absolute UTC accuracy, hardware
sample continuity, cause of the phase step, Linux/Pi build execution, or improved
satellite position convergence. No hardware settings or Windows services/drivers
were changed during this analysis.
