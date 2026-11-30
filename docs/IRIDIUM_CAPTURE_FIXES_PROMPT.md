# Prompt: fix the Iridium capture code (dropped samples, center frequency, timing)

Paste this whole file into a coding assistant (Claude Code, Codex or ChatGPT) that has the
`Iridium_Windows_Handoff_20261124/iridium_windows_handoff/` folder open. Line numbers were checked on 11-25 against the newest copies on the team Drive:
`live_stationary_navigation.cpp` (269 lines, 11-24 5:39 PM CT), `RUN_WINDOWS_LIVE.ps1` (23 lines, 11-24 1:53 PM CT),
`sdr_timing/rtl_sdr_timed_capture.cpp` (11-23). If your copy is different, find each spot by the code quoted below, not by line number.

---

## Context

We record Iridium signals with an RTL-SDR (RTL2832U + R820T) on a Windows laptop. Our goal is
pseudorange and Doppler positioning. The live capture program is
`live_stationary_navigation.cpp`, started by `RUN_WINDOWS_LIVE.ps1`.

The two 15-minute recordings from Tue 11-24 (`windows_live_20261124_204659` and
`windows_live_20261124_210647`) both lost samples:

| Run | Clock time (s) | Sample time at 2.024 MS/s (s) | Missing (s) | Shortfall |
| --- | --- | --- | --- | --- |
| 204659 | 953.877 | 951.761 | 2.116 | 0.221% |
| 210647 | 901.686 | 899.954 | 1.732 | 0.187% |

How we know:
- The numbers come from each run's `capture.blocks.csv`: last `callback_enter_monotonic_raw_ns` minus the first, compared with `first_sample_index / 2.024e6`.
- The loss grows steadily, by about 2.3 ms every second.
- Windows UTC time and QPC agree within 1 ms, so the computer's clock isn't the cause.
- The decoder stayed under 0.64 s of lag, so it isn't the cause either.
- Teammate analysis found each missing piece is exactly 94 samples (188 bytes) or a multiple of that.

**No line of our code throws samples away.** The data goes missing below the program, on the
dongle or USB side. The bug is that the program can't detect the loss:

- `live_stationary_navigation.cpp` line 38, `block.first = c.received;`, and line 42, `c.received += count;`: samples are numbered by how many have arrived, not by how much time has passed.
- Line 179, `if(block.first!=processed)`: this compares two counters that always grow together, so it can never fire.
- Lines 194 and 197, `sdrutc::startupModel(...)`: sample UTC = start + index ÷ rate, so every lost chunk makes all later timestamps early.
- `LiveIqQueue.h` is fine, because it stops on overflow instead of dropping data.
- `librtlsdr.c`, lines 1721–1746 (`_libusb_callback`), is the unmodified upstream library. Do not modify it.

Separate issue: center frequency is hard-coded to 1626.25 MHz. That puts the DC spike on top
of receding-satellite IRA bursts (Channel 7 nominal is 1626.2708 MHz). Every decoded IRA in
all three Windows runs had zero or positive Doppler. The fix is 1625.8 MHz, the value the
original recordings used (`rtl_sdr -f 1625800000 -s 2400000`). It keeps the whole
1626.0–1626.5 MHz search band inside the passband.

## Rules

- Make the smallest changes that do the job. Keep the existing code style.
- **Never repair, pad, or interpolate missing samples.** Detect the loss, record it, and stop or flag the run.
- Do not change `librtlsdr.c` or anything else under `windows_sdr/src/rtl-sdr-*`.
- Don't invent physical constants or oscillator values. If something is unknown, leave a clear `TODO` and say so in your summary.
- After each fix, build it and run the existing tests plus the new ones below. Report what passed and what failed, with output.

## Fixes

### 1. Change the default center frequency to 1625.8 MHz

Change `1626250000` to `1625800000` in:
- `RUN_WINDOWS_LIVE.ps1`, line 19, where `'--frequency','1626250000'` is hard-coded. Make it a `-Frequency` parameter with default `1625800000`, the same way `-SampleRate` is set on line 5.
- `live_stationary_navigation.cpp`, line 56 (the `args` default map) and line 51 (the `--help` text)
- `sdr_timing/rtl_sdr_timed_capture.cpp`, line 100 (`uint32_t frequency = 1626250000;`)
- `rtl_sdr_timed_capture.uploaded.cpp`, line 98. This is a second copy of the same tool, so check which one is actually built and fix both.

Then search the whole tree for `1626250000`, `1626.25` and `1626.25e6`, and also for any code that
assumes the IRA or simplex channels sit at a fixed offset from center. Make sure the decoder
works out channel offsets from the configured center frequency, not a hard-coded one. List each
place you changed or checked.

### 2. Detect sample loss while recording (main fix)

In `live_stationary_navigation.cpp`, add a continuity check that compares samples received with
time passed on the computer's monotonic clock (QPC on Windows).

- In the `callback` (lines 32–45), record the monotonic time of the first callback (`t0`). For every block, compute

  `deficit_s = (mono_enter_ns - t0) / 1e9 - c.received / rate`

  where `c.received` is the count *before* this block. Callbacks can arrive late but never early, so use the **lower envelope** of `deficit_s`: the minimum over the last 10 s of blocks. Late callbacks then won't trigger false alarms.
- Allowed deficit = `0.010 s + 150e-6 × elapsed_s`. That allows 10 ms of jitter plus a ±150 ppm crystal error. If the envelope goes above it, stop the capture with a clear error: `SAMPLE_LOSS: <deficit> s behind after <elapsed> s`. Make the stop work the same way the existing `NOT_REALTIME` and queue errors stop the run, so the files are flushed and the reason is logged.
- Add a `deficit_s` column to `capture.blocks.csv`, after `callback_enter_monotonic_raw_ns`. Keep the existing columns and their order.
- At the end of the run, write the total time, sample time, final envelope deficit, and `continuity=PASS` or `continuity=FAIL` to `capture.log`. Set `sample_continuity_proven` (or whatever the log key is called) from this check, not as a fixed string.
- Add `--max-sample-deficit-s` (default `0.010`) and `--max-sample-rate-error-ppm` (default `150`) so the thresholds can be tuned.

Check: on run 204659 this rule should fire about 10–15 s in. The deficit there is 0.245 s after 97 s, and grows about 2.3 ms per second.

### 3. Add a raw-only capture mode

Add `--raw-only 1`. It keeps the USB callback, the queue, the `capture.cu8` write, `capture.blocks.csv`, `capture.log` and the continuity check from fix 2. It skips the decode, frequency estimation, Channel 3 and EKF work. The goal is to make recordings with nothing else loading the computer. Make it a switch in `RUN_WINDOWS_LIVE.ps1` too.

### 4. Post-run check script

Add `tools/verify_capture.py` (standard library only). It takes a run folder, reads `capture.blocks.csv` and `capture.log`, and prints:
- block count
- clock time from first to last callback (QPC)
- sample time at the logged sample rate
- missing seconds and shortfall in ppm
- a least-squares fit of clock time against sample index, giving the effective sample rate
- how far UTC and QPC drift apart over the run
- PASS or FAIL against the thresholds from fix 2

It should also check that `capture.cu8` is exactly `2 × total samples` bytes. Run it on both 11-24 runs. Both should FAIL, with missing time of 2.116 s and 1.732 s (±0.005 s).

### 5. Log the time sync before every run

In `RUN_WINDOWS_LIVE.ps1`, before the capture starts:
- Run `w32tm /resync`. Don't stop if it fails.
- Save `w32tm /query /status` and `w32tm /stripchart /computer:time.windows.com /samples:5 /dataonly` into the run folder as `time_sync.txt`.
- Print a warning if the measured offset is over 20 ms.

Don't change how the program computes UTC. Only add this record.

### 6. Tests

Use the existing synthetic test driver to add the tests below. Find it by searching for the string "SYNTHETIC TEST DRIVER, NOT RTL HARDWARE". Its outputs are named `SYNTHETIC_CALLBACK_TEST.*`. If it can't drop chunks or add jitter, add that ability to the test driver only:
- **No loss:** a 10 minute synthetic run with no dropped samples and up to ±40 ms of random callback jitter. It must PASS.
- **Steady loss:** drop 94 samples about 50 times per second, which matches the real 0.22% loss. It must FAIL within 20 s with `SAMPLE_LOSS`.
- **One chunk lost:** drop a single 94-sample chunk. It's under the threshold, so it should PASS, but the final deficit in `capture.log` must show about 46 µs. This documents the smallest loss the check can resolve.
- **Crystal error:** a +100 ppm crystal error with no loss. It must PASS.

### 7. Report back

When you're done, give:
- a list of changed files, with a one-line reason for each
- the test output
- the `verify_capture.py` output for both 11-24 runs
- anything you couldn't do, and why

## Out of scope for now (just flag these)

- **Why the USB link drops data.** Once fix 3 is in, we'll find out with a hardware A/B test: 2 minutes of raw-only capture at 2.024 and 2.048 MS/s, then a USB port on the computer itself, then a different computer. Don't guess at a driver fix.
- **Oscillator noise settings** in the Channel 3 / EKF config. These are still placeholder values. List where they are set, but don't change them.
