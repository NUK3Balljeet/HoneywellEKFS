"""Render Stage9.7 reports from frozen experiment artifacts, without fitting."""
from stage97_common import *

def mdtable(rows,keys):
    return '\n'.join(['|'+'|'.join(keys)+'|','|'+'|'.join(['---']*len(keys))+'|']+['|'+'|'.join(str(r.get(k,'')) for k in keys)+'|' for r in rows])

def write(name,text): (ROOT/name).write_text(text.strip()+'\n',encoding='utf-8')

def run():
    b=json.loads((ROOT/'docs/stage97_static_release/blind_results.json').read_text())
    timing=json.loads((ROOT/'docs/stage97_timing/timing_models.json').read_text())
    rows=[dict(session=s,**r) for s,x in timing.items() for r in x['models']]
    write('STAGE97_TIMING_ANALYSIS.md','''# Stage 9.7 — Timing analysis

**INCONCLUSIVE: actual sample rate and UTC were not independently measured.** The conversion available is nominal `t=n/2400000`, verified against every admitted Stage9.6 integration epoch (37 five-minute, 31 ten-minute). It cannot be reconstructed using an unknown actual rate. No timing sidecars, hardware first-sample timestamp, PPS association, dropped-sample accounting or measured sample-clock reference were recovered. See `docs/stage97_timing/capture_metadata_evidence.json` and the recursive Stage9.6 inventory.

Original local-minute notes imply 23:59 UTC October30 and 00:41 UTC October31 (Chicago daylight time). The archived `2026-10-31T00:41:06.203Z` is an analyst-chosen time, not acquisition evidence. ZIP/file dates and decoder `u-recording` tokens do not establish hardware UTC. Packet timing and orbit-derived offsets are distinct from receiver UTC calibration.

Decoded spacecraft coordinates are compared with existing SGP4/TEME-to-ITRS trajectories, independently per recording. Only headers through the RF training endpoint fit each timing model; remaining spacecraft headers are held out. Signed 4km coordinate quantization, unknown coordinate age and orbit error remain in residuals. Timing fits contain no receiver coordinates.

'''+mdtable(rows,['session','model','shift_s','conditional_sample_rate_error_ppm','end_curvature_s','train_3D_RMS_km','heldout_3D_RMS_km','BIC'])+'''

Five-minute affine timing barely changes fit and worsens penalized score; curvature worsens holdout. Ten-minute affine fitting modestly improves heldout coordinate RMS but implies ~599ppm, confounded with coordinate age/quantization/orbits; it is **not** an actual sample-rate measurement. Curvature offers no reliable generalization. No independent nonconstant clock drift is established.

For hypothetical `Fs_actual=Fs_nom*(1+ppm*1e-6)`, time is `t_nom/(1+ppm*1e-6)` and physical RF is `1625800000+(RF_nom-1625800000)*(1+ppm*1e-6)`. LO error is separate unless a shared reference is independently documented. ±100ppm changes nominal endpoint time by ~0.03/0.06s and IF-derived frequencies by up to ~49Hz. Free satellite constants absorb most constant frequency change.

In the selected-model conditional coordinate-time/250m ellipsoid-height scenarios, ±0.1s causes ~655m five-minute and 331–335m ten-minute horizontal movement. Local allocations of the entire 500m budget are therefore about **0.076s and 0.15s**, respectively. These depend on a hypothetical fixed height and a fitted time origin; they are neither sufficient clock specifications nor confidence bounds. Unknown height, alternate models and weak geometry change them. A sub-10ms independently verified first-sample target is a prudent next-experiment target with margin, not a demonstrated requirement or guarantee. Inspect all model-specific free/fixed-height budgets in `observability_and_timing_budget.json`.

Reproduce: `python -B tools/analyze_stage97_timing.py --output docs/stage97_timing_NEW`. Inputs and output paths must remain distinct; output directories are newly created. Plot: `docs/stage97_timing/timing_residuals.png`. Local finite-perturbation tables are under `docs/stage97_static_release/{session}/local_timing_perturbations.csv`.
''')
    models=list(csv.DictReader((ROOT/'docs/stage97_static_release/frequency_model_comparison.csv').open()))
    write('STAGE97_FREQUENCY_ANALYSIS.md','''# Stage 9.7 — Frequency analysis

**Frequency nuisance fitting improves residuals but does not calibrate receiver or transmitters.** We preserve the real signed Doppler model and decoded nominal channel. M0 has one combined intercept per satellite; M1 adds one common linear trend; M2 adds individual satellite trends. A separate receiver constant and all transmitter constants have an exact gauge freedom, so receiver offset is unavailable. M1's common trend can include receiver, transmitter, timing and estimator errors. M2 trends do not prove transmitter drift.

'''+mdtable(models,['session','model','train_RMS_hz','heldout_RMS_hz','k','BIC','AICc','selected_by_training_BIC'])+'''

Selection uses training BIC alone; holdout performance does not choose the model. BIC/AICc are diagnostic iid Gaussian unknown-variance scores; dependence and active bounds preclude formal model probabilities. Five-minute M2 improves holdout but loses training BIC after its extra parameter penalty. Ten-minute M2 improves both scores and holdout, yet still has 21.83Hz heldout error and a bound-seeking position. More flexibility consumes position information.

Conditional phase-fit sigma medians are 5.66/6.40Hz. ML-minus-phase maximum absolute differences are 1.67/2.94Hz; autocorrelation-minus-phase maxima are 47.37/46.79Hz. Maximum trimming disagreements reach 42.35/42.12Hz. Estimators use the same waveform and are not independent validation. Conditional fit sigma excludes total RF bias, time, LO, orbit and transmitter errors; a calibrated total covariance is unavailable. All Stage9.6 admission masks and packet warnings remain preserved; no new exclusions improve this result.

A hypothetical ±41666.67Hz physical carrier change, with frequency constants refit at frozen positions, changes geometric Doppler by at most 0.886/0.622Hz. This tests carrier scaling, not alternative packet channel classification. Large constant shifts can hide in free offsets and cannot identify a channel by residual minimization. Shared sample-clock time/IF corrections are tested jointly at ±10 and ±100ppm. Unknown tuner LO coupling is not asserted.

Irregular successive residual correlations are exported per satellite, but fitting itself induces dependence. There are zero five-minute and only six ten-minute cross-satellite pairs within five seconds (descriptive correlation 0.346); these cannot calibrate common receiver noise. Hypothetical 10Hz white errors plus common frequency random walks of 0.1/1Hz/sqrt(s) use existing covariance code only as sensitivity cases. They are not measured noise specifications.

No concurrent SDR temperature or traceable tone/reference history exists. Temperature/nonlinear oscillator models were **not run**; November Arduino temperatures are not concurrent with October RF. Known-location Stage9.6 baselines remain explicitly position-conditioned diagnostics (`docs/stage96_multisatellite_diagnostics/known_location_frequency_baselines.json`), never input to blind selection.

Outputs: `docs/stage97_frequency/` contains estimator CSVs, residual correlations, carrier sensitivity, frequency diagnostics and constraint sensitivity plots. Model coefficients are in the frozen `docs/stage97_static_release/blind_results.json`. Reproduce postprocessing after blind freezing: `python -B tools/analyze_stage97_frequency.py --output docs/stage97_frequency_NEW`.
''')
    summary=json.loads((ROOT/'docs/stage97_static_release/summary.json').read_text())
    primary=[];geometry=[]
    for s,x in b.items():
        p=x['primary'];primary.append(dict(session=s,model=p['model'],latitude_deg=p['latitude_deg'],longitude_deg=p['longitude_deg'],height_m=p['altitude_m'],UTC_shift_s=p['lag_s'],heldout_Hz=p['exact_heldout_rms_hz'],reference_distance_m=summary['sessions'][s]['nominal_reference_comparison']['nominal_reference_surface_distance_m']))
        for mode in ['M0','M1','M2']:
            g=x['observability'][mode];geometry.append(dict(session=s,model=mode,rank=f"{g['rank_at_1e7']}/{g['dimension']}",position_singular_values_Hz_per_km=g['position_nuisance_projected_Hz_per_km']))
    write('STAGE97_STATIC_POSITIONING.md','''# Stage 9.7 — Static positioning

**500m requirement: NOT DEMONSTRATED. Unique, calibrated real position: INCONCLUSIVE.** These are numerical candidates, not defensible navigation fixes. No production EKF measurements are admitted. Existing EKF, SGP4/frames, coarse signed Doppler kernel and covariance implementation are reused without changes.

'''+mdtable(primary,list(primary[0]))+'''

Both primary candidates hit the +10km altitude bound; five-minute timing also hits −60s. Surface distances use the archived nominal reference only after freezing; its horizontal uncertainty and antenna ellipsoid height are unknown, so distances are not certified accuracy measurements. Altitude error and calibrated position uncertainty are unavailable. Lower Doppler RMS is not position accuracy.

Five-minute uses 24 training/13 heldout packets (IDs67:35,71:2); ten-minute uses20/11 (65:15,72:9,99:7). The ten-minute holdout contains only late ID65; it is a chronological extrapolation test, not validation of all transmitters at late times. Sessions retain separate position, UTC and frequency models. Catalog associations are inherited from packet-spacecraft-coordinate matching (67→43931,71→42809;65→43925,72→43927,99→42962), conditional on the supplied catalog/time envelope. No receiver truth or RF-based identity tuning is used.

M0/M1 replay frozen Stage9.6 194-start solutions with exact orbit verification; unchanged optimizations are not rebuilt. M2 runs194 starts per session:144 equal-area globe/time seeds plus50 training-only beam-derived seeds. Ground beam coordinates seed searches but impose no site constraint. No known receiver coordinate initializes or selects any primary result. Training-only BIC selects the family. `blind_results.json` is frozen and SHA256 recorded before reading reference notes; postprocessing verifies it remains unchanged. Completed five-minute M2 checkpoints were reused after a CSV export failure, with predictions/penalties replayed and checkpoint provenance recorded.

Generic primary height bounds −1000 to10000m and UTC±60s are search envelopes, not measured priors. The archived approximate terrain figure (~250m; analyst mentions Google253m) provides neither an ellipsoid datum nor antenna phase-centre offset. Thus0/250/500m fixed ellipsoid heights are explicitly hypothetical sensitivity experiments, not justified survey constraints. Coordinate-derived UTC is also conditional, even when held fixed.

'''+mdtable(geometry,['session','model','rank','position_singular_values_Hz_per_km'])+'''

Ranks use parameter scaling and relative threshold1e−7 as stored with the diagnostics. Position singular values project transmitter/intercept/trend and UTC nuisance columns out of the ECEF position Jacobian; full rank alone does not establish useful accuracy. Strongly unequal/weak singular values, altitude bounds and solution changes show practical ambiguity. Adding independent satellite trends removes more position information. Five-minute near-coplanar geometry and only two ID71 observations remain particularly weak; ten-minute temporal separation limits common-clock discrimination.

Every selected family is re-fit under coordinate-time±1/0.1s, fixed height0/250/500m, combined fixed time/height, ±10/100ppm coupled Fs/IF changes, alternative ML/AC estimators and hypothetical common correlated-frequency noise. These diagnostic searches start from five diverse existing candidate/beam seeds; only primary model-family searches are global194-start experiments. `sensitivity.csv`, local timing tables and post-freeze evaluation include every scenario, without selecting by reference error. No scenario supplies independent height, UTC or oscillator evidence.

Plots: `docs/stage97_static_release/clock_model_observability.png`, `frequency_residuals.png`, and `docs/stage97_frequency/constraint_sensitivity.png`. Full sensitivity coordinates, clock estimates, holdouts, source hashes and exact SGP4-vs-spline errors (<0.0001Hz for primary fits) are exportable in CSV/JSON. Calibrated confidence ellipses are deliberately unavailable: physical R, clock priors and independently verified timing/height are missing. Dominant uncertainties cannot be uniquely apportioned between receiver, transmitter, extraction and geometry from these data alone.

Reproduce: first run timing analysis, then `python -B tools/run_stage97_static.py --output docs/stage97_static_NEW`; optional `--resume docs/stage97_static_release` replays complete M2 checkpoints. Then run frequency postprocessing and `python -B tools/summarize_stage97.py`. Scripts use existing frozen Stage9.6 orbit caches, strict extracted observations and original Downloads historical constellation file; see existing provenance manifests. Original IQ is neither copied nor rewritten. Regression: `python -B -m unittest discover -s tests` (recorded log under `docs/stage97_frequency`).
''')
    write('STAGE97_HARDWARE_RECOMMENDATIONS.md','''# Stage 9.7 — Next physical experiment

**Essential evidence is a traceable time/frequency acquisition plus independent antenna survey and an independent repeat capture.** Current nuisance fits cannot recover that missing calibration. No hardware was operated, no COM8 access occurred, and firmware/EKF remain unchanged.

1. **Verify the actual SDR and reference chain.** Record model/serial, firmware, driver, configuration, gain, LO/tuning, sample format, nominal/measured Fs, reference source/lock and immutable raw hashes. An old SDR datasheet does not establish the device/reference used in October.
2. **Establish UTC at the first stored sample.** Use hardware PPS/time stamping where supported, or an independently measured equivalent with bounded latency. Save PPS-edge/sample-counter relationships, timed-start evidence and dropped/overrun sample accounting. Validate UTC throughout the recording, not just a software wall-clock start. Aim initially for ≤10ms verified uncertainty to leave margin under the conditional76–150ms single-error allocations; those allocations are not a complete500m budget.
3. **Measure the RF and ADC clocks.** An external traceable frequency reference is the preferred implementation if supported; an independently characterized equivalent is acceptable. Verify whether LO and sampling share it, and measure offsets/drift through cold start, warmup and recording. PPS establishes time and a10MHz reference establishes frequency; either alone leaves the other unverified. Device support must be checked before buying or connecting anything. Official [UHD synchronization guidance](https://files.ettus.com/manual_archive/v4.7.0.0/htm/page_sync.html) distinguishes these functions; this is guidance, not evidence that October hardware was a supported USRP.
4. **Survey the antenna phase centre independently.** Record horizontal datum, ellipsoid height, survey uncertainty, antenna offsets and station stability. Ground elevation is not antenna ellipsoid height: `h=H+N`, with compatible datums and antenna offset. See [NOAA height relationship](https://geodesy.noaa.gov/GEOID/GPSonBM96/gpsbms.html). A surveyed reference can evaluate blind navigation; do not feed it back into blind horizontal initialization. Height aiding is defensible only when explicitly declared with an uncertainty.
5. **Run a stationary frequency-stability experiment.** Record a traceable RF tone/reference through the same receive chain before/during/after warmup (e.g.30minutes, sufficient to observe stabilization), logging reference lock, temperature and counters. Validate estimator bias across SNR, packet length/trim and channel; quantify common versus independent errors. Freeze calibration on one experiment and validate on a separate capture. A known receiver location fitted to Doppler is not an independent oscillator calibration.
6. **Capture simultaneous diverse-plane satellites across useful pass curvature.** Preserve per-packet identities/warnings and obtain contemporaneous historical orbital elements. A second plane and overlapping long histories improve separation of common receiver errors from transmitter trends. No universal satellite count guarantees500m: require nuisance-projected conditioning, independent calibration and chronological/repeat-capture validation. Sparse sequential tracks or two isolated packets cannot establish a common noise model.

Optional for this static experiment: concurrent IMU (useful for independent motion checks), richer temperature/environment logs and additional satellites beyond the well-conditioned minimum. Temperature data become essential before claiming a physical temperature-dependent correction. Concurrent IMU/SDR with shared verified timing is required for later dynamic fusion; October RF and November Arduino are separate acquisitions. HWA2 software/compilation status does not imply flashed or approved hardware, conversion timestamps or SensorContract compliance. Do not change firmware as part of this offline stage.

Acceptance: freeze clock/estimator calibration and noise model independently, survey antenna, collect repeat sessions with common verified UTC/reference, blind-fit each session with fixed admission rules, examine nuisance-projected singular values and holdouts, then compare against surveyed truth. Only repeated position errors and calibrated uncertainty coverage can support500m; a fitted residual alone cannot.
''')
    p=ROOT/'STAGE97_STATIC_POSITIONING.md';text=p.read_text(encoding='utf-8')
    text=text.replace('`python -B -m unittest discover -s tests`',
        '`python -B -c "import sys,unittest; sys.path[:0]=[\'.audit_dependencies\',\'src\',\'tools\']; r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover(\'tests\')); sys.exit(not r.wasSuccessful())"`')
    text+='\nValidation: **408 tests passed**, including ten new Stage9.7 checks. The first unconfigured discovery lacked the local SciPy path; the configured full-suite log is `docs/stage97_frequency/regression_tests_configured.txt`. Position sensitivity map: `docs/stage97_frequency_release/position_sensitivity.png`.\n'
    p.write_text(text,encoding='utf-8')
    old=json.loads((ROOT/'docs/stage95_release/summary.json').read_text())['input_and_navigation_module_sha256']
    changed=[]
    for name,expected in old.items():
        path=Path(name);path=path if path.is_absolute() else ROOT/path
        if not path.exists() or digest(path)!=expected:changed.append(name)
    save(ROOT/'docs/stage97_frequency/preservation_check.json',dict(checked_original_count=len(old),mismatches=changed,production_admitted=0))
    if changed:raise RuntimeError('Original-file preservation mismatch: '+str(changed))
    files=[*ROOT.glob('tools/*stage97*.py'),ROOT/'tests/test_stage97_analysis.py',*ROOT.glob('STAGE97_*.md'),
        ROOT/'docs/stage97_static_release/blind_results.json',ROOT/'docs/stage97_static_release/summary.json',TLE]
    save(ROOT/'docs/stage97_frequency/release_sha256.json',{str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p):digest(p) for p in files})

if __name__=='__main__':run()
