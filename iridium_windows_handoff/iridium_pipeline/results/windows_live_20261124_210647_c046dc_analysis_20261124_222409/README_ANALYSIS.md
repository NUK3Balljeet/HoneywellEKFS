# Completed 15-minute recording: analysis and graphs

Original recording: `../windows_live_20261124_210647_c046dc/`.
Evaluation reference: **44.98737 N, -93.23177 longitude, 279 m WGS84 ellipsoidal
height**, as supplied by the operator, with survey uncertainty unspecified.
It is used only for evaluation and diagnostic geometry, never as an EKF
observation. The original initial guess and all live settings are retained.

## Result

The recording saved and processed all **900 nominal sample-seconds**:
1,821,600,000 samples / 3,643,200,000 raw bytes / 13,898 blocks. Acquisition
returned 0 without interruption or a recorded failure. Maximum processing lag
was about 0.638 s, below the unchanged 2 s guard.

The initial position error was **851.96 m**. Final error was **854.38 m**;
the estimate moved only **3.00 m**. Final position:
**44.9799047529, -93.2343566642**, height 279 m. The final local error is about
829.66 m south and 204.03 m west of the supplied reference. The large final error
mostly comes from retaining the initial guess, which was already 852 m away.

## Graphs

1. [Latitude and longitude](plots/01_latitude_longitude.png)
2. [Horizontal trajectory and error](plots/02_horizontal_error.png)
3. [Doppler offsets, rejections and oscillator](plots/03_doppler_and_oscillator.png)
4. [Oscillator uncertainty sensitivity](plots/04_oscillator_sensitivity.png)
5. [Timing diagnostics](plots/05_timing_diagnostics.png)
6. [Processing and lag](plots/06_processing_diagnostics.png)

The initial guess at t=0 is not a measured position fix. Rejected outliers are
shown separately. Timing fits display only measurements accepted by the
original run, with all attempted measurements retained in the diagnostic CSVs.

## Why the position remained near the guess

There are **373 accepted and 3 rejected updates, all from NORAD 43479**
(decoded IRA ID 22). The first usable update is at 393.52 s and last at 889.77 s:
an 8 min 16.25 s arc inside the 15-minute recording. Seventy-two decoded IRA
records do not represent 72 different satellites.

With this single satellite and the current flexible RF-bias/drift model, the
filter explains much of the changing frequency offset through oscillator states.
Position has little effective leverage and its conditional ECEF standard
deviations remain about 999, 708 and 707 m. The height constraint already removes
one position direction; these marginal ECEF values are not an independently
validated horizontal accuracy.

The final fitted RF term is +937.87 Hz (+0.57676 ppm). Its fit can also absorb
geometry, orbit, transmitter and timing errors. It is not a measured receiver
oscillator calibration. Accepted prior residual RMS after the first update is
17.62 Hz, but small residuals did not recover receiver position.

A single moving satellite can provide useful information over time under an
appropriate clock/error model. The finding here is specific to this recorded
arc and the active model, not a universal rule that one satellite can never
constrain position. Three signals are not an automatic solution either.

## Timing and measurement consistency

At capture startup, Windows reported leap indicator 3 and stratum 0, with no time
data available for its last synchronization attempt, although it retained an
older successful-sync timestamp. Absolute UTC and holdover bounds remain unknown.
The recorder's fixed UTC/QPC pairing prevents subsequent wall-clock adjustment
from re-anchoring RF measurements; it does not calibrate sample rate or loss.

Host callback elapsed time exceeds nominal sample-index elapsed time by
**1.7316 s** at the end. A fitted slope is about 1874.3 ppm. Meanwhile raw
wall-UTC and QPC elapsed agree to about 200 ns across the saved callback endpoints.
This isolates the growing discrepancy from a large relative wall-clock step
during the recording, but does not establish absolute UTC correctness.

Sixty-six same-ID/same-beam repeat-interval pairs support investigating compressed
sample time. The median discrepancy from the nearest decoded nominal repeat
multiple is **-6.905 ms** on sample time versus **-0.107 ms** on host delivery.
Summed interval discrepancies are about -1501 ppm and -17.3 ppm respectively.
For example, one nominal 4.320 s repeat spans 4.30891 s on the sample timeline
and 4.31930 s in host delivery. Repeat-period matching, propagation effects and
callback jitter are explicitly part of this diagnostic, not calibrated timing.

At the supplied reference, accepted observations leave 79.03 Hz RMS after one
common affine RF fit. The seed-versus-reference geometry differs by only
10.78 Hz RMS after removing such a term. A fitted constant satellite-time
shift of +0.85 s reduces accepted residual RMS to 28.83 Hz; the recorded
host-lateness hypothesis plus -0.30 s gives 29.68 Hz. These same-data,
reference-conditioned fits demonstrate timing/geometry confounding; they do
not identify a unique calibrated clock correction. No saved UTC was altered.

Thirty-three nearby IRA/Channel 3 comparisons show median absolute residual
difference **6.07 Hz** after scaling fractional frequency between carriers.
This supports consistency for those paired points, but both processing paths
share the SDR, orbit/timing assumptions and possible common errors. It does
not independently certify every inferred Channel 3 identity or absolute RF.

## Oscillator sensitivity

All variants retain the original candidates, RF, sample UTC, sigma=100 Hz,
gate=25, initial position and fixed 279 m height. No variant was deployed.

| Offline model | Accepted / rejected | Final error |
|---|---:|---:|
| Original model | 373 / 3 | 854.38 m |
| Initial bias/drift variances x 0.01 | 373 / 3 | 753.59 m |
| Initial bias/drift variances x 0.1 | 373 / 3 | 845.58 m |
| Driving PSDs x 0.01 | 373 / 3 | 1151.51 m |
| Driving PSDs x 0.1 | 373 / 3 | 882.03 m |
| Driving PSDs zero; bias and linear drift still estimated | 373 / 3 | 4881.75 m |
| Constant RF bias only | 373 / 3 | 4991.08 m |
| RF bias/drift fixed to zero | 2 / 374 | 360.32 m |

Reducing initial covariance produces a modest movement toward the reference
but does not converge. Reducing the driving noise makes the result worse.
The apparently smaller 360 m fixed-zero error uses only TWO accepted updates
and rejects the other 374 attempts. It is not a successful solution to the full
recording and does not establish a zero-error oscillator. Picking settings by
which happens to end nearer this reference would tune to the answer.

## Validation and next priority

Original acceptance decisions and prior residuals are reproduced exactly;
recorded positions reproduce within 3 nanometres. The selected local TLE
reproduces archived matching distances, without proving TLE accuracy. Raw byte
length, software sample continuity, metadata/profile totals and UTC joins pass.
Hardware ADC continuity remains unproven. Hashes and source snapshots are
retained in `input_sha256.csv`, `validation.txt` and `analysis_source/`.

This result combines weak effective position observability with an unresolved
sample-timeline inconsistency. Validate sample rate/continuity during actual
RF processing before interpreting another longer trajectory as navigation.
Then assess sufficiently varied, causally identified satellite geometry and
independently characterize oscillator behavior. Production algorithms, settings,
original RF measurements and timestamps were not changed by this analysis.
