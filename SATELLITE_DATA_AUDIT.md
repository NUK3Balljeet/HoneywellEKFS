# Satellite data audit

Audit date: 2026-11-14 (America/Chicago). Scope: the two new Honeywell ZIP archives and `capture_ira_10min-002.iq` in the project root. This document supersedes proceeding immediately with Stage 6; implementation awaits review of this audit.

## 1. Findings and readiness

The archives contain real Iridium burst-frequency logs, decoded internal satellite IDs, acquisition notes, Doppler comparison figures, two inertial-logging source files, three legacy MATLAB IQ workspaces, and background/design documents. They do **not** supply a reproducible satellite propagation or Doppler extraction implementation. No standalone TLE element file, RF configuration file, GNU Radio flowgraph, Python processing script, machine-readable fitted Doppler table, or complete RF timing/calibration record was found in the inventory.

These are useful inputs to an offline validation pipeline, but they are not yet ready for direct Stage 5 filter correction. Absolute burst frequency is not pure Doppler; satellite association, nominal channel frequency, capture epoch, frequency calibration, and measurement covariance require verification first. No ORBCOMM recording or decoded ORBCOMM observation was identified.

Key evidence boundaries:

- Acquisition notes explicitly give a tuning frequency of **1625.8 MHz**, a sampling-rate setting of **2400000**, gain **40 dB**, dates, approximate start times, and receiver coordinates for five- and ten-minute recordings.
- The exact SDR model, recorded sample encoding, I/Q ordering, number of hardware channels, clock/reference configuration, and hardware UTC epoch are **not established** by the supplied recording metadata.
- The root file size agrees exactly with ten minutes of interleaved unsigned-byte complex samples at 2.4 MS/s. This is a consistency check, **not proof of format, duration, or linkage to the notes**.
- `sat:067`, for example, is an Iridium protocol internal ID, not NORAD 67 or necessarily spacecraft named IRIDIUM 67. NORAD 43931 appears in comparison figures as an analyst association, not a verified mapping supplied with raw evidence.
- Published figures demonstrate previous analysis effort. They do not independently establish navigation accuracy, reliable satellite identification, calibrated Doppler uncertainty, or covariance consistency.

## 2. Inspection method and preservation

The first inspection used ZIP central directories only: all paths, uncompressed/compressed sizes, CRCs, directory flags, timestamps, and encryption flags were inventoried before content inspection. ZIP files were never unpacked wholesale. Selected small members were subsequently read through `zipfile` in memory; selected presentation images and PDF copies/renderings were written only to an analysis directory outside the project. Office XML, slide notes, workbook cells, and internal member lists were examined. Relevant project PDF text and selected graphical pages were inspected. The three MATLAB workspaces were inspected for headers, variable descriptors, and complex-array flags without loading their large arrays. General reference textbooks were classified as references, not treated as project implementations; image-only handwritten notes are not a reliable searchable source inventory.

For the root IQ recording, only three 65,536-byte windows were inspected: at offsets 0, 1,440,000,000, and 2,879,934,464. Distinct IQ bytes examined: **196,608** (approximately 0.00683% of the file). The same windows were read again for final preservation checks: cumulative IQ bytes read **393,216**. No FFT, full-record decode, or full-record memory load was performed. Archived IQ payloads were not decompressed. Full ZIP SHA-256 hashes were computed with 1 MiB streaming reads; a full decompression/CRC integrity test of every archive payload was intentionally not performed.

| Label | Root filename | Bytes | Entries | Uncompressed member bytes |
|---|---|---:|---:|---:|
| A | `Honeywell 2026 Fall -20261115T004107Z-1-001.zip` | 135,919,597 | 44: 42 files, 2 directories | 285,807,575 |
| B | `Honeywell 2026 Fall -20261115T004107Z-1-003.zip` | 522,011,150 | 43 files | 1,622,252,369 |
| IQ | `capture_ira_10min-002.iq` | 2,880,000,000 | One root file | — |

Neither ZIP has encrypted members, duplicate member names, or an archive comment. Both have the common member prefix `Honeywell 2026 Fall /` (including the space before `/`). The numbered filenames suggest an export split, but do not establish that the root IQ is the missing ZIP part, or that every source-project file has been provided.

Preservation fingerprints:

```text
A SHA256 c2c6f52e1c26a4c8cf82881018eb2f1369a8b701ddf9b1529413abdee37864b3
B SHA256 f733b6bf3c7ce0ff464111422f298a5cf0a788c82fa5aab70399251a7e9fea97
IQ window offset 0:
  48f6ece4c4b5c7fb82a51f5120e462f2e326ddbc81bc167ac4624ff63a7b0126
IQ window offset 1440000000:
  fa0c215aa8ed5d57d753b1deac7333d91dad1ee4dc52c8e1a3d14875ca21ae16
IQ window offset 2879934464:
  9c313aee1079f4d490183d13882b94bdda1a976ab1690d18d89fda8a85a7ec8f
```

These IQ fingerprints cover only the stated windows. They are not a full-file integrity hash. Final checks matched original ZIP/IQ sizes and modification timestamps, both ZIP member path/size/CRC inventories, and all three IQ window hashes. Original ZIP/IQ files were opened read-only. No original dataset, Arduino, dashboard, or navigation source was modified during this audit.

## 3. Acquisition metadata and IQ format

Primary source: A, `Tyson/Data/5 and 10 minute recording info.docx`.

| Field | Five-minute recording | Ten-minute recording | Evidence/qualification |
|---|---|---|---|
| Written start | 10/30/26 18:59 | 10/30/26 19:41 | No explicit timezone or start seconds in the capture entries |
| Latitude, longitude | 44.987777, -93.234399 | 44.987374, -93.231784 | Receiver coordinates in notes; survey method/datum/uncertainty absent |
| Tuning center | 1625.8 MHz | 1625.8 MHz | Acquisition setting, not satellite nominal carrier |
| Sampling-rate setting | 2400000 | 2400000 | Consistent with 2.4 million samples/s; recording datatype still needed |
| Gain setting | 40 dB | 40 dB | Gain stages, AGC state, and calibration absent |
| Written duration | 5 min | 10 min | Actual sample count requires encoding confirmation |
| Height used by analyst | — | 250 m; note cites approximately 253 m from Google | No verified antenna height or ellipsoid/MSL datum |
| Analyst absolute anchor | — | `2026-10-31 T00:41:06.203` | Note says this was used for results after a DST concern; no hardware-time provenance |

If the written local times mean Minneapolis civil time, October 30, 2026 is CDT (UTC−05:00); 19:41 then corresponds to October 31 00:41 UTC, and 18:59 to October 30 23:59 UTC. This conditional interpretation does not authenticate the analyst's extra 6.203 seconds. Do not use a November CST offset for an October 30 capture. Filesystem/ZIP creation times and export names are not acquisition timestamps.

### What can and cannot be determined exactly

| Property | Audit conclusion |
|---|---|
| Container/header | `.iq` extension; no recognizable self-describing header in the inspected prefix. Extension alone defines no encoding. |
| Encoding | **Unverified.** Byte values near 127/128 in the sampled windows are compatible with offset-binary uint8. Signed/unsigned interpretation, I/Q ordering, scaling, conjugation, and channel layout are not documented. |
| Sample rate | Capture note setting is 2400000; actual clock rate/error and dropped-sample history unknown. |
| RF center | Capture note setting is 1,625,800,000 Hz; LO error and any digital frequency shift unknown. |
| Channels | A single contiguous IQ file is present. Number of RF inputs, I/Q interleave, channel routing, antenna/polarization, filter bandwidth, and decimation cannot be established. |
| Timestamp reference | Minute-level written start plus an analyst-selected ten-minute epoch; no verified first-sample UTC/PPS/time-tag mapping. Parsed logs have file-relative times. |
| SDR | **Exact model unknown.** Meeting notes explicitly say the model was not remembered and needed checking. USRP discussion is not sufficient to identify the capture device. |
| Clock | GPSDO, external 10 MHz/PPS, internal oscillator, common LO/sample clock, and lock status not recorded. |
| Loss/clipping | Cannot be certified from small byte windows. No overflow log or continuous sample counter is supplied. |

Byte-count consistency, conditional on one complex sample being two bytes and Fs = 2,400,000 complex samples/s:

```text
root IQ:          2,880,000,000 / (2 × 2,400,000) = 600 s
B five-minute IQ: 1,440,000,000 / (2 × 2,400,000) = 300 s
A capture_ira.iq:   144,000,000 / (2 × 2,400,000) =  30 s
```

Other encodings imply different durations. The short IQ has no independently established capture epoch. PDR hardware comparisons mention RTL-SDR Blog V3 and SDRplay RSP1B; lab discussions mention USRP equipment. These are design alternatives/discussions, not reliable device attribution. Weekly meeting notes still list SDR model, GPSDO/10 MHz reference, and shared time source as questions to resolve.

## 4. Available measurements and identifiers

### Machine-readable parsed logs

| Quantity | A: `gr_iridium/5min.parsed` | B: `gr_iridium/10min.parsed` |
|---|---:|---:|
| File bytes | 169,616 | 266,637 |
| Text lines | 331 | 621 |
| Parseable frame-header rows | 330 | 620 |
| File-relative time span [s] | 1.3157617–299.1220986 | 1.1856011–599.5061316 |
| Estimated frequency range [Hz] | 1,626,068,992–1,626,470,784 | 1,625,749,888–1,626,467,200 |
| Demodulation confidence range [%] | 43–100 | 46–100 |
| IRA records | 28 | 16 |
| ITL records | 51 | 219 |
| RAW / IRI / IMS / IME records | 132 / 86 / 30 / 3 | 198 / 147 / 36 / 4 |
| Internal IRA IDs, including invalid records | 067: 26; 071: 1; 000: 1 | 065: 7; 072: 4; 099: 4; 000: 1 |
| Lines containing `ERR:` | 222 | 350 |
| Lines containing `TRUNCATED` | 3 | 2 |
| Lines containing `UNCLEAN` | 1 | 0 |
| Lines containing `Access code missing` | 49 | 89 |

Counts of text flags overlap and are not a calibrated valid/invalid classification. Both logs begin with a nonmeasurement GNU Radio buffer diagnostic. Header times are nondecreasing; neither log has repeated exact (time, frequency) pairs under this inspection. This does not prove that distinct decoded rows represent independent RF observations.

The upstream format defines relative time in milliseconds and estimated burst frequency in Hz, followed by demodulation confidence, signal/noise/SNR diagnostics, symbol length, and direction. Confidence is not frequency standard deviation. An `-eNNN` suffix records parser correction counts, not satellite identity. These files use `u-capture_ira_...` rather than an embedded Unix-start timestamp. IRA IDs are internal 7-bit identifiers; IRA position fields can alternate between spacecraft and beam-footprint locations. Their displayed latitude is a rough geocentric conversion. Consequently, decoded positions must not all be used as satellite ECEF states. See the [upstream parser format](https://github.com/muccc/iridium-toolkit/blob/master/FORMAT.md); the exact decoder revision used for these files is absent.

All frequency values in each supplied parsed log lie on a 128 Hz difference lattice. That observed output quantization is not an estimated noise variance or proof of the underlying estimator resolution. It also means these logs are not demonstrably the source of the finer-frequency 9 Hz residual plot. No calibrated Hz² covariance accompanies any row.

ITL records provide additional plane/index candidates. Five-minute text includes `P3 S05`, `P3 S06`, `P3 R02`, and incomplete entries; ten-minute text includes `P3 S10`, `P3 S11`, `P4 S10`, relative indices, and incomplete entries. These are additional association clues, not a ready NORAD mapping. Some malformed IRA records contain ID 000, zero coordinates and altitude −6355 km; they must be rejected as observations, not interpreted as physical spacecraft.

### Figures and prior analysis results

- A, `Notes_NTGN/Iridium_Decode_Figures/5Min/measurement_table.pdf`, page 1: figure title reports **52 decoded + 115 associated by Doppler, 55 rejected**; labels include IRIDIUM 126, 132, 167. Despite its name, this is a plot, not a supplied numerical measurement table.
- A, `.../DecodeComparision.pdf`, page 1: analyst reports 229 candidate samples, seven duplicates, 222 bursts, 130 unique-word failures, 31 header-error-correction failures, one nonsensical attitude result, 28 error-free and 24 corrected samples. Of 26 satellite-position decodes, 19 are called reliable. It reports predominantly internal ID 67 and four ID 71, unlike the packaged gr-iridium log with only one ID 71. Different selection/decoder paths are therefore present; do not merge counts as one dataset.
- B, `.../doppler_vs_tle_sat_norad_43931.pdf`, page 1: 48 fitted observations; displayed fitted offset **−7 Hz**, lag **−0.1 s**, RMS **9 Hz**, receiver 44.9878 N, −93.2344 E. These are reported fit results, not recomputed audit results. Fitting time/frequency offsets changes residuals and degrees of freedom; RMS is not automatically measurement sigma.
- B, `.../the_whole_pass_norad_43931.pdf`, page 1: predicted Doppler and elevation around the recording with the same fitted offset/lag. Underlying element lines, TLE epoch, EOP, frame conversion, code, exact f0 and numerical fit table are absent. Elevation is plotted; no numerical visibility series can be reproduced from this figure alone.
- A, `Tyson/Data/Decoded Signal Results.pptx`: twelve slides; raster figures show demodulated bursts, internal IDs, channel hypotheses, and accepted nominal-carrier-offset hypotheses for both recordings. These are analysis images and terminal screenshots, not source or machine-readable fitted observations.
- A/B, `gr_iridium/*frequency_vs_time.png`: ordinary and `--harder`-labelled plots exist. The harder-decoder parsed logs and exact commands are not included; harder plot points cannot be attributed automatically to the ordinary logs.
- B, `Tyson/10_30_2026_NewCapture/predicted_SAT_overhead_10-30-2026.pdf`, pages 1–4: predicted named spacecraft 172 at 18:00, 118 at 18:30, 126/167 at 18:59:30, and 126/167/132 at 19:00:25. It says three are in view only through approximately 19:00:25. These are scenario-viewer predictions, not confirmed received identities or raw TLE records.
- B, `Tyson/Iridium140.pdf`: explicitly labels capture date/time unknown, uses an arbitrarily selected October evening with `iridium_predict.m`, and calls decoder buggy. Screenshots show prediction output, but the `.m` file itself is absent. It must not be used to establish the timestamp/identity of the later recordings.
- B, `Notes_NTGN/Iridium_Notes/Parked_vs_Active_Iridium105&166.pdf`: graphical historical altitude/element plots identify names SV105 / catalog 41921 and SV166 / catalog 43570. This supports the importance of operational status checks; it is not an association to either capture or an archived TLE dataset.

There are no complete original TLE element lines or directly loadable ephemerides identified in these project data artifacts. Mentioning CelesTrak, SGP4, catalog numbers, or displaying orbital predictions is not equivalent to supplying the elements used. Recently obtained Stage 6 fixtures elsewhere in the checkout are separate from these archives and do not establish contemporaneous orbital truth for October 30.

## 5. MATLAB workspaces and reusable source

### Legacy raw-IQ MATLAB arrays

B contains three MATLAB level-5 workspaces in `Notes_NTGN/Iridium_Notes/RecoveringRawIQ_25-2026/`:

| File | Compressed MAT file bytes | Header creation date | Variables |
|---|---:|---|---|
| `RawBreakup1_1.mat` | 23,097,977 | 2025-11-19 08:56:43 | `complex_signal`, 12,500,000 × 1, complex double |
| `RawBreakUp1_2.mat` | 22,920,644 | 2025-11-19 16:57:47 | Same |
| `RawBreakUp1_3.mat` | 22,990,500 | 2025-11-19 16:58:01 | Same |

Headers identify MACA64; complex-array flags confirm complex values. Each array would occupy about 200 MB uncompressed (real and imaginary float64 arrays); none was loaded. Only `complex_signal` was listed: no Fs, RF center, capture epoch, channel configuration or satellite IDs. The 2025 MAT creation dates and folder name indicate legacy material; they do not establish acquisition dates or a relationship to the October 2026 recordings. These are data arrays, not MATLAB processing functions.

### Actual source files included

| Member | Functionality evident from source | Reuse/limits |
|---|---|---|
| A `Notes_NTGN/AllanVariance_Files/log_imu.m` | MATLAB serial raw-IMU logger; 115200 baud, sequence checks, raw-count CSV, 60 s buffering, host/start-time annotations, stop GUI and stall handling | Useful acquisition provenance and dropout-checking patterns. Not Doppler extraction, orbit propagation, or Allan analysis. Test-mode dependency `FakeImuPort.m` absent. Not executed or hardware-verified in this audit. |
| B `Notes_NTGN/AllanVariance_Files/ism330_allan_logger.ino` | ISM330DHCX raw Arduino logger, register configuration, data-ready checks, microsecond timestamps and sequence numbers; source comments/config specify 104 Hz, ±2 g and ±500 deg/s | Existing inertial acquisition reference only; do not transfer its scale factors to BNO055. `micros()` wrap and clock synchronization need handling. No matching raw logger CSV is included in these ZIPs. |
| A `PDR/RiskMatrix.tex` | Risk-matrix document source | Documentation only |

No other standalone `.m`, `.py`, `.ino`, `.c`, `.cpp`, `.h`, `.grc`, configuration, or CSV processing file appears in the outer archive inventory. Office-package internal inventories did not reveal embedded standalone processing source. Script names and screenshots in documents establish prior work existed, not that its implementation has been supplied.

### Algorithms that may be recoverable from their authors

The figures and notes support prior work on: burst detection/demodulation with gr-iridium; IRA decoding with a separate MATLAB decoder; nominal-channel selection; Doppler-to-TLE matching; fitted time/frequency offsets; and satellite visibility/propagation using a MATLAB `iridium_predict.m` tool. Their reproducibility is currently **partial/blocked by missing source and inputs**. Request the exact versions, helper functions, extraction commands, original burst records and fit tables before reusing them.

The externally linked [gr-iridium project](https://github.com/muccc/gr-iridium) supplies burst detection/demodulation; [iridium-toolkit](https://github.com/muccc/iridium-toolkit) supplies decoding and satellite-mapping utilities. These upstream repositories are leads, not bundled dependencies with a known version. Pin the actual acquisition versions and inspect licenses before incorporating code. The research papers on interpolated DFT, tracking, receiver architectures and multi-constellation SDR provide methods, not an implementation proven against these recordings.

## 6. Connection to the existing Stage 5 model

Existing implementation: `src/honeywell_nav/doppler.py`, `state.py`, `oscillator.py`, and `synthetic_doppler.py`; mathematical contract: `DOPPLER_MODEL.md`. `SatelliteState` requires explicit ID/constellation, ECEF position [m], ECEF velocity [m/s], carrier [Hz], transmitter fractional offset/key, common observation epoch [s], and provenance. Doppler uses a 17-dimensional navigation/receiver-oscillator error state and supports transmitter nuisance uncertainty. Barometer Schmidt nuisance cross-covariance must remain intact through subsequent RF corrections.

The model predicts received-minus-nominal shift:

```text
z_Hz = -(f0/c) uᵀ(v_sat − v_antenna) + f0(y_tx − y_rx) + noise.
```

Required adapter mapping, **not implemented during this audit**:

| Stage 5 input | Available lead | Required verification |
|---|---|---|
| Observation epoch | Parsed relative milliseconds + written/analyst start | Authenticate first-sample UTC, sample-clock scale, discontinuities, and latency; no arbitrary fallback epoch |
| Satellite identity | IRA internal ID, ITL hints, figure candidate names/catalog | Time-dependent internal-ID/name/NORAD association with independent evidence; preserve competing hypotheses |
| `z` [Hz] | Parsed estimated absolute burst frequency or recovered precise estimator | Determine correct nominal channel f0, sign/conjugation, frequency shifts and calibration; compute measured-minus-f0 |
| Satellite ECEF state | Prior TLE comparison plots | Obtain contemporaneous original elements and reproduce propagation/frame/time conversion with state uncertainty |
| f0 and y_tx | Nominal-channel hypotheses in figures | Trace channel plan and satellite/channel assignment to evidence; do not substitute tuning center or invent transmitter stability |
| Receiver oscillator offset/drift | No calibrated data | Characterize actual LO/sample clocks, warmup and reference locks; shared receiver state only if physically justified |
| R [Hz²] | Confidence/SNR and plotted residuals | Validate estimator uncertainty, quantization, within-burst dependence and cross-channel/common-clock correlation |
| Antenna geometry | Approximate receiver coordinates | Measure antenna position, phase-center lever arm, orientation and motion/time alignment; zero lever arm only as an explicit supported simplification |
| Freshness/provenance | Relative timestamps, filenames, parser flags | Stable observation IDs, deduplication across decoders, validity/rejection reasons and original member/row reference |

Tuning frequency is not the carrier assigned to every burst. Candidate nominal-channel ambiguity can mimic tens of kHz of Doppler and cannot be absorbed indiscriminately into receiver oscillator state. Transmitter uncertainty and receiver oscillator offset are coupled; treating both as freely estimable without prior constraints can make the system unobservable. A single pass frequency fit with fitted epoch/offset does not establish unique position or oscillator recovery. Evaluate stacked Jacobian rank/singular values under actual geometry and nuisance assumptions, then test multi-pass/multi-satellite ambiguity and covariance calibration.

No synchronized IMU/magnetometer/barometer series accompanies these RF captures, so a real fused navigation experiment cannot be reconstructed from these archives alone. Fixed coordinates may support a stationary RF residual experiment once timing and identity are established; they are not surveyed navigation ground truth.

## 7. Data quality and unresolved information

1. **Acquisition identity:** root IQ/log/note association is plausible from naming and byte counts, not authenticated by an acquisition manifest. Obtain original command line, recording software/version, source device serial/model and hashes.
2. **Encoding:** obtain dtype, byte order where applicable, complex packing/order, channel count and scaling. Validate on a bounded segment against a known reference decode before any long processing.
3. **Timing:** minute-level notes and a post-selected fractional epoch cannot support precision Doppler timing uncertainty. Resolve actual timezone, capture-start event, sample-to-UTC mapping, PC synchronization, reference lock, and dropped samples.
4. **Frequency:** obtain hardware/driver settings, actual Fs, tune corrections, RF/IF/digital shifts, gain stages, oscillator architecture, reference status, and estimator conventions. Do not infer carrier/channel f0 from tuner center.
5. **Decoder quality:** many rows are errors or incomplete. Require explicit type-specific validation, direction, error-correction handling and location interpretation. Unknown `u-` epoch prefixes must remain unresolved rather than parsed as UTC.
6. **Identity:** internal ID 000 with impossible decoded geometry is a rejection case. Candidate named satellites and NORAD 43931 have no supplied association manifest. Satellite being above the horizon does not confirm reception; Doppler similarity alone is potentially ambiguous.
7. **Reproducibility:** no exact TLEs/epochs, extraction script, complete configuration or fitted numerical table accompanies the best plot. Published 52-decode and packaged 28-IRA analyses differ. Preserve separate pipelines until their records can be reconciled.
8. **Uncertainty:** no validated Hz covariance, satellite-state covariance, timestamp covariance, antenna datum uncertainty or transmitter-frequency prior is supplied. Fitted residual RMS is conditional on the fit/model and may include selection effects.
9. **Integrity/completeness:** no producer manifest, full IQ checksum, overrun log or proof of continuous sampling. ZIP central-directory CRCs were inventoried; large IQ members were not decompressed to verify their CRC. Two export ZIP parts do not prove the shared drive is complete.
10. **Legacy data:** MATLAB arrays lack acquisition metadata and precede the current captures; do not combine them or assume concatenation order.

## 8. Recommended integration plan after review

1. **Recover provenance first.** Ask the recording/analysis authors for original capture configuration and software revisions, device identity/clock setup, exact start-time evidence, channel/encoding documentation, `iridium_predict.m` plus dependencies, custom decoder/extractor, original TLE lines with retrieval provenance/epochs, fit tables and quality masks. Obtain the harder-decoder logs separately. Record unavailable fields explicitly.
2. **Create an immutable dataset manifest.** Reference original paths/hashes without renaming or rewriting datasets. Store authoritative facts separately from inferred settings and competing hypotheses. Preserve the October 30 timing uncertainty; keep legacy 2025 arrays separate.
3. **Validate a bounded IQ segment.** Once encoding is documented, read blocks or memory-map; check packing, frequency sign, center/channel translation, rate and burst times against the supplied log. Inspect clipping, DC, spectrum and overruns with bounded resources. Do not initially decode the entire 2.88 GB recording.
4. **Import existing parsed logs through a read-only adapter.** Preserve raw rows, type, relative time, estimated RF frequency, confidence, correction flags, internal IDs and rejection reasons. Do not immediately instantiate EKF observations. Deduplicate shared RF bursts across ordinary/custom/harder paths.
5. **Reproduce historical orbital comparisons.** Resume Stage 6 with archived October 30 TLEs and explicit UTC/EOP inputs; validate TEME-to-ECEF velocity correctly. First reproduce the NORAD 43931 figure including its exact fit/selection assumptions, then independently test identity/timing alternatives and held-out bursts. Recent elements are not a substitute for contemporaneous archive inputs.
6. **Establish channel and satellite association.** Retain internal and NORAD IDs separately. Combine decoded spacecraft-location/ITL evidence, operational status, channel assignment, visibility and Doppler history. Reject unresolved associations rather than force a catalog ID.
7. **Calibrate and assess observability.** Estimate LO/sample-clock behavior from independently justified references; characterize transmitter/channel uncertainty and frequency estimator errors. Evaluate rank/conditioning, time-offset sensitivity and nuisance coupling before claiming a navigation solution.
8. **Connect validated observations to Stage 5.** Supply measured-minus-nominal Hz, synchronized ECEF satellite states, justified R and nuisance priors. Preserve receiver/transmitter and barometer Schmidt cross-covariances. Exercise dropouts, duplicates, incorrect IDs/channels, timing errors and correlated noise with replay tests before correction.
9. **Expand processing only after bounded validation.** Stream larger recordings to derived outputs in a separate location, with versioned configuration and timing/frequency quality summaries. Validate stationary RF residuals first; real fused navigation requires separately synchronized inertial data and independent ground truth.

### Acceptance gates

- No real-data correction until encoding, frequency convention, time origin and satellite/channel identity have defensible evidence or an explicitly supported uncertainty treatment.
- No reuse claim for unavailable code; recover and test it or implement a documented replacement after review.
- No accuracy claim from the 9 Hz fitted figure or orbital prediction alone.
- No Stage 6 completion claim: any previously started Stage 6 work remains paused and pending its own complete validation. This audit did not run or certify the navigation regression suite because it changed no navigation implementation.

## 9. Complete recursive outer-archive inventory

Paths below are relative to the literal common prefix `Honeywell 2026 Fall /`. Byte counts are uncompressed member sizes. DOCX/PPTX/XLSX internals were also inspected as ZIP containers; they contain Office document parts/media, not additional standalone RF source files. Directory entries are retained. No standalone nested `.zip` member exists.

### Archive A

| Member path | Bytes | Kind |
|---|---:|---|
| `Notes_NTGN/Iridium_Decode_Figures/10Min/` | 0 | Directory |
| `PDR/Photos/` | 0 | Directory |
| `PDR/RiskMatrix.tex` | 5,438 | TEX |
| `Notes_NTGN/AllanVariance_Files/log_imu.m` | 14,782 | M |
| `RolesUpdated.pdf` | 221,203 | PDF |
| `gr_iridium/5min.parsed` | 169,616 | PARSED |
| `PDR/RISK ASSEMENT MATRIX.png` | 329,001 | PNG |
| `Notes_NTGN/Iridium_Decode_Figures/5Min/measurement_table.pdf` | 48,342 | PDF |
| `gr_iridium/10min_frequency_vs_time.png` | 176,412 | PNG |
| `Tyson/9_21 discussion.docx` | 6,480 | DOCX |
| `gr_iridium/5min_frequency_vs_time.png` | 164,048 | PNG |
| `Resources/Software_Defined_Radio_Four-Element_Antenna_Array_Design_with_Nanosecond_Synchronisation (1).pdf` | 348,198 | PDF |
| `Trade Study 2/Improved Frequency Estimation by Interpolated DFT Method.pdf` | 223,049 | PDF |
| `Trade Study 2/Links to Resources.docx` | 7,395 | DOCX |
| `Tyson/Data/5 and 10 minute recording info.docx` | 7,295 | DOCX |
| `Requirement Verification Test Matrix_.xlsx` | 13,217 | XLSX |
| `PDR/Untitled presentation.pptx` | 31,780 | PPTX |
| `Honeywell Meeting Notes.docx` | 7,686 | DOCX |
| `Meeting with Dr. Gebre Notes.docx` | 564,937 | DOCX |
| `Meeting with Richard Gui Notes.docx` | 875,554 | DOCX |
| `REQUIREMENTS/Requirements Doc.docx` | 8,009 | DOCX |
| `Weekly Meetings /Weekly Meetings /Weekly Meeting Outline - TEMPLATE.docx` | 8,189 | DOCX |
| `Tyson/URS-FRS-DDS.docx` | 140,031 | DOCX |
| `Notes_NTGN/UpToPDR/RVTM - Trade Study Requirement Verification Test Matrix_.xlsx` | 6,774 | XLSX |
| `Resources/TextBooks/Suggested Reading.docx` | 567,636 | DOCX |
| `Notes_NTGN/Iridium_Decode_Figures/5Min/DecodeComparision.pdf` | 233,221 | PDF |
| `Weekly Meetings /Weekly Meetings with Joe/Week 6_ 10_15 - 10_19.pptx` | 189,242 | PPTX |
| `Weekly Meetings /Weekly Meetings with Joe/Week 9_ 11_02 - 11_06.pptx` | 225,642 | PPTX |
| `Notes_NTGN/UpToPDR/Notes&Questions_prePDR.docx` | 571,968 | DOCX |
| `Weekly Meetings /Weekly Meetings with Joe/Week 10_ 11_9 - 11_13.pptx` | 682,479 | PPTX |
| `Weekly Meetings /Weekly Meetings with Joe/Week 5_ 10_09- 10_13.pptx` | 189,470 | PPTX |
| `Weekly Meetings /Weekly Meetings with Joe/Week 10_ 10_19 - 10_23.pptx` | 302,848 | PPTX |
| `Weekly Meetings /Weekly Meetings with Joe/Week 2_ 09_21 - 09_25.pptx` | 558,516 | PPTX |
| `Tyson/Data/Decoded Signal Results.pptx` | 5,323,934 | PPTX |
| `Trade Study 2/Receiver architectures for positioning with low earth orbit satellite signals.pdf` | 1,542,238 | PDF |
| `Trade Study 2/Joint Doppler and Azimuth DOA Tracking for Positioning with Iridium LEO Satellites.pdf` | 3,726,384 | PDF |
| `PDR/Pre Instructor - PDR 2 (Last Updated 10_08).pptx` | 10,918,222 | PPTX |
| `PDR/Pre Instructor - PDR (Last Updated 10_06).pptx` | 11,540,656 | PPTX |
| `Trade Study 2/Multi-Constellation Software-Defined Receiver for Doppler Positioning with LEO Satellites.pdf` | 8,826,133 | PDF |
| `PDR/CONOPS Preliminary Design_.jpg` | 114,327 | JPG |
| `Tyson/Data/capture_ira.iq` | 144,000,000 | IQ |
| `Resources/TextBooks/Fundamentals_of_Astrodynamics_and_Applications_Vallado_Wertz .pdf` | 16,525,584 | PDF |
| `Resources/TextBooks/Understanding_GPS_GNSS_ Principles_and_Applications_Kaplan&Hegarty.pdf` | 43,807,162 | PDF |
| `Resources/TextBooks/Principles_of_GNSS_inertial_and_multi-sensor_integrated_Groves.pdf` | 32,584,477 | PDF |

### Archive B

| Member path | Bytes | Kind |
|---|---:|---|
| `Tyson/Data/capture_ira_5min.iq` | 1,440,000,000 | IQ |
| `gr_iridium/10min_--harder_frequency_vs_time.png` | 151,636 | PNG |
| `Notes_NTGN/Iridium_Decode_Figures/5Min/doppler_vs_tle_sat_norad_43931.pdf` | 42,217 | PDF |
| `Notes_NTGN/Iridium_Decode_Figures/5Min/the_whole_pass_norad_43931.pdf` | 57,138 | PDF |
| `gr_iridium/5min_--harder_frequency_vs_time.png` | 156,129 | PNG |
| `Notes_NTGN/AllanVariance_Files/ism330_allan_logger.ino` | 4,152 | INO |
| `gr_iridium/10min.parsed` | 266,637 | PARSED |
| `Notes_NTGN/UpToPDR/TradeStudy01/Weight_sensitivity_PLACEHOLDER.pdf` | 307,079 | PDF |
| `Notes_NTGN/Iridium_Notes/Parked_vs_Active_Iridium105&166.pdf` | 367,666 | PDF |
| `Tasks/week 10_19.docx` | 7,175 | DOCX |
| `Tyson/10_30_2026_NewCapture/predicted_SAT_overhead_10-30-2026.pdf` | 534,531 | PDF |
| `Honeywell email draft.docx` | 7,095 | DOCX |
| `Trade Study 2/Trade Study 2 Ideas.docx` | 7,604 | DOCX |
| `Resources/Kalman_and_Extended_Kalman_Filters_Conce.pdf` | 710,583 | PDF |
| `Weekly Meetings /Discussion/Weekly Meeting Outline - TEMPLATE.docx` | 8,653 | DOCX |
| `Tyson/Iridium140.pdf` | 262,106 | PDF |
| `Tyson/Honeywell meeting questions.docx` | 9,283 | DOCX |
| `Weekly Meetings /Discussion/Weekly Meeting Outline - 09_23.docx` | 9,173 | DOCX |
| `FMEA Analysis/Preliminary FMEA Outline.docx` | 566,315 | DOCX |
| `PDR/Systems Diagram Draft 3.jpg` | 93,189 | JPG |
| `Weekly Meetings /Discussion/9_28 to 10_2 Weekly Meeting Outline.docx` | 11,735 | DOCX |
| `PDR/Systems Diagram Draft 4.jpg` | 102,063 | JPG |
| `PDR/Systems Diagram Draft 2.jpg` | 71,057 | JPG |
| `PDR/Systems Diagram Draft 1.jpg` | 45,134 | JPG |
| `PDR/RAM.jpg` | 62,380 | JPG |
| `Notes_NTGN/Iridium_Notes/RecoveringRawIQ_25-2026/RawBreakUp1_3.mat` | 22,990,500 | MAT |
| `Weekly Meetings /Weekly Meetings with Joe/Week 3_ 09_25- 09_30.pptx` | 622,907 | PPTX |
| `Weekly Meetings /Weekly Meetings with Joe/Week 8_ 10_26 - 10_30.pptx` | 180,989 | PPTX |
| `Notes_NTGN/Iridium_Notes/RecoveringRawIQ_25-2026/RawBreakup1_1.mat` | 23,097,977 | MAT |
| `Notes_NTGN/UpToPDR/General_Structure.pdf` | 3,199,850 | PDF |
| `Weekly Meetings /Weekly Meetings with Joe/Week 4_ 10_03 - 10_07.pptx` | 622,914 | PPTX |
| `Weekly Meetings /Weekly Meetings with Joe/Week 7_ 10_19 - 10_23.pptx` | 239,359 | PPTX |
| `Resources/621.full.pdf` | 1,543,762 | PDF |
| `Notes_NTGN/Iridium_Notes/RecoveringRawIQ_25-2026/RawBreakUp1_2.mat` | 22,920,644 | MAT |
| `PDR/CONOPS Final Design_.jpg` | 51,616 | JPG |
| `Notes_NTGN/UpToPDR/10_6_BrianMtg_NTGN.pdf` | 5,671,864 | PDF |
| `Notes_NTGN/UpToPDR/preTS1_NTGN.pdf` | 8,080,330 | PDF |
| `Resources/Papers/GROUND STATION.pdf` | 3,051,903 | PDF |
| `Resources/TextBooks/Strapdown_Inertial_Navigation_Technology_Titterton&Weston.pdf` | 22,613,166 | PDF |
| `Resources/adafruit-9-dof-orientation-imu-fusion-breakout-bno085.pdf` | 6,784,761 | PDF |
| `Resources/TextBooks/Global_Positioning_System_Signals_Measurements_and_Performance_Misra_Enge.pdf` | 31,997,168 | PDF |
| `Resources/TextBooks/Aided_Navigation_GPS_with_High_Rate_Sensors_Farrell.pdf` | 6,574,662 | PDF |
| `Resources/SDR4Engineers (1).pdf` | 18,147,267 | PDF |


