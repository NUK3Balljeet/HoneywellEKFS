# Previous-team Doppler audit

Audited 2026-11-17. Result: source and intermediate offsets recovered; an end-to-end calibrated Iridium Doppler comparison is not reproducible from the supplied inputs. No implemented ORBCOMM RF measurement pipeline was found. No observations were admitted to the existing 17-state ES-EKF, and its implementation and validation rules were left unchanged.

## Scope and preservation

The actual directories are `HoneywellPreviousYearTeamGoogleDriveContent` (Drive) and `HoneywellPrviousYearGithubRepo` (GitHub). They were recursively read in place, never moved, renamed, merged, flattened or copied. Python `os.walk` and file opens used Windows extended-length absolute paths (`\\?\`); enumeration/read errors are fatal. All 72 regular files were streamed through SHA-256. There were **zero enumeration or read errors**. The longest full path in these two particular trees is 138 characters, so the reported earlier extraction failure does not imply these two current trees contain inaccessible paths.

| Archive | Files | Bytes | Contents |
|---|---:|---:|---|
| Drive | 13 | 45,610,417 | 6 DOCX, 3 PDF, 1 PPTX, 1 XLSX, 1 MAT, 1 MATLAB source |
| GitHub | 59 | 4,649,495 | 15 Python, 9 CSV, 9 JSON, 9 MAT, 4 PYC, 3 PNG, 2 C++, 2 extensionless offset logs, README, OEM TXT, INI, HPP, JPG, GIF |

**No SHA-256 duplicate groups exist either across these archives or within them. All files are byte-unique.** Several orbital files represent equivalent orbital rows with formatting/MAT-header differences; semantic overlap is not a byte duplicate. Cross-archive uniqueness does not establish that a file is original to this team.

Full individual paths, sizes and hashes: [INVENTORY.md](docs/previous_team_audit/INVENTORY.md). Machine-readable inventories: [initial](docs/previous_team_audit/inventory.json) and [replay-verified](docs/previous_team_audit/replay_v2/inventory.json). [Cross-archive duplicate result](docs/previous_team_audit/replay_v2/cross_archive_duplicates.json) is empty. The replay rehashed all originals after processing and verified unchanged contents. Archive credential configuration was hashed but its contents were not displayed or used.

No `.grc` flowgraphs, standalone `.iq`/`.wav`/`.ci16` recordings, decoded message logs, complete capture manifests, raw `raw_break_up_*` chunks, extracted burst text files, or raw two-line orbital element strings occur in these two trees. The Drive MAT file is a real complex sample array, discussed below. Root recordings and older Fall ZIPs are separate evidence, not files silently attributed to these archives. A supplemental search of the already-existing `Previous_Team` and `Honeywell-20261117T090616Z-1-002` trees found copies of the same named source families, not the missing historical MATLAB pipeline. No `Honeywell_Final_EKF.py` exists anywhere in the current workspace tree (case-sensitive spelling and wildcard search were checked).

## Source citation convention

Below, `P/` means `HoneywellPrviousYearGithubRepo/Python_Parsing/`; `S/` means `HoneywellPrviousYearGithubRepo/projProp/srcProp/`; `O/` means `HoneywellPrviousYearGithubRepo/projProp/`; `D/` means `HoneywellPreviousYearTeamGoogleDriveContent/`. `L` is a one-based line number in the actual preserved source. [SOURCE_SYMBOLS.md](docs/previous_team_audit/SOURCE_SYMBOLS.md) indexes functions/classes. Office documents have no source-code function or line numbers; citations instead identify document section or slide, with searchable derived text under `docs/previous_team_audit/`. Negative findings mean absent from the complete inventory/source review, not a claim that the team never wrote the missing code.

## Dependency map

| Actual source | Required input | Intermediate/output | Evidence and status |
|---|---|---|---|
| `D/Subsystems/SDR/Wav2CI16.m` | `14-48-19_1626000000Hz.wav` | interleaved signed int16 `SpringSignal_1626Mhz_14:48.19.ci16` | top-level L3-30; input absent; output name contains a Windows-invalid colon |
| `P/doppler.py` | numeric-sorted `SpringSignal/raw_break_up_*` chunks | complex IQ, FFT peaks, channel candidates, grouped offsets | `main` L20-63; chunks absent; three groups of ten files attempted |
| same | grouped offsets and raw chunks | `extractedf/channel_*_runningframe_*.txt`, `dopplershiftsnew` | `extract_frames_coarse` L67-87, `log_shifts` L92-107; original offset logs present, extracted IQ absent |
| `P/Main-demodparse.py` | `extractedf/channel_151.0_runningframe_45.txt` | bits, sync position, LCW bits, printed candidate SAT ID | top-level L76-100; input absent; screenshot exists in Drive slide 10 |
| `P/InitialDemodSkeleton.py` | already basebanded/corrected/filtered burst, SPS | timing phase, symbols, hard bits | `demod_iridium_for_soop` L82-130; preprocessing assumptions are not fulfilled by a connected caller |
| `P/parseiridiumframe.py` | bits | candidate ID dictionary | `parse_iridium_frame` L1-32; calls undefined `bits_to_int`, not imported by Main |
| `P/diagnostics_satid_check.py` | previously aligned bit array | alternative bit-order ID interpretations | `diagnostics_for_candidate` L39; diagnostic only, no calibrated identity result |
| `O/TLEdownload.py`, `O/TLEdl2.py` | Space-Track credentials/network | reduced orbital JSON/CSV/MAT | `fetch_gp` L155 / L174; original scripts would download/write; not executed |
| `S/SatIDmap.py` | integer assumed spacecraft ID | NORAD lookup | `CORRELATIONS` L1-86, `getNORADid` L88-92; table lacks mapping provenance |
| `S/Satellite.py` | reduced JSON keyed by `ID_NORAD`, UTC | SGP4 TEME, ITRS km and km/s | `__init__` L11-55, `satPropagateSetTime` L77-103 |
| `S/main_test_0.py` | ID 100, March JSON, hardcoded San Diego position/time | visibility and erroneous unsigned Doppler printout | top-level L7-45; prediction example, no measured-data reader |
| `S/test.py` | ID 42956, March JSON | TEME/ITRS position and elevation | top-level L9-65; separate 20:23 UTC example |
| `S/satVisVisualization.py`, `S/sat_visibility_globe.py` | mappings, JSON, times, Earth texture | 3D visibility displays/animation | `load_satellites`, `propagate_all`, `main`; no observed Doppler input |
| `O/issTest.py` | ISS OEM plus freshly requested ISS history | position/velocity comparison and PNG figures | `run_comparison` L301, `fit_error_model` L224; separate validation, not Iridium RF comparison |
| `O/C++/prototyping.cpp` | TLE strings | prototype SGP4 state | `parseTLE` L311-328 sets epoch to zero; `sgp4.cpp` empty; not connected to RF code |
| missing historical `iridium_predict.m` and decoder/fitter | October IQ/decoded bursts, carrier selection, original October TLE | NORAD 43931 fit and pass PDFs in older Fall ZIP | no source connection to Spring scripts established |

The Drive MAT is **not proven to be the input** to `doppler.py`. Nor is either extensionless output log proven to feed the decoded-ID screenshot or any orbital comparison. These are missing edges in the dependency map. Final GitHub PNGs are ISS error plots, not measured-versus-predicted Iridium Doppler plots. `D/Subsystems/OLD_subsystem_graph.pdf` is a conceptual block diagram, not executable provenance.

## Recovered signal and measurement implementation

### 1. IQ to received frequency

`Wav2CI16.m` top-level L6-29 reads stereo WAV, scales I/Q by 32767, interleaves int16 and writes binary. Its RF filename says 1626 MHz; its sample rate is merely printed from the WAV. It does not create UTC metadata or perform frequency calibration.

`P/doppler.py::load_in_raw_bin` L129-146 sorts filenames by embedded integers and reads native-endian int16; `ci_16_to_iq_format` L111-125 assigns alternating samples to real and imaginary components. `main` L27-32 sets Fs=3.2 MHz, RF center=1622 MHz, FFT N=200,000 and hop=100,000. The actual code settings override contradictory 20 MHz comments.

`stft_peaks` L224-253 takes rectangular windows with no taper, computes shifted FFTs, normalizes magnitudes by their global mean over the supplied chunk, and detects strict local maxima above 30 dB (`20 log10` magnitude ratio). Its output frequency is `(bin-N/2)*Fs/N`. The frequency lattice is 16 Hz; windows last 62.5 ms, with 31.25 ms hops. It reports window-center sample indices, not an absolute time. This is spectral-peak estimation; a peak in a modulated burst is not necessarily its RF carrier. There is no sub-bin fit, carrier likelihood, frequency uncertainty or independent calibration.

`InitialDemodSkeleton.py::coarse_freq_offset` L27-38 is a different Hann-window FFT maximum estimator within +/-200 kHz, default NFFT=2^18. `mix_down` L40-45 and `rrc` L47-62 exist, but `demod_iridium_for_soop` L82-130 does not call them: it assumes preprocessing, selects timing phase by mean magnitude, and differentially demodulates. Main feeds extracted raw complex text straight into this function at SPS=14 (`Main-demodparse.py` L76-100). No intervening resampling/filtering/frequency-correction evidence is supplied. The skeleton `read_iq` expects float32 IQ; the peak extractor expects int16. These formats must not be interchanged implicitly.

### 2. Carrier identification and sign

`P/IridiumDuplex.py::IridiumChannels.__post_init__` L8-10 constructs 240 indexed hypotheses: `1616e6 + .020833*(2*i-1)*1e6` Hz, i=0..239. This is a hardcoded approximate frequency grid, not a decoded/verified channel assignment. It even places index 0 below 1616 MHz. `duplex_comparisions` L208-220 tests every peak against every hypothesis and accepts only **30,000 < |f_nominal-f_received| < 45,000 Hz**. Its reported shift is **nominal minus received**, opposite to our EKF's received-minus-nominal convention. No nearest-channel or unique-association rule is implemented.

The replay constructs one artificial peak exactly at channel-139's nominal frequency and the actual matcher returns channel 138 at -41,666 Hz and channel 140 at +41,666 Hz. This diagnostic proves channel ambiguity in the algorithm; it is not a simulated replacement for missing observations. Archived same-time positive/negative tracks therefore cannot be assumed to be independent satellites.

### 3. Receiver oscillator correction

The comment in `doppler.py` L12-15 proposes estimating local-oscillator error from multiple channels of one satellite. No implemented estimator, calibration reference, correction application, oscillator time series or quantified oscillator uncertainty follows. `Satellite.propagateSatelliteRandomly` L130-145 adds supplied synthetic `(recDrift-satDrift)*C` to a signed projected speed. That simulation parameter is not a recovered SDR calibration. A fitted common frequency offset in the historical PDF cannot uniquely separate receiver and transmitter error.

### 4. Satellite identity

`Main-demodparse.py::force_parse_iridium_frame` L58-70 interprets nine LCW bits `[6:15]` after a 32-bit sync as an ID. The top-level routine L115-160 searches slips -10..10, penalizes IDs over 255, and rejects sync Hamming distance >6. It then takes the most frequent decoded candidate (L177-183). It provides no CRC/FEC validation or independent identity evidence. Slide 10 of `D/Honeywell SoOP Build Slides.pptx` embeds a terminal screenshot showing a single burst, correlation 24, zero slip and final candidate ID 100. Slide 8 embeds channel-offset rows (e.g. channels 194, 180, 193); those differ from the packaged logs and do not supply a UTC/identity link.

`S/SatIDmap.py` maps 100->42956 (L25) and 167->43931 (L78). Its integers follow spacecraft names such as IRIDIUM 167 in the orbital JSON. **It does not establish that a decoded protocol-internal SAT ID is the spacecraft name number.** In particular the historical protocol-ID hypotheses discussed in `REAL_IRIDIUM_DATA.md` cannot be mapped by silently adding 100 or by confusing channel indices, internal IDs, spacecraft names and NORAD numbers. The 43931 name/number in the JSON establishes an orbital object's identity, not reception of that object.

### 5. Orbital elements and UTC

`O/TLEdownload.py::fetch_gp` L155-183 requests the latest GP history and retains only name, epoch and eight numeric orbital fields. Raw TLE lines, original BSTAR and derivative fields are lost. `TLEdl2.py` L31-32 sets CASE=1 and cutoff March 10, 2026; L62 actually requests epochs **before** that date in descending order despite comments/UI saying "after". Thus its code and saved epochs agree better than its comments.

March snapshots contain Iridium epochs 2026-03-09T12:28:22.404000 through 23:39:18.613440, and ORBCOMM March 8-9. April snapshots contain Iridium April 27 and ORBCOMM April 26-27. Counts: 80 Iridium and 17 ORBCOMM entries per snapshot family. For NORAD 43931, the actual JSON record begins at L964 in both `S/TLEfile-2/IridiumTLE-2.json` and `S/TLEfile/IridiumTLE.json`; epoch at L967 is respectively **2026-03-09T22:39:34.779456** and **2026-04-27T10:23:54.996288**. Neither is the original October comparison TLE. Full field values and all snapshot epoch ranges are in replay `result.json`.

`S/main_test_0.py` L7-12 uses ID100 at **2026-03-10T08:23:00 UTC**, receiver ECEF [-2196.132,-4739.898,3434.375] km (San Diego). `S/test.py` L9-10 and visibility examples use 20:23 UTC / a 20:00-20:45 window, not a proven common capture epoch. No capture metadata reconciles these times. `satPropagateSetTime` L78-81 uses `replace(tzinfo=UTC)` even on aware inputs, relabeling a non-UTC timezone instead of converting it.

### 6. Propagation and theoretical Doppler

`Satellite.__init__` L22-55 converts JSON mean elements for `sgp4init`, uses WGS84, fixed BSTAR=3.8792e-05 and zero derivatives, and computes epoch days from JD-2433281.5. This reproduces their reduced-element propagation choice, not an exact reconstruction of the original TLE. `satPropagateSetTime` L84-103 calls SGP4 and transforms TEME position **and differential velocity together** to ITRS using Astropy, returning km and km/s; nonzero SGP4 errors raise. It lacks explicit archived EOP/leap/age policies. `satPropagate` L58-74 returns position only at wall-clock now.

`Satellite.estimatedDoppler` L172-207 computes a line-of-sight unit vector but never uses it. L201 uses the **norm** of relative velocity, and L203 multiplies that positive speed by f/c. It cannot produce approach/recession sign or zero Doppler at transverse motion. `main_test_0.py` L41-43 passes km/s into this purported m/s formula, adding a factor-of-1000 error. The correct first-order expression in our convention is `-f0/c * dot(u_receiver_to_satellite, v_satellite-v_receiver)` in SI units. The separate synthetic `propagateSatelliteRandomly` projected-speed convention must not be confused with this defective Hz helper.

`O/issTest.py::propagate_to_ecef` L151-190 and `j2000_to_ecef` L193-222 transform velocity as a separate position-like coordinate rather than a differential on the position, omitting the required rotating-frame velocity coupling (and risking dimensional transform errors). Its `fit_error_model` L224-298 fits cubic position/velocity error trends. This is **not a Doppler frequency/time fit**. Its 15-day ISS plots do not validate our target carrier observations. `C++/prototyping.cpp::parseTLE` L311-328 leaves epoch zero; it is not an accepted replacement propagator.

### 7. Measurements, fitting, uncertainty and outliers

`doppler.py::process_doppler_shifts` L156-205 averages shifts by channel and 300,000-sample bins. At the actual 3.2 MHz setting those bins last 93.75 ms, not the comment's 15 ms. It neither weights by quality nor outputs variance or sample count. `log_shifts` L92-107 stores only channel, shift, coarse sample index and file offset; no SAT ID or UTC is stored.

`load_in_raw_bin` L139 counts int16 scalars; IQ conversion halves their count. `extract_frames_coarse` L73 sums the selected group sizes, not preceding groups, without converting scalar counts to complex samples; that value is unused. Its +/-200,000 slicing L81 has no boundary check. Logs preserve local indices and group offsets, not a demonstrated global timing reconstruction. Missing chunk sizes/start UTC prevent a reliable absolute epoch.

No optimizer comparing these log rows to orbital predictions, fitted RF offsets/time shifts, Doppler RMS computation, covariance estimator, robust RF outlier model or independent held-out comparison exists in the new source. Existing cuts are the 30 dB peak threshold, the 30-45 kHz offset window, bin averaging and demod sync rejection. These are selection heuristics, not a measurement-noise model. FFT-bin spacing is not a calibrated standard deviation; fitting/selection can lower residual RMS without improving independent accuracy.

## ORBCOMM and documentary evidence

The ORBCOMM deliverables are reduced orbital snapshots, downloader filters and `D/Subsystems/SDR/orbcomm-rozhrani_02_06_2010.pdf` (protocol reference). There is no ORBCOMM IQ capture association, demodulator, decoded-message file, nominal RF assignment, Doppler observation table or real comparison. Do not apply the Iridium frequency grid to ORBCOMM.

Drive reports were text-extracted directly from DOCX/PPTX XML, preserving originals. `Honeywell SoOP Final Report.docx` sections 6.1/7.1 claim SAT100 decoding and visibility agreement, while 7.1 says gr-iridium cross-verification was unfinished; its Key Takeaways says real-Doppler EKF convergence remained out of reach. Section 7.2's ISS accuracy claims are not independently reproduced here. `Final Report 2.docx` likewise discusses simulation and incomplete real-time data. Report headings mix Spring 2025/2026; these labels must not be substituted for capture epochs. Slide 8/10 screenshots were inspected visually; extracted images/text are derived audit artifacts only. Other Drive files cover proposal, contacts/information, meeting minutes, Gantt planning, hardware and MATLAB SDR documentation. `MATLAB Documentation.docx` illustrates a B200 receiver at 1.57542 GHz, gain 8, decimation 24: this is a code snippet, not evidence of the 1622/1626 MHz recording settings.

The original October 43931 PDFs remain in `Honeywell 2026 Fall -20261115T004107Z-1-003.zip`, under `Honeywell 2026 Fall /Notes_NTGN/Iridium_Decode_Figures/5Min/`. Direct PDF text rereading corroborated the labels: 48 fitted observations, -7 Hz offset, -0.1 s lag, 9 Hz RMS and receiver 44.9878 N, -93.2344 E. These are a separate historical MATLAB analysis, not a proven output of the Spring repository. See [DOPPLER_REPRODUCTION.md](DOPPLER_REPRODUCTION.md) for reproducibility limits and the integration plan.

## Missing inputs and unresolved assumptions

1. Original `raw_break_up_*` files with ordering, scalar/complex sample lengths, dtype, endianness and capture manifest; original WAV/CI16 named in MATLAB; extracted burst file named in Main.
2. MAT capture provenance: RF tuning, sample clock, UTC start with seconds/timezone, receiver/antenna location and datum, front-end configuration and IQ sign convention. MAT file creation time is not reception time.
3. Reproducible burst association tying a frequency estimator integration to decoded bits, validated protocol identity, channel and NORAD; origin/validity of the static map.
4. Independent oscillator/sample-clock calibration and transmitter-frequency priors; no justified common oscillator correction can currently be recovered.
5. Original historical `iridium_predict.m`, decoder/helpers, October TLE lines/source/epoch, archived EOP/leap inputs, original 48 numerical observations, exact carrier/ring-alert channel, fit mask/objective/bounds and lag convention.
6. Timestamp, orbit, position, transmitter and RF-estimator uncertainty including correlations; independently assessed outliers and held-out performance.
7. ORBCOMM RF inputs and all measurement processing; the orbital snapshots alone do not constitute a measurement pipeline.
8. `Honeywell_Final_EKF.py` itself and its actual entry points if an interface to that filename is required. Current validated package equivalents are identified in the reproduction report.

No COM8 access, firmware operations, recording overwrites or orbital-data downloads were performed. Python scientific dependencies alone were installed into `.audit_dependencies` to enable offline inspection/tests; their versions and commands are recorded in the reproduction report.
