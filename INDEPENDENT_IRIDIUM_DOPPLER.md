# Independent October Iridium RF reconstruction — Stage 9.2

The original five-minute IQ now has a reproducible, waveform-driven extraction and protocol decoding path. It produces received-frequency observations with exact sample provenance. It does **not** yet establish NORAD 43931, absolute UTC, calibrated Doppler uncertainty, or navigation admission.

## Results

Final artifacts are `docs/independent_iridium/run_v2/` and `docs/independent_iridium/assessment_v3/`. Earlier pilot/run/assessment directories are preliminary and are not the delivered dataset.

| Quantity | Result |
|---|---:|
| Complex samples scanned | 720,000,000 |
| Spectral peak frames | 8,232 |
| Automatically grouped prefix candidates | 1,269 |
| Primary-consistent frequency estimates | 394 |
| Unique BCH/parity-validated ring-alert packets | 41 |
| Decoded protocol IDs | 67: 39 packets; 71: 2 packets |
| Protocol packets also passing primary frequency checks | 39 (67: 37; 71: 2) |
| Protocol packets passing all estimator crosschecks | 37 (67: 35; 71: 2) |
| EKF-admitted observations | **0** |

These are protocol satellite identifiers, not NORAD catalog numbers. No arithmetic conversion, static historical mapping, footprint coordinate, or fitted pass shape was accepted as an independently dated NORAD association.

## Original input and reproducibility

The input remains inside `Honeywell 2026 Fall -20261115T004107Z-1-003.zip`, member `Honeywell 2026 Fall /Tyson/Data/capture_ira_5min.iq`. The pipeline reads the ZIP member twice sequentially without extracting or modifying it. Its full 1,440,000,000-byte SHA-256 is `d83e4c53ecc22b7cf01d401c806841eb5ecbd55bc036f38d00ad462dad91add1`.

Unsigned interleaved I+jQ bytes, 2,400,000 complex samples/s, and tuner 1,625,800,000 Hz are the processing interpretation supported by the recovered recording notes and successful protocol decoding. Sample-rate accuracy, I/Q polarity calibration, LO accuracy and exact start epoch remain unverified hardware properties.

Version: `honeywell.independent-iridium/1`. Frozen extractor SHA-256: `e9a06ab4996a53d2fa6298a77d680050a265ba4d56dd4eea74cc67e769959084`. Final observations SHA-256: `4cee0bf50324cb8ce856d6b87e65fd98ad5b117a4c53a40bcb0071f5c11f48bd`.

From the project root in PowerShell, use fresh output directories:

```powershell
$env:PYTHONPATH = "$PWD\.audit_dependencies;$PWD\src"
python -B tools/extract_independent_iridium.py --output docs/independent_iridium/repeat_run
python -B tools/assess_independent_iridium.py --run docs/independent_iridium/repeat_run --output docs/independent_iridium/repeat_assessment
python -B -m unittest discover -s tests -v
```

Dependencies used are NumPy, SciPy, Matplotlib, crcmod 1.7, and the pinned toolkit source under `tools/vendor/iridium_toolkit_7938ae032e2a/`. The dependency directory already exists locally. The source manifest records exact hashes and Git blob verification. Toolkit files preserve upstream headers; no additional license grant is asserted here.

## Processing method and source locations

All line numbers below refer to `tools/extract_independent_iridium.py`.

1. `iq_bytes`, line 45, interprets bytes and centers each component at 127.5. `frame_peaks`, line 52, scans the visible simplex band plus 40 kHz margins using Hann FFT length 2,048, hop 1,024, peak/median-noise ratio 50 and central-three-bin concentration at least 0.35. This is a simplex detector, not a complete duplex/IBC decoder.
2. `group_detections`, line 74, requires at least two frames and joins nearby time/frequency peaks. `detect_stream`, line 108, preserves global sample indices across overlapping chunks and hashes the full recording. Neither function loads historical figure points or decoder timestamps.
3. `requested_windows`, line 131, streams bounded overlapping raw windows in forward order. `automatic_prefix`, line 170, selects a narrowband interval from waveform power and phase coherence: 0.4 ms windows, 0.1 ms hops, phase residual below 0.18 rad, minimum interval 0.9 ms. It trims 0.15 ms from the edges and caps the fitting interval at 2 ms.
4. `analyze`, line 308, mixes/resamples to 200 ksps and applies a zero-phase 6 kHz narrow filter. `phase_fit`, line 151, fits unwrapped phase slope with a conditional HAC standard error. Independent optimized periodogram and lag-eight autocorrelation estimates, plus 10% and 20% trimmed windows, are retained. Primary screening requires phase residual below 0.25 rad, phase/periodogram agreement below 50 Hz and trimmed-window changes below 50 Hz. Assessment additionally requires autocorrelation agreement below 50 Hz for the stricter 37-packet subset.
5. `demodulate`, line 214, uses 25 ksymbol/s QPSK, root-raised-cosine rolloff 0.4, preamble/downlink unique-word correlation, timing/phase search, differential decoding and a tracking loop. Parameters and symbol conventions were checked against [gr-iridium's source](https://github.com/muccc/gr-iridium/tree/master/lib).
6. `decode_toolkit`, line 263, passes raw demodulated bits to [iridium-toolkit commit 7938ae032e2a4e0da554a611ebc7f12a23101e0f](https://github.com/muccc/iridium-toolkit/tree/7938ae032e2a4e0da554a611ebc7f12a23101e0f), with no forced message type or frequency-derived identity. Beyond the toolkit result, all three ring-alert header BCH words must have zero syndrome and valid even parity. These are BCH/parity checks, not an asserted packet CRC. Actual phase confidence and symbol amplitude are recorded; no invented SNR is supplied.
7. `carrier_candidates`, line 299, preserves channel ambiguity for unclassified tones. A validated ring-alert packet supports nominal simplex channel 7, 1,626,270,833.333... Hz. The active simplex allocation and ring-alert assignment are documented by the [ICAO technical specification, Table 1-3](https://www.icao.int/safety/acp/ACPWGF/ACP-WG-M-11/ACP-WGM11-WP04-Draft%20Iridium%20Technical%20Specification%20Version%201.1%20-%20051906.pdf) and [Iridium NEXT Engineering Statement](https://naic.edu/arecibo/phil/rfi/sat/IridiumNextEngineeringStatement.pdf). The 40 kHz candidate envelope is a screening assumption, not a measured oscillator bound.

Reported RF is tuner plus signed complex-baseband frequency. Subtracting an associated nominal carrier gives a **conditional frequency offset**, still containing receiver LO, transmitter oscillator and sample-clock effects. It is not yet independently calibrated kinematic Doppler. Decoded footprint coordinates are not treated as satellite ephemerides.

## Independent estimator checks and uncertainty

For the 39 primary-screened protocol packets, prefix durations are 1.2–2.0 ms. Median phase/periodogram disagreement is 0.51 Hz (maximum 1.67 Hz); median trimmed-window change is 8.07 Hz (maximum 42.35 Hz). Autocorrelation disagreement has median 9.27 Hz and maximum 83.64 Hz; two fail the additional 50 Hz screen. Conditional phase standard errors range 2.28–13.36 Hz, median 5.75 Hz.

These diagnostics demonstrate sub-FFT-bin estimation on selected narrowband intervals. They do not establish a calibrated total frequency covariance: correlated filtering, residual modulation, interval choice, I/Q convention, sample clock, receiver LO and transmitter oscillator remain relevant. `frequency_sigma_hz` remains null. No reported historical 9 Hz fit residual is used as measurement uncertainty.

## Historical figure comparison — after extraction only

`tools/assess_independent_iridium.py:51` loads the recovered 48-point figure table only after the independent observations exist. A one-to-one diagnostic match requires a primary-consistent estimate within 10 ms and within 1 kHz under the channel-7 comparison hypothesis. It matches 43/48 points. Independent-minus-figure frequency RMS is **16.5736 Hz**, without a fitted frequency correction or time lag. The mean difference between integration midpoint and figure time is 1.038 ms; this describes event definitions and matching, not an independently known UTC anchor or fitted physical lag. Matching does not independently validate all 43 satellite identities. The plotted discrepancy includes several large differences; no outliers were removed to reproduce 9 Hz.

See `assessment_v3/figure_comparison.csv`, `independent_received_frequency.png` and `independent_vs_historical_figure.png`. Both plots were visually checked. They show RF estimates and reference differences; neither is a new SGP4 prediction. The reported historical -7 Hz, -0.1 s and 9 Hz cannot yet be independently reproduced because original orbital elements, UTC anchor, identity mapping and exact historical selection/fit objective remain missing. New orbital predictions, fitted corrections, training RMS and withheld RMS are explicitly null.

## Timeline

Exact original sample indices and integration midpoints are preserved. At the documented rate, sample spacing is 0.4167 microseconds and prefix selection spacing is 100 microseconds; these are resolutions, not timestamp accuracy. The approximately 18:59 local October 30 note implies 23:59 UTC under Minneapolis CDT. This is a hypothesis. If the minute was truncated its interval would be [23:59, 00:00); if rounded, [23:58:30, 23:59:30). The note does not establish either convention or a defensible absolute uncertainty bound.

At 300 s, hypothetical sample-clock errors of 1/10/100 ppm cause 0.3/3/30 ms timing errors. A sample-rate-only error at a 470 kHz baseband offset is about 0.47 Hz/ppm; a 1.626 GHz LO is about 1,626 Hz/ppm. Their actual errors and coupling are unknown, so these are sensitivities rather than assigned error bars. No absolute UTC packet was decoded by this simplex pipeline. A start-time fit cannot close that evidence gap.

## Validation

All **352 regression tests passed in 24.905 s**, including 21 new focused tests. Logs: `docs/independent_iridium/regression_tests.txt` and `focused_tests.txt`. Focused tests cover actual original-IQ reanalysis and two real decoded header fixtures, corrupted-word refusal, signed sub-bin estimation, alternate windows, streaming sample provenance, channel ambiguity, missing evidence, duplicate refusal, CDT conversion and rejection of November orbital elements. Test signals used for estimator checks are not recorded as satellite observations.

All 1,269 machine-readable candidates explicitly remain ineligible. See `REAL_DOPPLER_READINESS.md` and `HISTORICAL_TLE_RECOVERY.md` for the remaining evidence and the existing-EKF integration path. No navigation implementation, firmware or recording was changed.
