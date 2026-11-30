# Stage 9.3 — independent real Iridium RF versus historical SGP4

The independently extracted protocol-ID-67 frequencies closely follow the NORAD 43931 SGP4 Doppler shape **after fitting a roughly 42.35-second shift to the provisional recording epoch**. On a fixed alternating split, training RMS is **12.72 Hz** and held-out RMS is **6.65 Hz**. A chronological holdout gives **10.91 Hz**. At the unshifted 23:59:00 UTC hypothesis, a constant frequency correction alone leaves approximately **3.8 kHz** RMS error.

This is strong conditional evidence for the proposed association and timeline, not independent verification of either. No observation was admitted to the EKF. No navigation source, original TLE file or radio measurement was modified.

## Inputs and provenance

The original file was located at `C:\Users\vardh\Downloads\norad_43931_oct29_31_2026.txt` and read in place. Its SHA-256 is:

```text
f4aa2fe91736ad90e5af51ef5649115adc533aacef9422df9847fff58a540e7f
```

The user confirms a direct **Space-Track GP_HISTORY** download. Provider provenance is therefore user-attested; retrieval UTC and original request URL were not supplied. This stage did not independently download or authenticate the export. The original TLE set used by last year's team remains unknown. `docs/real_iridium_orbit_comparison/tle_validation.json` records strict validation; `provenance.json` records provenance and preservation.

The existing strict parser accepted all **10** two-line element sets: NORAD 43931, October 29–31, 2026, valid element syntax/checksums and distinct epochs. Selection used `select_tle` followed by the existing propagator's three-day maximum element-age policy, with future TLEs disabled. The latest preceding set is:

```text
1 43931U 19002K   26303.92452387  .00000029  00000-0  31386-5 0  9993
2 43931  86.3921 296.8596 0002254  94.7549 265.3904 14.34217783408413
```

Epoch: **2026-10-30T22:11:18.862368Z**. Age at provisional capture start: **0.0747816856 days**, about 1 h 47 min 41 s. Element-pair hash: `0938cf4835162f48578689ef5155ee7d342797d9f756e1cc3e9d85d5bf84aebd`. The same set is retained through the capture and timing exploration; no selection by best residual occurs.

Frequency inputs are frozen Stage 9.2 `docs/independent_iridium/assessment_v3/frequency_observations.jsonl`, SHA-256 `3c7fb14d66dc051c4a523760e193927cbb19258926b41264badaec5b01e3dcaf`. The primary comparison uses all **35 protocol-ID-67 packets** passing the existing primary frequency screen and autocorrelation crosscheck. The two additional ID-67 packets failing that crosscheck are included only in a selection sensitivity table. The historical 48 figure points and fitted curve are not read by the Stage 9.3 script.

## Epoch, receiver and propagation

Each integration midpoint is reconstructed from original complex-sample index divided by the documented **2,400,000 samples/s**, added to provisional **2026-10-30T23:59:00Z**. The underlying record has 720,000,000 complex samples, nominal duration 300 s. Capture start, actual sample clock and RF oscillator calibration remain unverified. The approximately 18:59 Minneapolis recording note supports the date/minute hypothesis, not precise seconds. The fitted start discussed below falls within that local minute, but this agreement does not independently date the samples.

Receiver latitude **44.987777 degrees**, longitude **−93.234399 degrees**, come from recovered notes. Horizontal uncertainty is unknown; decimal digits are not an accuracy claim. No defensible receiver height was recovered. Baseline height **0 m WGS84 ellipsoidal** is an explicit computational hypothesis, not a measured Minneapolis elevation or mean-sea-level conversion. Height and horizontal sensitivity are evaluated separately below. Receiver velocity is assumed zero in ECEF; no measured platform-motion record was available.

The script calls the existing `OrbitPropagator`: WGS72 SGP4, SI TEME position/velocity, and existing archived-EOP TEME-to-ITRS/ECEF transformation including the frame-rotation velocity term. It does not implement another orbit propagator. Existing archived leap seconds and EOP files are used with auto-download disabled. **EOP at these epochs is predictive**; the established explicit `allow_predictive_eop=True` diagnostic option is used and recorded, not silently accepted as final Earth orientation. EOP and leap hashes, UTC, element ages and ECEF states are retained in numerical outputs.

For a stationary ECEF receiver, the calculation is:

```text
u = (r_satellite - r_receiver) / ||r_satellite - r_receiver||
range_rate = u dot v_satellite_ecef                 [m/s]
predicted_Doppler = -nominal_carrier * range_rate / c [Hz]
observed_offset = received_RF - nominal_carrier     [Hz]
```

Channel 7 nominal carrier is **1,626,270,833.3333333 Hz**, supported by ring-alert decoding and the Stage 9.2 channel-allocation evidence. Approaching motion gives positive Doppler. Observed offset retains receiver LO, sample clock and transmitter oscillator contributions. No separate receiver/transmitter calibration is inferred from a common fitted offset.

## Fit objective and held-out results

The primary split is fixed by chronological packet index: even indices train (**18 packets**), odd indices held out (**17 packets**). No orbital residual mask or clipping is applied. For each candidate shift delta, a single offset b is estimated from training points only:

```text
model_i(delta,b) = SGP4_Doppler(provisional_UTC_i + delta) + b
b(delta) = mean_training(observed_offset_i - SGP4_Doppler_i(delta))
objective(delta) = mean_training((observed_offset_i - model_i(delta,b(delta)))**2)
```

Weights are equal because no calibrated total covariance exists. A ±60 s exploratory range covers both rounding and truncation interpretations of the local-minute note; it is not a prior confidence bound. One-second orbital grid predictions and cubic interpolation locate the training minimum; all final fitted predictions are recomputed by exact SGP4/frame calls. Maximum interpolation discrepancy at those epochs is **0.000093 Hz**. Held-out values do not affect either fitted parameter.

| Model | Frequency correction b | Time shift delta | Training RMS | Held-out RMS |
|---|---:|---:|---:|---:|
| Provisional UTC, offset fitted | −7,540.357 Hz | 0 s | 3,891.59 Hz | 3,766.27 Hz |
| Provisional UTC −0.1 s, offset fitted | −7,555.905 Hz | −0.1 s | 3,900.10 Hz | 3,774.50 Hz |
| Both nuisance parameters fitted on alternating training set | **−6.995 Hz** | **+42.353808 s** | **12.719 Hz** | **6.649 Hz** |
| First 23 packets train, last 12 held out | −8.489 Hz | +42.339689 s | 9.940 Hz | **10.913 Hz** |

Uncorrected, zero-lag all-point RMS is **8,496.22 Hz**. All-point RMS under the alternating-training fit is **10.231 Hz**; this includes training data and must not be presented as a withheld result. The chronological split was added as a sensitivity analysis after the primary result, not selected for its score. Its training ends at relative 267.621 s and holdout begins at 268.881 s; it tests late extrapolation, not another pass or independent receiver.

Positive delta means evaluating the prediction **later** than the provisional observation UTC. The fit therefore implies a conditional capture start of **2026-10-30T23:59:42.353808Z**, with the final sample near 00:04:42 UTC on October 31. It does not establish that start independently. Orbital timing/along-track error, receiver geometry, clock effects and identity assumptions can contribute to the fitted parameters.

An iid local-linear diagnostic gives offset standard error **7.33 Hz**, timing standard error **0.0337 s** and parameter correlation **+0.901**. These are conditional on the selected orbit, receiver, sample rate, identity and iid residual model; they are **not calibrated confidence bounds**. Shared clock, extraction correlations and orbital/position error are omitted. No claim of 34 ms absolute UTC accuracy is made.

## Sensitivities

Numerical tables retain individual cases; the following summarize their scale.

| Change | Conditional result |
|---|---|
| Timing +42.0 s | Training/held-out RMS 35.78/31.88 Hz after offset fit |
| Timing +43.0 s | 62.35/60.52 Hz after offset fit |
| Six preceding October TLEs, timing fixed at primary fit | Prediction changes 0–3.55 Hz RMS; offset refits span −10.21 to −7.00 Hz; held-out RMS 6.50–6.73 Hz |
| Receiver north ±100 m, lag fixed | Prediction changes about 3.35 Hz RMS |
| Receiver east ±100 m, lag fixed | About 0.50 Hz RMS |
| Receiver height ±100 m, lag fixed | About 0.88 Hz RMS |
| Receiver ellipsoid height +300 m, lag fixed | About 2.65 Hz RMS; held-out RMS 6.75 Hz after offset refit |
| Perturb fitted common offset ±10 Hz, lag fixed | Held-out RMS 11.39–12.60 Hz |
| Perturb fitted common offset ±100 Hz | Held-out RMS about 99.5–100.9 Hz |
| Include both ID-67 autocorrelation failures | 37 packets; demeaned all-point RMS 11.53 Hz at primary lag, versus 10.23 Hz for strict subset |
| Treat two ID-71 packets as NORAD 43931 at primary lag | Requires approximately −67.7 kHz offset; demeaned two-point RMS 23.49 Hz |

Position changes are scenarios, not estimated position uncertainty. Neighbor comparisons use only the six sets preceding the earliest explored epoch and within the three-day policy; four later sets are inventoried but not used. Their small spread is an element-consistency diagnostic, not an orbit-error covariance. Offset refits in the neighboring-orbit and position tables use the original training indices; timing remains fixed to isolate the perturbation.

The two ID-71 points provide too few observations to rule out arbitrary oscillator/time hypotheses. The ID-67 fit supports a candidate association but is not a dated protocol-to-NORAD mapping or a search over every possible satellite. A common oscillator shift is exactly degenerate with b; the data do not identify receiver and transmitter components individually. Oscillator drift was not fitted. At 300 s, sample-rate errors of 1/10/100 ppm would shift reconstructed time by 0.3/3/30 ms; actual sample-clock error is unknown. Static receiver and transmitter nuisance assumptions therefore remain material.

## Historical figure comparison

The previous report's **9 Hz RMS**, **−7 Hz offset** and **−0.1 s lag** remain historical claims for a different 48-point selection and an unknown exact TLE/UTC anchor/objective. Our −6.995 Hz fitted offset is numerically close, and the 6.65 Hz alternating held-out and 10.91 Hz chronological held-out errors are of comparable scale. That does not reproduce the original computation. The 42.35 s fitted shift is relative to our provisional whole-minute anchor; it cannot be equated to or subtracted from their −0.1 s lag without their original epoch and lag convention. Neither historical 9 Hz nor the new residual RMS is a measurement uncertainty.

## Reproduction and artifacts

Final results are under `docs/real_iridium_orbit_comparison/run_v2/`. `run_v1/` is preliminary and predates the user's source-provenance clarification and chronological analysis.

```powershell
$env:PYTHONPATH = "$PWD\.audit_dependencies;$PWD\src"
python -B tools/compare_real_iridium_orbit.py --tle C:/Users/vardh/Downloads/norad_43931_oct29_31_2026.txt --output docs/real_iridium_orbit_comparison/repeat_run
python -B -m unittest discover -s tests -v
```

Output directories must be fresh; existing results are not overwritten. The script records its hash and the frozen RF input hash. The original TLE hash is verified again after processing.

- `summary.json`: policies, hashes, fit parameters, uncertainty caveats and both splits.
- `observations.csv`: unique observation ID, provisional UTC, relative time, split, observed offset, exact predictions and independently checkable residuals.
- `prediction_states.csv`: fitted prediction UTC, SI ECEF state, Doppler and TLE age.
- `tle_inventory.csv`, `neighbor_tles.csv`: all ten epochs and preceding-set sensitivity.
- `timing_profile.csv`, `oscillator_sensitivity.csv`, `receiver_sensitivity.csv`, `identity_selection_sensitivity.csv`: numerical scenarios.
- `comparison.png`, `timing_profile.png`: reproducible plots, visually checked.

Eight focused regression tests cover Doppler sign, held-out exclusion from offset estimation, independently recomputed real residuals, strict selection/checksum, exact existing SGP4/frame replay, frozen RF selection, interpolation accuracy and continued admission refusal. **All 360 regression tests passed in 24.572 seconds.** Full results are recorded in `docs/real_iridium_orbit_comparison/regression_tests.txt`. Preservation checks reconfirmed hashes for all 80 previously inventoried original files/archives, the supplied TLE, and the frozen Stage 9.2 deliverables; see `preservation.json`.

## Readiness decision

The real frequencies follow the candidate historical orbit's Doppler shape to roughly ten Hz after explicit nuisance fitting. This resolves the previous inability to calculate an October orbital prediction, while leaving precise UTC, independently dated NORAD association, receiver height/location accuracy, calibrated frequency covariance, shared oscillator correlations and transmitter nuisance priors unresolved. Predictive EOP and unquantified TLE orbit error are also recorded. All observations remain `navigation_admissible=false`; the existing 17-state ES-EKF and its validation requirements are unchanged.
