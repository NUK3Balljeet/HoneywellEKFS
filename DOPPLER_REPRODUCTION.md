# Doppler reproduction and ES-EKF integration

2026-11-17. **Partial reconstruction only.** The available source, complex MAT samples, offset logs and reduced orbital snapshots support offline stage replays. They do not support an exact real measured-versus-predicted Doppler comparison. No calibrated real observations were passed to the EKF. See [audit](PREVIOUS_TEAM_DOPPLER_AUDIT.md) for original-source function/line citations and complete missing dependencies.

## Reproduction results

Runnable versioned evidence tool: [tools/reproduce_previous_team_doppler.py](tools/reproduce_previous_team_doppler.py), version `previous-team-evidence-replay/1`. Final run directory: [docs/previous_team_audit/replay_v2](docs/previous_team_audit/replay_v2/result.json). The earlier `replay_v1` is a preliminary bounded replay; v2 adds the original propagation example and corrected artificial ambiguity diagnostic. The tool reads originals only, disables bytecode writes before importing legacy source, never calls its downloading or export mains, refuses output inside either archive, refuses to overwrite an existing output directory, and verifies pre/post SHA-256 inventories.

| Recovered artifact | Recomputed result | Interpretation |
|---|---|---|
| `Python_Parsing/dopplershifts` | 47 rows, 6 channel indices; -39,824.20 to +44,783.00 Hz | exact numerical log export; unassociated nominal-minus-received offsets |
| `Python_Parsing/dopplershiftsnew` | 81 rows, 11 channel indices; -44,147.00 to +44,661.22 Hz | exact numerical log export; not independent verified Doppler observations |
| `RawBreakup1_1.mat` | `complex_signal`: 12,500,000 x 1 complex128; no other user variables | actual sample data, no RF/UTC metadata |
| Bounded original-function MAT replay | first 1,000,000 samples, 3 peaks, 3 candidates, 3 grouped rows | approximate settings hypothesis only; Fs=3.2 MHz, center=1622 MHz borrowed from code |
| Matcher ambiguity diagnostic | one constructed spectral peak -> channels 138 and 140, offsets -41,666/+41,666 Hz | algorithm behavior, not measured data |
| Separate original ID100 prediction example | NORAD42956, 2026-03-10T08:23:00Z; legacy +40.106855 Hz versus corrected signed geometry -12,364.704584 Hz | prediction diagnostic; km/s and norm errors demonstrated; no measurement match |

The MAT file header says created on November 19, 2025, MACA64; it does not establish a capture date. Its hypothesized 3.2 MHz setting yields a 3.90625 s total duration; this is not an observed duration. Original-function candidates for the bounded segment are channel137/+30,913 Hz at sample600,000 and channel160/-37,441 Hz plus channel161/+30,897 Hz at sample900,000. No satellite identity, oscillator correction or UTC is assigned to them.

The ID100 diagnostic uses the original March JSON, hardcoded receiver ECEF coordinates from `main_test_0.py` and `Satellite` implementation. Astropy bundled IERS with auto-download disabled is used, not an asserted historical capture EOP archive. Corrected signed geometry is a new diagnostic calculation, not an exact reproduction of their defective helper or a navigation accuracy result. No measured-minus-predicted RMS is defined for this example.

Outputs include machine-readable CSVs and [archived_channel_offsets.png](docs/previous_team_audit/replay_v2/archived_channel_offsets.png), visually checked for labels and layout. This figure intentionally shows local sample index and unassociated offset, with no invented orbital curve. No new measured-versus-predicted plot is defensible from the missing associations and epochs.

## Prioritized NORAD43931 historical case

| Required quantity | Evidence/status |
|---|---|
| Spacecraft/catalog identity | saved March/April JSON names IRIDIUM167, NORAD43931; historical figure labels NORAD43931, but actual reception association remains unverified |
| Capture date/time | existing acquisition notes report five-minute start 2026-10-30 18:59, local-looking; exact timezone/UTC start seconds not supplied. If Minneapolis civil time, minute converts to 23:59 UTC, but this is a hypothesis |
| Original TLE and orbital epoch | unavailable for the historical fit; no raw two-line TLE strings recovered. March9/April27 reduced records are not substitutes for October elements |
| Carrier/channel | historical plot says frequency relative to ring-alert channel; exact numerical RF carrier/assignment not supplied. Code's 1622 MHz center is not proof of this historical carrier |
| Extracted measured observations | figure reports 48 in-fit points; numerical time/frequency table and selected burst mask unavailable |
| Predicted Doppler | historical plotted curve exists; cannot recompute exact samples without original elements, UTC, carrier and frame policy |
| Frequency corrections | figure reports fitted -7 Hz common offset; receiver versus transmitter attribution unknown |
| Time correction | figure reports lag -0.1 s; objective/sign application/bounds unknown |
| RMS and count | **reported 9 Hz / 48 points**, directly corroborated from PDF labels; **recomputed RMS: unavailable** |

The original comparison and full-pass PDFs are present in the older root Fall `003.zip`, not in either newly audited archive. PDF text extracts are in `docs/previous_team_audit/*43931*.historical.text.txt`. No curve digitization was used to fabricate a numerical table. The existing parsed gr-iridium logs and root IQ are separate recordings/evidence paths audited in `REAL_IRIDIUM_DATA.md`; decoded frequency bins on their 128 Hz lattice are not interchangeable with these fine-residual historical points. Likewise static map167->43931 cannot authenticate historical protocol IDs such as067. An exact comparison remains blocked by the listed scientific inputs, not by a path-length error.

## Running the partial replay

The system Python 3.14.7 initially had NumPy/matplotlib but lacked SciPy/SGP4/Astropy. A normal pip request could not resolve PyPI in the restricted environment; an approved network installation placed libraries **only** in workspace `.audit_dependencies`. No RF/orbital replacement dataset was downloaded. Installed scientific versions: NumPy2.5.5, SciPy1.18.1, SGP4 2.27, Astropy8.0.2, pyerfa2.0.1.5, pypdf7.1.0; matplotlib3.11.2 already available. Astropy's package includes standard IERS data; it is explicitly a diagnostic dependency, not historical capture evidence.

From the workspace in PowerShell:

```powershell
$env:PYTHONPATH = "$PWD\.audit_dependencies;$PWD\src"
python -B tools/reproduce_previous_team_doppler.py --output docs/previous_team_audit/replay_repeat
python -B -m unittest discover -s tests -v
```

Use a new output directory for each replay. Portable dependencies are `numpy`, `scipy`, `matplotlib`, `sgp4`, `astropy`; `pypdf` was used separately for report extraction. Peak processing is deliberately bounded to 1M samples to test recovered functions without implying full-record reproduction. Full-original inventories cover every byte regardless of this signal-analysis bound.

## Comparison with the existing 17-state ES-EKF

| Concern | Previous-team implementation | Current module and disposition |
|---|---|---|
| Orbit propagation | reduced JSON, WGS84, substituted drag; implicit Astropy time tables | `orbits/tle.py::TleRecord` L24 and `select_tle` L95; `orbits/propagation.py::OrbitPropagator` L74 uses validated TLE/WGS72 and explicit age/future policy. Preserve it |
| Frames/UTC | UTC relabeling; separate velocity transform defect in ISS validator | `orbits/time_frames.py::ArchivedTimeFrames` L48, `FilterEpochMapping` L223; archived EOP/leap evidence, differential-aware SI states. No implicit UTC or stale elements |
| Signed Doppler | spectral peak candidates; helper uses unsigned speed and km/s | `doppler.py::DopplerModel.linearize` L87-107: `-f0/c*u·(vs-vr)+f0*(ytx-yrx)`, antenna lever-arm/rate geometry; `prepare_batch` L149 requires signed received-minus-nominal Hz |
| Receiver oscillator | LO correction only proposed in comment | `state.py::OscillatorState` and `oscillator.py::FrequencyNoise` L12: existing 17D error state includes fractional frequency y and drift d. Do not replace these with arbitrary Hz offsets per burst |
| Transmitter nuisance | synthetic drift inputs, no calibrated priors | `doppler.py::DopplerTracker` L187 and `transmitter_jacobian` L116: explicit keyed fractional-frequency nuisance priors and cross covariance; retain receiver/transmitter coupling |
| Coarse initialization | incomplete simulated convergence; no real batch shown | `coarse_initialization.py::CoarseProblem` L105, `solve` L178: training/holdout split, correlated clock noise, multistart ambiguity, conditioning and uncertainty checks |
| Covariance/gating | threshold selection, no Hz² calibration | `prepare_batch` L149, `measurement_update.py::correct` L215, `DopplerTracker` L194-280: preserve full covariance, duplicate/time/unit checks, NIS and condition checks |
| Handoff | no reproducible real-data covariance handoff supplied | `simulation/coarse_cases.py::make_handoff` L60 and `simulation/experiment.py` L103-121 demonstrate joint covariance mapping and retention. These are synthetic evaluation adapters, not an existing production real-RF importer |

The requested filename `Honeywell_Final_EKF.py` is absent. It cannot be edited or its call signatures honestly specified from this checkout. Implement the following adapter around the existing package, then bind it at that file's actual measurement entry point when the file is supplied. **The condition for a tested real-data EKF interface is not met; no production importer or changes to the EKF were made.** The replay is a tested, versioned evidence interface only.

## Precise integration plan for Honeywell_Final_EKF.py

1. **Recover and certify one historical comparison first.** Obtain the original October two-line TLE with retrieval source, capture UTC evidence, RF center/sample-clock configuration, channel and validated NORAD association, numerical observations and extraction version, calibration and selection mask. Hash inputs and record whether associations were independently verified or fitted. Reproduce raw and corrected curves, count, objective and residuals; validate on withheld bursts and alternative identities/channels/epochs. Do not replace historical elements with March/April/November elements.
2. **Create an append-only `honeywell.doppler-observation/1` dataset contract.** Each integration carries source SHA-256/path and sample interval; globally unique capture/integration/channel observation ID; measured RF frequency and confirmed nominal carrier in Hz; signed received-minus-nominal Hz; UTC with uncertainty and explicit filter-epoch mapping; protocol ID, spacecraft name, NORAD and association evidence separately; estimator/calibration versions; receiver clock hardware/reference; transmitter key/prior evidence; validity/selection reasons; full Hz² covariance including shared LO, timing/orbit/calibration correlations. Missing required evidence rejects navigation admission, preserving the candidate in audit output. A truthy provenance string alone is insufficient certification.
3. **Keep candidates outside navigation.** Parse existing offset logs into lossless candidate records (as this replay does), not `SatelliteState` observations. Negating their shifts corrects sign only; it does not resolve carrier ambiguity, UTC or identity. Never turn the 9 Hz fitted RMS into an assumed sigma or force every candidate onto a visible satellite.
4. **Add a separately tested real-data admission adapter.** After certification, validate the contract, select original `TleRecord`s under existing policy and use `ArchivedTimeFrames` plus `FilterEpochMapping`. Propagate at each actual integration epoch via `OrbitPropagator`; use explicit `CarrierAssignment` with `synthetic=False` and evidence. Supply antenna ECEF SI states, fractional transmitter mean and keyed nuisance prior. Check finite integration-time effects; do not relabel asynchronous epochs as synchronous. Keep original observations and corrections separately to prevent subtracting a receiver correction and estimating it again.
5. **Call the existing measurement boundary.** Build `Acquisition` metadata and `prepare_batch(..., unit='Hz')` with the retained full covariance; call existing `DopplerTracker` at the matching state epoch. Preserve all validation and NIS/conditioning checks, acquisition uniqueness and clock/transmitter cross covariance. Share an oscillator only where common physical RF clock evidence supports it. Orbit/timing uncertainty must be projected into observation covariance or explicitly modeled with validated cross terms; do not double-count uncertainty also carried in nuisance states.
6. **Initialize using only certified data and defensible priors.** Feed actual asynchronous observations through an explicitly supported batch representation (current `BatchData` expects a supplied time-by-satellite grid; absent data stay unavailable). Do not interpolate invented observations. Use known pressure datum, receiver-motion assumptions and independent oscillator/transmitter priors. Evaluate rank/singular values and competing channel/identity solutions, train/holdout NIS and horizontal uncertainty. Retain existing rejection thresholds. Test multi-satellite/multi-pass geometry before a position claim; single-pass frequency and time fitting can mask position error.
7. **Preserve the initialization posterior.** Carry joint `[r,v,y,d,p0,bbaro,tx...]` mean/covariance at the handoff epoch, marginalizing motion parameters and conditioning clock/baro diffusion as `CoarseProblem.solve` does. Map navigation entries to error indices0:6 and15:17, pressure/bias to17:19 and transmitter nuisance to19 onward. Attitude/IMU-bias marginal must be independent of consumed RF/pressure or carry actual cross covariance; do not zero unknown cross blocks. The synthetic `make_handoff` independence assumption cannot be adopted without evidence. Retain every navigation/nuisance cross term and consumed training/validation IDs; do not replay those measurements as fresh EKF updates.
8. **Bind and verify without rebuilding the EKF.** In the supplied `Honeywell_Final_EKF.py`, replace only its RF-source adapter with the certified dataset reader, leaving state definition, prediction, correction, oscillator and nuisance machinery intact. Add offline tests for sign, units, channel and protocol-ID ambiguity, UTC/timezone conversion, missing/old/future TLE, bounded time-fit uncertainty, receiver/transmitter degeneracy, shared covariance, asynchronous and duplicate integrations, rejected coarse modes and posterior handoff. Include a golden original-data regression and withheld-data residual/NIS checks. Only then enable opt-in real-RF updates.

## Regression and preservation checks

Existing suite command: `python -B -m unittest discover -s tests -v`, with workspace dependency path above. **312 tests passed in 26.903 s**, no failures or errors. Complete output: [regression_tests.txt](docs/previous_team_audit/regression_tests.txt). This covers existing orbital/frame, Doppler sign/Jacobian, oscillator/nuisance, covariance, gating, coarse/handoff and sensor regressions; synthetic accuracy lines in the log remain conditional synthetic results, not experimental performance.

The offline replay completed successfully using actual preserved legacy functions. Both full-archive SHA-256 inventories matched before and after; comparison with the initial inventory also matched. It generated zero admitted EKF observations. No COM8 access, firmware changes, raw recording overwrites or replacement RF/TLE downloads occurred.
