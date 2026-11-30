# Offline operation is a current design requirement

**2026-11-25 update:** the native Windows build now requires WinUSB parallel
transfers and monitors persistent sample/host delivery disagreement. It stops
navigation and preserves evidence when the timeline exceeds the engineering
limit; it does not repair archived UTC. See
[timing changes and actual validation limits](TIMING_REPAIR_20261125.md).

The intended workflow is **initialize UTC while connected, then acquire and
navigate without an internet connection**. Continuous internet access must not
be a dependency. Timing design is being addressed now; it is not postponed
until after navigation tuning.

## Two separate clocks must be validated

1. **Host UTC and offline holdover:** an external time reference initializes
   the host clock. A paired monotonic timestamp transfers that UTC anchor into
   the running recorder. During acquisition the mapping is
   `host_UTC(t) = initial_UTC + monotonic_elapsed(t)`. Subsequent wall-clock/NTP
   adjustments do not re-anchor the sample timeline.
2. **SDR sample time:** original sample index, actual sampling rate, startup
   latency and possible stream discontinuities determine when antenna samples
   were acquired. Host synchronization does not calibrate this clock or repair
   missing samples. RF oscillator epsilon/drift remain RF-frequency states,
   separate from both UTC clocks.

The shared 19 nominal / 18 error EKF representation and mathematical processing
are unchanged. Clock-time states are not added to the EKF.

## What is implemented now

- Native Windows acquisition pairs precise system UTC with a bracketed QPC
  reading immediately before acquisition. It uses the fixed pairing to evaluate
  the first callback's startup window. Sample UTC still follows the original
  sample indices and the explicitly provisional sample-clock model.
- Callback CSVs retain original wall UTC and monotonic timestamps as evidence.
  The wall timestamps are not substituted for RF measurement reception time.
- `capture.host_clock.json` records the UTC/monotonic pairing, read bracket,
  elapsed holdover time, no-internet requirement, and unknown accuracy bounds.
  `capture.utc_model.json` labels startup-monotonic holdover and unknown error.
- The mapping and bounded-error arithmetic are in `OfflineHostUtc.h`, which
  performs no network or wall-clock reads after initialization. Windows startup
  `w32tm /query` is a local status query. The acquisition code does not request
  an NTP synchronization or fetch TLEs during a recording.
- Linux/Pi retain the existing clock/status path; the portable host-holdover
  arithmetic is available for that platform's later field validation. The
  processing/EKF implementation stays shared.
- Tests cover monotonic-only elapsed time, ten minutes of synthetic holdover,
  unknown bounds, supplied synthetic bounds growing over time, invalid backward
  monotonic time and overflow. These are not real clock calibrations. The full
  Windows 23-suite regression passed after integration.

## Uncertainty must be measured, not invented

With independently justified initial absolute-error bound `B0`, host monotonic
rate-error bound `rho_ppm`, elapsed time `dt`, and clock-read bracket `w`:

```text
host_holdover_error_bound = B0 + w/2 + rho_ppm * 1e-6 * dt
```

All terms must use consistent units. This is a conservative bound, not a
Gaussian standard deviation. The helper implements this calculation when both
bounds are supplied. Production recording currently leaves them unknown/null
because this laptop's holdover rate and initial absolute accuracy have not been
independently characterized. Nanosecond timestamp representation is not
nanosecond timing accuracy.

The existing experimental navigation configuration still assumes input UTC
and orbits exact and transmitter offset zero. Offline time mapping alone does
not validate those assumptions. Before deployment, define an acceptable timing
budget from measured Doppler time sensitivity, validate the host/sample timing,
and stop or downgrade a run when its justified timing budget is exhausted.
Repeated observations share host timing errors; those errors must not be
treated as fresh independent noise on every sample merely to shrink covariance.

## Field workflow

Before disconnecting, use the configured Windows time source to obtain a fresh
successful synchronization. In an elevated PowerShell session, the built-in
commands are:

```powershell
w32tm /resync
w32tm /query /status /verbose
```

Check the actual command result, source, last successful synchronization and
reported uncertainty/status. Internet connectivity alone is not evidence of
success. No Windows Time service, time source, registry policy, or security
setting was changed by this work. Microsoft documents the commands in
[Windows Time service tools](https://learn.microsoft.com/en-us/windows-server/networking/windows-time-service/windows-time-service-tools-and-settings).

Keep the dated TLE snapshot locally. You may disconnect before acquisition;
time elapsed since synchronization contributes to the initial holdover error.
Start recording with the stationary antenna and preserve all raw/timing files.
There is no need to keep the connection active during the run. A reboot, clock
reinitialization or interrupted acquisition requires a new initialization and
capture segment; do not reuse a previous monotonic anchor across sessions.

The launcher remains explicitly provisional until timing accuracy is validated:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\RUN_WINDOWS_LIVE.ps1 `
  -Config .\iridium_pipeline\LEO_INS_EKF\config\stationary_windows_live.ini `
  -Seconds 600 -AllowUnverifiedHostUtc
```

`AllowUnverifiedHostUtc` records acceptance of unknown timing; it does not
synchronize the clock, establish an accuracy bound or fix USB discontinuities.

## Immediate diagnostic before another convergence trial

The preceding field run's nominal sample timeline fell about 0.919 s behind
host delivery elapsed time over 600 sample-seconds. Same-beam decoded repeat
intervals support investigating that discrepancy. Do not correct archived
timestamps using a fitted RF epsilon or average callback delivery rate.

`TEST_WINDOWS_SDR_STREAM.ps1` builds and runs a real USB counter diagnostic:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\TEST_WINDOWS_SDR_STREAM.ps1 -Seconds 60
```

It uses the same real librtlsdr/libusb and default 2.024 MS/s, 15 USB buffers and
262144-byte transfers. The RTL2832 built-in incrementing byte pattern replaces
antenna IQ only for the diagnostic. Test mode is disabled when the device is
closed. No EEPROM or production config is changed. The antenna does not need
to be at a reference site. Close other SDR applications first.

The pattern repeats every 256 bytes. Zero mismatches cannot exclude skipped
multiples of 256 bytes, nor prove ADC continuity or absolute UTC. Nonzero
mismatches indicate a counter discontinuity, not an exact total lost-sample
count. Delivery rate versus host monotonic time is diagnostic only, not RF
oscillator calibration. Test both otherwise-idle transport and transport under
representative processing load before deciding on a driver/sample-rate change.

First real idle test, `iridium_pipeline/results/windows_counter_20261124_173751_b9a280/`: 60 host
seconds, 926 callbacks, no counter mismatches, fitted delivered rate
2,024,017.3 samples/host-second (about +8.56 ppm). This does not reproduce the
field discrepancy.

The additional real test in
`iridium_pipeline/results/windows_counter_with_dsp_load_20261124_174033/` also
had zero counter mismatches over 60 host-seconds and a fitted delivery rate
about +10.84 ppm from nominal. A separate C++ frequency replay of 180 saved
sample-seconds ran concurrently as background DSP load. That is not identical
to the original live worker/USB/disk workload. Its output completed, but its
process exit code was not captured by the PowerShell wrapper (the evidence
records null); the real counter process returned 0.

The updated native launcher then saved and processed all 15 sample-seconds in
`iridium_pipeline/results/windows_offline_holdover_usb_20261124_174243/`,
30,360,000 samples / 60,720,000 bytes, async result 0, max processing lag about
25.8 ms. Its host-clock sidecar and new timing-quality labels are present.
The callback timeline endpoint differs from nominal elapsed time by about
35 microseconds, rather than reproducing the older run's large growing delay.
This was a short, light-reception test, not a convergence or calibrated-clock
test. No IRA identity or Doppler update was accepted. Its exit 1 is the
intentional no-position result. The network adapter was not disconnected during
this check; no-network arithmetic and dependencies were tested/inspected, while
a full disconnected field run remains to be validated.

These tests narrow the fault search; they do not establish why the older
600-second recording diverged. The earlier raw IQ and timestamps remain intact.
Do not deploy a fitted timing correction or reduce oscillator uncertainty to
mask the unresolved discrepancy. A fresh, UTC-initialized RF recording should
be checked for sample/host timeline consistency and decoded repeat intervals
before its position trajectory is interpreted as navigation evidence.
