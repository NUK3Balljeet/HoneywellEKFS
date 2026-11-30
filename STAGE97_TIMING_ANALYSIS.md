# Stage 9.7 — Timing analysis

**INCONCLUSIVE: actual sample rate and UTC were not independently measured.** The conversion available is nominal `t=n/2400000`, verified against every admitted Stage9.6 integration epoch (37 five-minute, 31 ten-minute). It cannot be reconstructed using an unknown actual rate. No timing sidecars, hardware first-sample timestamp, PPS association, dropped-sample accounting or measured sample-clock reference were recovered. See `docs/stage97_timing/capture_metadata_evidence.json` and the recursive Stage9.6 inventory.

Original local-minute notes imply 23:59 UTC October30 and 00:41 UTC October31 (Chicago daylight time). The archived `2026-10-31T00:41:06.203Z` is an analyst-chosen time, not acquisition evidence. ZIP/file dates and decoder `u-recording` tokens do not establish hardware UTC. Packet timing and orbit-derived offsets are distinct from receiver UTC calibration.

Decoded spacecraft coordinates are compared with existing SGP4/TEME-to-ITRS trajectories, independently per recording. Only headers through the RF training endpoint fit each timing model; remaining spacecraft headers are held out. Signed 4km coordinate quantization, unknown coordinate age and orbit error remain in residuals. Timing fits contain no receiver coordinates.

|session|model|shift_s|conditional_sample_rate_error_ppm|end_curvature_s|train_3D_RMS_km|heldout_3D_RMS_km|BIC|
|---|---|---|---|---|---|---|---|
|five_minute|constant_shift|42.42042256029869|0.0|0.0|1.8108494505632513|1.8881616195475999|545.938685650087|
|five_minute|affine_sample_clock|42.418810124996206|-10.210534251771552|0.0|1.810839582085949|1.889398178207128|549.6018222231513|
|five_minute|quadratic_timing_diagnostic|42.26833546448787|-2681.5929153911766|-0.7879472926468016|1.780607508388365|1.930872296403993|551.9521764689232|
|ten_minute|constant_shift|6.231308608596312|0.0|0.0|1.8399911824865942|2.0170897175914515|463.39836189408896|
|ten_minute|affine_sample_clock|6.377316066488968|599.3087783105093|0.0|1.6885138136204652|1.929971780292177|461.2246749692446|
|ten_minute|quadratic_timing_diagnostic|6.3461198990250836|276.5457971838247|-0.19775185167081288|1.6863294375938112|1.9552439402567647|464.6357451772341|

Five-minute affine timing barely changes fit and worsens penalized score; curvature worsens holdout. Ten-minute affine fitting modestly improves heldout coordinate RMS but implies ~599ppm, confounded with coordinate age/quantization/orbits; it is **not** an actual sample-rate measurement. Curvature offers no reliable generalization. No independent nonconstant clock drift is established.

For hypothetical `Fs_actual=Fs_nom*(1+ppm*1e-6)`, time is `t_nom/(1+ppm*1e-6)` and physical RF is `1625800000+(RF_nom-1625800000)*(1+ppm*1e-6)`. LO error is separate unless a shared reference is independently documented. ±100ppm changes nominal endpoint time by ~0.03/0.06s and IF-derived frequencies by up to ~49Hz. Free satellite constants absorb most constant frequency change.

In the selected-model conditional coordinate-time/250m ellipsoid-height scenarios, ±0.1s causes ~655m five-minute and 331–335m ten-minute horizontal movement. Local allocations of the entire 500m budget are therefore about **0.076s and 0.15s**, respectively. These depend on a hypothetical fixed height and a fitted time origin; they are neither sufficient clock specifications nor confidence bounds. Unknown height, alternate models and weak geometry change them. A sub-10ms independently verified first-sample target is a prudent next-experiment target with margin, not a demonstrated requirement or guarantee. Inspect all model-specific free/fixed-height budgets in `observability_and_timing_budget.json`.

Reproduce: `python -B tools/analyze_stage97_timing.py --output docs/stage97_timing_NEW`. Inputs and output paths must remain distinct; output directories are newly created. Plot: `docs/stage97_timing/timing_residuals.png`. Local finite-perturbation tables are under `docs/stage97_static_release/{session}/local_timing_perturbations.csv`.
