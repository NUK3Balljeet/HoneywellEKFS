# Experiment B — October 30 Iridium SDR validation

Four tracks have conditionally supported satellite associations. Track 71 remains unresolved. The archived frequency fits reproduce held-out RMS of **14.405 Hz** and **21.834 Hz**, each based on one track. The October recordings support diagnostic replay. **Zero tracks qualify as stationary EKF measurement updates.**

## Sources and timing

| Capture | IQ source | Bytes / complex samples | Nominal start from local note | Full extraction rows / strict packets |
|---|---|---|---|---:|
| Five minutes | `Honeywell 2026 Fall -20261115T004107Z-1-003.zip`, member `Honeywell 2026 Fall /Tyson/Data/capture_ira_5min.iq` | 1,440,000,000 / 720,000,000 | Oct 30, 2026 18:59 CDT → 23:59 UTC | 1,269 / 37 |
| Ten minutes | `capture_ira_10min-002.iq` | 2,880,000,000 / 1,440,000,000 | Oct 30, 2026 19:41 CDT → Oct 31 00:41 UTC | 2,166 / 31 |

The extraction interprets interleaved unsigned 8-bit I/Q at the documented setting of 2,400,000 complex samples/s, tuner center 1,625,800,000 Hz and gain setting 40 dB. The analysis uses nominal elapsed time from the packet integration-center sample index divided by nominal sample rate. Stage 9.8 streamed both payloads and recorded SHA-256 and byte statistics. The same fingerprints are carried forward in the results. Stage 9.8 found roughly 90% of scalar values in codes 127 and 128, zero rail components and zero constant/repeated adjacent scan blocks. Hardware sample rate, first-sample UTC and continuity remain unknown. The extra 6.203 seconds in the ten-minute note came from an analyst. Coordinate-based common shifts of +42.420 s and +6.231 s are conditional on spacecraft-position semantics, unknown header age and historical orbit accuracy. The RF-only M1/M2 fits use separate shifts of −60.000 s and +4.523 s. Both select a candidate at the 10 km height bound. The written sites (44.987777°, −93.234399° and 44.987374°, −93.231784°) lack independent survey and datum evidence. [Satellite audit](../../SATELLITE_DATA_AUDIT.md) · [Clock calibration](../../STAGE98_CLOCK_CALIBRATION.md)

Strict inputs are `docs/independent_iridium/assessment_v3/frequency_observations.jsonl` and `docs/stage96/ten_minute_recovery/frequency_observations.jsonl`. Full extractor inputs for estimator diagnostics are `docs/independent_iridium/run_v2/observations.jsonl` and `docs/stage96/ten_minute_recovery/observations.jsonl`. The existing screen requires protocol identity checks, frequency-consistency and autocorrelation checks, a unique channel hypothesis and no duplicate. Full row totals include rows outside that screen and cannot estimate a physical packet-loss fraction. No new IQ decoding was needed. [Results and input fingerprints](results.json)

## Satellite identification

The coordinate comparisons use decoded spacecraft positions from valid headers and the archived October 29–31 historical TLE catalog (1,021 records, 956 unique element pairs, 105 NORAD candidates). The existing association pipeline selected elements near the provisional recording midpoint, allowed future elements for retrospective analysis and searched ±60 s. Selected element hashes and epochs, same-plane alternatives and winning-orbit variants are archived. Coordinate residuals are on a 4 km quantization grid and the relative margins are descriptive. The coordinate comparison uses the available coordinate evidence and its ranking is retrospective. [Association inputs](../stage96_constellation/policy.json) · [Elements](../stage96_constellation/selected_elements.csv) · [Coordinate rankings](../stage96_constellation/candidate_rankings.csv)

The new RF comparison applies the same stationary candidate location and lag grid to every catalog satellite for each session. It uses the archived SGP4/ITRS state grids with spline interpolation, tests zero and six offsets spanning ±60 seconds plus the frozen RF lag, and ranks candidates visible throughout training by training RMS after a single constant estimated on training. The fit is carried to held-out packets unchanged. Raw RMS, counts below the geometric horizon and a linear-trend stress test are included in the JSON. Lag minima and RF ranks are conditional on the selected observer and a finite grid. Per-track minima are diagnostic and may use different lags. All five RF rankings change winner at some trial epochs. Rank gaps are score margins, with no probability-of-identification interpretation.

| Track | Prior NORAD and coordinate evidence points | Coordinate RMS vs runner-up | RF constant-only training RMS, best vs second visible | Decision |
|---|---|---|---|---|
| 5 min ID 67 | 43931 · 18 | 1.80 km vs 2,879.29 km (43070) | 43931 67.04 Hz vs 42961 4,111.22 Hz. Held out 84.30 vs 10,391.68 Hz. | Conditionally validated. Strong coordinate discrimination and held-out RF support at selected geometry. |
| 5 min ID 71 | 42809 · 1 | 2.07 km vs 331.91 km (24948) | 24948 1.63 Hz vs 42809 3.13 Hz. Two packets and no holdout. | **Unresolved.** 42809 remains the coordinate-favored hypothesis. RF ranking flips with epoch and a free line can interpolate two points. |
| 10 min ID 65 | 43925 · 9 | 1.84 km vs 127.53 km (43923) | 43925 5.29 Hz vs 43923 6.04 Hz. Held out 13.37 vs 104.04 Hz. | Conditionally validated. RF training margin is 0.75 Hz, and the ranking reverses at the frozen RF lag. Coordinates and held-out shape favor 43925. |
| 10 min ID 72 | 43927 · 4 | 1.55 km vs 126.68 km (56728) | 43927 52.54 Hz vs 56728 176.57 Hz. No holdout. | Conditionally validated from coordinates and in-sample RF. |
| 10 min ID 99 | 42962 · 4 | 1.77 km vs 887.41 km (43926) | 42962 129.94 Hz vs 56728 824.92 Hz. No holdout. | Conditionally validated from coordinates and in-sample RF. |

## Signed Doppler and sensitivity

Observed offset is extracted receive RF minus the nominal IRA channel, 1,626,270,833.333 Hz. This channel is a hypothesis from the upstream extraction and is distinct from the tuner setting. Predicted geometric offset is −(carrier/c) times line-of-sight range rate, in Hz with ECEF meters, m/s and c = 299,792,458 m/s. Closing motion produces positive signed Doppler. The independent vector calculation matches the existing model's exact SGP4/ITRS replay at the input epochs to 10⁻⁷ Hz. This checks software sign and units. Physical mixer-sign and carrier-reference traceability remain conditional on the capture chain and its extraction convention.

| Capture/model | Geometry training / holdout RMS, Hz | With fitted nuisance training / holdout RMS, Hz |
|---|---:|---:|
| Five min M0 | 26.114 / 19.841 | 8.712 / 15.697 |
| Five min M1, archived choice | 92.543 / 144.419 | 6.971 / **14.405** |
| Five min M2 | 450.436 / 41.976 | 6.930 / 10.391 |
| Ten min M0 | 304.326 / 289.228 | 14.828 / 68.224 |
| Ten min M1 | 317.919 / 57.726 | 12.430 / 97.161 |
| Ten min M2, archived choice | 405.549 / 82.168 | 6.764 / **21.834** |

Each geometry ablation freezes its corresponding archived solution, which was originally fitted with nuisance parameters. M0 has track constants, M1 adds one common slope and M2 uses per-track slopes. Training BIC selected M1/M2 before holdout evaluation. Chronological boundaries are 24/13 packets and 20/11 packets. Only ID 67 and ID 65 respectively appear in those holdouts. ID 65's constant-only test used a different lag from the M2 fit, so the 13.37 Hz result is a retrospective association diagnostic. The chosen M1 terms are +48.95/+240.87 Hz and +0.8847 Hz/s across IDs 67/71. M2 terms for 65/72/99 are −601.44/+452.51/+101.37 Hz and +2.317/−1.287/−2.473 Hz/s. Intercepts refer to the session training center. [Archived frequency model](../../STAGE98_FREQUENCY_CORRECTION.md)

Across the five tracks, +1 s epoch shifts change raw geometry by 15–219 Hz RMS. +0.01° latitude changes it by 2–37 Hz, +0.01° longitude by 2–10 Hz and +100 m height by 0.3–0.9 Hz. Hypothetical +1 km along satellite velocity changes it by 5–34 Hz, and +1 m/s in the same direction by 1–5 Hz. These perturbations measure local sensitivity under fixed assumptions. A +1 s epoch change followed by training-only nuisance refit raises held-out RMS to 27.88 and 26.14 Hz. A 10 Hz additive common bias is absorbed by the fitted constants. Moving the assumed transmit carrier by one 41.667 kHz channel changes absolute predicted RF by about that amount, yet changes held-out nuisance RMS by only ~0.09 Hz and ~0.00 Hz after intercept refit. The perturbation tests carrier sensitivity without reassigning decoded packets. Stage 9.8's ±2 ppm hypothetical shared LO/ADC scenarios likewise left held-out scores nearly unchanged after refitting. These responses show how geometry, epoch, transmit carrier, receiver error and extraction error can trade against fitted offsets and slopes. [Per-track sensitivity](results.json) · [Frequency correction](../../STAGE98_FREQUENCY_CORRECTION.md)

## Measurement uncertainty

| Component | Evidence and current limit |
|---|---|
| A. Random measurement noise | Per-track median conditional phase-fit sigma is 5.66–7.60 Hz. The estimator cross-checks show absolute AC-minus-phase up to 47.37 Hz and trim changes up to 42.35 Hz. This is conditional estimator precision and sensitivity. Unknown waveform, RF chain, screening, geometry and bias prevent identification of total independent packet variance. |
| B. Temporally correlated error | Elapsed-lag plots use irregular packet times. ID 65 has descriptive correlations +0.62 in 0–5 s (12 pairs) and +0.54 in 5–20 s (37 pairs). ID 67 has +0.15 and +0.23 in these bins. Pairs reuse packets, and drifts and fitted terms affect the correlations. |
| C. Common receiver error | There are zero cross-track pairs within 5 s in the five-minute data and six in the ten-minute data, all training pairs. The sparse overlap provides no held-out check or separable common receiver variance. |
| D. Satellite/model uncertainty | TLE/coordinate scores and state sensitivity characterize results under finite hypotheses. Absolute epoch, orbit prediction error and catalog association uncertainty have no calibrated probability distributions. Training-fit parameter uncertainty depends on geometry and residual assumptions. The prior iid fit covariances are conditional. |
| E. Unidentified systematics | Held-out mean residuals are −10.82 Hz and −18.74 Hz, with largest absolute residuals 34.96 and 37.60 Hz on IDs 67 and 65. These indicate model discrepancy. Sources remain confounded across receiver and transmitter bias, epoch/orbit, extraction and capture-chain effects. |

For a conditional predictive check, compare iid Gaussian residuals with a mixture of 25% independent variance and 75% exponential correlation at 2, 10, 30 or 90 s. Fit a separate scale under each shape on early residuals only. Select by training likelihood and score the full later-segment marginal Gaussian negative log likelihood per packet, with no holdout fit. The grid and mixture weights are diagnostic choices. ID 67 has enough early and late packets for this comparison. Its selected 2 s model scores 4.773 nats/packet on holdout versus 4.870 iid, after a training improvement of 0.004 nats/packet. The 90 s candidate scores 4.161 on holdout despite worse training likelihood. With one holdout, unknown mean-model discrepancy and training residuals from fitted geometry and nuisance terms, these scores do not establish a covariance kernel or independent variance component. ID 65 has only four training packets for a track with its own offset and slope, and the other three tracks have zero late packets. Total covariance, including cross-track blocks, remains unassigned.

Packet gaps are irregular. The largest per track is approximately 49, 4, 9, 143 and 100 s in table order. Gaps can arise from burst scheduling, reception, quality filtering or sample loss. Without counters or a continuous reference their source and loss rate are unresolved. The residual plots retain all strict packets, including the largest discrepancies. Phase-fit metadata support estimator comparisons, but the narrow single-channel selection, sparse tracks and confounded geometry provide no defensible frequency- or signal-quality-dependent variance law.

## Stationary replay readiness

All timestamps below are nominal seconds relative to their own recording. Absolute UTC confidence is low for every track. All track predictions rely on retrospective historical elements and a conditional epoch/observer. No track has an admitted covariance or validated independence assumption.

| Track | Usable packets and span, s | Geometry / fitted RMS train → holdout, Hz | Replay status |
|---|---|---|---|
| 5 min 67 → 43931 | 22 train + 13 holdout, 54.95–297.86 | Geometry 90.24 → 144.42. Fitted 7.26 → 14.41. | Conditional diagnostic replay. Weak evidence on correlation shape. Absolute timing and physical covariance unresolved. |
| 5 min 71 → 42809 hypothesis | 2 train, 15.89–20.21 | Geometry 114.90. Fitted 1.81. | Exploratory only. Identity unresolved, with no held-out prediction or covariance check. |
| 10 min 65 → 43925 | 4 train + 11 holdout, 486.38–552.79 | Geometry 22.82 → 82.17. Fitted 4.97 → 21.83. | Conditional diagnostic replay. Held-out bias, epoch sensitivity and correlated residuals block admission. |
| 10 min 72 → 43927 | 9 train, 4.15–199.37 | Geometry 558.64. Fitted 7.42. | In-sample diagnostic only. No held-out prediction or covariance check. |
| 10 min 99 → 42962 | 7 train, 132.05–262.63 | Geometry 261.47. Fitted 6.77. | In-sample diagnostic only. No held-out prediction or covariance check. |

An independent receiver frequency reference, verified sample-rate and first-sample UTC mapping, continuity evidence, credible emitter/model uncertainty and a defensible measurement covariance are missing. Independent surveyed antenna reference and a valid measurement admission process are prerequisites for a physical stationary positioning result. The October RF and November IMU sessions are separate. Family 1's synthetic results and oscillator-gating studies remain applicable as software diagnostics. [Family 1 EKF replay](../family1_ekf_validation/REPORT.md) · [Monte Carlo](../family1_monte_carlo/REPORT.md) · [Failure isolation](../family1_failure_isolation/REPORT.md)

## Requirement disposition

| Requirement | Disposition |
|---|---|
| Source paths, stored-byte evidence, extracted inputs, nominal settings and sample-index replay | Validated |
| Documented RF/time hypotheses, and existence of strict extracted packets | Validated |
| Actual carrier reference, mixer-sign traceability, actual sample rate, UTC and continuity of October captures | Unresolved |
| Catalog and RF shape comparisons with alternate IDs and numerical margins | Validated |
| Unique physical association for IDs 67, 65, 72, 99 | Conditionally validated within the available coordinate, orbit and epoch evidence |
| Physical association for ID 71 | Unresolved |
| Software units, Doppler sign, geometry-only and nuisance replay, train/holdout statistics and sensitivity calculations | Validated |
| Prediction as a session-specific held-out fixture for IDs 67 and 65 | Conditionally validated |
| Prediction outside those holdouts, independently calibrated Doppler, and attribution of the nuisance terms | Unresolved |
| Scatter, lag, outlier, gap, estimator and cross-track diagnostics, conditional train/holdout covariance comparison | Validated |
| Physical white, correlated, common receiver, orbit/association and unidentified systematic covariance components, plus a frequency/quality covariance law | Unresolved |
| Track readiness assessment and protection of production admission | Validated |
| Actual stationary EKF measurement replay and positioning accuracy | Unresolved |
| Independent SDR RF frequency/reference and absolute timing calibration tests | Deferred to Experiment C |

## Reproduction and artifacts

From the repository root run `python -B tools/validate_experiment_b.py` with NumPy, SciPy, Astropy, SGP4 and Matplotlib available. The run checks the historical TLE file at the location used by Stage 9.7, `C:/Users/vardh/Downloads/iridium_constellation_oct29_31_2026.txt`, against the archived state-grid hash. That file is an external replay dependency. The generated data contain packet IDs, sample indices, splits, trajectories, per-track tests, and the alternative-candidate scores. Run the suite using `$env:PYTHONPATH='src;.audit_dependencies'` and `python -B -m unittest discover -s tests`. The new tests cover signed Doppler, the holdout boundary, archive RMS reproduction, timestamps and the admission guard.

[Five-minute plots](five_minute_diagnostics.png) · [Ten-minute plots](ten_minute_diagnostics.png) · [Results](results.json) · [Baseline log](baseline_tests.txt) · [Final regression log](regression_tests.txt)
