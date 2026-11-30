# Raw recording of the 5 MHz function-generator reference

This is a separate native C++ recorder for the operator's RTL-SDR Blog V3C /
RTL2832U / R860 / HF model. It saves continuous unsigned 8-bit interleaved I/Q
directly from the real USB device. It does not use satellite packet decoding,
Iridium burst/onset gates, TLEs or the EKF. Satellite settings still use
1625.8 MHz; this recorder does not edit them.

## Configured acquisition

| Setting | Value |
|---|---|
| Generator, operator-declared | 5 MHz sine, 0.001 Vpp, 0.00 V DC offset |
| SDR center | 4.5 MHz |
| Nominal complex output sample rate | 2.4 MS/s |
| HF input | Direct sampling, Q branch; API mode 2, checked by readback |
| Expected tone | +500 kHz in complex baseband |
| Requested tuner gain | 40 dB |
| Configured tuner setting | Nearest supported manual setting (40.2 dB on this receiver) |
| Effective HF tuner gain | **Not applicable: the tuner is bypassed in direct sampling** |
| RTL digital AGC | Off |
| Frequency/PPM correction | Zero; no oscillator compensation applied |
| Bias tee | Explicitly off; GPIO0 output/input read back low before acquisition |
| Raw processing | None: recorded bytes are not rescaled, corrected, resampled or rewritten |

The HF analog path has its own fixed gain; this recorder does not claim a
measured value for it. The hardware cannot provide an effective 40 dB tuner gain
in Q-branch direct sampling. Metadata preserves both the requested tuner setting
and its inapplicability to HF, rather than labeling the recording as 40 dB HF.

The 1 mVpp amplitude and zero DC offset are declarations from the generator's
front panel, not voltages measured by this program. Verify the generator's load
setting against the connected load. Keep the bias tee off when cabled to the
generator. The recorder never enables it and disables it again on close.

## Run from the outer extracted directory

Connect the generator's output by coax to the SDR's HF-capable antenna input and
turn the generator output channel on. Close other SDR applications. Then run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\iridium_windows_handoff\RECORD_WINDOWS_FUNCTION_GENERATOR.ps1 -Seconds 600
```

This requests ten minutes and about **2.88 GB** of raw IQ. Set `-Seconds` to a
different duration if needed. A new output directory is created automatically:

```text
iridium_windows_handoff\iridium_pipeline\results\function_generator_5MHz_<timestamp>_<unique>\
```

The raw file is **`capture.cu8`**. Timing, settings and health are saved alongside:

- `capture.metadata.json`: requested/recorded samples, raw byte count, actual
  configured mode, bias tee, gain applicability, completeness and errors.
- `capture.blocks.csv`: original sample indices, original callback UTC/QPC and
  full delivered callback count, including final partial-file-block provenance.
- `capture.utc_model.json`, `capture.host_clock.json`: provisional nominal sample
  time and fixed startup UTC/monotonic pairing. Absolute accuracy remains unknown.
- `capture.sample_clock.csv`: the existing 100 ms engineering delivery-consistency
  guard. This is fault detection, not a calibrated sample-clock accuracy bound.
- `reference_health.csv`: coarse FFT frequency/contrast, rail fraction, expected
  tone presence. FFT values are diagnostics, not oscillator calibration results.
- `capture.log`: configured settings and final acquisition outcome.

No internet connection or Windows time resynchronization is needed for this raw
frequency experiment. Absolute UTC accuracy is not established by the recorder.
The host monotonic clock, the SDR reference and the generator reference are
different quantities. No startup warm-up is discarded; raw capture begins at
sample zero after device configuration. Device power-on time/temperature are
unknown unless independently recorded.

Ctrl+C stops cleanly and preserves the partial recording, marked incomplete.
The wrapper reports this without erasing data. Existing output folders are
refused. Disk space is checked against the full requested raw size plus headroom.

## Health checks and failure behavior

- WinUSB RAW_IO remains required, with fifteen 262144-byte transfers. The existing
  final post-preparation FIFO reset, bounded 32-block queue, 2-second worker-lag
  limit, 10-second USB-stall detection, session sleep prevention and input-thread
  priority are retained. No sample gaps are silently closed.
- Every recorded block is checked for ADC rail bytes. At least 0.1% rail bytes in
  a block stops acquisition with `ADC_CLIPPING`; the failing raw block survives.
- Roughly once per second, a 65536-sample Hann FFT searches within 10 kHz of the
  expected +500 kHz offset. A peak at least 15 dB above the local median and no
  clipping counts as reference-band presence. It does not independently identify
  the signal's source or prove frequency-reference accuracy.
- If no reference is detected by five seconds, or it subsequently disappears
  for three successive health checks, recording stops with
  `REFERENCE_NOT_DETECTED`. Check the connection, generator output enable, level
  and HF input. The raw file and failure metadata remain available.
- A persistent delivery/sample-time disagreement stops acquisition. No RF or UTC
  correction is fitted to conceal it. No arbitrary SDR oscillator priors are
  inserted into the HF capture's timing-uncertainty fields.

The native `--require-tone 0` argument is reserved for explicit hardware/noise
diagnostics. The ordinary recording wrapper always requires the reference.

## Build and validation

`BUILD_WINDOWS_HF_RECORDER.ps1` builds
`windows_sdr/rtlsdr/bin/record_hf_reference.exe` using the existing real native
RTL-SDR/libusb DLLs and FFTW. It runs synthetic sine/noise/clipping and exact
partial-callback byte-preservation checks. No shared navigation source is edited.

Real hardware validation on 2026-11-25:

- Configuration readback succeeded at 4.5 MHz, 2.4 MS/s, Q branch, zero PPM, no
  offset tuning and bias-tee GPIO0 low. The operator subsequently confirmed the
  function generator was **not connected yet**.
- The reference-required check stopped after 5.24288 sample-seconds with no tone,
  no clipping, 12582912 samples / 25165824 bytes retained. This validates the
  missing-reference guard; it does not validate generator reception.
- A real Windows console Ctrl+C check passed: exit 130, exact raw byte/sample
  agreement, metadata marked interrupted/incomplete, bias tee left off.
- Reusing an existing output directory was refused before device acquisition.
- The finite 15-second hardware/no-reference diagnostic saved all 36000000
  samples / 72000000 bytes in 275 callbacks, exit 0, async result 0. It had no
  clipping, max worker lag 17.94 ms, and the delivery-clock guard was ready and
  consistent. Endpoint host-minus-sample elapsed was -0.2934 ms; fitted delivery
  excess -2.57 ppm is diagnostic, not physical oscillator calibration. Its tone
  requirement was explicitly disabled for this USB test, and metadata records
  that the reference was absent. Paths and timing audit are recorded under
  `windows_sdr/validation/hf_recorder_finite_*`.

The driver may print `PLL not locked` while initializing the R820T before the
Q-branch switch. The HF path bypasses that tuner PLL. Mode readback and actual
reference-band detection, rather than that startup line alone, determine whether
the HF acquisition is usable.

Actual connected-generator reception was subsequently recorded for five minutes
and then one hour. The one-hour capture has 3470/3470 passing tone checks, no
clipping and one unexplained phase step. See the authoritative
[one-hour analysis](iridium_pipeline/results/function_generator_5MHz_20261125_175400_14b74f_analysis_20261125_v2/README_CALIBRATION.md)
and its seven plots. Build the separate C++ analyzer with
`BUILD_WINDOWS_HF_ANALYSIS.ps1`. Original raw data are preserved.

Generator accuracy/drift remains unknown. The operator explicitly authorized
provisional HF-to-1.6GHz reuse; live settings now select the documented profile.
That assumption does not establish independently measured L-band bias, validated
power-cycle uncertainty or improved navigation accuracy. The fitted frequency
drift is local and changes over the hour. The profile retains broad engineering
startup uncertainty rather than substituting tiny within-record fit errors.

References: [RTL-SDR V3 Q-branch HF guide](https://www.rtl-sdr.com/rtl-sdr-blog-v-3-dongles-user-guide/),
[generator output-load settings](https://helpfiles.keysight.com/Standalone_BenchVueSoftware_PW_HelpFiles/PWFGApp/Content/Configure%20Waveforms/Waveform%20Configuration/Output%20Load%20Termination.htm).
