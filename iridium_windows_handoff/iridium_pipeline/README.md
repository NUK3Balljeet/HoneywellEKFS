# Iridium frequency measurements and packet decoding

One Windows x64 package for streaming raw IQ through precise-frequency measurement,
Iridium burst demodulation and IRA/IMS field decoding, followed by satellite orbit
association, predicted Doppler, RF/orbit graphs and an offline 3D globe animation.
**All processing, CSV production, matching and orchestration are C++.**
Python only draws the graphs/animation from the C++ CSVs. Prebuilt executables and
runtime DLLs are included in `bin/`.

For **live stationary position estimates on a Raspberry Pi**, use the separate
C++ Linux launcher described in [LIVE_STATIONARY_TEST.md](LEO_INS_EKF/LIVE_STATIONARY_TEST.md).
Build it on the Pi with `bash build_pi_live.sh`. It connects acquisition, IRA
decoding, Channel 3 association, SGP4 and the stationary EKF while recording;
it displays measurement age and stops on processing overruns. Pi 4 throughput
and field accuracy still require a hardware trial.

For an exploratory **stationary position estimate without an IMU**, there is now
a separate `bin/stationary_doppler_ekf.exe` stage. Edit
`LEO_INS_EKF/config/stationary_no_imu.ini` and follow
[the stationary replay instructions](LEO_INS_EKF/STATIONARY_NO_IMU_TEST.md).
It uses the existing Channel 3 Doppler CSV, explicitly assumes a fixed receiver,
and logs the deliberately deferred orbit/TX/UTC errors. It is not enabled
automatically for recordings from a moving receiver.

## Run on your 10-minute file

From `C:\Users\tpfar\Desktop\Honeywell`:

```powershell
.\iridium_pipeline\bin\iridium_pipeline.exe --input .\capture_ira_10min.iq --format u8 --sample-rate 2400000 --center 1625800000 --gain-db 40 --output .\iridium_pipeline\results\my_new_run --python .\.venv-plot\Scripts\python.exe
```

**Choose a fresh output folder for every run.** The program refuses to overwrite an
existing folder. The completed demonstration is in `results/capture_ira_10min/`.
Open its `summary.txt`, `decoded_ira_review.csv`, and `plots/` first.

Before processing, the program now asks for any missing values:

1. Recording-start UTC for the **first IQ sample**, e.g. `2026-10-31T00:41:00Z`.
2. Receiver latitude in degrees, north positive.
3. Receiver longitude in degrees, east positive.
4. Receiver **ellipsoidal** height in meters, not mean-sea-level height.

The existing orbit stage then automatically selects the newest dated snapshot in
`LEO_INS_EKF/satellite_orbits/tle_data/`, uses the decoded spacecraft positions to
associate IDs, and predicts geometric Doppler at the supplied receiver location.
It does not download orbital files; continue pasting `tleMM_DD_YY` snapshots there.
The filename-date selection and original orbit gates/algorithms are unchanged.
UTC remains user-supplied and unverified. This simple connection uses the existing
explicit approximate-EOP mode; it does **not** automatically fit a time adjustment.

Results are grouped in the same output folder:

- `plots/`: existing frequency/decoder figures.
- `orbits/`: orbit associations, trajectories and predicted Doppler CSVs.
- `orbits/plots/`: orbit/Doppler PNGs and `globe_animation.html` (open in Chrome/Edge).
- `logs/orbits.log`, `logs/orbit_plots.log`, `logs/orbit_animation.log`: stage diagnostics.
- `channel3/`: causal IRA-seeded Channel 3 frequency associations and Doppler candidates.
- `channel3/plots/`: Channel 3 RF/offset plots, prediction residuals and identity timeline.

After the orbit stage, the C++ Channel 3 tracker uses decoded IRA spacecraft
packets as identity/frequency seeds and follows subsequent PASS frequency points,
including old ambiguous `3|4` assignments. It preserves original measurements and
quality flags, rejects ambiguous associations, and never backfills earlier points
from later decoded IDs. Only Channel 3's own `measured_RF - nominal_Channel3` is
exported in `channel3/channel3_doppler_observations.csv`; IRA is the identity anchor.
This is an inferred frequency-continuity association, not a decoded Channel 3
payload ID. Read [the math, causal behavior and engineering limits](LEO_INS_EKF/satellite_orbits/CHANNEL3_TRACKING.md).
No receiver-position EKF run is authorized by these associations alone: missing
initial state/covariance, clock PSDs, synchronized UTC and SDR/TX/orbit uncertainty
remain listed in `channel3/navigation_readiness.txt`. All `navigation_ready` values
remain 0. The current main program still replays recordings; it is not a live SDR driver.

For unattended execution, supply the four values as flags, for example add:

```text
--start-utc 2026-10-31T00:41:00Z --receiver-lat-deg 44.987374 --receiver-lon-deg -93.231784 --receiver-height-m 250
```

These are example recording coordinates, not defaults for a new capture. The same
keys can be placed in the settings INI. `run.ps1` accepts `-StartUtc`,
`-ReceiverLatitude`, `-ReceiverLongitude` and `-ReceiverHeight` and forwards them.
`--no-plots` skips all graphs/animation but still runs C++ orbit prediction.
`--no-orbits` deliberately runs only the original IQ/frequency/decoder workflow,
without asking for receiver metadata. A failed requested stage prevents
`COMPLETE.txt` and leaves `run_settings.json` marked incomplete. A completed run
with zero confirmed orbit matches is possible: it does not imply successful
satellite identification or a solved receiver position.

On another computer, install Python 3 with plotting dependencies once:

```powershell
python -m pip install -r .\iridium_pipeline\requirements.txt
```

Then use `--python python`, or provide the path to that Python executable. Python
is not required for `--no-plots` runs. You can regenerate just the figures later:

```powershell
python .\iridium_pipeline\plots\plot_results.py --directory .\iridium_pipeline\results\my_new_run
```

## Other recordings

Provide the actual **complex** sample rate in samples/second, actual SDR tuning
frequency in Hz, and actual byte format. The tuning frequency is not the nominal
frequency of Channel 7. Input file duration is obtained from its byte count.

| `--format` | On-disk encoding | Bytes per complex sample |
|---|---|---:|
| `u8` | unsigned 8-bit I,Q interleaved; rtl_sdr output | 2 |
| `s8` | signed 8-bit I,Q interleaved | 2 |
| `s16le` | signed 16-bit little-endian I,Q | 4 |
| `f32le` | IEEE float32 little-endian I,Q, nominal full scale ±1 | 8 |

All formats mean `I0,Q0,I1,Q1,...`. This package accepts these four formats; it
cannot infer unknown encoding, I/Q swaps, incorrect metadata, or missing samples.
The supported configured-rate range is 100 kS/s to 50 MS/s. Successful decoding
still requires adequate captured bandwidth, signal quality and supported frames.
That range is an input-validation range, not a claim of validated live throughput
or universal decoding performance across every SDR setting.

Example with a different recording:

```powershell
.\iridium_pipeline\bin\iridium_pipeline.exe --input D:\captures\recording.cf32 --format f32le --sample-rate 2000000 --center 1626200000 --output D:\results\recording_001 --python python
```

Or edit `examples_recording.ini` and run:

```powershell
.\iridium_pipeline\bin\iridium_pipeline.exe --settings .\iridium_pipeline\examples_recording.ini --python python
```

Put `--settings` before command-line overrides. File `input`/`output` paths are
resolved relative to the settings file; command-line paths are relative to the
working directory. `gain-db` is a provenance label. `start-utc` now supplies the
orbit observation times; it does not recalibrate the IQ or establish verified UTC.
Frequency graphs use relative recording time. A partial requested RF band is explicitly reported and the
frequency scanner processes only the captured overlap. No overlap is an error.

## Main controls

```text
--rf-min 1626000000 --rf-max 1626500000
--max-difference-hz 30
--channel-gate-hz 50000
--acquisition-db 15 --decoder-threshold-db 16
--match-time-ms 10 --match-frequency-hz 2000
--window-seconds 60
--max-seconds 20
--show-channel4
--no-plots
--no-orbits
```

These are configurable engineering gates, not calibrated accuracy limits.
`--max-seconds` is useful for short trials. The full input is used when omitted.

## Processing design

1. C++ validates sample format/count and recording settings. Raw IQ is read in
   bounded blocks; the entire recording is never loaded into RAM. There are two
   streaming reads, one for precise measurements and one for packet decoding.
2. The frequency branch uses the existing 4096-point Hann FFT at 1024-sample hops
   to acquire candidates in 1626.0–1626.5 MHz. It retains the existing onset,
   short-tone, signal-quality and burst-duration checks. FIR durations/decimation
   are scaled for other sample rates. Fine zero-padded FFT interpolation and
   least-squares phase slope provide the two frequency estimates. The phase
   estimate is the main RF measurement; FFT/phase disagreement is a review flag.
3. A separate C++ RF branch detects, downconverts, filters, synchronizes and DQPSK
   demodulates captured bursts. Its anti-alias FIR uses the actual recording rate.
   Integer decimation plus fractional interpolation maps each narrowband burst to
   exactly 300 kS/s (12 samples/symbol). All CFO and timestamps use that actual
   internal rate. This fixes the old 240-vs-250-kS/s mismatch.
4. The C++ packet parser deinterleaves, BCH-corrects and extracts IRA/IMS fields.
   Parity failures, incomplete data and header-ID usability are explicit. Packet
   timestamps now refer to the correlated unique word; precise timestamps refer
   to the trimmed tone midpoint. Original sample indices remain available.
5. C++ joins a packet to a precise measurement only when the configured time and
   frequency gates give a **unique match in both directions**. Header-review rows
   remain in the packet CSV; their IDs are not silently attached to measurements.
   Unmatched or undecoded frequency measurements are retained. No identity is
   propagated along a frequency curve, between bursts, or to other carriers.
6. C++ generates channel hypotheses, offsets, statistics and plot tables. Python
   reads those tables and renders the figures. It does not implement DSP, decode
   packets, assign channels, associate IDs or write analysis CSVs.

## Channels and alternatives

Nominal carrier: `1626000000 + (2*channel-1)*(500000/24)` Hz.
The exploratory ±50 kHz gate is applied to channels 3, 4, 7, 10 and 11.
All compatible hypotheses are retained in the CSV, including ambiguous matches.
The plot shows Channels 3, 7 and 11 and the remaining visible alternatives.
**Channel 4 alternatives are hidden by default**, as requested; `--show-channel4`
shows them. Hiding that alternative does not verify Channel 3 or relabel an
ambiguous observation as unique. Hollow markers represent repeated mathematical
references for the same measurement, not additional transmissions.
Channel 10 hypotheses are always hidden in the graphs and remain in the original
CSV results. Any uniquely assigned measurements for that hidden channel remain
visible as neutral "Other carrier candidates" in the received-frequency view.

## Outputs

Each run is self-contained under its selected output folder:

```text
run_settings.json                 Recording settings and completion state
COMPLETE.txt                      Present only after all requested stages succeed
summary.txt                       Counts and interpretation notes
frequency_measurements.csv        Precise frequencies, quality and attached IDs
channel_offset_hypotheses.csv     Every compatible nominal-carrier hypothesis
ira_channel7_measurements.csv     Channel-7-compatible precise measurements
decoded_ira_review.csv            Decoded IRA fields and explicit review flags
decoded_ira_cleaner_review.csv    Selected 22 IRA columns in the requested order
decoded_ims_review.csv            IMS/MSG fields, completeness and text fragments
packet_frequency_matches.csv     Unique/ambiguous/unmatched packet joins
detection_activity.csv            Counts for 10-second plot intervals
ira_observation_gaps.csv          Consecutive Channel 7 observation gaps
frequency/                       Original frequency outputs, rejects and phase fit
decoder/                         RAW bits, packet JSONL, CSVs and frame diagnostics
logs/                            Each child process's console output
plots/                           Saved PNG figures
orbits/                          Existing C++ orbit/ID/Doppler CSVs and manifest
orbits/plots/                    Orbit PNGs and offline globe_animation.html
channel3/                        Causal IRA-seeded Channel 3 decisions and Doppler candidates
channel3/plots/                  Channel 3 RF/offset plots and association diagnostics
```

`decoded_ira_review.csv` retains the fields used in the earlier review file:
time/frequency/SNR, internal satellite and beam IDs, raw coordinate integers,
kilometre coordinates, geocentric/geodetic latitude, longitude, both altitudes,
interval/scheduling fields, pages, BCH information and raw bits. It adds sample
bounds, parity failures, `header_id_usable`, `review_status`, timestamp basis and
position-classification basis. Old reference-parser columns are not invented for
new recordings. `header_id_usable=1` is this decoder's BCH/parity policy, not an
independent verification of the entire frame or a NORAD identity.

The position-type label is inferred using **WGS-84 ellipsoidal height**: ground
when |height| ≤50 km; spacecraft when 100–2000 km; otherwise undetermined. Raw XYZ
values use 4 km units. Beam ground position describes a broadcast beam reference
location, not the receiver's location. The toolkit approximation remains as a
comparison column and does not control the new label.

## Figures

- `all_frequencies.png`: precise RF measurements across the requested band,
  including review points and matched decoded header IDs.
- `all_channel_offsets.png`: nominal-carrier hypotheses, hollow alternatives and
  matched IRA header IDs. Channel 4 is hidden by default.
- `ira_channel7_offsets.png`: Channel 7 frequency measurements; unknown IDs stay
  visible and matched IDs use star markers.
- `ira_<start>_<end>s.png`: the same Channel 7 view in configurable time windows.
- `frequency_estimator_agreement.png`: signed FFT-minus-phase differences.
- `detection_activity.png`: PASS, review and rejected acquisition counts.
- `ira_quality_over_time.png`: Channel 7 SNR, estimator disagreement and phase RMS.
- `decoded_frame_overview.png`: raw demodulations and decoded packet candidates.
- `decoded_ira_offsets_by_header_id.png`: decoded packet frequency offsets, using
  the decoder CFO estimator, with header-review points marked separately.
- `tone_phase_fit.png`: the existing best PASS candidate's phase-regression fit.

The two RF estimators have different precision and timestamps. Packet-decoder RF
values are rounded to integer Hz; the precise branch retains double precision.
No lines connect separate transmissions. The phase-fit line belongs to one tone.

## Rebuild and test

From the package folder, with MSYS2 UCRT64 g++ supporting C++20:

```powershell
.\build.cmd
.\build.cmd C:\msys64\ucrt64\bin\g++.exe tests
```

The first argument can select another compiler, for example
`.\build.cmd C:\path\to\g++.exe tests`. An optional `build.ps1 -Tests` launcher
is also included for environments that permit PowerShell scripts.
Build scripts invoke the C++ compiler plus the existing orbit CMake target and
copy executables/runtime libraries; PowerShell does not implement processing.
The package does not require WSL, GNU Radio, a Python decoder or a network service.
It has been built/tested on this Windows machine; other OS builds are not claimed.

The C++ tests cover all four byte formats, quoted CSVs, known FFT/phase frequencies
at four rates, a known real IRA packet at five rates (including a non-round rate),
decoded header fields, WGS-84 conversion and BCH/parity behavior. The 32-ms test IQ
fixture's source sample indices and recording hash are recorded beside it.
The full real-recording regression is summarized in `VALIDATION.md`.
The connected workflow has a separate small real-IQ smoke test:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tests\test_connected_pipeline.ps1
```

## Interpretation limits

This is an offline frequency/IRA decoding and forward-orbit/Doppler package, not
a complete Iridium protocol decoder or receiver-position navigation solution. A plausible BCH
header can still be misclassified, especially after corrections. Check parity,
completeness and review flags. Corrected or partial headers are candidates, not
independent ground truth. The protocol implementation has no absolute RF-power or
frequency calibration. Passing FFT/phase agreement does not certify accuracy.

Unsupported/undecodable packets and rejected precision measurements are retained
in diagnostics. Packet decoding is not a required frequency-measurement gate;
using it that way would introduce additional gaps. Counts do not establish recall
because the recording has no known list of every transmitted packet.

IMS acquisition headers are supported. Pager text fragments may be exported, but
complete-message checksum7 verification/multipart assembly is not established here;
this package therefore leaves `message_complete=0` rather than claiming verified
assembled text. No TLE, Kalman filter, CPA, receiver location or long-term track
association is implemented. See `NOTICE.md` for source provenance and licenses.

`decoded_ira_cleaner_review.csv` is an additional formatting-only view of every
row in `decoded_ira_review.csv`. It preserves the original field text and row
order, including review records. No measurements or decoder decisions change.

## Sample-based UTC timestamping

The timestamping code is C++17-compatible. `include/sdr_utc.hpp` reads a
capture-specific `.utc_model.json`; `small_json.hpp` preserves integer numeric
tokens instead of first converting Unix nanoseconds to double. No production
anchor is hardcoded. The supplied three anchors occur only in regression tests.

`frequency_measurements.exe` accepts `--utc-model CAPTURE.utc_model.json` and
automatically discovers that filename beside the input IQ file when present.
The main pipeline forwards the option, derives its start UTC from the model and
rejects a conflicting `--start-utc`. Capture/model filenames and available
metadata sample rate/center are checked. Missing models leave explicitly invalid,
blank UTC fields; an explicitly requested missing/invalid model is an error.

For the uploaded Pi capture settings, use **u8, 2048000 samples/s and
1626250000 Hz center**, not the older recordings' 2.4 MS/s/1625.8 MHz settings.

```powershell
.\iridium_pipeline\bin\iridium_pipeline.exe --input C:\YOUR_DATA\iridium_30s.cu8 --format u8 --sample-rate 2048000 --center 1626250000 --gain-db 40.2 --utc-model C:\YOUR_DATA\iridium_30s.utc_model.json --output .\iridium_pipeline\results\iridium_30s_new_run --python .\.venv-plot\Scripts\python.exe
```

The actual `.utc_model.json` remains on the Pi until copied. The review models
under `results/utc_timestamp_review_20261123/regression_models/` are explicitly
**regression fixtures**, not production replacements for that missing file.

### Equations and sample intervals

The timing oscillator variables below describe the PHYSICAL sample rate. With
`a=1+epsilon`, `d=epsilon_dot`, and `s=n/Fs_nominal`, elapsed seconds solve:

```text
s = a*tau + d*tau^2/2
tau = 2*s / (a + sqrt(a^2 + 2*d*s))
```

The stable nonnegative root avoids subtraction cancellation. The zero/negligible
drift limit is `tau=s/a`; the code rejects nonpositive physical sample rates,
invalid indices/rates, missing anchors, recording-bound violations and overflow.

```text
offset_ns = round(tau * 1e9)                 // long double elapsed calculation
UTC_ns    = int64_anchor_ns + int64_offset_ns // checked integer addition
```

An FFT over N actual input samples starting at n0 uses
`n_effective=n0+(N-1)/2`, including half-sample centers. Zero padding does not
extend its observation interval. Fine FFT and baseline FFT support are exported
separately. Candidate trigger rounding is not reused as the FFT measurement time.

The phase estimator retains the original-rate sample centers after symmetric FIR
filtering/decimation. Its raw contributing interval extends from the first center
minus FIR group delay to the last center plus that delay, inclusive. Equal-spaced
OLS samples use their midpoint. For a nonuniform OLS phase fit, under locally
linear frequency, `n_effective=mean(n)+sum((n-mean)^3)/(2*sum((n-mean)^2))`.
The effective-time method is recorded. Filter computational latency is never
added to the RF sample time, and FIR group delay is accounted for once.

`frequency/frequency_measurements_utc.csv` retains coarse FFT, interpolated FFT,
phase regression and baseline diagnostic outputs, including valid estimates from
rejected/review candidates. `frequency_measurements_utc.csv` at the run root adds
decoded header IDs only through the existing unique packet matches. Unidentified
measurements retain their timestamps and empty IDs. Every row preserves original
sample first/last/count, fractional effective sample, model/segment identity,
integer UTC and a nine-digit ISO UTC string. Estimator rows may arrive in
processing order; consumers must order by sample time, not assume CPU order is
physical order. The existing raw RF, baseband, channel-reference and measured
carrier-offset meanings are unchanged; carrier offset is not geometric Doppler
alone. Decoder correlated-unique-word time remains protocol metadata, not a
replacement timestamp for a phase or FFT frequency observation.

### Uncertainty and oscillator convention

The initial time sensitivities are:

```text
d_tau/d_epsilon     = -tau / (1+epsilon+d*tau)
d_tau/d_epsilon_dot = -tau^2 / (2*(1+epsilon+d*tau))
```

Output distinguishes the anchor heuristic PLUS/MINUS range, conditional uniform
startup-window sigma, Chrony bound, epsilon-range contribution, epsilon-uniform
sigma, provisional drift sigma contribution and detector/sample-position sigma
when supplied. With a +/-3 ppm assumed range, the diagnostic elapsed-time range
is approximately +/-3e-6*tau. The combined oscillator sigma column is deliberately
blank: separate ranges/sigmas are not silently added as if measured, independent
Gaussian uncertainties. Unavailable frequency/detector uncertainties stay blank,
not zero. The current oscillator-process PSD configuration is unchanged; these
initial timing diagnostics are conditional on the model's epoch epsilon/drift
uncertainties and do not claim a complete stochastic sample-clock calibration.

The anchor is shared by all measurements in a capture. Its error is correlated,
not independent noise to add to every Doppler R. No automatic timing-R inflation
or new clock-time state is introduced. Nanosecond formatting does not demonstrate
nanosecond or microsecond absolute reception-time accuracy.

The EKF's existing positive epsilon raises REPORTED RF; physical positive
sample-rate error shortens elapsed time. For a verified common multiplicative
reference, `f_reported=f_true/(1+delta_clock)`, so the adapter uses
`delta_clock=-epsilon_RF/(1+epsilon_RF)` and
`delta_dot=-d_RF/(1+epsilon_RF)^2` at the anchor epoch. It does not silently equate
these signs or infer TCXO calibration from an effective RF bias that may contain
other effects. `TimedDoppler.h` requires explicit verification of that mapping;
the default timing parameters are epsilon=d=0 and no unverified closed-loop
retimestamping occurs. No RF correction is applied twice.

### Live Pi acquisition and EKF handoff

The uploaded `../sdr_timing/rtl_sdr_timed_capture.cpp` now writes a provisional UTC
model for a NEW capture segment. Its original `written_samples` remains the single
acquisition counter. The shared scanner accepts its indexed buffers and refuses
counter resets/gaps. Retuning/restarting requires a new segment/prefix/anchor.
Old capture filenames are refused rather than overwritten. An uploaded-source
backup is preserved in `sdr_timing/reference/`.

On the Pi, with the real librtlsdr/FFTW development libraries available:

```bash
cd /home/seniordesign/sdr_timing
bash build_pi.sh /home/seniordesign/iridium_pipeline
./rtl_sdr_timed_capture --seconds 30 --sample-rate 2048000 --frequency 1626250000 --gain 40.2 --prefix iridium_new --process-frequency 1
```

Live anchor assumptions use the window from UTC-before-async to
`UTC_first_callback-full_received_block_duration`; its midpoint estimates sample
zero. The full received length is used even if recording truncates that block.
The midpoint bounds are not RTL hardware guarantees. A conditional uniform sigma
is width/sqrt(12); heuristic plus/minus is half-width plus the conservative host
clock diagnostic `abs(system_offset)+root_dispersion+root_delay/2`. See
[Chrony's tracking documentation](https://chrony-project.org/doc/4.6.1/chronyc.html).
Chrony's host frequency correction is NOT an SDR TCXO calibration.

`--process-frequency 0` keeps acquisition without live DSP; `1` also writes
`PREFIX.frequency_measurements_utc.csv`. Live and offline use the same scanner,
frequency estimator, FIR sample mapping and timestamp writer. A callback test
driver is confined to `LEO_INS_EKF/tests/mock/` and is never on the Pi include path.
Ordinary USB callbacks cannot prove absence of internal sample loss. Continuity
remains explicitly unproven; known discontinuities flag subsequent timing and
require re-anchoring before normal EKF use.

Channel 3 export propagates the satellite at the frequency observation's sample
UTC. Integer timing/audit columns continue into its Doppler CSV and stationary
replay. `TimedDoppler.h` provides a typed nanosecond ephemeris/event handoff; the
normal EKF checks observation/event/satellite integer times for agreement. It
does not label a heuristic software anchor as independently synchronized or
fabricate a Gaussian UTC sigma. The old orbit backend accepts double seconds at
its final API boundary, with roughly sub-microsecond numerical granularity near
these epochs; integer nanoseconds remain available for audit. Arduino-to-SDR
alignment and the common absolute anchor error still need an external policy
for calibrated combined navigation. The separately selected stationary test
mode explicitly uses input UTC as given; it is not a timing-validation result.

### Tests and review outputs

`TestSdrUtc` exercises requested tests A-I, all three real block-counter timelines,
FIR/OLS mapping, live buffer-size invariance and the typed EKF handoff. Additional
CTest cases run the production frequency CLI, sidecar-only block audit and the
original acquisition callback against a clearly synthetic mock driver. No real
Pi hardware execution or raw `.cu8` processing is claimed. The review CSVs use
uploaded block records and the user-supplied regression anchors, with RF columns
blank because no RF frequency can be recovered from a block timestamp log alone.
The four UTC/capture suites use the extracted `sdr_timing/` inputs; set CMake's
`SDR_TIMING_INPUT_DIR` if that folder lives elsewhere. Without those optional
regression inputs the production package still builds and reports that those
four suites were skipped, rather than requiring someone else's capture logs.
