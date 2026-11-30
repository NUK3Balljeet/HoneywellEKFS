# Stage 9.8 — Clock and continuity analysis

**Actual Fs, first-sample UTC, dropped-sample count and independently calibrated clock drift remain unavailable.** Confirming a TCXO model does not supply these measurements.

Both recordings were read completely without copying or changing them. The scan uses1Mi complex-sample blocks, and exports mean I/Q, power, ADC rail fraction, boundary jumps and constant/repeated-block indicators.

|Session|Bytes|Complex samples|Duration at nominal2.4MS/s|Constant blocks|Repeated adjacent blocks|Rail components|
|---|---:|---:|---:|---:|---:|---:|
|Five-minute|1,440,000,000|720,000,000|300s|0|0|0|
|Ten-minute|2,880,000,000|1,440,000,000|600s|0|0|0|

SHA256 values are `d83e4c53ecc22b7cf01d401c806841eb5ecbd55bc036f38d00ad462dad91add1` and `48ff29015620003be79ddeab95d328bec38853bbff1a7c4bfcd6d95f4e85e6ae`. Valid lengths and ordinary noise statistics do **not** prove continuity: arbitrary sample removal can preserve them. No counters, overflow log, known continuous pilot or calibrated periodic marker accompanies these RF files. Buffer-boundary jumps in random IQ are not independently identifiable loss events. No gaps were repaired or inserted.

The verified available conversion is `t_nominal=n/2400000`. With measured scale `k=Fs_actual/Fs_nominal`, elapsed time is `t_nominal/k`. One positive ppm shortens actual elapsed time by about0.3ms over300s or0.6ms over600s. Neither expression supplies UTC without an independently measured origin and bounded pipeline/marker latency. PC start time, file modification time, ZIP export date and USB callback time are not first-sample UTC.

The approximate local-minute notes imply2026-10-30T23:59Z and2026-10-31T00:41Z. The note `2026-10-31T00:41:06.203Z` is an analyst-selected time. IRA spacecraft coordinates support the **conditional** Stage9.7 shifts +42.420423s/+6.231309s against existing historical SGP4/ITRS trajectories. Constant-shift heldout coordinate RMS is1.888/2.017km. Those signed4km-grid coordinates have unknown age, and no independently calibrated coordinate timestamp. They cannot establish TCXO ppm or UTC to milliseconds.

Stage9.7 affine fits imply approximately−10.21/+599.31ppm; the latter is far outside the product's nominal TCXO description. This is evidence against interpreting that orbit fit as a hardware clock calibration, not a measurement that the actual unit violates its specification. Satellite coordinate age, quantization, element error and satellite/session geometry remain confounded. Quadratic timing did not improve heldout performance reliably.

A new training-only diagnostic compares constant, linear and single-step models of spacecraft-coordinate residuals projected along satellite velocity. Five-minute BIC prefers constant (heldout0.145s). Ten-minute BIC prefers a−0.254s step somewhere in the177.8–262.6s coordinate gap, represented by its midpoint220.20s; heldout RMS0.157s versus0.176s constant and0.157s linear. The sparse gap does not locate an event at220.20s. This is not a verified USB discontinuity; coordinate quantization/age and orbit errors can cause the pattern, and the negative step does not identify missing samples. No timing correction is admitted from it. All searched candidates and penalties are retained in `docs/stage98/coordinate_clock_step_diagnostics.json`.

The earlier conditional fixed-height numerical experiments move position ~655m/~333m per0.1s. Their500m single-error UTC allocations (~76/150ms) depend on the candidate/model/height and do not constitute sufficient timing requirements. Targeting independently validated≤10ms first-sample uncertainty for the next experiment leaves margin, but must be validated with frequency/geometry/height errors included. Native V3 lacks that guarantee; a recorded UTC-coded RF marker with calibrated path delay is a possible external solution.

The reusable `fit_anchors` function and `anchors` command in `tools/rtlsdr_v3_calibration.py` fit elapsed-reference-time versus sample index, retaining residuals and conditional covariance. They never promote host callback times or supplied labels to verified UTC. Absolute origin and marker latency must be independently established. See the experiment report for input schema and operator steps.
