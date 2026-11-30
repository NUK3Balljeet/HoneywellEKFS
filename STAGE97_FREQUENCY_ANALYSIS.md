# Stage 9.7 — Frequency analysis

**Frequency nuisance fitting improves residuals but does not calibrate receiver or transmitters.** We preserve the real signed Doppler model and decoded nominal channel. M0 has one combined intercept per satellite; M1 adds one common linear trend; M2 adds individual satellite trends. A separate receiver constant and all transmitter constants have an exact gauge freedom, so receiver offset is unavailable. M1's common trend can include receiver, transmitter, timing and estimator errors. M2 trends do not prove transmitter drift.

|session|model|train_RMS_hz|heldout_RMS_hz|k|BIC|AICc|selected_by_training_BIC|
|---|---|---|---|---|---|---|---|
|five_minute|M0|8.711994375065817|15.69746352437944|6|122.9739749880347|120.84682847653525|False|
|five_minute|M1|6.970804315713265|14.405263918523493|7|115.44945764195239|114.20308082951676|True|
|five_minute|M2|6.929997323779927|10.39098746217357|8|118.3456858468011|118.52125520401754|False|
|ten_minute|M0|14.827946190241864|68.22393166800364|7|128.8306737982204|131.1938812166758|False|
|ten_minute|M1|12.429781381686203|97.16131128132416|8|124.76968349207095|129.89473439454812|False|
|ten_minute|M2|6.764285825147241|21.833815273832826|10|106.42358582661475|120.9107075355193|True|

Selection uses training BIC alone; holdout performance does not choose the model. BIC/AICc are diagnostic iid Gaussian unknown-variance scores; dependence and active bounds preclude formal model probabilities. Five-minute M2 improves holdout but loses training BIC after its extra parameter penalty. Ten-minute M2 improves both scores and holdout, yet still has 21.83Hz heldout error and a bound-seeking position. More flexibility consumes position information.

Conditional phase-fit sigma medians are 5.66/6.40Hz. ML-minus-phase maximum absolute differences are 1.67/2.94Hz; autocorrelation-minus-phase maxima are 47.37/46.79Hz. Maximum trimming disagreements reach 42.35/42.12Hz. Estimators use the same waveform and are not independent validation. Conditional fit sigma excludes total RF bias, time, LO, orbit and transmitter errors; a calibrated total covariance is unavailable. All Stage9.6 admission masks and packet warnings remain preserved; no new exclusions improve this result.

A hypothetical ±41666.67Hz physical carrier change, with frequency constants refit at frozen positions, changes geometric Doppler by at most 0.886/0.622Hz. This tests carrier scaling, not alternative packet channel classification. Large constant shifts can hide in free offsets and cannot identify a channel by residual minimization. Shared sample-clock time/IF corrections are tested jointly at ±10 and ±100ppm. Unknown tuner LO coupling is not asserted.

Irregular successive residual correlations are exported per satellite, but fitting itself induces dependence. There are zero five-minute and only six ten-minute cross-satellite pairs within five seconds (descriptive correlation 0.346); these cannot calibrate common receiver noise. Hypothetical 10Hz white errors plus common frequency random walks of 0.1/1Hz/sqrt(s) use existing covariance code only as sensitivity cases. They are not measured noise specifications.

No concurrent SDR temperature or traceable tone/reference history exists. Temperature/nonlinear oscillator models were **not run**; November Arduino temperatures are not concurrent with October RF. Known-location Stage9.6 baselines remain explicitly position-conditioned diagnostics (`docs/stage96_multisatellite_diagnostics/known_location_frequency_baselines.json`), never input to blind selection.

Outputs: `docs/stage97_frequency/` contains estimator CSVs, residual correlations, carrier sensitivity, frequency diagnostics and constraint sensitivity plots. Model coefficients are in the frozen `docs/stage97_static_release/blind_results.json`. Reproduce postprocessing after blind freezing: `python -B tools/analyze_stage97_frequency.py --output docs/stage97_frequency_NEW`.
