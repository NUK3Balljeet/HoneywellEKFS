# Honeywell SoOP navigation handoff for ChatGPT web

## Current experiment status — November 18, 2026

- **Experiment A is complete.** The six-hour stationary IMU recording exists. Preserve the raw data and keep October RF and November IMU sessions separate.
- **Experiment B software validation is complete.** The October 30 Iridium IQ archives yielded 37 strict packets in the five-minute capture and 31 in the ten-minute capture. Replay reproduced 14.405 Hz and 21.834 Hz held-out RMS with the frozen nuisance models, compared with 144.419 Hz and 82.168 Hz at the same geometry with nuisance terms removed. Those holdouts cover IDs 67 and 65 only. The RMS figures characterize session-specific fit prediction.
- **Satellite identity.** Five-minute ID 67 → NORAD 43931, and ten-minute IDs 65 → 43925, 72 → 43927 and 99 → 42962 are conditionally supported by packet spacecraft coordinates and the historical catalog. ID 71 remains unresolved. 42809 is the coordinate-favored hypothesis from one spacecraft coordinate, and RF fits from two training packets can favor 24948. RF rankings depend on assumed epoch.
- **Covariance and replay.** ID 67 and ID 65 can serve as conditional diagnostic fixtures. IDs 72 and 99 have training-only observations, and ID 71 is exploratory. Residual bias and temporal structure remain, and there are zero held-out near-simultaneous cross-track pairs. No independently justified total RF covariance or common receiver component was identified. Zero tracks qualify as stationary EKF measurements. Actual stationary positioning accuracy remains unresolved.
- **Experiment C owns independent SDR RF frequency calibration and absolute timing calibration.** References are needed for receiver LO offset/drift, sample-rate scale, first-sample UTC and marker/path delay, with continuity evidence. Source associations, transmit/reference assumptions, uncertainty and independent surveyed antenna truth will still need explicit admission checks before any physical positioning claim. Stage 9.8 calibration tools are available for these reference tests.
- **Integrated stationary live IMU + SDR fusion is later work.** Production EKF behavior, gates, firmware and raw recordings were preserved. The fitted October constants and slopes remain session nuisance parameters.
- **Verification.** The full regression suite passed 436 baseline tests and 439 final tests. See `docs/experiment_b_validation/REPORT.md`, `results.json`, both diagnostic PNGs and the baseline/final test logs. Reproduce with `python -B tools/validate_experiment_b.py`. The replay depends on the previously acquired historical TLE file and checks its hash.

## Suggested continuation prompt for ChatGPT web

Use the Experiment B report and this handoff to plan Experiment C's independent frequency and absolute timing reference tests. Specify traceability, capture metadata, separate training and verification runs, continuity checks and uncertainty propagation. Keep the admission criteria explicit before an integrated stationary live fusion experiment. The earlier Family 1 numerical work below remains a separate software track.

## User workflow

The user requests a corresponding export document with every response so ChatGPT web can understand project status, track progress, and help draft the next expansion prompt. Maintain this handoff in this Codex chat and link it in responses. ChatGPT web needs the user to upload or paste the file to read the local workspace content.

## Current project

Workspace is C:/Users/vardh/OneDrive/Documents/HoneywellEKFS.
The project develops GNSS-denied navigation from Iridium/ORBCOMM Doppler, SDR measurements and IMU using existing 15-state and 17-state error-state EKF implementations.

## Completed stages

1. Family 1 calibration package and CLI, using two November 17 V5 IMU recordings and archived October Iridium Doppler fits.
2. Family 1 offline EKF integration validation with cross-recording gyro transfer and synthetic 15-state and 17-state experiments.
3. Family 1 Monte Carlo validation with 2,000 holdout worlds and 40 separate development worlds. The paired inertial configurations account for 5,600 holdout filter runs.

## Current findings

- Sensor-X apparent gyro correction is conditionally usable for offline replay. It reduced cross-recording held-out X means from roughly -0.008 deg/s to roughly 0.001 deg/s in magnitude.
- XYZ correction worsened Z transfer between real recordings. It remains diagnostic.
- Direct X measurement correction and initialization of the existing gyro bias state produced identical synthetic navigation and covariance histories under matching priors.
- In the 30-second combined Monte Carlo case, baseline versus X-corrected position RMSE was 56.40 versus 55.51 m. These are synthetic results with assumed distributions.
- The 120-second transfer-mismatch stress produced roughly 3.6 km position RMSE and severe covariance undercoverage.
- The matched 17-state RF ensemble had offset/drift RMSE 1.39 ppb / 0.082 ppb/s, normalized NIS 1.017, normalized NEES 0.997 and 95.5% joint coverage.
- With +500 ppb receiver offset and a 5 ppb prior standard deviation, all 4,000 Doppler epochs were rejected across 200 worlds.
- Receiver and transmitter frequency constants share a gauge ambiguity. Free transmitter trends introduce a matching drift ambiguity.
- All Monte Carlo worlds completed without numerical failure. Intermediate covariance roundoff warnings were counted and investigated. No clipping was introduced.
- Current baseline passed 431 tests. Final suite passed 433 tests.

## Limits and preservation requirements

Production EKF behavior, state definitions, raw recordings, firmware and earlier outputs were preserved. Corrections remain disabled by default.
Real IMU and RF recordings are from different sessions and cannot be fused as simultaneous data.
Independent rest/rate, mounting, attitude, sensor conversion-time and RF reference evidence remains missing.
Synthetic results do not establish 500 m physical positioning accuracy, end-to-end latency below 200 ms, or a navigation output rate above 1 Hz.
The Monte Carlo scope used selected 30/120-second inertial and 20-second RF scenarios. Some adverse factors were bundled, limiting attribution. Four development worlds per scenario provide limited mesh-sensitivity evidence.
No Family 1 physical calibration has been approved for production navigation.

## Main artifacts

- docs/family1/REPORT.md and results.json
- docs/family1_ekf_validation/REPORT.md and results.json
- docs/family1_monte_carlo/REPORT.md and results.json
- docs/family1_monte_carlo/holdout/manifest.json and trials.jsonl
- docs/family1_monte_carlo/development/manifest.json and trials.jsonl
- docs/family1_monte_carlo/baseline_tests.txt and regression_tests.txt
- tools/run_family1_monte_carlo.py
- tools/summarize_family1_monte_carlo.py
- tools/validate_family1_ekf.py
- src/honeywell_nav/family1/

Read the reports and code before choosing subsequent experiments. The JSON and trial files supply exact scenario definitions, seeds, covariance and per-world results.

## Earlier Family 1 continuation prompt

Review this handoff and help draft the next Codex task. Prioritize a critical audit of Monte Carlo truth generation, uncertainty accounting, statistical consistency and mesh sensitivity before broadening the readiness claims. Identify a bounded next experiment that isolates the causes of long-horizon inertial inconsistency and RF rejection. Reuse the existing filter and simulation infrastructure, preserve production defaults, use separate development and holdout seeds, and request an updated export handoff with results. Ask for the detailed reports or source files when conclusions depend on content absent from this handoff.

## Original handoff request

The user requested an export document corresponding to every response. This document establishes that workflow. No additional navigation experiment was requested in this interaction.

## Failure isolation update

The subsequent Family 1 failure-isolation request is completed in docs/family1_failure_isolation/.
- 676 planned worlds were attempted across the main, mesh and RF groups. 644 completed. All 32 one-second gyro-noise-only holdout worlds failed the existing semidefinite Qd guard. An initial stopped launch is preserved separately.
- A 900 microrad/s persistent gyro transfer perturbation alone produced 3.65 km position RMSE at 120 s. Initial tilt alone produced about 994 m. Ideal data produced 0.012 m at the coarse step and converged under refinement.
- The old gyro prior understated transfer variance. Matching it corrected much of the marginal covariance mismatch but joint NEES remained around 501 at 120 s with ten-degree attitude error. Full-state linearization and correlations require further validation.
- Eight matched initial seeds across 1, 0.5 and 0.25 s kept transfer-only drift within millimeters of 3.686 km and combined drift near 3.5 km. Severe joint undercoverage persisted.
- The +500 ppb / +2 ppb/s RF case rejected 640/640 epochs with a 5 ppb prior. At 200 and 500 ppb prior SD, it accepted 636/640 and 637/640, with final offset RMSE about 0.25 ppb in this synthetic domain.
- One bounded buffered cold replay after three rejects recovered clean synthetic worlds. Single-track faults were rejected, but a common wrong RF shift passed the checks. Independent identity/geometry and clock constraints are required for safe recovery.
- A captured fatal Qd example has absolute minimum eigenvalue -3.74e-23 versus largest entry 3.21e-7. The row-scaled guard reported -3.11e-10. Production checks and gates were preserved.
- The report, results, plots, seed manifests, individual trials, numerical probe and regression logs are under docs/family1_failure_isolation/.
- New entry points are tools/isolate_family1_failures.py, tools/summarize_family1_isolation.py and tools/probe_family1_covariance.py.

Recommended next prompt for ChatGPT web:
Review the failure-isolation report and numerical matrix capture. Draft a bounded Codex task investigating semidefinite covariance discretization and scale-aware validation using independent analytic cases and regression protection for truly indefinite matrices. Then define aided, small-attitude-error consistency experiments and a recovery policy with independent satellite identity/geometry constraints. Preserve production defaults pending verified fixes and update this handoff with each substantive response.

Failure-isolation regression verification passed 433 baseline tests and 436 final tests. Five plots and the results JSON were verified. The next stage remains a numerical-method investigation and constrained aided/recovery validation, with hardware accuracy and latency unresolved.

