# Challenge 6 · Stationary Iridium navigation

**The causal Python receiver passed the November 30 roof test.** It stayed below 500 m from 29 min 34 s onward, reached a worst error of 491 m over the final ten minutes and issued a fix every second. Every scored fix fell inside its reported 95% ellipse. The same configuration on November 29 produced fixes every second but reached 830 m in that window. One of eleven satellite deletions also missed the 500 m final-fix test. Neither roof run met the 200 m stretch goal. [Official judge output](analysis/convergence_results/waveform_integrity/official_scores.txt)

## How the receiver works

The same crystal timestamps the radio bursts and tunes the receiver. The filter estimates its phase, frequency error and drift together, so a change seen in both arrival time and Doppler need not move the estimated receiver. Each satellite gets its own carrier offset, marker delay and orbit correction. An Iridium Ring Alert (IRA) that broadcasts the spacecraft’s coordinates supplies an independent check on its orbit. Valid coordinates specify a 4 km cell on each axis. Conditioning the joint state on those cells can correct a position estimate formed from earlier bursts. A later satellite can contribute without overlapping the previous pass. The filter starts at 45° N, 93° W with 20 km standard deviation on each horizontal axis and fixed 336 m ellipsoidal height. It carries the uncertainty and correlations forward as new spacecraft appear. [Receiver](analysis/stationary_filter.py) · [Orbit-cell update](analysis/broadcast_orbit.py)

Complete acquisition-group paging headers establish the coarse clock. On parity-checked full-length IRAs the waveform mode identifies the first unique-word symbol from the slot structure and refines the clock modulo 90 ms. The assumed symbol center is 3.58 ms after the frame boundary. This clock depends on the Era 3 phase convention and receiver group delay. Channel 3 contributes separate pilot frequency and unique-word arrival measurements when an earlier spacecraft track uniquely matches both carrier evolution and frame timing. Channel 7 retains one carrier observation per physical burst. A bounded five-packet history estimates its noise separately for bursts with and without a detected coherent pilot. These operations add measured timing, orbit and relative-frequency information without learning a transmit offset at a known site. [Frame structure](https://doi.org/10.3390/electronics9010037) · [Paging convention](clock_solution/Iridium_Clock_Solution.md) · [Channel 3 association](analysis/stationary_tones.py) · [Carrier-noise diagnostic](analysis/convergence_results/pilot_rf_diagnostic.csv)

With `--integrity`, the receiver keeps a causal copy of the filter for each spacecraft seen so far. Each copy omits that spacecraft. At every second, the receiver compares their positions at a common orbital payload epoch and computes a delete-one-satellite jackknife covariance. In coordinates scaled by the EKF covariance, it keeps the larger variance along each axis. It also propagates the uncertainty in the time represented by the spacecraft coordinates. The external assumption here is a zero-centered ±100 ms uniform-equivalent epoch range. The receiver multiplies its variance by the **estimated sensitivity of position to that epoch**. Neither the roof error nor a requested coverage percentage enters this calculation. The point trajectory is identical with this option on and off. The satellite deletion check assumes the observed passes can usefully represent between-spacecraft variation. The absolute epoch range has no independent calibration on these captures. [Implementation](analysis/satellite_integrity.py) · [Jackknife variance](https://epubs.siam.org/doi/abs/10.1137/1.9781611970319.ch3) · [Iridium broadcast-epoch measurements](https://doi.org/10.1109/TAES.2024.3432645)

### Why the recorded filter missed

| Recorded run | Evidence |
|---|---|
| Nov 30 | Known-site calibration froze at 1,699.108 s. The EKF first navigated at 1,699.198 s, leaving less than 12 of 40 minutes. All 902 subsequent Doppler updates were accepted. It ended 5,554 m east and 2,328 m north, with a 4,879 m window median, a 6.48 s maximum gap and 9.5% coverage by the scorer’s approximate ellipse. |
| Nov 29 | After 2,342.78 s there were 658 decoded IRAs, nine confirmed NORAD IDs and 3,374 passing tone candidates. The known-site gate still had one of three qualified offsets. It accepted zero navigation Dopplers and emitted zero fixes. |
| Nov 25 | The recorded filter ended 1,686 m from the approximate site center. The site itself is uncertain by ±1.5 km. |

The recorded implementation froze calibration coefficients as exact and set satellite covariance and UTC uncertainty to zero. A +0.523 s clock bias on November 30 corresponds to kilometres of along-track error. These modeling choices explain lost geometry and underestimated uncertainty. The logs do not isolate their individual contributions to the final error. The recorded filter logged ECEF axis standard deviations, so the judge’s east/north ellipse for that baseline is approximate. [Recorded scores](baseline/live_ekf_scores.json) · [November 30 assumptions](runs/windows_live_20261130_170414_f72465/test_assumptions.txt) · [November 29 status](runs/windows_live_20261129_212524_19f522/live_status.csv) · [Original implementation](code/LEO_INS_EKF/src/LiveStationary.cpp)

## Real-data evaluation

| Run | Final error, E / N | Final distance | Window median / worst | Within 95% ellipse | Max gap | Permanently under 500 m |
|---|---:|---:|---:|---:|---:|---|
| Nov 30 roof | +42 / +414 m | 416 m | 416 / 491 m | 100% | 1.0 s | 1,774 s |
| Nov 29 roof | −613 / +273 m | 671 m | 738 / 830 m | 100% | 1.0 s | Never |
| Nov 25 estimated site | +1,552 / −1,206 m | 1,966 m | 2,602 / 3,061 m | 21.5% against center | 1.0 s | Never against center |

The judge uses the last `live_status.csv` record to define run end. The capture block index includes one more integer-second tick on each date. The official scorer includes this last tick, so its window contains 601 rows. A separate check restricted to the 600 integer ticks ending inside the status interval gives 100% coverage on November 30 and a 673 m final distance on November 29. The maximum errors and pass verdicts agree under both conventions. November 29 starts at the challenge’s 260.6 s cutoff, with its first integer tick at 261 s. [Official scores](analysis/convergence_results/waveform_integrity/official_scores.txt) · [Strict-grid results](analysis/convergence_results/waveform_integrity/assessment.json)

![Waveform receiver horizontal error and directional two-sigma uncertainty on November 30 and 29](analysis/convergence_results/waveform_integrity/roof_error.png)

With the EKF covariance alone, the scored coverage was 70.7% on November 30 and 40.3% on November 29. With the additional uncertainty terms the final November 30 ellipse had 95% semiaxes of about 733 m and 980 m. The observed 491 m worst error is a separate accuracy measurement. A single stationary run with 100% coverage cannot establish calibration at 95%. [Conditional EKF scores](analysis/convergence_results/waveform/official_scores.txt)

The plotted 2σ radius follows the direction of the actual horizontal error through the full east/north covariance ellipse. The judge instead uses the two-dimensional 95% contour, whose squared Mahalanobis radius is 5.991. The roof reference enters both calculations only during evaluation. [Scoring code](analysis/score_filter.py)

### Robustness on November 30

| Check | Result |
|---|---|
| One satellite removed | 10 of 11 final fixes under 500 m. Removing NORAD 42958 gave a 529 m final error. Five of 11 stayed below 500 m throughout the scoring window. |
| Remove potentially attributable anonymous paging too | Withhold paging whenever the omitted satellite could be visible within the regional test area. Again 10 of 11 final fixes passed the distance threshold and five of 11 passed throughout the window. |
| Start 5 min late | Final 454 m, window maximum 558 m. It stayed below 500 m from capture second 1,882, or 26 min 22 s after restart. |
| Start 10 min late | Final 436 m, window maximum 541 m. It stayed below 500 m from capture second 1,860, or 21 min after restart. |
| 20 km wrong start | Eight compass directions tested. All eight had window maximum 489–491 m and final error 414–416 m. |
| Satellites, passes and time | Nine repeatedly observed spacecraft had contributed by 1,774 s in the standard run, within one orbital revolution. This is an observed sufficiency result for this geometry. The two recordings do not establish a universal minimum. |

Eleven identified slots include sparsely received spacecraft. Iridium 105/166 is removed as one slot. All navigation observations identified with the excluded satellite are dropped. The extra paging test accounts for the lack of transmitted satellite ID on those headers. [Per-case results](analysis/convergence_results/waveform_integrity/stress.csv)

### Runtime and causality

| Run | Update median / p99 / max | Max frontend time + max filter time | Full-slot clock anchors |
|---|---:|---:|---:|
| Nov 30 | 2.73 / 9.74 / 23.32 ms | 25.58 ms | 1,116 |
| Nov 29 | 1.09 / 4.18 / 6.00 ms | 30.83 ms | 334 |
| Nov 25 | 1.51 / 4.07 / 4.93 ms | 7.10 ms | 143 |

Times are from a serial replay of each decoded capture. The largest recorded estimator callback was 23.32 ms, and the largest 1 Hz output callback was 22.42 ms. The safe sum of separately measured frontend and update maxima stayed below 31 ms on all three dates. Each new packet reaches at most one replica per previously encountered satellite. Waveform processing allows an additional one-frame wait of up to 90 ms to pair the pilot and IRA. Each packet carries its sample time and its decoder/block availability time. A timer emits position at 1 Hz between packets. The antenna is stationary, so the horizontal prediction holds while the clock model advances to the next measurement. Each satellite has a bounded history. The state dimension is bounded by the orbit catalog. Processing cost has no growing fit over prior measurements. Physically truncating the input files at mid-run reproduced every historical position and covariance through that cut, for 1,200 / 1,041 / 450 output rows respectively. Raw-IQ acquisition and front-end demodulation latency on hardware were outside this replay. [Timing and prefix checks](analysis/convergence_results/waveform_integrity/assessment.json)

## Synthetic evaluation

The generator uses the November 30 schedule, SGP4, the reference roof only inside the simulator, 20 Hz Doppler noise, independent 500 Hz standard-deviation transmitter offsets, a 300 Hz receiver warm-up over eight minutes and its integrated sample-clock change. With orbit error enabled it perturbs each satellite independently by a uniform ±1 km along track. The filter retains the published elements. It receives regenerated paging, frequencies, arrival markers and quantized orbit coordinates. Anonymous Channel 3 candidates include simulated clutter, and the receiver recomputes their identities. We show two carrier models because the cross-channel transmitter offset relationship is unverified on the real recordings. [Generator](analysis/simulate_channels.py)

| Waveform simulation with Channel 3 | Draws | Windows under 500 m | Windows under 200 m | Worst window error | Final ellipse coverage | Mean window coverage |
|---|---:|---:|---:|---:|---:|---:|
| Exact orbit, same fractional offset across carriers | 1 | 1 | 1 | 198 m | 1/1 | 100% |
| Exact orbit, independent carrier offsets | 1 | 1 | 1 | 182 m | 1/1 | 100% |
| ±1 km orbit, same fractional offset | 50 | 48 | 15 | 624 m | 50/50 | 100% |
| ±1 km orbit, independent carrier offsets | 50 | 49 | 10 | 524 m | 50/50 | 100% |

Both 50-draw sets met the 90% simulated accuracy criterion. Every scored tick in both sets fell inside the reported ellipse. The reported uncertainty was conservative in these simulations, and nominal 95% calibration remains unverified. Across the 50 draws the association accepted 169,078 of 179,900 valid candidates under shared fractional offsets and 20,661 of 179,900 under independent offsets. Neither case accepted a clutter candidate or assigned a wrong hidden transmitter. These labels exist only in simulation. Actual transmitter markers, equipment group delay and TLE errors can differ from the generator. [Every trial and association count](analysis/convergence_results/waveform_integrity/waveform_draws.csv) · [Paired results including Channel 3 disabled](analysis/convergence_results/waveform_integrity/waveform_summary.json)

The point trajectories and carrier associations come from 204 simulated cases, including the runs with Channel 3 disabled. The integrity option only changes the reported covariance. Six cases were rerun directly, including both seeds with previously uncovered ticks. For each of the other 198, the original covariance already covered every tick and the new covariance contains the original ellipse. A full simulation replay is available with the reproduction command below. [Verification method and input hash](analysis/convergence_results/waveform_integrity/integrity_provenance.json) · [Six direct checks](analysis/convergence_results/waveform_integrity/direct_integrity.csv)

## Evidence for the remaining error

The initial IRA-and-paging joint filter had worst errors of 719 m on November 30 and 907 m on November 29. Disabling the spacecraft coordinate updates increased these to 771 m and 959 m. Disabling the IRA arrival measurements instead increased them to 2,249 m and 3,188 m. The intermediate receiver using additional identified Channel 3 tones reached 512 m and 800 m. Within the waveform receiver, disabling full-slot clock refinement gave 524 m and 844 m, and removing Channel 3 gave 532 m and 925 m. The pilot-based carrier weights did not improve roof distance consistently. The fixed-20-Hz comparison gave 478 m and 785 m; the pilot-conditioned estimates arose from previous RF measurements. [Default ablations](analysis/convergence_results/ablation.csv) · [Intermediate judge](analysis/convergence_results/channel3/official_scores.txt) · [Waveform ablations](analysis/convergence_results/waveform/assessment.json)

A satellite’s transmitted position has a reference epoch that can differ from its RF emission epoch. On these near-parallel tracks, a common epoch shift looks like an along-track error in each orbit. Five well-sampled tracks on November 30 and four on November 29 were all ascending. A 100 ms shift moves the nominal spacecraft by about 744 m. After fitting each track’s constant local orbit correction, the residual change predicted from velocity variation is only 0.23 m RMS, far below the 4 km quantization step. The narrow-epoch default receiver, evaluated with assumed means of −100 ms and +100 ms, produced positions 1,202 m apart on November 30 and 1,111 m apart on November 29. The respective 95th-percentile RF innovations changed by only 0.03 Hz and 1.00 Hz. This experiment uses no roof coordinates. The broader waveform prior is centered at zero with a uniform-equivalent ±100 ms scale. The measurements support an ambiguity on these runs, while the tests leave open whether other independent information could break it. [Epoch profile](analysis/convergence_results/epoch_sensitivity.csv) · [Liang, Qin & Li, broadcast orbit epoch](https://doi.org/10.1109/TAES.2024.3432645)

The same test on the full-slot receiver gave two November 29 solutions **1,081 m apart** when its orbital payload epoch was fixed at −100 ms and +100 ms. Their 95th-percentile absolute timing residuals were 1,062 m and 1,067 m. Their corresponding carrier residuals were 45.44 Hz and 45.32 Hz. Covering both candidate positions from a single point requires a radius of at least **540 m**. This describes a conditional ambiguity in this measurement model. The test does not prove a universal accuracy floor for every causal estimator or show that both hypotheses are equally probable. The newly constrained RF marker is physically distinct from the epoch referenced by the XYZ payload. [Full-slot epoch diagnostic](analysis/convergence_results/waveform/epoch_sensitivity.csv)

## Reproduction

The receiver variants were developed and evaluated sequentially on these same recordings. The standard reported configuration is `--waveform --integrity`. Each variant’s measurement rules were fixed before its own position scoring. No roof coordinate, roof-score-fitted position correction, or archived transmitter calibration is used in navigation. Every variant uses the same settings across dates. The two roof recordings therefore measure replay performance, and generalization to a new site, pass geometry or device remains unverified.

Run these commands from the bundle root. Receiver inputs are the archived decoded packet and tone tables, capture metadata/block indexing and the prescribed OMM catalog. The archived initial timestamp supplies a coarse date/epoch. Paging resolves time within its repeating schedule under the clock solution’s assumptions. Surveyed coordinates and known-position calibration tables appear in neither the estimator inputs nor initialization. The Python implementation runs alongside the recorded C++ pipeline. A fresh run of the three receiver commands reproduced all 5,385 archived output rows byte for byte and the supplied judge reproduced the scores below. The verification record includes hashes of the tested sources and CSVs. [Verification record](analysis/convergence_results/waveform_integrity/assessment.json)

```powershell
python -m pip install -r requirements.txt
python analysis/stationary_filter.py 1130 --waveform --integrity --output analysis/convergence_results/waveform_integrity/1130.csv
python analysis/stationary_filter.py 1129 --waveform --integrity --output analysis/convergence_results/waveform_integrity/1129.csv
python analysis/stationary_filter.py 1125 --waveform --integrity --output analysis/convergence_results/waveform_integrity/1125.csv
python analysis/score_filter.py 1130 analysis/convergence_results/waveform_integrity/1130.csv
python analysis/score_filter.py 1129 analysis/convergence_results/waveform_integrity/1129.csv
python analysis/score_filter.py 1125 analysis/convergence_results/waveform_integrity/1125.csv
python analysis/assess_convergence.py all --waveform --integrity --workers 4 --draws 50
```

To reproduce earlier variants, run `python analysis/assess_convergence.py all` followed by `python analysis/assess_convergence.py all --channel3`. Their saved CSVs also serve as regression references for the waveform suite. The independent diagnostics run with `python analysis/ablate_stationary.py`, `python analysis/diagnose_epoch.py`, `python analysis/diagnose_epoch.py --waveform` and `python analysis/diagnose_pilot_rf.py`. [Requirements](docs/REQUIREMENTS.md) · [Capture clock assumptions](clock_solution/Iridium_Clock_Solution.md)

### Other measured configurations

With identified Channel 11 paging bursts, the same hardware supplied an additional frequency and arrival time. This reduced the November 29 final error to 471 m and the scoring-window maximum to 592 m. On November 30 the maximum was 507 m. A two-second history allowed late packets to update the current estimate in reception-time order. With Channel 11 enabled this gave window maxima of 506 m and 593 m, and with the waveform mode alone it gave 490 m and 828 m. The table above uses one configuration on all dates. No variant tested here passed the continuous 500 m requirement on November 29. [Channel 11 scores](analysis/convergence_results/messaging/official_scores.txt) · [Channel 11 with late updates](analysis/convergence_results/messaging_ordered/official_scores.txt) · [Waveform with late updates](analysis/convergence_results/waveform_ordered/official_scores.txt)

To reproduce either late-packet experiment use `python analysis/assess_convergence.py real --messaging --ordered` or `python analysis/assess_convergence.py real --waveform --ordered`. The history is limited by time and by a finite frame-count bound. Every archived result retains the measurements available when its output was issued.

### Files

| Source | Purpose |
|---|---|
| [stationary_filter.py](analysis/stationary_filter.py) | Joint receiver, event and 1 Hz callbacks, covariance output, replay and command line. |
| [stationary_inputs.py](analysis/stationary_inputs.py) | Time-ordered IRA and paging events, operating-satellite selection, causal identity, SGP4 state and paging clock. |
| [broadcast_orbit.py](analysis/broadcast_orbit.py) | Orbit correction basis and joint truncated-Gaussian update for each 4 km coordinate cell. |
| [stationary_tones.py](analysis/stationary_tones.py) | Associate Channel 3 pilots and unique words using earlier tracks. |
| [stationary_pilots.py](analysis/stationary_pilots.py) | Match each IRA to a coherent pilot and estimate conditional RF noise. |
| [slot_clock.py](analysis/slot_clock.py) | Refine paging time from complete, verified full-slot geometry. |
| [satellite_integrity.py](analysis/satellite_integrity.py) | Estimate uncertainty from satellite deletion and sensitivity to the orbital payload epoch. |
| [ordered_receiver.py](analysis/ordered_receiver.py) | Optional fixed-lag handling of delayed packets. |
| [stationary_messaging.py](analysis/stationary_messaging.py) | Experimental association of primary messaging-channel headers to a preceding track. |
| [assess_convergence.py](analysis/assess_convergence.py) | Real scoring, prefix, start/omission tests, plot and IRA-only simulations. |
| [simulate_channels.py](analysis/simulate_channels.py) | Paired waveform simulations including raw anonymous candidates and clutter. |
| [ablate_stationary.py](analysis/ablate_stationary.py) | Compare four fixed measurement combinations on the two roof runs. |
| [diagnose_epoch.py](analysis/diagnose_epoch.py) | Measure receiver displacement and residual changes under alternative payload epochs. |
| [diagnose_pilot_rf.py](analysis/diagnose_pilot_rf.py) | Measure carrier consistency and evaluate pilot-based RF noise estimates without site truth. |

| Results under [analysis/convergence_results/](analysis/convergence_results/) | Contents |
|---|---|
| [waveform_integrity/1130.csv](analysis/convergence_results/waveform_integrity/1130.csv) | Main roof run, 2,401 rows. |
| [waveform_integrity/1129.csv](analysis/convergence_results/waveform_integrity/1129.csv) | West-side roof run, 2,083 rows. |
| [waveform_integrity/1125.csv](analysis/convergence_results/waveform_integrity/1125.csv) | Approximate-site consistency run, 901 rows. |
| [waveform_integrity/official_scores.txt](analysis/convergence_results/waveform_integrity/official_scores.txt) | Verbatim judge output for all three runs. |
| [waveform_integrity/roof_error.png](analysis/convergence_results/waveform_integrity/roof_error.png) | Roof error and 2σ directional radius at every output. |
| [waveform_integrity/assessment.json](analysis/convergence_results/waveform_integrity/assessment.json) | Strict 600-tick score, callback timings, prefix tests, ablations and source hashes. |
| [waveform_integrity/stress.csv](analysis/convergence_results/waveform_integrity/stress.csv) | Each holdout, masked-clock holdout, late start and displaced start. |
| [waveform_integrity/waveform_draws.csv](analysis/convergence_results/waveform_integrity/waveform_draws.csv) | Per-seed distances, coverage and candidate identity counts. |
| [waveform_integrity/waveform_summary.json](analysis/convergence_results/waveform_integrity/waveform_summary.json) | Aggregated synthetic results. |
| [Default receiver results](analysis/convergence_results/official_scores.txt) | Top-level run CSVs, judge, plot, assessment, stress cases and synthetic draws for the IRA-only path. |
| [Channel 3 receiver results](analysis/convergence_results/channel3/official_scores.txt) | Same output set under `channel3/`, with independent Channel 3 tracking and the broader epoch prior. |
| [ablation.csv](analysis/convergence_results/ablation.csv) | Effects of removing burst arrivals and broadcast coordinate cells. |
| [epoch_sensitivity.csv](analysis/convergence_results/epoch_sensitivity.csv) | Effect of changing payload epoch while holding the starting receiver prior fixed. |
| [pilot_rf_diagnostic.csv](analysis/convergence_results/pilot_rf_diagnostic.csv) | Truth-free RF scatter and predictive noise tests. |

<details>
<summary>Waveform and integrity mode · verbatim output from the supplied judge</summary>

```text
1130
run                              1130
outputs                          2401
run_end_s                        2399.8
final_error_m                    416
final_east_north_m               (42, 414)
window_max_error_m               491
window_median_error_m            416
window_inside_95pct_ellipse      1.0
window_max_gap_s                 1.0
converged_under_500m_at_s        1774.0
converged_under_200m_at_s        None
pass_500m                        True
pass_200m_stretch                False

1129
run                              1129
outputs                          2083
run_end_s                        2342.8
final_error_m                    671
final_east_north_m               (-613, 273)
window_max_error_m               830
window_median_error_m            738
window_inside_95pct_ellipse      1.0
window_max_gap_s                 1.0
converged_under_500m_at_s        None
converged_under_200m_at_s        None
pass_500m                        False
pass_200m_stretch                False

1125
run                              1125
outputs                          901
run_end_s                        899.4
final_error_m                    1966
final_east_north_m               (1552, -1206)
window_max_error_m               3061
window_median_error_m            2602
window_inside_95pct_ellipse      0.215
window_max_gap_s                 1.0
converged_under_500m_at_s        None
converged_under_200m_at_s        None
pass_500m                        False
pass_200m_stretch                False
note                             11-25 site is only known to +-1.5 km; report, don't pass/fail
```

</details>
