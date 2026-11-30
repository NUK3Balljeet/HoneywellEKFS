# Stage 5.5 — Real Iridium data preparation

Prepared 2026-11-14 (America/Chicago). Basis: `SATELLITE_DATA_AUDIT.md`, both original ZIP archives, the root ten-minute IQ recording, and the actual parsed log bytes. This stage prepares evidence and diagnostics; **no recorded observation was passed to the EKF**. No satellite identity, nominal transmitter carrier, absolute reception epoch, or Hz² covariance has been fabricated.

## 1. Deliverables and provenance

Final outputs are in `docs/real_iridium_v2/`. `real_iridium_v1` is an earlier preparation snapshot retained unchanged; use v2 for the final parser statistics, refined labels and bounded spectral comparisons.

- [Content-addressed dataset manifest](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/real_iridium_v2/manifest-1ab61977013c603ec4e70314d0f8de3fab38d0a01ffb6c0a7d92936fa797d53e.json)
- [Quality statistics](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/real_iridium_v2/quality_summary.json)
- [Bounded IQ checks](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/real_iridium_v2/iq_checks.json)
- [Preservation verification](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/real_iridium_v2/preservation_check.json)
- [Five-minute lossless records](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/real_iridium_v2/5min_records.jsonl) and [ten-minute lossless records](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/real_iridium_v2/10min_records.jsonl)

The manifest covers all **87** archive entries, including full paths with their literal `Honeywell 2026 Fall /` prefix. It records archive membership, sizes, ZIP CRC metadata and hash scope. **61 project members**, including both parsed logs, acquisition notes, project Office documents and Doppler figures, have full SHA-256 hashes of their uncompressed bytes. Large archived IQ/MAT and reference-library members are explicitly marked as covered by the full archive hash plus their central-directory CRC; their individual SHA-256 is null. They have not silently been labelled fully member-verified.

The two ZIPs and root IQ have complete-file streaming SHA-256 hashes. Original-file hashes, sizes and modification timestamps matched before and after preparation. ZIP-member reads did not extract or alter originals. The root IQ was hashed sequentially in **1 MiB chunks**, not loaded into an array. Full-file hashing is distinct from the bounded signal analysis below.

| Original root file | Bytes | Complete SHA-256 |
|---|---:|---|
| `Honeywell 2026 Fall -20261115T004107Z-1-001.zip` | 135,919,597 | `c2c6f52e1c26a4c8cf82881018eb2f1369a8b701ddf9b1529413abdee37864b3` |
| `Honeywell 2026 Fall -20261115T004107Z-1-003.zip` | 522,011,150 | `f733b6bf3c7ce0ff464111422f298a5cf0a788c82fa5aab70399251a7e9fea97` |
| `capture_ira_10min-002.iq` | 2,880,000,000 | `48ff29015620003be79ddeab95d328bec38853bbff1a7c4bfcd6d95f4e85e6ae` |

| Selected archive member | Archive | Full member SHA-256 |
|---|---|---|
| `gr_iridium/5min.parsed` | A (`001.zip`) | `426689b491097cab441e97759adbfce3acb625294d6a2a797400f4994c268777` |
| `gr_iridium/10min.parsed` | B (`003.zip`) | `68fefcedb3c9f49a0a00a10f5a702f7fea972a1a9c691067b8422a6a95997fbd` |
| `Tyson/Data/5 and 10 minute recording info.docx` | A | `ea81738d31404be48a75046f2bdb51a970823c1139a0da2199150d87b947d05f` |
| `Notes_NTGN/Iridium_Decode_Figures/5Min/doppler_vs_tle_sat_norad_43931.pdf` | B | `be7f0e0c054e3b6b024ac9f112f1b53861be8e7b9546f0983805847e8be5fbfa` |

### Meaning of immutable

`provenance.write_snapshot()` serializes canonical ordered JSON, names it with its SHA-256, and opens with exclusive `xb` creation. It refuses replacement even for identical content. `load_snapshot()` recomputes the content address and rejects a changed file. Revised evidence creates a new snapshot; existing snapshots are not edited. This is an append-only application contract with tamper detection, not WORM storage, a digital signature, or proof that acquisition notes are true. A privileged filesystem user can still change a file; consumers must verify its digest. Generated derived files are separate from the raw-source manifest.

### Verified facts versus written/inferred metadata

The notes explicitly report center setting **1,625,800,000 Hz**, sampling-rate setting **2,400,000**, gain **40 dB**, dates/times and coordinates. These are reported settings, not independently measured clocks or RF calibration. The manifest distinguishes them from unknowns and labels recording/log/IQ association plausible by naming and size, rather than acquisition-authenticated.

| Recording | Written local-looking start | Latitude, longitude [deg] | Remaining timing issue |
|---|---|---|---|
| Five-minute | 2026-10-30 18:59 | 44.987777, −93.234399 | Timezone and start seconds not supplied |
| Ten-minute | 2026-10-30 19:41 | 44.987374, −93.231784 | Analyst used `2026-10-31T00:41:06.203`; hardware provenance absent |

If the written times use Minneapolis civil time, October 30 is UTC−05:00; the minute-level ten-minute start then becomes October 31 00:41 UTC. No UTC conversion or extra seconds are inserted into adapter records. Notes mention analyst height 250 m and approximately 253 m from Google; antenna phase center, survey accuracy and ellipsoid/MSL datum remain unknown. File/export timestamps are not reception epochs.

## 2. Parser and API

Implementation: [parsed.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/src/honeywell_nav/recorded_iridium/parsed.py), [provenance.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/src/honeywell_nav/recorded_iridium/provenance.py), and [iq.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/src/honeywell_nav/recorded_iridium/iq.py). Preparation/figures: [prepare_iridium_data.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/tools/prepare_iridium_data.py). Production navigation modules are unchanged.

```python
from honeywell_nav.recorded_iridium import read_zip_log

records = read_zip_log(
    "Honeywell 2026 Fall -20261115T004107Z-1-001.zip",
    "Honeywell 2026 Fall /gr_iridium/5min.parsed",
)
for record in records:
    # Diagnostics only: neither a Doppler value nor a UTC epoch.
    time_s = record.relative_time_s
    received_hz = record.estimated_burst_frequency_hz
    reasons = record.rejection_reasons
```

`read_log()` handles standalone binary files; `iter_records()` handles an already-open binary stream. ZIP readers require exactly one matching member, use read-only access and never extract files. Each frozen `ParsedRecord` includes:

- Relative reception time [s], estimated received burst frequency [Hz], message type and recording token.
- Internal Iridium ID where IRA/IBC supplies one; no NORAD field, inferred spacecraft name, or propagation association.
- Confidence [%], signal/noise [dBFS], SNR [dB], symbol count, direction and parser correction-count tuple where present.
- Original archive filename, full member filename, **one-based physical line number**, complete original bytes including newline, payload, quality flags and rejection reasons.

The adapter follows the numeric-frequency variant of the [upstream parser format](https://github.com/muccc/iridium-toolkit/blob/master/FORMAT.md): header times are milliseconds converted to seconds; frequencies are received burst estimates. `-eNNN` describes parser corrections. Confidence measures demodulation agreement, not frequency variance. Channelized frequency strings are retained with an unsupported-format reason rather than converted using an assumed channel plan. Internal IDs are not object names or NORAD numbers. The acquisition's exact decoder revision remains unknown.

**Every physical line is preserved**, including the initial GNU Radio diagnostic, malformed data, duplicates, invalid UTF-8 and missing final newline. `raw_bytes` is authoritative; the JSONL export stores it as `raw_bytes_base64`. Decoding and concatenating that field reconstructs the exact member bytes. `raw_text` uses UTF-8 surrogate escape for reversible text access. No original payload fields are silently discarded even when not separately interpreted.

Partial-header handling is driven by the actual logs: access-code failures can omit symbol count and direction while retaining numeric time/frequency and bit payload. Their payload words are not parsed as enormous symbol counts. Unparseable fields become null with explicit reasons. Finite/range checks reject nonfinite or negative times/frequencies, confidence outside 0–100%, invalid directions and out-of-range internal IDs. Impossible decoded geometry is flagged without discarding the raw row. Corrected-bit markers remain metadata; no arbitrary confidence threshold or error-correction weighting was introduced.

`header_valid` means a complete, structurally valid numeric header, independent of payload success. `rejection_reasons` describes interpretation/decoder failures; clean headers and even empty rejection lists **do not authorize filter use**. Every record exposes the same unresolved integration blockers: UTC epoch, satellite association, nominal carrier, frequency calibration, covariance and ECEF satellite state. There is deliberately no conversion to Stage 5 `SatelliteState`, `Acquisition` or a correction batch.

## 3. Actual log measurements and quality

Statistics below are recomputed from these two supplied logs. Historical fitted figures are not combined with them.

| Quantity | Five-minute | Ten-minute |
|---|---:|---:|
| Physical lines, including diagnostic | 331 | 621 |
| Numeric time/frequency rows | 330 | 620 |
| Complete valid numeric headers | 281 | 531 |
| Partial numeric rows missing length/direction | 49 | 89 |
| Time coverage [s] | 1.3157617–299.1220986 | 1.1856011–599.5061316 |
| Received-frequency range [Hz] | 1,626,068,992–1,626,470,784 | 1,625,749,888–1,626,467,200 |
| ITL / IRA / RAW | 51 / 28 / 132 | 219 / 16 / 198 |
| IRI / IMS / IME | 86 / 30 / 3 | 147 / 36 / 4 |
| Lines with `ERR:` | 222 | 350 |
| Truncated / unclean lines | 3 / 1 | 2 / 0 |
| Lines with any adapter rejection reason | 226 | 352 |
| Lines without such reasons, still not EKF ready | 105 | 269 |
| Frequency difference GCD [Hz] | 128 | 128 |
| Exact repeated (time, frequency) pairs | 0 | 0 |
| Timestamp regressions | 0 | 0 |
| Median inter-record gap [s] | 0.5399900 | 0.7219948 |
| Largest logged gap [s] | 8.3698777 | 7.3804909 |

Flag counts overlap. The diagnostic line also contributes malformed-field reasons; it does not represent a sensor observation. A clean record does not establish independent frequency information, valid association, transmitter stability or calibrated measurement noise.

Internal IRA candidates:

| Log | All logged ID counts | Counts with no adapter rejection reason |
|---|---|---|
| Five-minute | 67: 26; 71: 1; 0: 1 | 67: 24 |
| Ten-minute | 65: 7; 72: 4; 99: 4; 0: 1 | 65: 6; 72: 4; 99: 4 |

The ID-0 rows are rejected because they contain impossible zero-position/−6355 km geometry and/or truncation, not because zero is outside a 7-bit field. Likewise, an IRA decoded position can describe a beam footprint rather than the spacecraft; this preparation does not use these fields as satellite ephemerides. ITL plane/index text remains in payload as additional future association evidence.

### Frequency versus relative time

![Five-minute received frequency](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/real_iridium_v2/5min_frequency.png)

![Ten-minute received frequency](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/real_iridium_v2/10min_frequency.png)

The MHz axes may display a common additive axis offset; all plotted values are absolute estimated received frequency. Multiple frequency tracks can represent different channels or sources. They are not converted into Doppler by subtracting a single guessed carrier or the tuning center.

### Types, ID candidates, demodulation and invalid records

![Five-minute quality](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/real_iridium_v2/5min_quality.png)

![Ten-minute quality](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/real_iridium_v2/10min_quality.png)

Confidence ranges 43–100% and 46–100%, respectively. It is not used to manufacture Hz² variance. Histograms include numeric-prefix rows with errors to expose logging coverage; error flags and message type must be inspected separately.

### Quantization and possible gaps

![Five-minute quantization and gaps](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/real_iridium_v2/5min_quantization_gaps.png)

![Ten-minute quantization and gaps](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/real_iridium_v2/10min_quantization_gaps.png)

Every logged frequency is an exact multiple of **128 Hz**; adjacent unique-frequency differences have GCD 128 Hz. This establishes a lattice in the output, not independent uniform quantization noise or an uncertainty of 128/sqrt(12) Hz. No such covariance is assigned. The longest five-minute gap is 167.0030455–175.3729232 s; the longest ten-minute gap is 470.1764925–477.5569834 s. These are gaps between logged candidates, not proof of ADC data loss or receiver outages. Weak signals, decoding policy, visibility and other selection effects remain possible explanations. Start/end silence and duplicates across separate decoder runs cannot be excluded from these logs alone.

## 4. Bounded IQ investigation

Analysis reads five windows of **8,388,608 bytes** each: total **41,943,040 bytes (40 MiB)** per preparation run. Window limits are enforced by the API. Root-file windows use seek/read; deflated archive IQ is read only at its prefix, avoiding a deep seek that could decompress gigabytes. Derived complex working arrays are bounded by window size. Full-record hashing uses separate streaming reads and no signal array. Both preparation runs used these bounds; the final run did not inspect or decode the complete recording.

Hypotheses, explicitly not verified metadata:

```text
one complex sample = two consecutive uint8 bytes
candidate signal   = (byte0 − 127.5) + j(byte1 − 127.5), then remove local DC
assumed Fs         = 2,400,000 complex samples/s
assumed RF mapping = 1,625,800,000 Hz + baseband frequency
conditional time   = byte_offset / (2 Fs)
```

| Window | Source | Byte offset | Conditional time span [s] |
|---|---|---:|---|
| Ten-minute start | Root IQ | 0 | 0–1.7476267 |
| Ten-minute middle | Root IQ | 1,435,200,000 | 299–300.7476267 |
| Ten-minute end | Root IQ | 2,870,400,000 | 598–599.7476267 |
| Five-minute prefix | B, `Tyson/Data/capture_ira_5min.iq` | 0 | 0–1.7476267 |
| Short prefix | A, `Tyson/Data/capture_ira.iq` | 0 | 0–1.7476267 |

All inspected bytes fall in **124–131**, with channel means approximately **127.397–127.399** and standard deviations **0.666–0.709 counts**. No byte hits unsigned rails 0 or 255 in these windows. Interpreting the same bytes as signed int8 produces approximately 126-count standard deviations because the data straddle the signed boundary. Together with time/frequency agreement below, these observations support offset-binary uint8 as a strong candidate. They do not certify the ADC encoding, scale, usable resolution, full-record clipping, hardware channels or absence of sample loss. Low amplitude relative to an assumed 8-bit range may warrant investigating gain/scaling, but cannot be diagnosed without the recording chain.

![Bounded IQ hypotheses](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/real_iridium_v2/iq_hypotheses.png)

The plot uses 1 ms block powers in ADC counts² and 4096-point spectra (conditional bin spacing **585.9375 Hz**). Swapping I and Q gives `j conj(signal)`, which mirrors the spectrum. Power statistics alone cannot distinguish these orders or establish physical RF sign.

### Conditional checks at logged burst times

For six numeric log rows inside these windows, a bounded ±20 ms search compares spectral peaks in ±20 kHz bands about the expected positive baseband offset and its mirror. The ratios below are maximum-bin power divided by that FFT's median power; they are descriptive, uncalibrated diagnostics, not detection probabilities, frequency covariances or carrier estimates.

| Source log line | Relative time [s] | Logged RF minus assumed tuner [Hz] | Positive-branch peak [Hz] | Positive / mirrored peak-to-median ratios |
|---|---:|---:|---:|---|
| Ten-minute 2 | 1.1856011 | 306,496 | 306,445.3125 | 829.8 / 12.3 |
| Ten-minute 3 | 1.4555972 | 306,624 | 306,445.3125 | 299.3 / 13.0 |
| Ten-minute 380 | 300.7052628 | 301,888 | 301,757.8125 | 5,698.2 / 11.4 |
| Ten-minute 620 | 598.6961275 | 299,456 | 299,414.0625 | 629.5 / 11.5 |
| Ten-minute 621 | 599.5061316 | 299,072 | 299,414.0625 | 1,580.6 / 13.0 |
| Five-minute 2 | 1.3157617 | 270,144 | 270,117.1875 | 1,230.1 / 16.2 |

Selected positive-branch frame centers differ from logged times by approximately −1.23 to +1.33 ms. Agreement near the ten-minute file's start, middle and end and the five-minute prefix supports the candidate packing/rate/orientation **relative to these logs** and makes gross rate/order errors less plausible. This is not an independent clock calibration: the logs may have been generated with the same assumed settings. A modulated burst's spectral maximum is not its precise center frequency; the 585.9375 Hz FFT bins do not validate the logs at Hz-level accuracy. The short recording has bursts but no supplied matched log/UTC evidence. No full Iridium decoder was run, no hardware configuration recovered, and no independent calibration reference observed. Therefore encoding, I/Q order, actual sample rate and RF orientation remain **candidate/conditional**, not verified.

## 5. Historical results are separate evidence

The archived NORAD 43931 plot reports 48 fitted measurements, −7 Hz fitted offset, −0.1 s fitted lag and 9 Hz RMS. Another figure reports 52 decoded plus 115 Doppler-associated and 55 rejected candidates. These are historical analyst results with missing source numerical tables, original TLEs, code and fit-selection details. They are not recomputed here and are **not** appended to the 330/620 actual logged rows. The 128 Hz output lattice also prevents assuming these parsed logs are the source of the fine-frequency residual plot. The different custom-decoder ID-71 counts and harder-decoder plots require reconciliation with their original logs.

The audit's reported 2025-created MATLAB IQ arrays remain legacy material without Fs/center/epoch variables. They are inventoried, but not loaded or merged into the 2026 recordings. No ORBCOMM observation was identified.

## 6. Stage 5 integration readiness

| Required field/assumption | Status | Required next evidence |
|---|---|---|
| Relative observation time [s] | Available from log, file-relative | Confirm event definition, sample alignment and delay |
| Absolute observation epoch | Missing/unverified analyst hypothesis | First-sample UTC/reference and uncertainty; correct local timezone |
| Received burst frequency [Hz] | Available, quantized log estimate | Validate estimator conventions, calibration and channel mapping |
| Nominal transmitter f0 [Hz] | Missing | Authoritative channel definition/assignment for each burst; tuner center is not f0 |
| Signed received-minus-nominal Doppler [Hz] | Not constructed | Verified f0, RF sign and LO/digital-shift corrections |
| Internal Iridium ID | Available on some IRA rows | Keep separate namespace and quality evidence |
| NORAD association | Missing | Independent time-dependent association and competing-hypothesis testing |
| Satellite ECEF position/velocity [m, m/s] | Missing for observation epoch | Contemporaneous TLEs, SGP4, validated TEME-to-ECEF/time/EOP pipeline and error treatment |
| Receiver oscillator offset/drift | Uncalibrated | Device/clock architecture, references, warmup/stability data and defensible priors |
| Transmitter frequency uncertainty | Missing | Evidence-based model/priors by actual transmitter/channel; retain nuisance coupling |
| Measurement covariance R [Hz²] | Missing | Estimator validation and timing/clock/selection/correlation uncertainty; no arbitrary SNR mapping |
| Antenna lever arm/motion | Missing | Physical phase-center measurement and synchronized IMU rates |
| Observation validity/provenance | Available as preserved record metadata | Type-specific association/quality policy and deduplication across decoders |
| Simultaneous inertial/pressure data | Not supplied for RF runs | Synchronized acquisition required for real fused-navigation validation |

The Stage 5 model remains `z = -(f0/c) uᵀ(v_sat-v_antenna) + f0(y_tx-y_rx) + noise`. Estimated received frequency alone cannot fill `z`. Offset/drift, channel ambiguity, transmitter frequency uncertainty, satellite geometry and timing errors can couple strongly; do not absorb unknown channel identity into receiver oscillator state. Observability must be checked with the actual available geometry and nuisance priors. Future correction must preserve existing barometer Schmidt nuisance cross-covariance and transmitter uncertainty; none was discarded or touched in this preparation stage.

## 7. Verification and reproducibility

Tests: [test_recorded_iridium.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/tests/test_recorded_iridium.py). Sixteen tests cover real-record counts/fields/IDs and original-byte reconstruction, partial headers, diagnostics, malformed/nonfinite fields, channelized-frequency refusal, invalid geometry, repeated observations, invalid UTF-8 and line endings, read-only file access, bounded hashing, manifest exclusive creation/tamper detection, IQ window bounds/archive prefix reads, and synthetic frequency-sign/probe checks. Synthetic tone checks validate diagnostic code conventions, not the recorded RF hardware.

The full suite includes all 108 Stage 1–5 regressions, 16 existing in-progress Stage 6 tests, and the 16 new preparation tests. Its initial run exposed a pre-existing Stage 6 test-fixture error: catalog 28872 returned SGP4 status 0 at +1000 minutes although the test expected an error. Direct library inspection returned decay status 6 at +55 minutes. The test now explicitly verifies that reference status and tests exception propagation at +55 minutes. **Only that existing test fixture changed; orbital implementation did not.** This does not constitute Stage 6 completion or historical-capture validation.

Final suite log: [stage55_regression_tests_verified.txt](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/stage55_regression_tests_verified.txt). **All 140 tests passed in 28.866 s**: 108 Stage 1–5 regressions, 16 existing Stage 6 tests, and 16 new preparation tests. Earlier failed-run logs are retained to make the fixture correction traceable. Existing roundoff-scale covariance warnings remain visible rather than suppressed or clipped. No navigation performance or experimental covariance-consistency claim is made from this data preparation.

To reproduce, use Python 3.11+ with the existing covariance/orbit dependencies for all tests and `requirements-iridium-preparation.txt` for figures. Execution here used Python 3.14.7, NumPy 2.5.4, SciPy 1.18.1, Matplotlib 3.11.2, sgp4 2.27 and Astropy 8.0.2. Dependencies were installed in temporary directories, not vendored into navigation source.

```powershell
# Run in the project root with dependencies installed in the selected environment.
python tools/prepare_iridium_data.py --output docs/real_iridium_new_snapshot
python -m unittest discover -s tests -v
```

The output directory must not already exist. Source paths are anchored to the script's project root. Each run hashes all originals before/after and records preparation-source hashes. Original navigation, Arduino, dashboard, CSV, ZIP and IQ implementations/data were not rewritten by preparation. The original audit remains unchanged.

## 8. Transition to orbital and real-data validation

1. Recover original recording command/software/version, device model/serial, packing/order, rate/center/gain settings, clock/PPS/10 MHz status, overflow records and authenticated timing. Preserve the current hypotheses until supported by independent evidence.
2. Recover the custom MATLAB decoder, `iridium_predict.m` and helpers, precise numerical measurement/fit tables, harder-decoder logs, original extraction settings and contemporaneous October 30 TLE lines with source/epoch. Hash them into a new immutable snapshot.
3. Resume Stage 6 offline orbital validation with explicit UTC, archived EOP/leap-second inputs, stale-element diagnostics and TEME-to-ECEF frame-derivative velocity. Recent November elements cannot be substituted silently for October capture elements. Propagated visibility is candidate evidence, not reception confirmation.
4. Reproduce the historical 43931 comparison with its actual carrier/channel, timing fit, selection mask and raw estimates; test alternate identities/epochs, retain unassociated bursts, and validate on withheld observations. Distinguish fitted residual statistics from independent sensor accuracy.
5. Establish decoded-ID-to-NORAD associations using independent decoded/temporal/geometric evidence. Establish nominal carriers, sign, oscillator calibration and defensible covariance/correlation. Assess observability before claiming position/velocity/clock recovery.
6. Only then create validated Stage 5 measurement objects. Test freshness/deduplication, dropouts, ambiguity rejection, nuisance cross-covariance preservation and replay behavior before any real-data correction. Collect synchronized IMU/magnetic/barometric data and independent ground truth for an actual fused navigation experiment.

The data are now organized for traceable offline investigation. The remaining blockers are physical acquisition provenance, timing, identification, channel/carrier definition and uncertainty calibration; these are not resolved by a parser or by propagating a visible satellite.
