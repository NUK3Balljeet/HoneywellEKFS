# Honeywell SDR / Iridium Doppler navigation — Codex handoff

Prepared 2026-11-24, America/Chicago. Read this before changing the project.
Paths below are relative to the extracted handoff root unless stated otherwise.

## Windows laptop continuation (2026-11-24)

GLOBE FORECAST EXTENSION (2026-11-29): the same satellite_prediction command
now generates globe animations from visualization/globe_template.html alongside
sky animations for both horizons and every selected recording window. C++ adds
full-catalog ECEF/elevation/range/geometric-Doppler exports at overview frame
spacing and above-horizon-union exports for each best window, with exact display
endpoints. Python fills the existing offline template; no orbit fitting in Python.
Forecast mode labels catalog predictions, uses predicted-overlap bars rather
than decoded-packet ticks, local-time/UTC labels, horizon filtering, bounded
trails, and practical forecast playback speeds. Existing recorded-data mode
retained and browser-tested. Raw template now shows an explanatory notice when
opened without populated data. New complete preview:
satellite_prediction/results/11_29_26_12_07_pm/index.html (14sky+14globe pages).
Native prediction/orbit/tracker checks passed; strengthened clustered-fixture
test verifies best-window endpoints. Browser checks passed for24h,72h,best-window
and legacy modes;7623 sampled embedded values match C++ CSVs. All37 shared core
hashes unchanged. Evidence: windows_sdr/validation/satellite_prediction_globe_20261129/.
No live settings, original recording or prior completed forecast was rewritten.

SATELLITE PREDICTION OPERATION (2026-11-29): new offline feature under
iridium_pipeline/LEO_INS_EKF/satellite_orbits/satellite_prediction/.
Read its README.md and edit settings.ini; run_prediction.ps1 builds only the
satellite_visibility CMake target, computes24h/72h with shared SGP4/WGS84/frames,
then uses Python only for presentation. Default latest site44.9046103,-94.2744846,
height382m,5s samples, minimum3, ranking15deg, top6 nonoverlapping30min windows.
Same newestElementFile filename-date rule as live; input TLE/settings frozen.
Each invocation gets results/MM_DD_YY_hh_mm_am|pm (suffix_02 on collision).
HTML reports, PNG graphs, printablePDF/CSV tables, standalone interactive sky
animations for both horizons and each best window. Linux/Pi shell entry supplied;
Windows tested, Linux/Pi execution not performed. First complete run:
satellite_prediction/results/11_29_26_11_03_am/index.html using tle11_29_26.
Three targeted CTest suites passed: VisibilityPrediction,OrbitPipeline,
Channel3Tracker; headless Edge rendered the animation and control checks passed.
Validation: windows_sdr/validation/satellite_prediction_20261129/.
No live SDR/EKF configuration, original recording, or shared37 core math changed.

CURRENT SITE-SPECIFIC FIELD CONFIG (updated2026-11-29): next 30-minute command uses
config/stationary_windows_site_20261128.ini under LEO_INS_EKF. Its calibration
site was operator-updated to44.972285,-93.218930. Initial/fixed/calibration
height remains382m. User requested a fresh5000m initial displacement from the
current file's calibration site; set due south at44.9272929710444,-93.218930
(WGS84 meridian surface distance4999.99999999991m). Operator requested initial
position sigma5500m; the displacement is approximately0.909sigma in its direction.
NIS25, Doppler sigma100Hz, oscillator P/Q,15points/15s and
3-satellite startup remain. Default/live-template INIs retain their earlier
sites; use this site-specific INI for the latest location. Numerical calculation
and previous site INI: windows_sdr/validation/initial_guess_5000m_sigma5500_20261129_123602/.
No capture started and no shared DSP/orbit/EKF code changed.

CURRENT FIELD SETTINGS (2026-11-26): operator changed both live calibration INIs
to minimum15 observations spanning15s, known site44.9028829N,-94.2723412,
initial guess44.8926320N,-94.2646352 and initial position sigma1000m.
Existing initial/fixed/calibration WGS84 ellipsoidal height279m is retained
because no replacement height was supplied. Independent >=10 training and
>=10 later holdout observations, >=5s holdout span,30s C3 freshness, minimum3
satellites, later additions and RMS10000Hz remain. Consequently >=20 distinct
observations are still necessary;15 is the configured count gate, not a promise
of qualification after exactly15 samples or15s. Config-only change; no build
or new RF capture required/performed. Previous INIs saved in
windows_sdr/validation/field_settings_20261126_215313/. Older coordinate and
30point/30s descriptions below are historical and superseded by this note.

CURRENT LIVE IDENTITY POLICY (2026-11-26): operator explicitly requested reducing
IRA spacecraft-position confirmation from2 packets to1. Both supplied live
calibration INIs now set ira_position_confirmations=1. LiveStationary passes
this explicit policy to the existing AssociationTable; shared OrbitAssociation
defaults/math are unchanged and omitted key keeps historical2-packet behavior.
One eligible header/spacecraft-position/geometric match immediately confirms
the ID; the independent repeat-position cross-check is removed. Header,
distance/ambiguity/orbit-age/conflict handling and causal3-point/>=0.5s Channel3
continuity remain. Startup still needs3 qualified satellites; later additions,
RMS10000Hz, P/Q/R, known/reference sites and raw/UTC guards unchanged. Saved
test_assumptions records the selected policy; nav-only replay strips the key
because it uses already-recorded identities. Validation:
windows_sdr/validation/single_ira_identity_20261126/. Native build clean; all27
Windows CTest suites passed67.58s, including one eligible IRA per satellite,
unusable-header rejection, retained3-point C3 continuity, later-fourth addition,
legacy2-packet behavior and exact navigation replay. Shared37 core hashes match.
No new real RF capture or Linux/Pi build.

CURRENT ADDITIONAL-SATELLITE MODE (2026-11-26): Both supplied calibration INIs
retain minimum3 and RMS10000Hz and now set tx_calibration_add_satellites=true.
Native launcher rebuilt. Startup freezes the first >=3 qualifying satellites;
unfinished tracks retain their pre-startup calibration history, then additional
satellites can qualify independently at the SAME stationary known site while
existing satellites keep navigating. Only original known-position geometry and
capture-reference epsilon0+d0*t train these effective offsets, never EKF state
or innovations. Existing coefficients and600s validity are never refit/renewed.
Additional qualifying observation is not used in EKF. Bidirectional10ms/global
raw-IQ guards prevent calibration/navigation reuse, including across satellites.
The table CSV only appends new rows, each active from its qualification UTC;
final combined table + nav-only config/observations reproduce the full run.
New additional_transmitter_calibration_observations.csv and
additional_transmitter_calibration_validation.csv record later training/holdout.
Terminal reports calibrated_satellites=N additional_pending=M and additions.
Omitted/false new key preserves historical single-freeze behavior. Original
recordings and shared37 DSP/orbit/EKF math sources unchanged. All27 Windows
suites passed60.52s, including three-startup/fourth-later with live/replay match
and both raw-IQ overlap guards. Evidence:
windows_sdr/validation/additional_satellites_20261126/. No new RF capture or
Linux/Pi build. Analysis tools now audit additional evidence and plot all IDs.
Older descriptions below of excluding ALL new satellites after freeze describe
the previous mode; unknown satellites now train only when this explicit key is on.

LATEST QUALIFICATION REVIEW (2026-11-25):
iridium_pipeline/results/windows_live_20261125_222033_2e679e_calibration_audit_20261125_v2/README_REVIEW.md
and calibration_threshold_review.png explain the10:07 wait. No live limits were
changed in this audit: both supplied calibration INIs still require3 satellites
and RMS<=10000Hz. First usable C3:43479 at10.436s,last420.117s;
43249 at477.536s,qualified518.486s;43480 at528.837s,qualified606.956s.
43480 identity candidate appeared477.088s but second eligible position packet
confirmed it528.373s. No ten-minute timer. Tested54 policies: all27 three-satellite
cases have no freeze on this recording. Reducing minpoints30->20 or span30->10
alone saves no time; combined aggressive count/split/span relaxation saves12.960s.
RMS50/100/2000/10000 all freeze606.955649s. Recommend restoring100Hz RMS,
NOT DEPLOYED; RMS limits scatter around fitted offset, not its9.3kHz magnitude.
Keep causal identity, disjoint holdout, freshness and3-satellite requirement.
Standalone C++ audit reproduces recorded freeze and matches30673 production
qualification/freeze comparisons. Core math37 hashes unchanged; no RF started.

LATEST COMPLETED ANALYSIS (2026-11-25):
iridium_pipeline/results/windows_live_20261125_222033_2e679e_analysis_20261125_calibrated_v1/README_ANALYSIS.md
contains eight plots and exact frozen-profile/TX replay. Full900s IQ saved;
calibration froze606.955649s, nav607.133744..898.464254s,616 accepted/2 rejected,
NORAD43249+43480. Initial horizontal error851.960m, closest243.554m,
final858.864m (710.245m north,482.907m west): NOT convergence.
Offline calibration100/2000/10000Hz all freeze identically. Smaller oscillator
Q/P0 did not fix drift. Accepted known-site residuals after fixedTX and common
affine RX fit27.740Hz RMS; diagnostic additional relative offset35.966Hz reduces
to22.801Hz, NOT deployed or proven physical TX error. Weak local batch position
direction sigma~1545m under independent100Hz/exactTX/affineRX assumptions.
Relative stream monitor passes(max3.903ms), but absoluteUTC remains unverified;
host reported phase offset0.2762688s/root dispersion8.0462718s, not calibrated
actual timestamp error. Reference was used to train calibration, so this is not
an independent unknown-site trial. New standalone C++ analyzer/build wrapper
and plot-only Python added; production settings/math unchanged,37 math hashes
match baseline. Original recording SHA256 manifest in the analysis directory.
No new live capture or Linux/Pi build during analysis.

CURRENT NEXT FIELD MODE (2026-11-25): read TRANSMITTER_CALIBRATION_FIRST.md.
Operator authorized calibration first at 44.98737N, -93.23177 longitude, h279m,
then navigation from the existing offset guess (44.9799297,-93.2343712,h279).
stationary_windows_live.ini now matches stationary_windows_tx_calibration_first.ini.
Do not start a real recording until physically placed/ready; none was started
during implementation. Receiver-only control config is
stationary_windows_live_receiver_only.ini. Oscillator revision3 means/Q/P0 below
are retained, and shared DSP/orbit/Doppler/EKF math/state representation unchanged.

New C++ calibration adapter computes KNOWN-POSITION EFFECTIVE frequency offsets,
NOT independently isolated transmitter oscillator biases. Receiver/TX common
frequency offset is a gauge ambiguity; orbit/time/model errors can enter the
residual too. Calibrator uses epsilon0+d0*t at this capture's sample zero,
operator-declared exact site only during calibration, bounded 120s/4096-point
windows per satellite, 70% time training and later >=10-point/>=5s holdout with
10ms/original-IQ-span separation. Active thresholds: >=30 points, >=30s span,
>=3 recent qualifying satellites, training and holdout RMS <=10000Hz, track last
seen <=30s. Freeze training-only coefficients once; do not refit using nav
innovations. Unknown/expired satellite-carriers are excluded (still recorded).
Operator explicitly raised the calibration RMS limit from100 to2000Hz, then to
10000Hz for now on 2026-11-25. Both live calibration INIs now specify
10000Hz; Doppler measurement sigma stays100Hz. Operator subsequently increased
tx_calibration_min_satellites from2 to3 in both supplied live calibration INIs.
Three recent qualifying satellites are required before freeze/navigation;
this is not a per-update simultaneous-packet gate after freeze.
Existing processes keep their startup settings; the change applies to
the next run. This relaxed test does not resolve
the observed frequency-track association/model inconsistencies. No rebuild is
needed; settings are loaded at startup. Original run assumptions remain intact.
600s per-row validity is an ENGINEERING test reuse limit. Fixed coefficient
uncertainty is explicitly treated exact FOR TEST; persistent parameter errors
are correlated and NOT inserted as independent per-observation noise.

No EKF before freeze; reference is never an EKF position observation. After
freeze and an additional 10ms raw-index guard, init at the OFFSET GUESS using
new measurements. Mean epsilon advances only WITHIN this capture to match the
calibration reference; no wall-time extrapolation. No calibration observations
or overlapping IQ intervals are reused for navigation. This known-site test
is not independent unknown-site accuracy evidence. It can stay CALIBRATING
for the entire capture if qualifying tracks never appear; preserve IQ, no fake
positions. Capture duration covers both phases and is not reset at transition.

New outputs: all channel3_doppler_observations.csv with original precise sample
audit/UTC and satellite state; transmitter_calibration_observations.csv with
qualification/RMS; frozen transmitter_calibration.csv + validation.csv;
transmitter_residual_diagnostics.csv (apparent TX+model errors, not a new fit);
navigation_doppler_observations.csv + navigation_settings.ini +
navigation_oscillator_profile.ini for exact post-transition replay. Replay those
nav-only files, not the calibration-first live settings. No corrected RF bytes
or measurement values are written. No numerical real-satellite corrections are
preloaded; the upcoming field run must learn them. All27 Windows suites passed,
including synthetic end-to-end phase separation and exported live/replay match;
native build no warnings,37 core math sources hash unchanged. Evidence:
windows_sdr/validation/tx_calibration_first_20261125/. No new physical SDR or
Linux/Pi accuracy/build validation was performed for this mode.

CURRENT startup revision 3, operator requested replacing old defaults and choosing
new P0 before another recording: read OSCILLATOR_STARTUP_20261125.md. Both the
compiled RtlSdrV3Oscillator defaults AND selected live profile now use calibrated
means/Q (same values as below). New engineering startup sigma_epsilon=3e-6
(3ppm), sigma_d=1e-9/s (0.001ppm/s), covariance diagonal 9e-12 and 1e-18,
initial cross=0. Bias is deliberately broad for unverified generator/RF transfer;
3sigma drift covers the largest measured ten-second-window drift departure
2.58162e-9/s. These are assumed startup standard deviations, NOT measured bounds.
Unlike the previous integration below, configs without the optional file now
also receive the new COMPILED defaults. Original result files remain unchanged;
use recorded old parameters to reproduce historical runs. Current profile ID
ends STARTUP_V3. Live/replay position CSVs append sigma_epsilon,
sigma_epsilon_dot_s_inv and covariance_epsilon_epsilon_dot_s_inv for comparison
alongside existing evolving means. Future HF analysis exports current startup
covariance defaults. Previous source/profile/settings saved in
windows_sdr/validation/oscillator_startup_20261125_v3/. Shared algorithms unchanged.
Native build and analyzer self-tests passed; all 25 Windows suites pass their
latest execution (24 in full run; one test-fixture reuse fix/retry). Actual live
settings were checked with a mock, and both default/explicit-profile replay and
future export checks passed. This is not a new real-device/position trial.

One-hour function-generator calibration completed 2026-11-25. Authoritative
report: iridium_pipeline/results/function_generator_5MHz_20261125_175400_14b74f_analysis_20261125_v2/README_CALIBRATION.md.
Full 3600s/17.28GB capture; all 3470 tone checks pass, no ADC rail bytes, no
software index gaps or delivery-monitor failures. One unexplained 0.329217-cycle
phase step at 1556.979s; operator reports no adjustments. Exclude seconds
1554..1558 only from continuous-phase noise likelihood and restart its nuisance
phase model; original IQ/timing/frequency evidence retained. Cause unresolved.
Do not certify hardware sample continuity or attribute the step to USB.

Operator explicitly authorized provisional HF-to-1.6GHz reuse before later
validation. Actual live settings now select oscillator_calibration_file=
rtl_sdr_hf_provisional_20261125.ini (relative to config). New portable config
loader is OscillatorCalibration.h; LiveStationary and stationary replay apply
only an explicitly selected profile and log full provenance. Active epsilon0
-5.2484590723438594e-6, d0 -1.0044365484823976e-11/s; Q engineering envelope
q_epsilon 3.1773129388971288e-19/s and q_d 4.488073817207852e-22/s^3. The INITIAL
integration kept old floors 3e-12 and 1e-16; startup revision 3 ABOVE supersedes
those floors and replaces the compiled defaults too. Conditional fitted P is
reported separately and is NOT a cross-power-cycle uncertainty.
No wall-time extrapolation, PPM/resampling/UTC correction or Doppler R/gate change.
Generator accuracy and HF/RF transfer are unverified. Bias maps to about -8.53kHz
at 1625.8MHz under the operator assumption and disagrees with earlier satellite
conditional positive bias fits; do not claim independently measured L-band bias
or improved position convergence. Drift changes direction; first-half linear
extrapolation performs much worse than constant-frequency holdover. Analysis
and fitting are C++ (BUILD_WINDOWS_HF_ANALYSIS.ps1); Python only plots. See the
analysis VALIDATION.md for executed build/tests and source integrity evidence.

Separate function-generator raw recording tool added 2026-11-25: read
WINDOWS_FUNCTION_GENERATOR_RECORDING.md. Operator's board label: RTL-SDR Blog
V3C / RTL2832U / R860 / TCXO / HF / bias tee. Recorder uses 4.5MHz center,
2.4MS/s, HF direct Q, bias tee OFF/readback low, AGC off, PPM 0. Requested 40dB
tuner setting is configured nearest (40.2dB) but is BYPASSED in direct sampling;
effective HF gain is unknown, never claim 40dB HF. Root wrapper is
RECORD_WINDOWS_FUNCTION_GENERATOR.ps1 (default 600s). It requires a continuous
5MHz reference, not Iridium bursts. Synthetic and real USB no-reference/Ctrl+C
checks passed; operator confirmed generator was NOT connected during the check,
so actual generator reception/calibration is still unverified. Preserve that
distinction. Satellite default remains 1625.8MHz, separate from this HF tool.

Operator setting update, 2026-11-25: future live satellite recordings use center
frequency 1625800000 Hz (1625.8 MHz). RUN_WINDOWS_LIVE.ps1 and the shared native
launcher's default were updated. Preserve the older recordings' original center
frequencies; do not replace them in replay/diagnostic provenance.

Latest timing work (2026-11-25): read TIMING_REPAIR_20261125.md. Windows now uses
libusb 1.0.30 with checked WinUSB RAW_IO and a final post-preparation FIFO reset.
A sample/host delivery monitor stops capture/navigation on persistent mismatch
(default 100ms engineering limit, NOT measured ADC accuracy), retaining original
raw/index/UTC evidence. All 24 suites passed, including an injected-slip CLI
guard test. Clock, orbit and RF calibration remain provisional. Serial and
parallel short load comparisons both passed today; do NOT state that the older
field discrepancy's physical cause is proven fixed. Shared math/config intact.

Read `WINDOWS_LIVE_SDR.md` for the continuation and validation on this laptop.
The original handoff below is retained as historical context. Native Windows
USB dependencies and a platform port have now been added; distinguish current
real-device results in that document from the original offline/mock results.
The antenna reference supplied during continuation is a PLANNED placement for
later, not the current USB diagnostic location. Do not start its 600-second
position trial until the operator says the antenna is positioned and ready.

## Immediate objective and current boundary

The operator is moving development to a DIFFERENT Windows laptop to obtain more
CPU headroom than a Raspberry Pi 4 Model B. The SDR will be connected to that
laptop. First verify actual Windows SDR access and sustained acquisition; then
implement a native Windows live launcher around the EXISTING shared C++ pipeline.
Use longer useful recordings to evaluate stationary position convergence. Later
rebuild the same shared source for the Pi and optimize/benchmark its throughput.

**Windows offline processing and the mathematical EKF already work. Native
Windows LIVE SDR acquisition/navigation has NOT been implemented or tested.**
Do not mistake MockLiveStationary for real USB acquisition. Do not claim the
Windows laptop can use the Pi executable. The latest Linux live source is here,
but needs a small platform-specific acquisition/timing port, not another EKF.

The previous Codex computer was NOT the computer with the connected SDR. A device
enumeration there was denied; the user clarified the SDR would be on another
computer. Do not infer anything about the new laptop's USB driver from that.
Confirm its Windows version/CPU architecture and actual SDR/device/driver state.
The bundled executables and compiler target Windows x64. Never overwrite an
unrelated USB device's driver or alter clock/security services without explaining
the concrete action and obtaining applicable authorization.

The operator wants candid, tested reasoning: challenge assumptions; do not call
printed coordinates or accepted updates a successful position solution. Prefer
useful autonomous progress. Do not keep asking to reinstall Linux; the chosen
development plan is Windows first, Pi later.

## Non-negotiable project conventions

- Processing, FFT/frequency estimates, decoding, association, orbit propagation,
  calibration fitting, CSV creation, acquisition and navigation are C++.
  Python is for plots/animation only. Existing PowerShell/bash build wrappers are
  fine. Preserve clear readable comments; avoid unnecessary new abstractions.
- Preserve the 19 nominal components / 18 error components. No extra clock-time
  states. Epsilon and its drift are RF fractional frequency error/rate, NOT
  receiver clock time bias/drift.
- Keep one shared DSP/decoder/orbit/EKF implementation across Windows/Linux.
  Confine OS differences to device/time/clock-status/build support.
- Preserve original recording/results. Always use a NEW output directory.
- Keep original acquisition sample indices and UTC nanoseconds. Never silently
  drop samples, close gaps, retimestamp with processing completion, reset sample
  counters per burst, or weaken guards merely to make a run appear successful.
- Do not invent measured oscillator/noise/orbit/timing accuracy. The current
  live experiment explicitly makes provisional assumptions; record them.
- Retain causal identity association: no IDs before their IRA evidence was
  available, no identity backfill along visually similar earlier curves.
- Do not tune sigma, remove oscillator states, change gates, or inject reference
  latitude/longitude merely to force coordinate movement.

## What is in this package

- `iridium_pipeline/`: current full C++ source, Python plotters, Windows offline
  executables/runtime DLLs, bundled Eigen/FFTW/CMake, configuration templates,
  tests and calibration/orbit documents. Pi support is retained.
- `toolchains/ucrt64/`: relocatable native MinGW/UCRT GCC build snapshot from the
  original machine. This is a C++ build environment, not an installed MSYS2
  package manager. No installation or PATH change is necessary to use the wrapper.
- `BUILD_AND_TEST_WINDOWS.ps1`: build with that compiler and run the tests.
- `RUN_WINDOWS_SMOKE_TEST.ps1`: use prebuilt Windows tools to decode the known RF
  fixture and replay the real run-162 Doppler measurements with height constrained.
- `sdr_timing/`: original timed-capture C++ acquisition code, three captures'
  block logs/metadata and diagnostic inputs used by timing tests.
- `iridium_pipeline/results/stationary_test_162_review/live_stationary_162/`:
  the COMPLETE uploaded run-162 dataset, including 931,135,488-byte `capture.cu8`.
  Its `analysis_final/` sibling has the report, plots, diagnostics and portable
  `recorded_doppler_observations.csv` for immediate EKF replay on Windows.
- Run-155 raw/logs and reviews, run-02 review/replays, the latest height/performance
  validation, and the long stationary IMU/barometer analysis are also included.
- Old 5/10-minute IQ recordings and run-02 raw IQ are NOT duplicated here; they
  remain on the original machine. They are not needed for the immediate port.
  The complete run-162 raw recording provides a substantial regression input.
- No `.git`, old CMake build caches, Python virtual environment, credentials or
  machine-specific Codex settings are included. Build caches contain absolute
  paths and must be regenerated. Python plotting requirements are supplied but
  a Python interpreter/packages are not bundled.
- No real Windows RTL-SDR driver/library/test utility has been added. That is
  an explicit next-machine setup/verification task, not a missing completed port.

`PACKAGE_MANIFEST.csv` and `VERIFY_PACKAGE.ps1` check copied file bytes. The
standalone handoff text is also inside the ZIP. Do not blindly execute older
absolute paths in historical logs; those paths are provenance.

The transfer copy was rebuilt from its relocated directory using the BUNDLED
GCC 13.1.0 toolchain, bundled CMake/Eigen/FFTW and fresh caches: all 21 CTest
suites and the real RF known-answer checks passed. Its prebuilt Windows smoke
test also accepted the original 35 Doppler measurements at fixed 279 m. These
are tests on the original computer from the moved folder, not access to the
other laptop's actual SDR.

## Quick checks on the new Windows laptop

Open PowerShell in the extracted package root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\RUN_WINDOWS_SMOKE_TEST.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\BUILD_AND_TEST_WINDOWS.ps1
```

The smoke script is OFFLINE. It cannot prove real SDR access. It uses the supplied
fixed-height replay configuration containing the same initial GUESS as run 162;
the antenna's true latitude/longitude are not inserted as EKF observations.

For graphs only, install a suitable Python and the supplied requirements on the
new machine when authorized: NumPy >=1.24, pandas >=2.0, Matplotlib >=3.7. An old
`.venv-plot` from the original path is not portable. Python is unnecessary for
the native smoke/build/mathematical tests or a `--no-plots` processing run.

Useful executables in `iridium_pipeline/bin`:
`iridium_pipeline.exe`, `frequency_measurements.exe`, `iridium_decoder.exe`,
`orbit_pipeline.exe`, `channel3_pipeline.exe`, `stationary_doppler_ekf.exe`,
`sdr_timestamp_audit.exe`, `test_core.exe`. Their required runtime DLLs are adjacent.
The ordinary main executable processes FILES, not a live SDR.

## Main source map

| Area | Files |
|---|---|
| Offline orchestration | `iridium_pipeline/src/pipeline.cpp`, `build.ps1`, `run.ps1` |
| IQ/FFT/phase DSP | `include/tone_estimator.hpp`, `include/frequency_stream.hpp`, `src/frequency_measurements.cpp` |
| Sample-index/UTC handoff | `include/sdr_utc.hpp`, `include/frequency_timing.hpp`, `LEO_INS_EKF/include/TimedDoppler.h` |
| Streaming packet decoding | `include/packet_stream.hpp`, `include/packet_decoder.hpp`, `src/packet_stream.cpp`, `src/radio/` |
| Orbit/frame/identity | `LEO_INS_EKF/satellite_orbits/include/`, `src/`, `third_party/sgp4/` |
| Causal Channel 3 tracking | `satellite_orbits/include/Channel3Tracker.h`, `src/Channel3Tracker.cpp`, `CHANNEL3_TRACKING.md` |
| Shared live processing/estimation | `LEO_INS_EKF/include/LiveStationary.h`, `src/LiveStationary.cpp` |
| Actual Linux RTL launcher | `LEO_INS_EKF/src/live_stationary_navigation.cpp` |
| Bounded input queue | `LEO_INS_EKF/include/LiveIqQueue.h` |
| EKF / Doppler math | `LEO_INS_EKF/src/NavigationEKF.cpp`, `src/DopplerModel.cpp`, `include/NavigationTypes.h`, `include/NavigationConfig.h` |
| Stationary settings/profile | `LEO_INS_EKF/config/StationarySettings.h`, `StationaryNoImu.h`, `stationary_no_imu.ini` |
| Oscillator assumptions | `LEO_INS_EKF/config/RtlSdrV3Oscillator.h`, `OSCILLATOR_PARAMETERS.md` |
| Offline stationary replay | `LEO_INS_EKF/src/stationary_doppler_ekf.cpp`, `STATIONARY_NO_IMU_TEST.md` |
| Full inertial/calibration | `HoneywellV5CsvInput.cpp`, `NavigationInput.cpp`, `config/HoneywellV5FirstDraft.h`, `MeasuredSensorParameters.h`, `analysis/` |
| Live instructions/tests | `LEO_INS_EKF/LIVE_STATIONARY_TEST.md`, `tests/TestLiveStationary*`, `tests/TestStationaryNoImu.cpp` |

The table's abbreviated `include/` and `src/` refer to the enclosing project or
subproject named in that row. Inspect actual files; do not reconstruct them from
this prose. `LEO_INS_EKF/tests/mock/rtl-sdr.h` is SYNTHETIC and must never appear
on the production Windows or Pi target's include path.

## Signal-processing pipeline and frequency meaning

The project began with a 30-second raw-IQ/FFT detector, adjacent-bin clusters,
track association, short-burst grouping and median/MAD burst representatives.
It evolved into the current raw-IQ short-tone estimator plus a separate packet
decoder. Use current code, not an early median-cluster frequency as if it were
the present precise phase estimate.

Verified RTL-SDR file encoding is unsigned 8-bit interleaved I/Q, 2 bytes per
complex sample. Early conversation initially specified signed 8-bit; later
recorder commands confirmed U8 for the 5/10-minute rtl_sdr recordings and live
captures. Check metadata for any OTHER input; do not blindly treat it as signed.
The package can also accept explicit s8/s16le/f32le offline inputs.

Current workflow:

1. Read bounded IQ blocks; normalize U8 components as `(byte-127.5)/128`.
2. Coarse acquisition uses 4096-point Hann FFTs at 1024-sample hops, with explicit
   positive/negative baseband bin mapping and the configured RF search region
   1626.0–1626.5 MHz. Default acquisition threshold is 15 dB.
3. Retain bounded pre/post-candidate IQ, inspect a wide filtered envelope for
   a distinct onset and expected tone/burst behavior. Reject persistent/no-onset
   features. Candidate failures remain audited, not fabricated frequency zeros.
4. Digital downmixing at coarse baseband frequency plus symmetric FIR filtering
   and decimation isolate the short unmodulated tone. Sample timestamps refer to
   original-rate FIR kernel centers; filter group delay is accounted for once.
5. Estimate tone frequency with fine FFT interpolation and unwrapped-phase linear
   regression. If phase is `phi(t) = a + b*t`, residual frequency is `b/(2*pi)`.
   Add back the digital translation to obtain input-baseband frequency.
6. Report RF as `configured_center + estimated_input_baseband`. The configured
   center is already added. Do NOT subtract the receiver LO or add center again.
   Actual LO/sample-clock calibration is not established by an RF-looking number.
7. FFT/phase disagreement, phase RMS, half-tone slope, SNR, modulation/onset and
   duration checks decide PASS/review/failure. RF power is relative dB, not dBm.
   Current live FFT/phase disagreement limit is 20 Hz; it is not EKF sigma.
   Offline defaults/flags may differ: use the saved settings for a comparison.
8. Separately detect bursts, anti-alias/downmix/resample to exactly 300 kS/s
   (12 samples per 25-kbaud symbol), demodulate and decode packet fields/BCH.
9. Join precise estimates to packet headers only when the time/frequency match
   is unique; graphs retain ambiguity and review categories.
10. Match eligible decoded spacecraft ECEF positions to same-UTC SGP4 positions,
    establish causal identity, then follow Channel 3 frequencies for Doppler.

Estimator agreement is a consistency check, not independent absolute calibration.
Both estimators share IQ, SDR oscillator and sample-rate errors. A smooth curve
or small estimator disagreement does not establish navigation frequency accuracy.

## Iridium channels, decoding and graph conventions

Nominals in the current code:

- Channel 3: `1626000000 + 5*(500000/24)` = about 1,626,104,166.6667 Hz.
- Channel 7: `1626000000 + 13*(500000/24)` = about 1,626,270,833.3333 Hz.
- Channel 11 uses the existing channel-reference table; it is displayed for
  inspection but is not the current navigation measurement stream.

Channel labels are initially nominal-carrier hypotheses. Hollow alternative
points are alternate assignments of the SAME observation, not extra detections.
The user requested Channel 4 and Channel 10 alternatives hidden on offset plots;
do not delete or rewrite measurement evidence merely to clean a graph. The plot
code hides them while retaining original ambiguity. Channel 7 carries IRA ring
alerts; Channel 3/quaternary messaging supplies the denser navigation frequencies.
An assumed nominal frequency gate alone is not proof of channel/satellite identity.

Decoded IRA payload supplies an internal satellite header ID, spot-beam ID and
quantized X/Y/Z position integers (4 km units), plus decoded protocol fields.
ECEF km = 4 * integer. Decimal geographic outputs do not restore lost payload
precision. Latitude/longitude/radius/WGS84 height and position-type labeling are
DERIVED by the toolkit/code, not extra high-precision transmitted coordinates.
`spacecraft_position` versus `spot_beam_ground_position` is a radius/altitude
interpretation. A beam's ground position is not the receiver's location. Only
eligible spacecraft positions seed a new orbit identity. A ground-position IRA
can refresh an already established identity but cannot supply the initial
spacecraft XYZ match. Decoded header IDs are not NORAD catalog IDs.

`decoded_ira_review.csv` is the full diagnostic file. The added
`decoded_ira_cleaner_review.csv` selects the user-requested fields, preserving
their meanings and original fuller output. Amplitude/SNR/confidence/demod_id are
receiver/decoder diagnostics; they are not all decoded over-air payload fields.

IRA anchors initialize causal Channel 3 frequency association. Common fractional
offset transfers using `Channel3Nominal/Channel7Nominal`; do not blindly assert
exactly equal Hz Doppler on different carriers. Channel 3's OWN measured RF minus
its nominal is exported to the EKF. IRA residual is not subtracted from Doppler.
Channel 3 identity is inferred from IRA evidence/continuity, not decoded from
its payload. Preserve that distinction in CSVs and plots.

Current engineering association settings: base/cap 5000 Hz (formerly 300 Hz),
maximum gap 120 s (formerly 10 s), maximum rate 600 Hz/s, ambiguity margin 150 Hz,
history span 20 s / 12 points, confirmation at least 3 points spanning 0.5 s.
There is one-to-one/ambiguity handling and per-track accepted-point indexing.
Gates are not measured sigmas or navigation covariances. Do not increase them
merely because an unrelated frequency looks visually close to a curve.

## TLE / UTC / geometry workflow

TLE snapshots are pasted by the operator into
`iridium_pipeline/LEO_INS_EKF/satellite_orbits/tle_data/`, named `tleMM_DD_YY`
(e.g. `tle11_23_26`). The newest filename date is selected once at startup.
No automatic internet fetch is currently implemented. Filename recency alone
does not certify orbital epoch or accuracy. Keep all dated snapshots for later
error analysis. Vallado SGP4 returns TEME; the existing frame code converts to
rotating ECEF position AND velocity. Approximate-EOP mode uses UT1=UTC and zero
polar motion/LOD. Current field experiments deliberately defer orbit covariance.

Decoded spacecraft XYZ at its reception UTC is compared to candidates. Identity
requires consistent spaced evidence, then remains causal. Do not simply choose
a satellite by RF frequency or propagate the decoded quantized XYZ as an orbit.
Use each RF measurement's own UTC for the satellite state, not callback time,
packet availability time, current PC time or a different satellite's epoch.

Timed capture source records original sample indices, callback UTC/monotonic
times and metadata. Sample zero has an explicit PROVISIONAL software UTC anchor.
`sdr_utc.hpp` maps phase measurement support to integer Unix UTC nanoseconds and
retains support/uncertainty/quality provenance. Raw RTL streams do not have an
ADC sample counter proving hardware USB continuity. Sequential software indices
alone cannot establish that no samples were lost before callbacks.

RF oscillator epsilon is not automatically the physical sample-clock error.
The helper in TimedDoppler.h requires a verified common-reference scale and
anchor-epoch snapshot before translating it; the signs differ. Windows host
clock rate/`w32tm` data must not be called SDR RF oscillator calibration. Never
double-correct an RF measurement or retimestamp it using a fitted RF bias.

Initial timing-regression anchors from operator-supplied Pi files were:
timed_10s 1795243673038563569 ns; timed_30s 1795243729486285403 ns;
iridium_30s 1795243781657417068 ns. These are provisional TEST inputs, never
hardcoded production anchors. Actual utc_model files remain configurable.

## EKF model and configuration

Nominal fields: ECEF position r(3), velocity v(3), body-to-ECEF quaternion(4),
accelerometer bias(3), gyro bias(3), fractional RF error epsilon, its rate d,
barometer bias bh: 19 stored components, 18 independent errors.
Error indices in NavigationTypes.h: r=0..2, v=3..5, attitude=6..8, ba=9..11,
bg=12..14, epsilon=15, d=16, bh=17. The additive error convention is
estimate-minus-truth; injection SUBTRACTS the estimated additive error.

First-order Doppler model in rotating ECEF:

```text
u = (r_sat-r_receiver) / norm(r_sat-r_receiver)
range_rate = u dot (v_sat-v_receiver)
z = measured_RF - nominal_RF
h(x) = -(nominal_RF/c)*range_rate + nominal_RF*epsilon + transmitter_offset
residual stored by EKF = predicted - measured
S = H*P*H^T + R
NIS = residual^2 / S
```

Update uses the existing Jacobian/Kalman solve, Joseph covariance, error injection
and reset. It does not first independently solve latitude/longitude and then
weight those solved coordinates. Position is corrected directly by Doppler.

StationaryNoImu mode assumes exactly zero ECEF receiver velocity and constant
physical position between observations. Only position/epsilon/d are active;
other covariance rows/columns are zero. No IMU, barometer or magnetometer is
fabricated, required, or secretly collected in this mode. Oscillator dynamics:

```text
epsilon_dot = d + w_epsilon
d_dot = w_d
Q_osc = [[q_epsilon*dt + q_d*dt^3/3, q_d*dt^2/2],
         [q_d*dt^2/2,              q_d*dt]]
```

The operator's active, UNMEASURED engineering oscillator assumptions are:
epsilon_0=0; d_0=0; epsilon uniform assumed range +/-3 ppm;
P_epsilon0=3e-12 (std about 1.732 ppm); P_d0=1e-16 s^-2;
q_epsilon=(1e-7)^2/30 = about 3.333e-16 s^-1;
q_d=(1e-8)^2/30 = about 3.333e-18 s^-3. Their provisional nature is intentional.
An initial zero ESTIMATE is not zero uncertainty. Actual bias estimation can
absorb some geometry/orbit/transmitter/timing error; it is not an independent
hardware calibration. Do not assume these PSDs are optimal just because supplied.

Current stationary INI uses initial position std 1000 m per ECEF axis, Doppler
sigma 100 Hz, NIS gate 25, and explicit true flags treating input UTC/orbits as
exact and transmitter error as zero for this experiment. Those errors are then
absent from conditional covariance. R contributes sigma^2; sigma 100 Hz is NOT
a hard +/-100 Hz gate. With little state uncertainty, gate 25 is roughly 5 sigma;
large clock/position P can make the innovation gate much wider.

Asynchronous satellite signals are normal. Propagate state/P to each reception
time, use that satellite's same-UTC ECEF state, then update the same filter. A new
satellite does not reset it. Simultaneous packets are unnecessary. Longer arcs
and diverse satellite geometry can separate position from common RF bias/drift.
Too-flexible uncharacterized clock dynamics or poor geometry can prevent that.
This EKF rejects observations older than current state time; arbitrary late
arrival needs buffering/replay, not silent backward propagation.

## Latest implemented changes: fixed height and performance

The operator explicitly asked to constrain altitude because the antenna is
stationary and the supplied ellipsoidal height is 279 m. Optional INI key:

```ini
fixed_ellipsoidal_height_m=279
```

This is now IMPLEMENTED in the real state/covariance, not a display override.
NavigationEKF::constrainHeight retracts ECEF -> geodetic -> same lat/lon at fixed
height -> ECEF after initialization and each accepted correction. It transforms
the ENTIRE covariance, including position/clock cross terms, with the surface
map Jacobian. It does not hold ECEF Z constant. It assumes height EXACT for this
experiment; no actual height uncertainty is represented by that hard constraint.
Horizontal coordinates remain estimable; no extra states or fake barometer
samples are added. With no optional key, old behavior remains unchanged. It is
refused in moving/inertial mode. Startup and assumptions file identify it.
`enable_fixed_height.sh 279` edits only that key and keeps an INI backup on Linux.
The supplied `stationary_windows_test.ini` enables it for Windows replay.

Performance changes already implemented and regression-tested:
- Exact Hann coefficients and fixed bin/search tables cached.
- FFT/noise scratch buffers reused; exact median behavior retained.
- Ring IQ copied in spans ending at the ORIGINAL FFT sample boundaries.
- Cooldown skip occurs before unnecessary local-noise work.
- Narrow FIR deferred until wide-envelope onset/support checks pass.
- Channel vectors reserve their known output counts.
- Envelope smoother caches individual sample powers; sum order retained.

No sample rates, FFT lengths/hops, thresholds, RF formulas, UTC conventions,
association rules, oscillator PSDs, Doppler sigma/NIS or queue/lag limits were
changed to obtain these speedups. Frozen test-only original headers are in
LEO_INS_EKF/tests/reference_frequency. Never use them as production headers.

All 21 current CTest suites passed after the changes, including height Jacobian
finite differences/poles, covariance/cross terms/PSD, horizontal correction,
causal live adapter, known RF fixture, sample UTC, constrained offline CLI and
forced lag/output guards. Root native known-answer tests also passed across five
sample rates (1M, 2M, 2.4M, 2.56M and 2,500,001 samples/s).
Mock tests are not measurements of real Windows USB or updated Pi throughput.

## Run 162: authoritative recent experiment

Reference supplied specifically for run 162: latitude 44.987771 N, longitude
-93.234431, WGS84 ellipsoidal height 279 m. Survey uncertainty unspecified.
Initial GUESS: 44.97995, -93.23441, 279 m. Do not treat either location as a
default for another recording/site.

Capture: U8 IQ, Fs=2,024,000 complex/s, center=1,626,250,000 Hz, gain=40 dB,
requested 600 s, queue 32 blocks, max lag 2 s, FFT/phase disagreement limit 20 Hz.
Raw sample-zero UTC anchor: 1795499295864394610 ns =
2026-11-24T05:48:15.864394610Z, PROVISIONAL. Saved 230.023588933 s;
465,567,744 samples / 931,135,488 bytes / 3552 blocks. Received 469,630,976;
31 blocks / 2.0075 s at tail were unsaved when acquisition was cancelled.
Stop: NOT_REALTIME: DSP block completion exceeds maximum lag. No Ctrl+C.

Measured Pi elapsed wall time per block (not isolated CPU):
frequency+logging 57.772 ms (90.45% of worker), packet/seed 5.570 ms (8.72%),
raw/block writes .498 ms, navigation/orbits/EKF .01157 ms (0.018%). Whole worker
63.875 ms versus 64.759 ms per arriving block; 21.42% of blocks exceeded that
interval. Final 20 sample-seconds averaged 69.296 ms/block, growing the backlog.
Failing block had queue wait 1895.89 ms + about 155.45 ms work; guard stopped at
about 2051.34 ms. Raising max lag alone can merely hit the separate queue limit.
A 32-block queue represents about 2.07 s at this rate; it is not a speedup.
The power/undervoltage issue from earlier tests was reported FIXED by the user.
Do not blame it again without new evidence. No CPU-clock/temp/IO-wait history
was provided; elapsed stage timings cannot identify those effects separately.

19 IRA packets, 474 demodulated frames, 10111 acquisition candidates. 9770 failed
no_distinct_power_onset, motivating deferred narrow FIR. 341 phase estimates:
196 PASS, 13 duration-review, 1 estimator disagreement, 73 poor phase linearity,
42 unstable phase slope, 16 no post-tone energy. Not all rejected candidates are
demonstrated lost valid transmissions. Channel3_measurements has 210 rows but
they are not all proven Channel 3 navigation signals.

One identified satellite: decoded ID 24 -> NORAD 42803. Thirty-five accepted EKF
updates, NONE rejected in original model. First at 178.817074111 s, last at
229.936473320 s: only a 51.1194 s usable arc. Local tle11_23_26 reproduces stored
spacecraft match distances to about 1e-7 m; median separation ~1451 m includes
decoded 4-km XYZ quantization, timing/orbit and other errors, not TLE covariance.

Original initial ECEF position error 869.1988 m; final 870.7180 m, slightly WORSE.
Estimate moved 2.2003 m. Final per-axis conditional position std stayed almost
1000 m. Estimated epsilon ended +0.49448 ppm, contributing +804.08 Hz; this is
a combined fitted correction, not independently measured SDR bias. First prior
residual -793.51 Hz; final +5.37 Hz. Maximum original NIS only .07927.

At reference location the measured-minus-geometric offset is roughly 814 Hz
with a small fitted slope; affine residual RMS ~8.54 Hz on the SAME fitted data.
Do NOT call that independent absolute frequency accuracy or an optimum sigma.
The geometric difference between the wrong seed and reference is only 12.26–18.19
Hz over this arc; after fitting a constant+linear trend its remaining RMS is
only .0358 Hz. This is direct evidence of weak separation from bias/drift here.

Actual offline sensitivity tests, same observations and gate 25:

| Model | Sigma Hz | Accepted/rejected | Final ECEF error m |
|---|---:|---:|---:|
| Current oscillator | 100 | 35/0 | 870.72 |
| Current oscillator | 30 | 35/0 | 870.79 |
| Current oscillator | 10 | 35/0 | 870.84 |
| Bias/drift/P/Q fixed zero | 100, 30 or 10 | 0/35 | 869.20, unchanged |
| Constant bias only, no drift or driving PSDs | 100 | 35/0 | 874.75 |
| Same constant-bias model | 30 | 35/0 | 907.68 |
| Same constant-bias model | 10 | 35/0 | 1039.53 |

Fixed-zero at sigma=100 produced NIS 58.4–64.9 >25, so no correction occurred.
Constant bias/sigma10 moved 172 m but worsened error. More movement is not
success. The user questioned the unmeasured oscillator model, which is a valid
reason for diagnostic comparisons; neither the existing model nor fixed-zero
should be declared physically validated.

New fixed-height replay: all 35 accepted; state remains 279 m to numerical
precision, but final horizontal error stays ~870.72 m. Height constraint alone
did not cure the short-arc geometry problem. Unconstrained replay reproduced
original results within nanometre-scale numerical differences.

Two rounds of HOST performance work, all same saved IQ:
- Earlier scanner caching: run02 full replay 62.38 ->14.46 s; run155 median
  3.18 ->.847 s. These are historical desktop comparisons, not Pi measurements.
- Latest onset/FIR update on run162: full pipeline 44.1971 ->31.4412 s (~29%
  less elapsed time); frequency stage 41.8252 ->29.1145 s. Scanner-only omitting
  audit formatting 40.6624 ->27.6753 s; candidate analysis 18.7789 ->6.0365 s.
- Height DISABLED for before/after performance equality: frequency audit,
  Channel3 associations, IRA seeds, Doppler innovations and position CSVs are
  byte-identical. All 474 payload bitstrings and 19 IRA payloads match; all 341
  phase RF values match exactly. Separate float decoder SNR/amplitude diagnostics
  can vary minutely across FFTW_MEASURE planner runs, as with the original binary.
- Replays use fixed block-end+.25 s availability for controlled comparisons;
  original Pi scheduling/USB and duplicate raw-IQ writes are not reproduced.
- The latest optimized binary has NOT yet been benchmarked on the Pi or a real
  Windows SDR. Do not transfer desktop speed ratios into guaranteed Pi deadlines.

Full report and comparison figures: results/stationary_test_162_review/analysis_final/.
Latest code/performance note: iridium_pipeline/exports/HEIGHT_REALTIME_UPDATE.txt.

## Earlier recordings and experiments (avoid confusing them with run162)

- 5-minute original recorder command:
  `rtl_sdr -f 1625800000 -s 2400000 -g 40 -n 720000000 capture_ira_5min.iq`.
- 10-minute command:
  `rtl_sdr -f 1625800000 -s 2400000 -g 40 -n 1440000000 capture_ira_10min.iq`.
  Both confirmed unsigned 8-bit I/Q. Earlier discussion of start UTC/DST was
  provisional; 2026-10-31T00:41:06.203Z was mentioned but not tied by independent
  evidence to the first ADC sample. Do not promote it to hardware-verified UTC.
  Original heights used for those reviews were 250 m ellipsoidal, not 279 m.
- Run02: Fs2.048M, center1626.25M, gain40.2, saved119.488 s before queue overrun.
  Original longitude guess was WRONG SIGN +93.23441 east; actual reference then
  was 44.98737,-93.23177,279. It had 39 final accepted updates, one satellite,
  ~64.8 s arc. Correcting longitude alone still did not converge (~850 m error
  improved <1 m). Original bad-seed run stayed ~9991 km away; a permissive NIS
  due to clock uncertainty was not a visibility or identity guarantee.
- Run155: Fs2.024M, center1626.25M, saved5.958 s, 16-block queue overrun. One
  decoded IRA was a ground-position record with no prior usable spacecraft seed;
  zero confirmed orbit, zero EKF updates. Its overrun was not EKF matrix cost.
- Prior 1.024M live sampling gave poor IRA decoding. That did not prove half
  rate inherently fails: sky/SNR and rate-dependent DSP may differ. At1.012M,
  center1626.25M covers1625.744–1626.756M, including the target region. Correct
  anti-alias filtering/resampling and same-IQ comparison are required before
  blaming sample rate. The recent optimization kept2.024M to isolate workload.
- The operator chose a laptop to obtain headroom before returning to Pi. This
  does not remove position observability, oscillator calibration, identity,
  timing or orbit uncertainties.

## IMU/barometer framework retained for later work

The full inertial framework uses raw accelerometer specific-force and gyro
outputs with its own attitude/gravity/navigation equations. Do not substitute
BNO055 fused linear acceleration/orientation without changing the error model.
Sensor mounting and magnetic calibration/reference uncertainty matter. Full
inertial IMU max hold policy was set to .25 s; stationary no-IMU mode has no
fabricated hold samples or inertial integration.

Stationary sample statistics are in MeasuredSensorParameters.h and the original
Honeywell_Static_EKF_Statistics.csv. Sample variance is not a continuous PSD.
Long recording HoneywellV5_20261117_005329.csv and its C++ analyses are bundled.
User confirmed calibrated BNO055, stationary fixed orientation, +Z up, fixed
barometer height, actual t_us timestamps. +Z up does not prove perfectly horizontal
X/Y; fused orientation/gravity are internal diagnostics, not independent truth.
Use actual t_us differences, rollover and missing sequence IDs, not forced25Hz.
Fixed-height pressure changes combine atmosphere/sensor effects without an
independent pressure reference. Internal NDOF filtering/adaptation may affect
effective output noise. Do not claim physically uncalibrated sensor errors from
already calibrated/fused outputs or unidentifiable Gauss–Markov time constants.

The user-selected ACTIVE first-draft profile is HoneywellV5FirstDraft.h: gyro
bias random walk; accelerometer bias Gauss–Markov per-axis; barometer bias random
walk. It retains exploratory status and source assumptions. Gyro GM tau/latent
stationary variance are absent/not applicable to the selected RW model. Barometer
GM alternative is documented but inactive. Initial navigation covariance and
sensor calibration assumptions must remain explicit. None of these inactive
sensor states explains the stationary no-IMU field throughput problem.

## Native Windows live port: recommended concrete work

1. Verify the new laptop's actual SDR device and Windows driver binding, then
   a sustained raw stream at2.024M. Use an appropriate official librtlsdr/libusb
   Windows distribution or build, documenting exact provenance and x64 ABI.
   Do not install/change a driver on the wrong interface. No real USB access was
   established by the old machine's tests.
2. Reuse LiveIqQueue, LiveRadioPipeline and LiveStationaryEstimator. Preserve
   existing file schemas, raw recording, stage profiler, finite queue and fail-
   fast behavior. Keep acquisition callback bounded and lightweight.
3. Replace Linux clock_gettime CLOCK_REALTIME/CLOCK_MONOTONIC_RAW and chronyc
   integration with native Windows UTC/monotonic/clock-status support. Candidate
   APIs are GetSystemTimePreciseAsFileTime and QueryPerformanceCounter; verify
   official units, epochs, precision, monotonic scaling and overflow behavior.
   Do not mistake Windows FILETIME ticks for Unix nanoseconds. Keep software UTC
   anchors provisional and their limitations explicit; no hardware PPS claim.
4. Keep the Linux path working and mock drivers test-only. Current CMake option
   HONEYWELL_BUILD_LIVE_NAV explicitly rejects non-UNIX; adapt it deliberately
   to link real Windows librtlsdr rather than bypassing that check onto mocks.
5. Build/test on Windows, including timestamp conversion, same-IQ regression,
   no-signal/no-position guard, overflow/lag/cancel cleanup and file survival.
   Preserve raw.cu8/metadata/block logs so results remain inspectable.
6. Run short acquisition tests, then a full600s stationary trial with independently
   recorded antenna reference. Initial guesses may be modestly displaced within
   a justified prior; a continent-scale seed is not a fair local-EKF test.
7. Evaluate actual error, covariance, residuals, accepted/rejected counts and
   satellite geometry from multiple initial guesses. Do not certify convergence
   merely from small residuals or a result near its supplied seed.
8. Later recompile the shared source for Pi4/Linux and measure actual queue/lag
   margins there. Preserve recent optimizations and power-fix context. Longer
   buffers cannot fix sustained overload. Consider further profiling/optimization
   or a controlled lower-rate test as evidence warrants.

Windows does not inherently give better Doppler observability; the extra compute
headroom should allow complete recordings and independent development/testing.
The operator's practical goal is a real working stationary position experiment,
then future SDR/IMU/barometer navigation, not another disconnected mathematical
demonstration or a graph that appears to track a satellite.
