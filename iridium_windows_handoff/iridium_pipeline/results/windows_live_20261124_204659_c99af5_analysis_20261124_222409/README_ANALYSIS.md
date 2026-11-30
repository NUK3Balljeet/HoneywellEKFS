# Interrupted 30-minute request: analysis and graphs

Original recording: `../windows_live_20261124_204659_c99af5/`.
This report uses the supplied reference **44.98737 N, -93.23177 longitude,
279 m WGS84 ellipsoidal height**, for evaluation only. The reference has no
stated survey uncertainty. It was not an EKF observation. The initial guess
remains 44.9799297, -93.2343712, 279 m, with 1000 m position std per ECEF axis.

## Result

The position error grew from **851.96 m to 4218.57 m**. Final coordinates:
**44.9500560054, -93.2219573346**, height 279 m. The final error is about
4146.88 m south and 774.40 m east of the supplied reference. The estimate moved
3461.50 m from the initial guess. This was not position convergence.

Requested duration was 1800 s; saved duration was **951.8262 nominal sample
seconds (15 min 51.8 s)**: 1,926,496,256 samples / 3,852,992,512 raw bytes /
14,698 blocks. There were 385 accepted and 3 rejected Doppler updates.
The last recorded navigation update was at 940.0367 sample-seconds, before
the terminal sleep-related processing stall. Sleeping explains the early stop,
but not the preceding wrong trajectory.

## Graphs

1. [Latitude and longitude](plots/01_latitude_longitude.png)
2. [Horizontal trajectory and error](plots/02_horizontal_error.png)
3. [Doppler offsets, rejections and oscillator](plots/03_doppler_and_oscillator.png)
4. [Oscillator uncertainty sensitivity](plots/04_oscillator_sensitivity.png)
5. [Timing diagnostics](plots/05_timing_diagnostics.png)
6. [Processing and terminal stall](plots/06_processing_diagnostics.png)

Original gate rejections are shown separately. The timing-fit panel uses only
originally accepted observations; the CSV retains both all-attempt and
accepted-only results. An initial guess at t=0 is not a measured position fix.

## Why the position moved away

Two satellite streams supplied usable Doppler:

| NORAD | Decoded IRA ID | Accepted / rejected | Attempted Doppler arc |
|---|---|---:|---:|
| 43570 | 96 | 145 / 0 | 301.28–634.23 s |
| 41919 | 4 | 240 / 3 | 528.27–940.04 s |

Their accepted arc ranges overlap by about **105.95 s**. Most position movement
occurs in that overlap. Replaying either satellite alone with the original model
moves the estimate only 2.65 m or 2.22 m. Combining the streams makes their
different residual patterns inform position, and the resulting correction is
wrong relative to the supplied antenna reference. A third tentative decoded
identity did not supply confirmed navigation measurements.

There are 29 cross-satellite observation pairs within one nominal second; the
median absolute difference of their measured-minus-reference-geometric offsets
is **146.61 Hz**. These pairs are not all independent, and that number alone is
not proof of a wrong ID or a nonzero transmitter offset under a 100 Hz sigma.
It is evidence of the differences the filter is trying to reconcile. The
geometric signature separating the initial guess from reference is much smaller:
**7.07 Hz RMS after removal of a common affine RF term**, using accepted data.

At the supplied reference, accepted observations leave **125.39 Hz RMS** after
one common constant+linear RF fit. The recorded filter's accepted prior
innovations, excluding the first update, have **42.96 Hz RMS**. The smaller
filter residual is not independent accuracy: position and a flexible RF bias
are available to absorb the mismatch. The final fitted RF contribution is
+860.82 Hz (+0.52938 ppm), not an independent oscillator calibration.

## Timing evidence

Before the terminal stall, host callback elapsed time exceeds the nominal
sample-index timeline by **2.1160 s**. Its fitted delivery-discrepancy slope is
about 2211.6 ppm. This is not the EKF RF epsilon or a calibrated physical
sample-clock error.

Seventeen same-ID/same-beam repeat-interval pairs support a compressed sample
timeline. Under the nearest integer multiple of each decoded repeat period,
the median sample-interval discrepancy is **-11.41 ms**, versus about
**+0.0026 ms** for host delivery. Summed interval discrepancies are about
-2256 ppm for nominal sample time and -6.6 ppm for host delivery. This uses the
decoded repeat-period hypothesis, with propagation and callback jitter included;
it is diagnostic evidence, not hardware clock calibration or a loss counter.

Decoded spacecraft/TLE matching also benefits from time shifts comparable to
the host-delivery lateness. For example, at 604.684 s the original separation
is 14.46 km, while an independently unvalidated best epoch shift of +1.93 s
reduces it to 1.47 km. At 629.822 s the host-lateness hypothesis is +1.522 s;
the best decoded-position fit is +1.52 s. Payload positions have 4-km units,
and payload age, quantization and orbit errors remain possible contributors.

At the supplied receiver reference, a fitted constant satellite-time shift of
+2.05 s plus common RF bias/drift reduces accepted-data residual RMS to 37.95 Hz.
Using the recorded host-lateness hypothesis plus +0.40 s gives 33.31 Hz.
These are same-data, reference-conditioned hypotheses, not validated timestamp
corrections. No original observation time or live filter output was changed.

Eight nearby IRA/Channel 3 comparisons show median absolute difference **6.81 Hz**
after scaling the IRA fractional offset to Channel 3. This supports cross-channel
processing/association consistency for those points; both paths share the SDR
and timing errors, and the IRA decoder frequency has its own estimation error.

The startup log reported a successful Windows synchronization at 20:44:32,
leap indicator 0, but unknown absolute accuracy and about 7.82 s reported root
dispersion. Recorded wall-UTC elapsed and QPC elapsed differ by only about
1.044 ms over the saved callbacks. That small difference does not fix the
separate, growing nominal-sample timeline discrepancy.

## Oscillator tests

All tests use the original candidate IDs, RF values, reception UTC, 100 Hz sigma,
NIS gate 25 and fixed height. Only the named oscillator assumptions differ.

| Offline model | Accepted / rejected | Final error |
|---|---:|---:|
| Original model | 385 / 3 | 4218.57 m |
| Initial bias/drift variances x 0.01 | 385 / 3 | 4059.88 m |
| Driving PSDs x 0.01 | 385 / 3 | 4642.84 m |
| Driving PSDs x 0.1 | 385 / 3 | 4439.81 m |
| Driving PSDs zero; initial bias/drift still estimated | 385 / 3 | 10260.78 m |
| Constant RF bias only | 385 / 3 | 11295.34 m |
| RF bias/drift fixed to zero | 130 / 258 | 23508.01 m |

Reducing initial variances influences the answer, but does not recover the true
position. Reducing ongoing driving noise worsens it. A variance multiplier of
0.01 reduces standard deviation by 10. The priors/PSDs remain uncharacterized;
none of these variants was deployed or selected as physically calibrated.

## Stop reason and validation

Windows power events show Modern Standby entry at 21:02:26, reason Idle Timeout,
and exit at 21:05:09, reason Power Button. The last worker block spent 134.09 s
elapsed in frequency processing/logging and tripped the unchanged 2 s lag guard.
This includes suspension, not 134 s of isolated DSP CPU time. The Windows events
are retained in `windows_power_events.csv`. Before the failing block, mean
worker time was 47.65 ms and maximum completion lag about 0.227 s.

The original-model replay reproduces all acceptance decisions, every prior
residual exactly, and positions within 2.8 nanometres. The selected TLE snapshot
reproduces archived position-match distances. Raw length, block/profile indices,
and sample totals agree. Contiguous software indices do not prove ADC continuity.
`input_sha256.csv`, `validation.txt`, and `analysis_source/` preserve provenance.
Original input files and production C++ processing/EKF/configuration were not
modified. All analysis is C++; Python renders the figures only.
