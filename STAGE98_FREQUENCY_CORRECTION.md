# Stage 9.8 — Frequency correction and remaining ambiguity

**No independent reference measurement was recovered for October. The only independently justified applied correction is identity.** No receiver ppm, LO offset or temperature curve was invented. Product stability descriptions are not per-recording correction coefficients.

The exact existing SGP4/signed-Doppler predictions and training-only linear nuisance estimates were replayed for all Stage9.7 models; chronological splits and masks were unchanged. Values below are identical before/after admissible correction.

|Session|Model|Training RMS Hz|Heldout RMS Hz|Training BIC|
|---|---|---:|---:|---:|
|Five-minute|M0 satellite constants|8.712|15.697|122.97|
|Five-minute|M1 + common trend|6.971|14.405|115.45|
|Five-minute|M2 satellite trends|6.930|10.391|118.35|
|Ten-minute|M0|14.828|68.224|128.83|
|Ten-minute|M1|12.430|97.161|124.77|
|Ten-minute|M2|6.764|21.834|106.42|

Receiver constant and unrestricted transmitter constants share an exact gauge: a common change of all transmitter offsets can cancel a receiver change. M0 estimates combined offsets only. Common drift can also include transmitter behavior, time errors and extraction bias. M2 improves ten-minute validation but consumes position information; it does not independently identify transmitter drift. Five-minute M1 remains the training-BIC choice even though M2 has lower heldout error. BIC/AICc assume an iid likelihood for diagnostic comparison, not calibrated model probabilities.

The existing phase/ML/autocorrelation and trimming comparisons remain important: AC-minus-phase reaches47Hz; trim changes reach42Hz; conditional phase sigmas ~6Hz do not include these biases or clock/orbit errors. No known frequency reference in the packets distinguishes estimator bias from oscillator error. The sparse, irregular data do not calibrate common-error covariance: zero/fewer than ten close cross-satellite pairs were available. Existing conditional noise and random-walk sensitivity cases remain hypothetical. No receiver temperature data justify a thermal correction.

The full-byte audit also finds ~90% of stored scalar components in just codes127/128. Poor stored dynamic-range use or requantization is an additional capture-chain issue to investigate, despite no rail clipping. Its separate frequency-bias contribution is not identifiable from these files; reference-tone tests must compare gain, float-to-byte scaling and estimator behavior before assigning it to hardware.

The new shared-clock sensitivity assumes, explicitly, that ADC rate and RF LO scale together by `k=1+ppm*1e-6`, with unchanged acquisition correction settings. Thus `t=t_nom/k`, `RF=k*RF_nom`. This complements Stage9.7's IF-only scaling with a separate unknown LO. At assumed±0.5/1/2ppm, selected-model local refits change heldout RMS only14.4039–14.4067Hz and21.8291–21.8383Hz. Positions move only metres to tens of metres around their frozen candidates. Free satellite intercepts absorb most of the large common RF shift. These are local hypothetical sensitivities, not calibrated corrections or new global solutions. They cannot rescue a24km/676km error.

## Reusable independent-reference method

`tools/rtlsdr_v3_calibration.py` fits

`reference_RF - nominal_center = k * measured_nominal_IF + L0 + L1*(nominal_elapsed-t0)`.

Two distinct simultaneous independently known tones separate effective sample scaling from LO offset; one fixed tone is rank deficient if LO and sample scaling are both free. References at multiple epochs identify effective LO drift. The constant-k/linear-LO model must pass chronological and independent repeat-capture tests before transfer; a real varying sample clock needs marker-based timing or a justified integrated clock model, not this constant-rate assumption.

The tool requires declared traceability, capture hash, continuity evidence, positive total frequency uncertainty and chronological train/validation labels. It accepts a full measurement covariance to retain shared reference errors. It does not estimate unknown systematic uncertainty from fitted RMS. Outputs include conditional parameter covariance, offset, drift, sample scale and heldout residuals, with `validated_for_navigation=false`.

`apply_reference` returns corrected elapsed times, corrected RF and shared frequency calibration covariance. It rejects capture-hash mismatch and time extrapolation. `joint_calibration_covariance` retains induced time/frequency correlation. These exclude estimator noise, absolute UTC-origin uncertainty, marker/path delay uncertainty and model discrepancy, which must be added independently. A different capture requires documented transfer/validation; the guarded application function intentionally does not silently transfer calibration across captures.

`tones` reuses the existing phase-slope estimator on filtered, identified CW windows. It writes **blank total sigma and UNASSIGNED split**, preventing conditional estimator sigma being silently treated as total uncertainty. Narrowband filtering also induces correlation. Populate a defensible total covariance and freeze splits before fitting. Never use satellite Doppler at known receiver coordinates as a traceable RF reference and call the result blind calibration.

Outputs: `docs/stage98/correction_comparison.csv`, `shared_clock_sensitivity.csv`, `recomputed_observability.json`, and `IQ_and_clock_sensitivity.png`. Synthetic regression fixtures demonstrate algorithm correctness only; no file is labeled a measured October calibration.
