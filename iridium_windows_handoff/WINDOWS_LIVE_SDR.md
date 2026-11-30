# Windows live SDR continuation, 2026-11-24

**Identity setting, 2026-11-26:** the supplied live calibration INIs explicitly
select `ira_position_confirmations=1` at the operator's request. One eligible
IRA spacecraft-position packet establishes identity; header/geometric matching,
Channel 3 continuity and calibration validation still apply. Three qualifying
satellites are required at startup, with separately qualified additions allowed.
See `TRANSMITTER_CALIBRATION_FIRST.md` and
`windows_sdr/validation/single_ira_identity_20261126/` for the updated policy.

**Live recording setting, 2026-11-25:** the operator selected **1625.8 MHz**
(`1625800000` Hz) as the center frequency for future satellite recordings.
Both RUN_WINDOWS_LIVE.ps1 and the native launcher's default use this value.
The sample rate, DSP/EKF settings and original recording metadata are unchanged.

**Latest continuation, 2026-11-25:** [Windows timing update](TIMING_REPAIR_20261125.md)
adds libusb 1.0.30/WinUSB parallel transfers, session-scoped acquisition priority
and sleep prevention, and a persistent sample-clock disagreement guard. All 24
regression suites passed. The original field fault has not yet been reproduced
under today's conditions, so its physical cause is not certified fixed.

Offline operation is an explicit design requirement: initialize UTC while
connected, then record/navigate without internet. See
[offline timing design and new real-device checks](OFFLINE_OPERATION_AND_TIMING.md).
Windows now freezes a startup UTC/monotonic pairing and saves
`capture.host_clock.json`; absolute accuracy and holdover bounds stay unknown
until characterized. This does not alter RF oscillator states or fix sample
loss. The earlier field discrepancy was not reproduced by the new short tests.

Latest field recording: `iridium_pipeline/results/windows_live_20261124_163416_029709/`.
The full 600 nominal sample-seconds were saved and processed. Its completed
[C++ analysis and plots](iridium_pipeline/results/windows_live_20261124_163416_029709_analysis_20261124_165324/README_ANALYSIS.md)
found 471 updates from two satellites but worsening position error (852 m to
2767 m). Lower oscillator P0/Q did not cure it. The recording reports unsynced
host UTC and a growing sample/host timeline discrepancy, corroborated by decoded
IRA repeat-interval diagnostics. Resolve timing/stream consistency before
tuning the navigation model. Original data, timestamps and live settings remain
unchanged. The earlier "planned position trial" section below is historical.

This laptop is Windows 11 Pro x64, Intel i7-8650U (4 cores / 8 logical CPUs).
The real USB receiver is Realtek RTL2838UHIDIR, serial 00000001, USB 0BDA:2838;
librtlsdr identifies its tuner as Rafael Micro R820T (not an independent V3 or
oscillator calibration). Initially both interfaces lacked drivers (code 28).
Interface 0 now has WinUSB, oem134.inf, problem code 0. Interface 1 and the
composite parent were left unchanged.

## Build and implementation

From this handoff directory:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\BUILD_WINDOWS_SDR.ps1
```

This builds official Osmocom RTL-SDR source against official x64 native libusb,
then the real `LEO_INS_EKF/build-windows-live/live_stationary_navigation.exe`.
Exact upstream commit, archives and hashes are in `windows_sdr/PROVENANCE.md`.
The release libusb DLL has an internal export-table filename different from its
distributed filename. The wrapper generates an import library from its supplied
DEF with `--dllname libusb-1.0.dll`; no MSYS runtime is required.
All required MinGW/FFTW/RTL/libusb DLLs are copied adjacent to the executable.
No permanent PATH edits or package-manager installation are used.

`LivePlatform.h` contains OS clock/status/console support only. Windows uses
GetSystemTimePreciseAsFileTime (100 ns FILETIME since 1601 converted to integer
Unix ns) and QueryPerformanceCounter/QueryPerformanceFrequency, with checked
integer scaling. The existing `callback_enter_monotonic_raw_ns` CSV column holds
QPC nanoseconds on Windows; capture.log and acquisition_assumptions.txt identify
this explicitly. Linux/Pi retain CLOCK_REALTIME, CLOCK_MONOTONIC_RAW and the
chronyc synchronization check. `build_pi_live.sh` remains the Pi build entry point.
The Pi itself has not been rebuilt or benchmarked here.

The existing LiveIqQueue, LiveRadioPipeline, causal IRA/Channel 3 processing,
SGP4/orbit code and 19 nominal / 18 error EKF are reused. An independent
cancellation thread handles Ctrl+C even if callbacks stop. Production CMake
configuration rejects the test mock header directory. No DSP thresholds,
association gates, measurement sigmas, oscillator PSDs or lag/queue guards were
relaxed. Original data/results and PACKAGE_MANIFEST.csv remain preserved.

The initial hardware launcher check exposed an invalid startup bound: the FIFO
was reset before slow DSP initialization and the first callback could include
pre-anchor buffered samples. The reset is now after initialization, inside the
measured startup window just before USB reading. Startup observations are logged;
the original consistency check still refuses a negative window. The first raw
block/timestamps survive even if startup UTC is rejected. The software midpoint
remains provisional; no hardware timing bounds or USB continuity are certified.

Microsoft API references:
[high-resolution timestamps](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps),
[precise system UTC](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getsystemtimepreciseasfiletime).

## Hardware and regression evidence

- `results/windows_raw_20261124_134752/`: real asynchronous upstream rtl_sdr
  capture at 2,024,000 complex samples/s, center 1,626,250,000 Hz, requested gain
  40 dB (driver chose 40.2 dB). Full requested 121,440,000 samples / 242,880,000
  bytes, exit 0, 61.0005 seconds wall including startup. Original raw and logs
  retained. The utility prints "User cancel" even on its finite-count completion;
  the exact requested byte count was reached. It establishes no sample UTC.
- `results/windows_raw_rf_review_20261124_135132/`: C++ processing of that real
  recording: five PASS tones, one review, no decoded IRA, no identified frequency
  points. A working stream does not guarantee usable Iridium reception.
- `windows_sdr/validation/`: build/CTest, RF known-answer and real run-162 replay
  logs; default unknown-UTC guard and explicit production mock-header rejection.
  Synthetic tests cover native Windows console cancellation with stalled
  callbacks, no-position behavior, malformed IQ, overflow, maximum lag, rejected
  startup UTC with saved first IQ, time conversions and overflow.
- `manifest_algorithms_unchanged.json`: 81 original processing/orbit/EKF/config
  source files compared against original transfer hashes, no changes. Timing
  support and the acquisition launcher are the deliberate source changes.

An initial native hardware diagnostic that failed the startup guard is retained
as `results/windows_live_usb_diagnostic_20261124_135339/`; do not interpret its
empty raw file or null UTC as a completed stream.

After moving the startup FIFO reset:

- `iridium_pipeline/results/windows_live_usb_diagnostic_20261124_135600/` saved
  and processed all 15 s / 30,360,000 samples / 60,720,000 bytes. C++ UTC audit:
  232 continuous software-index blocks. Maximum processing lag 26.7611 ms.
- `iridium_pipeline/results/windows_live_usb_sustained_20261124_135647/` ran
  through `RUN_WINDOWS_LIVE.ps1` for the full 60 s at 2.024 MS/s. Received, saved,
  and processed counts all equal 121,440,000; raw bytes exactly 242,880,000.
  C++ UTC audit: 927 blocks, consistent saved counts and sample timeline.
  Maximum block completion lag 38.598 ms, async result 0, no queue/lag failure.
  The final partial block was retained with original indices. Seven PASS tones,
  43 detector bursts, zero decoded IRA, zero confirmed identities or accepted
  Doppler; position CSV contains only its header. Exit 1 is the intentional
  no-position guard, not a failed or incomplete capture. This reception workload
  does not establish performance margins for a different signal environment.
- The latter capture's startup software window is about 3.477 ms. Host UTC
  uncertainty stays UNKNOWN; continuity remains unproven despite consistent
  software counters. No convergence or absolute timing accuracy was measured.
- Final verification: all **23 CTest suites passed** after the startup change.
  `windows_sdr/validation/windows_live_verified_build.txt` contains the result;
  the offline known RF and run-162 replay smoke also passed (35 Doppler updates,
  fixed 279 m). Numerical/synthetic tests remain distinct from hardware evidence.

## Planned position trial

The operator says antenna placement is **planned for later**. Do not start or
claim the 600-second reference-site trial yet.

`config/stationary_windows_live.ini` contains only the supplied initial GUESS:
44.9799297 N, -93.2343712 longitude, 279 m, position std 1000 m per ECEF axis;
the existing exact-height option is 279 m. The independent operator reference
44.98737 N, -93.23177 longitude, 279 m is stored ONLY in
`windows_sdr/planned_stationary_reference.json` for evaluation. Survey uncertainty
is unspecified; the reference is never an EKF observation.

Windows Time currently reports unsynchronized / Local CMOS Clock. No Windows
Time service, synchronization policy, host-time setting or driver signature
enforcement setting was changed. Windows navigation
requires explicit `-AllowUnverifiedHostUtc` / `--allow-unverified-host-utc 1`.
This records unknown host UTC error; it does not turn it into a measured bound.
Chrony-specific uncertainty fields stay null on Windows. The EKF's existing
exact-input-UTC assumption is still an experimental simplification.

Once the antenna is actually positioned and the operator is ready:

```powershell
.\RUN_WINDOWS_LIVE.ps1 `
  -Config .\iridium_pipeline\LEO_INS_EKF\config\stationary_windows_live.ini `
  -Seconds 600 -AllowUnverifiedHostUtc
```

The wrapper chooses a new results folder, saves raw IQ and all usual sidecars,
and uses the previous field-test settings: 2.024 MS/s, queue 32, max lag 2 s,
FFT/phase disagreement 20 Hz, gain requested 40 dB. 600 s uses 2.4288 GB of raw
IQ plus diagnostics. The executable keeps its original default settings when
invoked directly. Ctrl+C requests a graceful stop. Exit 1 can mean a completed
capture without accepted Doppler; inspect capture.log and metadata before
classifying the outcome. Never infer position convergence from accepted updates
or small residuals; evaluate actual error, covariance and satellite geometry.
