# Real Doppler readiness — Stage 9.2

**Zero observations are eligible for the existing Doppler measurement contract.** The new result is independently extracted real RF with decoded protocol identity on a useful subset; absolute satellite-associated Doppler still requires evidence listed below. Existing EKF admission checks and the 17-state model were preserved.

## Evidence and missing-evidence checklist

| Requirement | Current evidence | Needed before admission |
|---|---|---|
| Original RF and uniqueness | Full original IQ hash; sample-index intervals, raw-window hashes; 41 unique validated ring-alert packets | Preserve capture-level and burst-level uniqueness through any adapter |
| Frequency extraction | 394 primary-consistent tones; 39 also decoded; 37 pass all estimator comparisons | Calibrate estimator uncertainty, bias and rejection thresholds on independent evidence |
| Satellite identity | Header BCH/parity validates protocol ID 67 or 71 | Dated, independently supported protocol-ID-to-NORAD mapping; no assumed ID+100 conversion |
| Nominal carrier | Ring-alert decoding supports simplex channel 7 | Preserve exact nominal channel and RF/IQ sign calibration; other tones remain ambiguous |
| UTC | Sample indices and documented-rate relative times; local minute hypothesis | Independent UTC start evidence, seconds/convention, timestamp latency and clock accuracy |
| Orbit | Tested SGP4 implementation already exists | Authentic applicable October TLEs, provenance, EOP/leap policy and age validation |
| Total frequency covariance | Conditional phase and estimator-consistency diagnostics | Receiver LO/sample-clock calibration, temporal/shared covariance and transmitter contribution |
| Nuisance coupling | Capture grouping key retained | Defensible receiver common-clock and per-transmitter offset/drift priors and observability treatment |
| Historical reproduction | 43/48 post-extraction reference matches, 16.5736 Hz discrepancy RMS | Original TLE/configuration, exact selection mask, units and objective/lag convention |

Machine-readable records are `docs/independent_iridium/assessment_v3/frequency_observations.jsonl`; full extraction details and raw demodulated bits are in `run_v2/observations.jsonl`. `assessment_v3/admission_status.json` gives explicit per-candidate rejection reasons. Schema versions, script hash, capture hash, sample intervals, integration epochs and estimator diagnostics support reproducibility. NORAD, absolute UTC and calibrated total frequency sigma are deliberately absent, with `navigation_admissible=false`. These are candidate records, not certified production `Measurement` objects. `tools/assess_independent_iridium.py:19` rejects missing evidence, invalid uncertainty and duplicates and always marks this dataset uncertified; filling truthy placeholders cannot admit it.

## Concrete path into the existing software

1. Obtain authentic October elements and their provenance using `HISTORICAL_TLE_RECOVERY.md`. Independently verify whether protocol 67 is NORAD 43931 at reception. Use decoded header bits and dated external mapping; decoded beam/footprint coordinates and a visual pass resemblance are insufficient.
2. Recover recording UTC seconds, hardware time/capture notes or another independent recorded timestamp. Validate I/Q frequency polarity, actual sample rate, LO offset/drift and their common-reference relationship. Quantify remaining UTC and integration timing uncertainty. A fitted capture start remains a fitted nuisance, not independent timing evidence.
3. Reprocess frozen sample intervals with calibrated frequency error bounds and a justified estimator acceptance policy. Keep the two additional autocorrelation failures visible. Model covariance across observations sharing the same receiver clock and across bursts from a transmitter. Do not treat 9 Hz historical fit RMS or the 16.57 Hz figure discrepancy as covariance.
4. Create a versioned adapter only after this evidence is complete. Map an immutable admitted record to existing `CarrierAssignment` (`src/honeywell_nav/orbits/propagation.py:53`), `OrbitPropagator` (line 74), `SatelliteState` (`src/honeywell_nav/doppler.py:28`) and `prepare_batch` (line 149), preserving units, signed frequency definition, acquisition epochs, provenance and full covariance. Exercise the existing validation contract; do not bypass it in `Honeywell_Final_EKF.py`.
5. Use the existing predicted Doppler convention, with SI relative velocities and line-of-sight range rate: approaching motion gives positive received-minus-nominal frequency. Preserve receiver and transmitter oscillator ambiguity. Fit a clearly defined common frequency correction and, only when independently constrained, timing correction on a predeclared training subset. Declare lag sign algebraically (for example prediction evaluated at observation time plus delta), nuisance priors, objective, masks and units. Report parameter uncertainty and held-out residuals separately. No such fit was performed this stage.
6. Use the existing coarse Doppler initializer only with admitted measurements and nuisance handling. Propagate initializer covariance and shared nuisance correlations through the existing initialization-to-EKF handoff; do not replace it with historical fit residual variance. Add contract tests using authenticated observations once available. No EKF changes or adapter that pretends current candidates are admitted were made.

## Scope and regression outcome

The detector and protocol decoder independently processed original IQ; the historical figure was read only during subsequent comparison. No new orbit curve or measured-versus-orbital-prediction plot is justified yet. Training/withheld orbital RMS, frequency correction and fitted time lag remain null in `assessment_v3/summary.json`.

The full suite passed **352 tests in 24.905 seconds**, including 21 new focused tests in `tests/test_independent_iridium.py`. Real fixtures retain original-IQ provenance under `tests/data/independent_iridium/`; synthetic estimator unit inputs are not navigation measurements. Original folders, ZIP archives and recordings were only read. COM8 and firmware were not accessed. The navigation source was not edited.
