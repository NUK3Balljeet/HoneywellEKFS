# Latest calibration-first satellite recording

Recording: `windows_live_20261125_222033_2e679e`, November 25, 2026, local date.

The complete 15 minutes were saved. The EKF briefly approached the declared site, then moved past it and finished slightly farther away than its initial guess. This is **not sustained position convergence**.

| Result | Value |
|---|---:|
| Initial horizontal error | 851.960 m |
| Closest horizontal error | 243.554 m at capture time 650.695 s (10:50.695) |
| Final horizontal error | 858.864 m |
| Final north / east error | +710.245 m / -482.907 m |
| Movement from initial guess | 1,562.018 m |
| Final latitude / longitude | 44.9937605823, -93.2378936834 degrees |
| Fixed ellipsoidal height | 279 m |
| Calibration freeze | 606.955649 s (10:06.956) |
| First / last navigation output | 607.133744 / 898.464254 s |
| Navigation span | 291.330510 s (4:51.331) |
| Doppler updates | 616 accepted, 2 rejected |
| Satellites used in navigation | NORAD 43249 and 43480 |

Declared antenna/calibration site: **44.98737, -93.23177 degrees, WGS84 ellipsoidal height 279 m**. Initial guess: **44.9799297, -93.2343712 degrees, height 279 m**, with the recorded 1,000 m initial position standard deviation per ECEF axis. The operator confirmed this stationary site. It was used to fit the original correction table, so this is not independent unknown-site accuracy validation. No reference-position observation was added to the navigation EKF.

## Graphs

1. [Latitude and longitude](plots/01_latitude_longitude.png)
2. [Horizontal error, local trajectory and final model covariance](plots/02_horizontal_error.png)
3. [Doppler, innovations, oscillator bias and drift](plots/03_doppler_and_oscillator.png)
4. [Oscillator Q and startup covariance sensitivity](plots/04_oscillator_sensitivity.png)
5. [Timing diagnostics](plots/05_timing_diagnostics.png)
6. [Processing diagnostics](plots/06_processing_diagnostics.png)
7. [Calibration residuals and satellite qualification](plots/07_calibration_and_satellites.png)
8. [Frozen-correction and satellite-only comparisons](plots/08_transmitter_correction_comparison.png)

The gray calibration interval contains no EKF position estimates. A horizontal initial-guess line is a prior, not a measured position. Post-transition uncertainty bands and the ellipse describe the recorded model covariance, not demonstrated error bounds. The ellipse has axes equal to one standard deviation, not a 68% joint-coverage claim.

## Why the estimate moved away

The data support a combination of weak position information and residual measurement/model inconsistency. They do not establish one unique physical fault.

**Position and oscillator states remain coupled.** Each Doppler observation constrains their combined frequency contribution. Two satellite tracks over only 4 minutes 51 seconds of navigation do not guarantee that the EKF can separate horizontal position from the common receiver frequency trajectory. A reference-conditioned linearized batch diagnostic gives a weakest horizontal standard deviation of approximately **1,545 m**, even assuming independent 100 Hz noise, exact frozen corrections, fixed height, and a common affine receiver frequency. This is a local diagnostic with no position prior, not a forecast or proof of nonlinear observability. The 852 m initial displacement is smaller than that weak direction's uncertainty.

**The fixed corrections do not completely explain the later data at the declared site.** For the 616 accepted observations, after subtracting known-site geometric Doppler and the frozen satellite corrections, a best common affine receiver-frequency model leaves **27.740 Hz RMS**. Allowing an additional relative constant for satellite 43480 versus 43249 reduces this to **22.801 Hz RMS**, with a fitted relative difference of **35.966 Hz**. This is a diagnostic fit at the known site; it was not fed back into navigation. Tens of hertz of persistent relative error can affect position despite being smaller than the 100 Hz per-observation noise setting. Persistent correlated error does not average away like independent noise. Non-affine receiver behavior, satellite association, RF estimation, orbit/time errors, and imperfect frozen offsets remain possible contributors. The reduction in RMS alone cannot identify a physical transmitter bias.

**The covariance does not cover all the observed behavior.** Final conditional north sigma is **173.434 m**, while the north error is **710.245 m**. Final horizontal normalized error squared is **17.843** under that covariance. The filter's internal confidence is therefore not sufficient evidence of accuracy. The original frozen coefficients were deliberately treated as exact for this test; their persistent uncertainty and correlations are not modeled by independent measurement noise.

## Is oscillator uncertainty too high?

Simply making it smaller did not solve this recording. All these offline trials use the same saved observations, original satellite states, 100 Hz measurement sigma, NIS gate 25, fixed height, initial position, and frozen correction table. Only the stated oscillator covariance block or both oscillator process-noise densities change.

| Offline replay | Final horizontal error |
|---|---:|
| Recorded settings | 858.864 m |
| Oscillator Q x0.1 | 1,092.536 m |
| Oscillator Q x0.01 | 1,177.345 m |
| Oscillator Q zero | 1,189.512 m |
| Oscillator Q x10 | 709.936 m |
| Initial oscillator covariance x0.1 | 893.724 m |
| Initial oscillator covariance x0.01 | 984.298 m |
| Initial oscillator covariance x10 | 854.374 m |

Reducing oscillator freedom forces more of the unexplained frequency evolution into other states, including position. Increasing Q improved this one endpoint but still did not converge. Selecting Q against a known endpoint would be tuning to this recording, not validation of the oscillator model. No trial settings were deployed.

The final recorded oscillator state was epsilon **-5.291628059 ppm**, drift **-1.069632681e-10 /s**. These are estimates under this run's frozen-offset convention, not independent measurements of the physical receiver oscillator. The HF generator accuracy and transfer from 5 MHz to L-band remain unverified.

## Did satellite corrections or the relaxed RMS limit help?

| Satellite | Fixed effective correction | Training RMS | Later holdout RMS | Accepted navigation updates |
|---|---:|---:|---:|---:|
| 43249 | +9,332.014 Hz | 6.696 Hz | 30.273 Hz | 455 |
| 43480 | +9,346.147 Hz | 13.524 Hz | 32.737 Hz | 161 |

The original 43479 track contained a large inconsistent branch during calibration and never overlapped another recent qualifying track sufficiently to start navigation. It contributes no navigation updates here. Neither three identified tracks across a capture nor satellites overhead is equivalent to three usable navigation tracks together.

Replaying the chronological calibration with **100, 2,000 and 10,000 Hz** RMS limits gives the **same freeze time and same two coefficients**. Both final holdouts already meet 100 Hz. Raising the RMS limit therefore did not change this recording's transition. The arrival and qualification of the two later tracks enabled it.

The approximately 9.3 kHz coefficients are **effective known-position residual offsets**, not independently isolated satellite transmitter oscillator biases. Receiver bias and a common transmitter offset are ambiguous in the measured-frequency equation; time, orbit, identity and RF errors can also enter the residual.

| Further offline replay | Final horizontal error |
|---|---:|
| Original frozen corrections, both satellites | 858.864 m |
| No corrections, same oscillator initialization | 991.117 m |
| No corrections, common startup frequency shift matched | 990.905 m |
| Only 43249 | 956.522 m |
| Only 43480 | 718.620 m |

The common-shift comparison removes the large change in frequency convention when omitting the corrections. The relative frozen corrections improve this endpoint by about 132 m, but do not solve the drift. The single-satellite trials use different measurement subsets and have different observability; their endpoint ranking is not evidence that one satellite is sufficient. Three suitable tracks could improve geometry and model checks, but would not automatically remove persistent frequency errors.

## Capture and timing checks

Center frequency **1625.8 MHz**, nominal sample rate **2.024 MHz**, requested gain **40 dB**. Raw CU8 contains **1,821,600,000 complex samples**, **3,643,200,000 bytes**, exactly **900 s** at the nominal rate. The saved/processed/received counts agree. All 13,898 block and processing-profile rows match with contiguous software indices. Capture ended normally: async result 0, interrupted 0, blank error. There were 250 decoded IRA rows and 1,814 passing phase-regression tone candidates; only associated and qualified observations reached the EKF.

Maximum processing lag was **67.516 ms** in the processing profile, with no queued blocks observed at worker entry; only three blocks took longer than their reception interval. The persistent sample-delivery disagreement was at most **3.903 ms**, below the recorded 100 ms engineering guard, and there were no sample-clock monitor fault rows. No sleep interruption or processing backlog explains this result.

These checks do **not** prove hardware sample continuity, absolute UTC accuracy, orbit accuracy, or identity correctness. The host log explicitly labels UTC accuracy/bounds unknown; W32Time reported a phase offset of **0.2762688 s** and root dispersion **8.0462718 s**. These values are host synchronization diagnostics, not a measured actual timestamp error or certified uncertainty. No retiming was applied. Smooth relative delivery does not resolve absolute time calibration.

## Verification and provenance

The new C++ analyzer loads the original navigation-only settings, frozen oscillator profile, transmitter table, precise sample UTC and saved satellite states. It reproduces the live trajectory to **2.92e-9 m maximum ECEF difference**, innovations to **0 Hz difference**, and every acceptance decision exactly. It also checks original RF/UTC joins, candidate order, and disjoint calibration/navigation IQ spans with the recorded 10 ms guard. This validates reproduction of the implementation, not truth of the RF model.

All **37 shared DSP/orbit/EKF math source hashes** match the existing baseline: [integrity results](shared_math_integrity.csv). No production source, live configuration, original recording or previous analysis was modified. Only standalone analysis/build/plot tooling, this new result folder and the handoff note were added/updated. No live capture was started. Linux/Raspberry Pi code was not changed; no new Linux/Pi build was run.

Original raw IQ: [`../windows_live_20261125_222033_2e679e/capture.cu8`](../windows_live_20261125_222033_2e679e/capture.cu8).
SHA-256 hashes of every original recording file, including raw IQ: [original_recording_sha256.csv](original_recording_sha256.csv). These are hashes recorded during analysis, not a claim of comparison to a pre-existing raw hash.

Numeric outputs are generated in C++; Python only draws the exported CSV values. See [metrics.csv](metrics.csv), [diagnostic_trials.csv](diagnostic_trials.csv), [measurement_diagnostics.csv](measurement_diagnostics.csv), [calibration_threshold_comparison.csv](calibration_threshold_comparison.csv), [analysis_configuration.txt](analysis_configuration.txt) and [validation.txt](validation.txt).

Build from the handoff project root with `powershell -NoProfile -ExecutionPolicy Bypass -File .\BUILD_WINDOWS_CALIBRATED_ANALYSIS.ps1`. Run `windows_sdr\rtlsdr\bin\analyze_calibrated_recording.exe INPUT NEW_OUTPUT 44.98737 -93.23177 279`, using the original recording directory and a new output path. Then run `windows_sdr\analysis_tools\plot_calibrated_recording.py NEW_OUTPUT` with the installed real Python executable. Reusing an existing analysis directory is refused by the numerical analyzer.

The next model investigation should compare the time-varying residuals at the known site with independently checked UTC, satellite identity/orbits and an L-band receiver reference, then test persistent correction uncertainty on separate data. This analysis did not silently change those assumptions or tune the EKF to the reference position.
