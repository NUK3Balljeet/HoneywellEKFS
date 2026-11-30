# Stage 9.7 — Static positioning

**500m requirement: NOT DEMONSTRATED. Unique, calibrated real position: INCONCLUSIVE.** These are numerical candidates, not defensible navigation fixes. No production EKF measurements are admitted. Existing EKF, SGP4/frames, coarse signed Doppler kernel and covariance implementation are reused without changes.

|session|model|latitude_deg|longitude_deg|height_m|UTC_shift_s|heldout_Hz|reference_distance_m|
|---|---|---|---|---|---|---|---|
|five_minute|M1|38.9352004187604|-93.91748313942028|9999.999999999998|-59.99999999999999|14.405263918523493|675653.5471030753|
|ten_minute|M2|44.91217485643236|-93.5178778985703|9999.999999999887|4.522920722705886|21.833815273832826|24114.470240364393|

Both primary candidates hit the +10km altitude bound; five-minute timing also hits −60s. Surface distances use the archived nominal reference only after freezing; its horizontal uncertainty and antenna ellipsoid height are unknown, so distances are not certified accuracy measurements. Altitude error and calibrated position uncertainty are unavailable. Lower Doppler RMS is not position accuracy.

Five-minute uses 24 training/13 heldout packets (IDs67:35,71:2); ten-minute uses20/11 (65:15,72:9,99:7). The ten-minute holdout contains only late ID65; it is a chronological extrapolation test, not validation of all transmitters at late times. Sessions retain separate position, UTC and frequency models. Catalog associations are inherited from packet-spacecraft-coordinate matching (67→43931,71→42809;65→43925,72→43927,99→42962), conditional on the supplied catalog/time envelope. No receiver truth or RF-based identity tuning is used.

M0/M1 replay frozen Stage9.6 194-start solutions with exact orbit verification; unchanged optimizations are not rebuilt. M2 runs194 starts per session:144 equal-area globe/time seeds plus50 training-only beam-derived seeds. Ground beam coordinates seed searches but impose no site constraint. No known receiver coordinate initializes or selects any primary result. Training-only BIC selects the family. `blind_results.json` is frozen and SHA256 recorded before reading reference notes; postprocessing verifies it remains unchanged. Completed five-minute M2 checkpoints were reused after a CSV export failure, with predictions/penalties replayed and checkpoint provenance recorded.

Generic primary height bounds −1000 to10000m and UTC±60s are search envelopes, not measured priors. The archived approximate terrain figure (~250m; analyst mentions Google253m) provides neither an ellipsoid datum nor antenna phase-centre offset. Thus0/250/500m fixed ellipsoid heights are explicitly hypothetical sensitivity experiments, not justified survey constraints. Coordinate-derived UTC is also conditional, even when held fixed.

|session|model|rank|position_singular_values_Hz_per_km|
|---|---|---|---|
|five_minute|M0|6/6|[13.70213761625411, 0.06416424501904329, 0.0004449070502367933]|
|five_minute|M1|6/7|[10.637084968389358, 0.03137958192263721, 2.3114951385370152e-05]|
|five_minute|M2|7/8|[10.309374683509226, 0.023953437294640147, 8.86108021618231e-06]|
|ten_minute|M0|7/7|[9.859845977032021, 3.988472668943712, 0.012459369819698083]|
|ten_minute|M1|8/8|[4.093943287449187, 1.455609603059004, 0.004228447686277235]|
|ten_minute|M2|10/10|[1.2442213428760804, 1.1528006228672638, 0.00356109243156217]|

Ranks use parameter scaling and relative threshold1e−7 as stored with the diagnostics. Position singular values project transmitter/intercept/trend and UTC nuisance columns out of the ECEF position Jacobian; full rank alone does not establish useful accuracy. Strongly unequal/weak singular values, altitude bounds and solution changes show practical ambiguity. Adding independent satellite trends removes more position information. Five-minute near-coplanar geometry and only two ID71 observations remain particularly weak; ten-minute temporal separation limits common-clock discrimination.

Every selected family is re-fit under coordinate-time±1/0.1s, fixed height0/250/500m, combined fixed time/height, ±10/100ppm coupled Fs/IF changes, alternative ML/AC estimators and hypothetical common correlated-frequency noise. These diagnostic searches start from five diverse existing candidate/beam seeds; only primary model-family searches are global194-start experiments. `sensitivity.csv`, local timing tables and post-freeze evaluation include every scenario, without selecting by reference error. No scenario supplies independent height, UTC or oscillator evidence.

Plots: `docs/stage97_static_release/clock_model_observability.png`, `frequency_residuals.png`, and `docs/stage97_frequency/constraint_sensitivity.png`. Full sensitivity coordinates, clock estimates, holdouts, source hashes and exact SGP4-vs-spline errors (<0.0001Hz for primary fits) are exportable in CSV/JSON. Calibrated confidence ellipses are deliberately unavailable: physical R, clock priors and independently verified timing/height are missing. Dominant uncertainties cannot be uniquely apportioned between receiver, transmitter, extraction and geometry from these data alone.

Reproduce: first run timing analysis, then `python -B tools/run_stage97_static.py --output docs/stage97_static_NEW`; optional `--resume docs/stage97_static_release` replays complete M2 checkpoints. Then run frequency postprocessing and `python -B tools/summarize_stage97.py`. Scripts use existing frozen Stage9.6 orbit caches, strict extracted observations and original Downloads historical constellation file; see existing provenance manifests. Original IQ is neither copied nor rewritten. Regression: `python -B -c "import sys,unittest; sys.path[:0]=['.audit_dependencies','src','tools']; r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('tests')); sys.exit(not r.wasSuccessful())"` (recorded log under `docs/stage97_frequency`).

Validation: **408 tests passed**, including ten new Stage9.7 checks. The first unconfigured discovery lacked the local SciPy path; the configured full-suite log is `docs/stage97_frequency/regression_tests_configured.txt`. Position sensitivity map: `docs/stage97_frequency_release/position_sensitivity.png`.
