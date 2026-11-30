# Stage 9.1 — October Doppler recovery

2026-11-17. The historical comparison is now **numerically recoverable at figure precision**, and its relationship to the original five-minute IQ is strongly corroborated. Exact original observations, original TLEs and executable fitting methodology remain unavailable. The navigation software and raw measurements were preserved; no observations were admitted to the ES-EKF.

## New recoveries

| Result | Value and qualification |
|---|---|
| Plotted observations recovered | 48 time/frequency pairs, with corresponding residuals, from original PDF vector paths |
| Residual RMS recomputed from lower panel | **8.9166744 Hz**, consistent with displayed rounded 9 Hz |
| Independent upper-panel check | Measured points minus a newly interpolated plotted prediction: **8.9159726 Hz RMS** |
| Agreement between the two residual reconstructions | Maximum difference **0.01397 Hz**; establishes graphical consistency |
| Observation span | 26.24329994–298.84983015 s relative to figure recording origin |
| Relative frequency span | +33,067.3944 to -4,479.3866 Hz relative to the figure's ring-alert reference |
| Recovered figure selection | Same 48 symbols as the **IRIDIUM 167 decoded** class in `measurement_table.pdf` |
| Agreement across these two original figures | Maximum 28.66 microseconds and 0.01220 Hz after separate tick calibrations |
| Link to packaged ordinary gr-iridium log | 41 joint time/frequency candidates under explicit exploratory thresholds; identity/row equivalence remains unverified |
| New original-IQ extraction | 48 prefix-tone RF candidates at figure-selected times; **13.3808 Hz RMS** difference from figure coordinates, max 36.9677 Hz |
| Sensitivity to prefix interval | Extending fit endpoint by 0.25 ms changes estimates by **15.9357 Hz RMS** |

The last two RMS figures compare estimators using the same recording and figure-selected times. They are not satellite-model residuals, independent validation, or calibrated measurement uncertainty.

Final outputs:

- [Recovered 48 plotted observations](docs/october_doppler_recovery/vector_v3/figure_48_approximate.csv), [plotted fitted prediction curve](docs/october_doppler_recovery/vector_v3/plotted_fitted_prediction_curve.csv), [summary](docs/october_doppler_recovery/vector_v3/summary.json).
- [Classification-figure coordinates](docs/october_doppler_recovery/vector_v3/measurement_table_decoded_167_approximate.csv), [joint log candidates](docs/october_doppler_recovery/vector_v3/joint_log_candidates.csv).
- [New IQ frequency candidates](docs/october_doppler_recovery/iq_probe_v2/iq_frequency_candidates.csv), [full diagnostics](docs/october_doppler_recovery/iq_probe_v2/result.json).
- [Historical figure reconstruction](docs/october_doppler_recovery/vector_v3/historical_43931_vector_reconstruction.png), [IQ versus figure candidates](docs/october_doppler_recovery/iq_probe_v2/iq_vs_figure_candidates.png), [four IQ spectrograms](docs/october_doppler_recovery/iq_probe_v2/selected_iq_spectrograms.png).
- [RF provenance and observation-chain assessment](OCTOBER_RF_PROVENANCE.md), [missing-evidence checklist](docs/october_doppler_recovery/MISSING_EVIDENCE_CHECKLIST.md).

## Archive coverage and neighboring material

Every existing local ZIP was located recursively with Windows extended-length paths. Eight ZIP paths resolve to six distinct archive byte hashes: the two Fall exports, the larger Honeywell download, the GitHub download, an existing team sensor-package ZIP, and a library example ZIP. The other two paths duplicate the larger Honeywell and GitHub downloads. All unique ZIP members, Office package internals, nested package payloads and PDF attachments were inventoried, fully streamed, CRC-checked and SHA-256 hashed. **3,861 recursive member records** were examined; no standalone nested ZIP inside the project archives concealed additional RF software. The member count includes Office XML, media and directories; it is not 3,861 separate project artifacts.

Final complete scan: [archive_scan_v3/scan.json](docs/october_doppler_recovery/archive_scan_v3/scan.json). Concise original Fall evidence inventory: [fall_evidence_inventory.json](docs/october_doppler_recovery/fall_evidence_inventory.json). Original eight ZIP fingerprints matched after scanning. The root ten-minute IQ also matches its previous full-file SHA-256, recorded in [root_iq_verification.json](docs/october_doppler_recovery/root_iq_verification.json).

The exact `Notes_NTGN/Iridium_Decode_Figures/5Min/` contents are split across the literal `Honeywell 2026 Fall /` prefix in two archives:

| Archive | Member | Bytes | Full SHA-256 |
|---|---|---:|---|
| `001.zip` | `measurement_table.pdf` | 48,342 | `893cbde2e4c22f9fd7850e7aa2ff875950c099901e9e38f838107522d8e440c8` |
| `001.zip` | `DecodeComparision.pdf` | 233,221 | `a9d84281c96f0dfe300feb8c814fc9d33bd9d2e60190e97b838e71709e65d134` |
| `003.zip` | `doppler_vs_tle_sat_norad_43931.pdf` | 42,217 | `be7f0e0c054e3b6b024ac9f112f1b53861be8e7b9546f0983805847e8be5fbfa` |
| `003.zip` | `the_whole_pass_norad_43931.pdf` | 57,138 | `de25b29cf1db525671b12e0c1fde6fce73fc207488debdd634dc10eb298a27af` |

There are no additional sibling files in that directory. Relevant neighbors were checked: the acquisition DOCX, twelve-slide decoded-results presentation and all ten embedded images, ordinary `.parsed` logs, harder-decoder plots, short/five-minute IQ, three legacy raw MAT arrays, October scenario-viewer PDF, `Iridium140.pdf`, weekly notes/slides, relationships, custom/chart/property parts and Office attachments. No Office embedding or chart-cache member was present. One reference paper contains only an Adobe `folder.joboptions` attachment. None of the four historical analysis PDFs contains an attached original table, `.fig`, MATLAB workspace or source script.

The three Fall MATs contain only `complex_signal`, each 12.5 million complex doubles, with 2025 creation headers. They contain no observation table, Fs, UTC, channel or orbital metadata. `iridium_predict.m` is referenced in the October documents/screenshots but absent from every inspected archive and the loose workspace search. No original October TLE strings or original fitting CSV/MAT were found. The larger Honeywell ZIP contains Spring 2026 WAV/CI16 files, including the WAV named by `Wav2CI16.m`; these are newly located Spring inputs, not evidence that the Spring code generated the October figures.

Scan limitations are explicit: pypdf repaired several invalid object-offset references while reading a reference PDF; its warnings are retained in [archive_scan_v3_run.txt](docs/october_doppler_recovery/archive_scan_v3_run.txt). AES-encrypted **metadata** in the reference textbook `Resources/SDR4Engineers (1).pdf` could not be decoded without the optional cryptography package; the complete bytes were hashed, its attachment-name tree was checked, and the exception is recorded. All relevant project PDFs were read and rendered successfully. No project evidence was silently skipped for path length.

## Recovery method and independent checks

`tools/recover_october_vectors.py::drawing_paths` (L34) resolves PDF graphics transform stacks and retains painted paths with content-operation provenance. `extract` (L73) pins the source digest, uses reviewed axis ticks in PDF page coordinates, recovers the 48 black markers and lower orange residual polyline, and matches their x coordinates. The legend marker is excluded by comparison with residual abscissae. It also recovers the upper orange fitted curve (content operations 861–1162); the lower residual series occupies operations 3576–3624. These refer to the original PDF content stream, not MATLAB source lines.

`extract_measurement_table` (L185) independently calibrates the other PDF's time/frequency axes and recovers its 48 filled blue triangles. Their agreement with the comparison's 48 points establishes the **figure-level selected class**. `DecodeComparision.pdf` p1 reports 52 decoded samples, four with SAT 71 and the remainder SAT 67; p3 explicitly labels SAT 67 as IRIDIUM 167 and SAT 71 as IRIDIUM 126. Thus 52 minus four is consistent with the 48-point class. This recovers the analyst's assertion and selection category; the original 222-burst indices, quality flags and independent internal-ID-to-NORAD verification remain missing.

The PDF metadata identifies MATLAB R2026b / Qt6.8.5, with comparison creation `2026-11-04 19:41:46 -06:00`, full-pass figure two seconds later and classification figure at 19:42:50. These are export timestamps. They neither date the RF recording nor identify the TLE retrieval or element epoch. `DecodeComparision.pdf` identifies Nils Narum as author and dates the analysis November 4, 2026.

The numerical outputs are **vector-coordinate reconstructions**. Their decimal precision describes the drawing representation, not accuracy or byte-for-byte recovery of the input arrays. No OCR, guessed points, fabricated orbital states or replacement TLEs were used. Two original figures agreeing to 0.013 Hz does not establish RF accuracy to 0.013 Hz.

The lower-panel residuals were converted to Hz and RMS computed as `sqrt(mean(r**2))`. Independently, the upper observations were calibrated in Hz and a new cubic spline through the drawn fitted curve was evaluated at observation times. The close agreement validates axis/sign/unit extraction and the figure's rounded RMS. The latter operation is an interpolation of an already fitted plotted curve, **not a fresh SGP4 prediction or fit**.

## Fit parameters: what is still unresolved

| Quantity | Current status |
|---|---|
| NORAD 43931 / IRIDIUM 167 | Explicit analyst association in figures; no independently validated reception mapping supplied |
| 48 selected points | Recovered as approximate figure coordinates; all match the decoded-167 class |
| Frequency offset -7 Hz | Verified printed legend; original unfitted model unavailable, so parameter not independently re-estimated |
| Time lag -0.1 s | Verified printed legend; whether model uses `t+lag` or `t-lag`, and where lag enters UTC, is unknown |
| Reported 9 Hz RMS | Supported by figure-derived 8.9167 Hz RMS; exact source-array RMS unavailable |
| Objective | Missing: unweighted/weighted least squares, robust loss, bounds, grids and fitted parameter set cannot be determined |
| Selection mask | Decoded-167 plotted class recovered; original raw-burst/decoder mask and rejection policy missing |
| Carrier | Companion screenshot implies channel 7 reference 1,626,270,833.333333 Hz; application to the Nils fit is a supported hypothesis, not authenticated original configuration |
| Frequency correction attribution | -7 Hz is a common fitted correction; receiver LO, transmitter offset and other model bias cannot be separated |
| Measurement covariance | Unrecovered; no 9 Hz or 13.38 Hz RMS is automatically converted into sigma or R |

Re-fitting offsets against the already adjusted PDF curve would be circular and cannot verify the original -7 Hz/-0.1 s result. There is no new claim of exact historical reproduction.

## New extraction from original IQ

`tools/probe_october_iq.py::stream_windows` (L32) reads the deflated five-minute IQ sequentially once, retaining 48 nonoverlapping 24 ms windows and discarding other samples without extraction. Full decompression verifies CRC and computes the complete member digest. Signal processing uses **2,764,800 complex samples** (1.152 s total under the 2.4 Msps hypothesis). Four representative windows are visualized. `window_bounds` (L22) explicitly converts complex-sample counts to byte offsets; no Spring int16-scalar/complex-sample confusion is inherited.

`tone_probe` (L68) assumes `(byte0+j*byte1)` offset-binary uint8, removes local DC, and searches a fixed +/-45 kHz band around the companion channel 7 reference. A 2048-point Hann FFT identifies a coarse spectral line; mixing, an 8 kHz sixth-order zero-phase lowpass and an unwrapped phase-versus-time regression yield a **tone-frequency hypothesis**. A short maximum-energy fit proved unstable (four initial probes differed by 22–289 Hz). The final analysis uses the same two fixed interior-prefix intervals for every figure point: +0.25 to +1.75 ms, and +0.25 to +2.00 ms. Their choice follows the observed narrowband prefix; it is not optimized per point against the figure's frequencies. Figure times supply the prefix-origin hypothesis, so burst detection is not independent.

For all 48 points the first interval yields 13.3808 Hz RMS difference from plotted frequency, with max 36.9677 Hz. Changing the endpoint yields 15.9357 Hz RMS changes and a large individual change near the transition to modulation. This is direct evidence that the original IQ can support useful fine-frequency extraction, and that prefix boundaries/filter transients/modulation must be resolved before admission. The algorithm does not decode bits, validate channel identity, estimate LO calibration or attach UTC/NORAD. Every output explicitly has `navigation_admissible=False`; no spectral peak is promoted into a Doppler measurement.

## Reproduction commands and testing

Run from the workspace in PowerShell, supplying a **new** output directory each time:

```powershell
$env:PYTHONPATH = "$PWD\.audit_dependencies;$PWD\src"
python -B tools/audit_october_archives.py --output docs/october_doppler_recovery/archive_repeat
python -B tools/recover_october_vectors.py --output docs/october_doppler_recovery/vector_repeat
python -B tools/probe_october_iq.py --output docs/october_doppler_recovery/iq_repeat
python -B -m unittest discover -s tests -v
```

Dependencies reuse the existing workspace scientific packages (NumPy, SciPy, pypdf, matplotlib). No new package or RF/TLE dataset was downloaded in Stage 9.1. All tools read originals; outputs use exclusive new directories. Earlier scan/probe attempts remain labeled by version, and failed metadata/vector-layout attempts are retained separately. Final outputs are **archive_scan_v3, vector_v3, iq_probe_v2**.

Thirteen focused tests in `tests/test_october_doppler_recovery.py` cover recursive packages/chart data, traversal-safe non-extraction, duplicate ZIP rejection, graphics transforms, tick calibration, source digest refusal, actual 48-point/RMS/classification recovery, nonpromotion of log associations, streaming hashes/bounds/truncation, complex-sample timing and positive/negative phase-frequency signs. The final complete regression log is [regression_tests_final.txt](docs/october_doppler_recovery/regression_tests_final.txt). **All 331 tests passed in 24.481 s**, including the 13 focused Stage 9.1 tests. Existing navigation implementation was not changed.

## Path to admitted real Doppler

1. Recover the minimal historical inputs in the checklist: original observation/decoder output and burst indices; original orbital elements and UTC anchor; original fitter/configuration. Use recovered figure points as cross-checks, preserving their approximation status.
2. Certify IQ encoding/rate/RF sign and continuous sample timeline against original acquisition settings and a reference decode. Implement data-driven burst/prefix boundaries with exclusion of filter-edge and modulated samples; retain multiple candidate carriers until decoded channel/identity evidence resolves them. Compare frequency estimators and hold out bursts; derive uncertainty empirically with temporal/common-clock correlation.
3. Establish protocol SAT 67 -> spacecraft IRIDIUM 167 -> NORAD 43931 independently for this capture. Visibility and fitted Doppler similarity alone do not authenticate this chain. Tie each accepted decoded frame to its exact IQ sample interval and quality record.
4. Obtain original October elements with source/epoch and archive UTC/EOP/leap inputs. Use existing `OrbitPropagator` at certified reception epochs, returning SI ECEF position/velocity. Preserve current element-age and frame policies; use signed line-of-sight range rate, not velocity norm.
5. Form received-minus-confirmed-nominal Hz with explicit correction bookkeeping. Retain one physical receiver oscillator and keyed transmitter nuisance priors, their cross covariance, orbit/time/calibration uncertainty and unique acquisition IDs. Do not subtract the fitted -7 Hz and also estimate it again as receiver state.
6. Admit only certified records through existing `CarrierAssignment`, `SatelliteState`, `Acquisition`, `prepare_batch` and `DopplerTracker`. Keep all current epoch, covariance, freshness, duplication, conditioning and NIS gates. Coarse initialization must retain current train/holdout, ambiguity and covariance-handoff requirements. Consumed RF data must not be replayed as fresh updates.

The current deliverable is a real-RF evidence recovery path, not a rebuilt EKF or an enabled real-data adapter. Missing evidence continues to block admission; the new numerical artifacts make the remaining reproduction checks concrete.
