# Evening recordings: why neither position result is accurate

Both recordings have been analyzed in C++ using the same shared DSP/orbit/EKF
sources and captured TLE snapshot. All original raw data, candidate IDs,
reception UTC and live settings were preserved. Python renders the plots.
The supplied antenna reference is evaluation-only: 44.98737, -93.23177,
279 m ellipsoidal height; survey uncertainty unspecified.

[Side-by-side comparison graph](recording_comparison.png)

- [Interrupted 30-minute request: report and six plots](../windows_live_20261124_204659_c99af5_analysis_20261124_222409/README_ANALYSIS.md)
- [Completed 15-minute run: report and six plots](../windows_live_20261124_210647_c046dc_analysis_20261124_222409/README_ANALYSIS.md)

## Recorded outcomes

| Quantity | Interrupted 30-minute request | Completed 15-minute run |
|---|---:|---:|
| Saved nominal sample duration | 951.826 s | 900 s |
| Raw bytes | 3,852,992,512 | 3,643,200,000 |
| Accepted / rejected Doppler | 385 / 3 | 373 / 3 |
| Satellites supplying Doppler | 2 | 1 |
| Initial error | 851.96 m | 851.96 m |
| Final error | 4218.57 m | 854.38 m |
| Movement from initial guess | 3461.50 m | 3.00 m |
| Final latitude | 44.9500560054 | 44.9799047529 |
| Final longitude | -93.2219573346 | -93.2343566642 |
| Height | fixed 279 m | fixed 279 m |
| End callback-minus-sample elapsed discrepancy | 2.1160 s | 1.7316 s |

The interrupted run went wrong before the sleep-related stop. Its two useful
satellite arcs overlap for about 106 s, from 528.27 to 634.23 s; most wrong
position movement occurs there. Either satellite alone moves only about 2–3 m
with the current flexible RF model. Adding the second stream produces a
position correction that reconciles mismatched measurements/model assumptions,
but it is wrong against the supplied reference.

The completed run retains almost the initial guess. Only one satellite supplied
accepted Doppler, beginning 393.52 s into the recording. Its remaining error is
mostly the original 852 m seed error; accepting hundreds of updates did not
provide enough effective independent position information under the active
bias/drift model. A longer wall recording is not automatically a longer or more
diverse usable Doppler arc.

## The strongest repeated fault evidence is in sample time

Neither standby nor the host UTC synchronization status alone explains all the
data. The nominal sample-index timeline runs short relative to host delivery
in both recordings, including the completed run. Same-satellite/same-beam
decoded repeat periods provide a supporting consistency check:

| Diagnostic | Interrupted run | Completed run |
|---|---:|---:|
| Usable nominal repeat-pair hypotheses | 17 | 66 |
| Median sample interval minus nominal repeat multiple | -11.41 ms | -6.90 ms |
| Median host-delivery interval minus nominal repeat multiple | +0.003 ms | -0.107 ms |

These observations support concern that the sample-time model or delivered
sample stream is inconsistent with reception cadence. A 1–2 s reception-time
error changes the satellite geometry used for Doppler; an incorrect physical
sample-rate scale could also bias digital frequency estimates. The diagnostics
do not distinguish sample-rate error from loss before callbacks or another
acquisition/timing fault. Callback timestamps alone are not calibrated ADC
timestamps, and contiguous software indices do not prove hardware continuity.

The previous short test-counter captures passed. The counter repeats every
256 bytes, so zero mismatches cannot exclude lost multiples of 256 bytes.
Those tests were also not identical to prolonged RF/DSP/recording operation.
Their success does not invalidate the repeated field timing discrepancy.

Originally accepted data at the supplied reference fit considerably better
under diagnostic timing hypotheses, while leaving receiver position fixed:

| Same-data fit at the supplied reference | Interrupted run RMS | Completed run RMS |
|---|---:|---:|
| Original time, fitting common affine RF term | 125.39 Hz | 79.03 Hz |
| Fitted constant satellite-time shift plus affine RF term | 37.95 Hz (+2.05 s) | 28.83 Hz (+0.85 s) |
| Host-lateness hypothesis plus fitted constant shift | 33.31 Hz (+0.40 s) | 29.68 Hz (-0.30 s) |

These are retrospective, reference-conditioned fits. Their free parameters can
also absorb orbit, transmitter and other errors. They are evidence supporting
the timing investigation, not calibrated corrections or a corrected navigation
solution. The analysis does not re-anchor archived measurement UTC, change
sample counts, close gaps, or deploy a fitted timing adjustment.

## Oscillator uncertainty is influential, but reducing it is not the fix

The oscillator priors remain unmeasured engineering assumptions. Initial
variance and ongoing driving noise were varied separately in offline replays:

| Model | Interrupted final error | Completed final error |
|---|---:|---:|
| Original | 4218.57 m | 854.38 m |
| Initial bias/drift variances x 0.01 | 4059.88 m | 753.59 m |
| Driving PSDs x 0.01 | 4642.84 m | 1151.51 m |
| Driving PSDs zero | 10260.78 m | 4881.75 m |

All four cases keep the original acceptance counts, measurement sigma 100 Hz,
NIS gate 25, fixed height and initial coordinates. Reducing initial variances
changes the first correction and modestly improves these endpoints; it does
not produce convergence. Reducing ongoing oscillator flexibility forces more
unmodeled frequency error into position and worsens both runs. Making the
coordinates move more is not a calibration strategy.

A flexible oscillator can absorb true oscillator error as well as incorrect
geometry, orbit, transmitter and timing assumptions. That explains how the
single-satellite run can have accepted prior-residual RMS only 17.62 Hz while
retaining an 854 m position error. The two-satellite run has accepted prior
residual RMS 42.96 Hz after the first update while ending 4.22 km away.

## Rejections and cross-channel evidence

Each original run rejected three large NIS outliers. They are retained in the
CSV exports and marked on the Doppler plot. Fits treating them as accepted
would substantially exaggerate ordinary measurement residual RMS; accepted-only
diagnostics use precisely the original gate decisions, not a new reference-based
filter or a relaxed gate.

Nearby decoded IRA and original Channel 3 points have median absolute normalized
offset differences of 6.81 Hz (8 pairs) and 6.07 Hz (33 pairs). This supports
cross-channel consistency for those pairs. Both paths share hardware, software
time and orbit assumptions. It is not independent RF calibration or proof of
every Channel 3 identity. TLE/transmitter/timing errors remain assumed exact/zero
in the active EKF rather than independently measured.

## What is established, and what remains unresolved

Established: the early stop was Modern Standby, the interrupted run's position
error developed before that stop, the completed run has only one useful
satellite, both runs show the recurring sample/host cadence discrepancy, and
reducing oscillator uncertainty did not recover the supplied position.

The exact physical source of the timing/stream discrepancy is not established
by these files. The next priority is to validate sample rate and continuity
under the actual prolonged RF/DSP/write workload, with diagnostic information
that can reveal losses missed by a repeating 8-bit test pattern. UTC should be
initialized and its holdover uncertainty recorded for offline use. Only after
input timing is validated should independent oscillator characterization and
more diverse, causally identified satellite geometry be used to assess
convergence. A third satellite alone is not a guaranteed cure.

Both current-model replays reproduce all prior residuals and acceptance
decisions exactly, and recorded positions within 3 nanometres. Raw sizes,
software indices, profile/metadata totals and RF/integer-UTC joins pass. The
captured TLE snapshot reproduces archived matching distances, which establishes
consistency but not absolute TLE accuracy. Each report includes input hashes
and the analysis source snapshot. No production processing/EKF settings or
algorithms were changed by this review.
