# Windows acquisition timing changes, 2026-11-25

The launcher now uses WinUSB parallel transfer support and stops navigation when
the delivered sample timeline persistently disagrees with host monotonic time.
This is not a calibration of reception UTC or a retrospective correction to the
earlier recordings. The original field fault has not yet been reproduced under
today's test conditions; do not claim that its physical cause is proven fixed.

## Changes

1. Upgrade the local Windows USB dependency from official libusb 1.0.29 to
   official 1.0.30 and explicitly enable WinUSB RAW_IO on endpoint 0x81. The
   production path checks support/maximum size and refuses serial fallback.
   Fifteen original 262144-byte transfers remain in use. Version, download
   hashes, source generation and pristine backups are in
   [dependency provenance](windows_sdr/PROVENANCE.md).
2. Reset the device FIFO after RAW_IO configuration and transfer allocation,
   immediately before submission. The first attempted short counter capture
   showed one modular jump inside its first callback when preparation followed
   the reset. That failed diagnostic remains preserved. Subsequent comparisons
   after the final reset show no counter jumps. This is startup evidence, not
   proof of a field-scale loss mechanism.
3. Run the Windows USB event thread above normal priority; the DSP worker remains
   at normal priority. Request ES_SYSTEM_REQUIRED for the capture session and
   restore the previous execution state/priority afterward. No permanent power
   plan changes; no realtime process priority.
4. Add `SampleClockMonitor.h`, separate from the 19 nominal / 18 error EKF. It
   observes original delivered sample totals and original callback QPC time.
   It allows five host-seconds for startup settling, then compares a five-second
   lower envelope of delivery excess with the startup reference. The default
   **100 ms engineering limit** is a fault-detection policy, not measured ADC
   accuracy, calibrated uncertainty or a claim that errors below it are safe.
5. On persistent disagreement, preserve the failing block's raw/timing evidence,
   record `SAMPLE_CLOCK_DISAGREEMENT`, stop capture/navigation and mark the timing
   segment as failed. Never adjust UTC or frequency using callback delivery.
   Per-block evidence is `capture.sample_clock.csv`; metadata records readiness,
   consistency and the limit. Existing lag/queue/startup guards remain enabled.

The wrapper exposes `-MaxSampleClockDisagreementSeconds` (default 0.1). Increasing
this limit does not repair data or establish timing accuracy. The equivalent
native argument is `--max-sample-clock-disagreement-seconds`.

## Archived evidence replay

The exact new production monitor, run read-only on the three original callback
logs, would stop the recordings at:

| Recording | First stopped sample time | Persistent discrepancy |
|---|---:|---:|
| `windows_live_20261124_163416_029709` | 80.8191 s | 100.213 ms |
| `windows_live_20261124_204659_c99af5` | 48.2454 s | 100.116 ms |
| `windows_live_20261124_210647_c046dc` | 64.1113 s | 100.558 ms |

Both evening runs would stop before their first EKF update. In the earlier
600-second run, updates began at 36.56 s; its 80.82 s stop would follow those
first updates but precede the large wrong correction during the 310–410 s
two-satellite overlap. Original raw bytes,
sample indices, RF measurements, identities and UTC were not rewritten.
The new monitor does not prove exactly where samples were lost, or distinguish
all sample-clock errors from sustained USB delivery latency. It refuses the
inconsistent timeline instead of feeding it onward as accurate navigation time.

## Current hardware checks

- Before the USB change, a new 90-second native RF recording,
  `iridium_pipeline/results/timing_baseline_20261125_003116/`, saved all
  182160000 samples. Endpoint host-minus-sample elapsed was -0.705 ms; fitted
  delivery excess was -14.25 ppm. The original discrepancy was absent even
  before the change. It had four passing tones and no IRA/navigation updates.
- Controlled 90-host-second comparisons use the real SDR, the same libusb 1.0.30,
  same transfer sizes, same above-normal input priority, a 32-block worker queue,
  real USB disk writes and the original packet/tone DSP replaying archived field
  IQ. An additional explicit 4 ms callback delay stresses transfer dispatch.
  Replay output is labeled workload only, has no assigned reception UTC, and is
  never fed to navigation. Actual USB bytes are stored separately.

| Input | WinUSB mode | Endpoint host-minus-sample span | Counter mismatches |
|---|---|---:|---:|
| RTL counter | serial diagnostic | -0.822 ms | 0 |
| RTL counter | parallel RAW_IO | -0.674 ms | 0 |
| Actual antenna RF | serial diagnostic | +0.109 ms | unavailable |
| Actual antenna RF | parallel RAW_IO | -0.570 ms | unavailable |

All four acquired 364118016 bytes in 1389 callbacks and exited 0. The precise
test parameters, paths and outputs are in
`windows_sdr/validation/timing_transport_ab_paths.json` and
`windows_sdr/validation/timing_rf_transport_ab_paths.json`.
The counter repeats every 256 bytes: zero mismatches cannot rule out losses in
multiples of 256 bytes. RF has no hardware continuity counter. Delivery rate is
not RF calibration or certified physical ADC rate. Both serial and parallel tests
passed; these comparisons do not establish a causal fix of the earlier fault.

## Regression and remaining validation

All **24 CTest suites passed** after the changes, including a new sample-clock
suite and a CLI test that injects a timing slip, checks the stop and checks raw
evidence survives. Transient delivery latency and startup backlog tests pass.
Native Windows Ctrl+C cleanup passed outside the restricted sandbox; its first
sandboxed attempt could not deliver the console event and is retained in the
earlier test log. No production cancellation change was needed for that failure.
The 51 original algorithm/config hashes in the prior baseline remain unchanged.

The five-minute production RF validation is
`iridium_pipeline/results/timing_rf_validation_20261125_010453/`:

- All 607200000 requested samples were saved and processed: 1214400000 raw bytes,
  4633 callbacks, async result 0, no interruption or acquisition error.
- Final host-minus-sample elapsed discrepancy: **-2.4313 ms** across 300 nominal
  sample-seconds; fitted delivery excess -7.4683 ppm. This is a delivery
  consistency observation, not physical sample/RF oscillator calibration.
- Final persistent disagreement: -2.4758 ms; monitor ready/consistent true.
  Maximum processing lag 285.7134 ms; unchanged 2-second limit did not trigger.
- Two passing tones, no decoded IRA or accepted navigation updates. Captured
  process exit 1 is the intentional no-position outcome, not a failed capture.
  The operator confirmed the antenna was connected elsewhere/indoors during
  this test, unlike the outdoor field recordings. Reception was light; this is
  not a reference-site position accuracy trial or
  a demonstration of over-air cadence consistency under the old field workload.
- Original callback wall UTC, QPC, nominal sample indices and raw IQ are saved.
  No NTP request, time correction, RF correction or reference position injection
  occurred. `capture.sample_clock.csv` contains the actual monitor observations.

[Delivery timing comparison](windows_sdr/validation/timing_repair_20261125/delivery_timing_comparison.png)
shows the old field discrepancy and today's baseline/updated production checks.
The small before-change baseline error prevents attributing today's good result
solely to RAW_IO. Input test paths and captured exit code are in
`windows_sdr/validation/timing_rf_validation_*`.

Host absolute UTC accuracy and holdover bounds remain unmeasured. Initialize
UTC before disconnecting; no ongoing internet connection is required. Shared
DSP/orbit/EKF algorithms, oscillator P/Q, measurement sigma, association gates and
the initial/reference positions are unchanged. Linux/Pi source support remains;
no Pi hardware build or field validation was performed here.

A new stationary field recording with the active guard must still demonstrate
consistent sample time and over-air repeat cadence under the original reception
conditions. Passing the guard is not, by itself, a guarantee of position accuracy.

From the outer extracted directory, once the antenna is back in its stationary
outdoor setup, the existing 15-minute command uses the updated executable:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\iridium_windows_handoff\RUN_WINDOWS_LIVE.ps1 -Config .\iridium_windows_handoff\iridium_pipeline\LEO_INS_EKF\config\stationary_windows_live.ini -Seconds 900 -AllowUnverifiedHostUtc
```

The command does not synchronize Windows time. Initialize UTC before starting,
as described in OFFLINE_OPERATION_AND_TIMING.md; internet can then be disconnected.
