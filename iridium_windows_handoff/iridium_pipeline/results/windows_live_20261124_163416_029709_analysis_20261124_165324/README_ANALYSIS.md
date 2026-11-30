# Completed Windows recording: position and oscillator analysis

Input: `../windows_live_20261124_163416_029709/`. All input files and production
processing/EKF settings were preserved. Calculations and counterfactual EKF
replays are C++; Python is used only to render the diagnostic CSVs.

**The run did not converge to the supplied antenna reference. Reducing oscillator
uncertainty did not fix it. Timing calibration and consistency between the two
satellite measurement streams need attention before tuning the EKF.**

## Recorded position result

| Quantity | Result |
|---|---:|
| Initial latitude / longitude | 44.9799297, -93.2343712 degrees |
| Supplied antenna reference | 44.98737, -93.23177 degrees |
| Final estimated latitude / longitude | 44.9627663361, -93.2263762509 degrees |
| Ellipsoidal height | Fixed at 279 m |
| Initial position error against reference | 851.96 m |
| Final position error against reference | 2767.26 m |
| Final local north / east error | -2734.34 m / +425.57 m |
| Displacement from initial guess | 2009.04 m |

Reference latitude/longitude were used only to evaluate error and diagnostic
geometry. They were never EKF observations. The supplied reference has no stated
survey uncertainty; these error values assume the antenna was at that location.

- [Latitude and longitude](plots/01_latitude_longitude.png)
- [Horizontal trajectory and position error](plots/02_horizontal_error.png)
- [Doppler offsets and fitted oscillator](plots/03_doppler_and_oscillator.png)
- [Oscillator sensitivity tests](plots/04_oscillator_sensitivity.png)
- [Timing diagnostics](plots/05_timing_diagnostics.png)

## Acquisition and replay validation

All 600 nominal sample-seconds were recorded: 1,214,400,000 complex samples,
2,428,800,000 raw bytes, 9,266 blocks. Saved, processed and received sample counts
agree. The acquisition returned 0, without interruption or a recorded failure.
Maximum processing completion lag was about 0.2213 s against the unchanged 2 s
limit; maximum queue depth at worker start was 2 of 32 blocks. This does not
prove continuity inside the hardware/USB path, which has no ADC sample counter.

There were 27 decoded IRA records, 1,193 demodulated frames, 713 PASS phase-tone
estimates, and 471 accepted / 0 rejected Doppler updates. The updates span
36.5605 to 599.7096 sample-seconds. Not every PASS tone has an identified satellite.

The offline original-model replay used the captured `tle11_24_26` snapshot and
reproduced every recorded acceptance decision, every prior residual exactly,
and every recorded ECEF position within 2.8 nanometres. The TLE snapshot also
reproduced the archived decoded-position matching distances. This establishes
software reproducibility, not orbital or navigation accuracy. Candidate IDs,
measured RF and integer sample UTC were checked against original phase records.

SHA256 files record the raw IQ, original sidecars and analysis tools. The saved
data and completed plots survived the subsequent computer shutdown. Production
DSP/orbit/EKF algorithms were not modified by this analysis.

## What happens when oscillator uncertainty is reduced?

Initial covariance (P0) and ongoing driving-noise PSDs (Q parameters) do different
jobs. The following offline variants change one group at a time. Measurement
sigma stays 100 Hz, NIS gate stays 25, the fixed height stays 279 m, the original
471 measurements/identities/sample timestamps stay unchanged, and the supplied
initial position stays unchanged.

| Offline model | Accepted / rejected | Final ECEF error |
|---|---:|---:|
| Recorded model | 471 / 0 | 2767.26 m |
| Initial bias and drift variances x 0.01; original Q | 471 / 0 | 2689.78 m |
| Initial bias and drift variances x 0.1; original Q | 471 / 0 | 2759.91 m |
| Original P0; both driving PSDs x 0.01 | 471 / 0 | 2888.34 m |
| Original P0; both driving PSDs x 0.1 | 471 / 0 | 2818.28 m |
| Original P0; both driving PSDs zero | 471 / 0 | 4699.52 m |
| Constant RF bias only, no drift or driving noise | 471 / 0 | 6161.05 m |
| RF bias/drift fixed to zero with zero covariance/noise | 297 / 174 | 14854.04 m |

A variance multiplier of 0.01 reduces standard deviation by 10, not 100.
The zero-Q case still estimates initial RF bias and linear drift; it does not
assume zero RF bias. The fixed-zero case changes both assumptions and acceptance
counts and is not a controlled Q-only comparison. Full results, including
increased-uncertainty variants, are in `diagnostic_trials.csv`.

The present oscillator priors remain unmeasured engineering assumptions; none
of these trials identifies physically correct PSDs. Selecting the model with the
smallest error on this same reference/run would be tuning to the answer. The
trials show that excessive oscillator uncertainty is not a sufficient explanation
or a demonstrated fix for this recording. No variant was deployed.

## Why did the position move in the wrong direction?

Two observations explain the behavior without interpreting accepted updates as
successful navigation:

1. **Each satellite alone gives very little independent position information
   with the current flexible RF-bias model.** NORAD 43925 supplies 184 updates
   from 36.56 to 409.99 s. NORAD 42963 supplies 287 from 309.64 to 599.71 s.
   Keeping only either satellite in diagnostic replays moves position just
   1.39 m or 0.91 m. Most of the roughly 2 km movement in the real run occurs
   during their overlap, about 310 to 410 s. It then nearly stops when only
   the second satellite remains.

2. **The two streams have different residual structure at the supplied antenna
   location.** For 69 cross-satellite pairs received within one nominal second,
   the median absolute difference between measured-minus-reference-geometric
   Doppler is 86.83 Hz. One common constant+linear RF term leaves 57.32 Hz RMS;
   fitting separate affine terms per satellite reduces it to 36.79 Hz, with
   extra free parameters. These are same-data fits. The nearby-pair differences
   are not, by themselves, statistically impossible under a 100 Hz measurement
   sigma, and do not prove wrong IDs or transmitter offsets. They do show the
   structure that can be traded against position when both satellites are used.

The geometry difference between the initial guess and supplied reference is
only 7.19 to 27.67 Hz in magnitude for these observations; after removing a
common constant+linear trend, its RMS is 5.76 Hz. Thus the signature that would
distinguish the correct position is small relative to the observed residual
structure. A fit can reduce frequency residuals while worsening coordinates.

The final fitted oscillator term is +0.32224 ppm, or +524.00 Hz. This term can
also absorb orbit, transmitter, geometry and timing errors: it is not a measured
receiver-oscillator calibration. The original maximum NIS is only 0.408 versus
gate 25. All updates passing this gate does not validate their physical model.

## Timing is a concrete unresolved concern

At startup, the recording log reports leap indicator 3, stratum 0, Local CMOS
Clock, and no successful Windows Time synchronization. Absolute UTC error is
unknown, even though the experimental EKF treats sample UTC as exact.

Separately, elapsed host callback time exceeds the nominal sample-index elapsed
time by **0.91882 s** at the end. A linear fit to this delivery discrepancy has
a slope of about 1616.5 ppm and RMS about 8.5 ms. This is not the RF oscillator
epsilon or a measured sample-clock calibration. Buffering, delivery scheduling,
sample-rate error, or loss before the software callback can contribute. Stable
UTC-minus-QPC elapsed time during this run (about -400 ns end-to-end) does not
establish absolute UTC accuracy or physical sample continuity.

There is another consistency check in the decoded packets themselves. Repeated
usable IRA headers for the same satellite and spot beam advertise a nominal
4.32 s repeat interval. For example:

| Repeat hypothesis | Nominal elapsed | Sample-index elapsed | Host-delivery elapsed |
|---|---:|---:|---:|
| Three repeats, decoded ID 65 / beam 23 | 12.960000 s | 12.938388 s | 12.960709 s |
| One repeat, decoded ID 65 / beam 41 | 4.320000 s | 4.311748 s | 4.320324 s |
| One repeat, decoded ID 57 / beam 29 | 4.320000 s | 4.311657 s | 4.320110 s |

The full diagnostic includes all matching consecutive header pairs, not just
these examples: `ira_repeat_interval_diagnostics.csv`. This comparison assumes
the nearest integer number of decoded repeat periods describes each pair. It
supports concern about compressed nominal sample time; it is not independent
hardware calibration or proof of a specific USB loss mechanism.

Decoded spacecraft XYZ gives a related warning: its separation from same-time
TLE positions grows from about 1 km early to as much as 9.60 km later. Shifting
individual orbit epochs by roughly 0.7 to 1.3 s can reduce many later separations.
The decoded positions have 4-km quantization and possible payload/orbit errors,
so fitted shifts are diagnostics, not ground-truth timestamps.

A constant satellite-time shift of +0.95 s, fitted at the supplied reference
while also fitting common RF bias/drift, reduces residual RMS from 57.32 to
37.66 Hz. A callback-lateness hypothesis plus +0.25 s gives 37.18 Hz. These
reference-conditioned same-data fits are not approved clock corrections, do
not cure all residual structure, and were never used to alter saved UTC or the
recorded EKF result. Timing is a strong suspect, not a proven sole cause.

## Next work supported by this evidence

First verify actual host UTC synchronization and the nominal sample timeline
against independent stream/cadence evidence. A real RTL test-counter acquisition
can help diagnose detectable USB discontinuities; it does not supply PPS or
prove absence of every possible lost block. Do not substitute callback time for
measurement time or rescale samples from average delivery rate without validation.

Then check satellite-dependent RF residuals with validated timing and retained
causal association evidence. Transmitter-frequency and TLE uncertainties were
assumed zero here, not measured zero. Characterize oscillator P0 and driving PSDs
from independent receiver data, then validate on another recording. Lowering
uncertainty until this plot approaches the supplied reference would not establish
a working navigation solution.
