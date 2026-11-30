# Stage 9.8 — Reproducible RTL-SDR V3 calibration experiment

**Design only: no receiver, driver installer or reference equipment was operated.** The offline tools and real-data diagnostics were executed. No live RTL capture software was recovered or found on PATH, so the following commands are source-verified operator commands for a separately provisioned build, not a claim the present workstation can already execute them.

## Equipment and evidence

Use a traceably characterized RF synthesizer capable of two simultaneous tones in the same2.4MHz receive band, or two sources with independently known frequencies and documented covariance. A GPS-disciplined/other traceable standard may reference the generator; it is not thereby connected to the V3's clock. Record source calibration certificates, reference uncertainty/lock, RF path, device serial, exact DLL/executable hashes and applied PPM. A borrowed laboratory source avoids purchasing equipment before the characterization result.

Use a shielded cabled connection, attenuator/combiner and DC isolation appropriate to the chain, with receiver bias tee off. Proposed test tones are1625.400MHz and1626.200MHz around1625.800MHz. Start with an engineer-verified low level, for example−70dBm per tone at the receiver, and confirm non-clipping and estimator invariance against gain/input-level changes. These are proposed bench settings, not recorded historical values. Do not radiate calibration signals into the satellite band.

For independent timing, record a UTC-coded modulation marker/continuous pilot in-band, generated from a traceable time reference. Measure generator-to-receiver path and group delay independently, including filters/cables, marker detection bias, jitter and epoch identification. An uncoded repeated PPS-like envelope leaves integer-second ambiguity. The V3 has no native PPS input/timestamp in the reviewed capture API. Host timestamps can diagnose delivery latency but cannot replace RF marker timing. Record multiple markers throughout each acquisition to estimate Fs and detect clock steps/missing samples; a clean `rtl_test` run before recording is useful, but does not prove continuity during the later RF capture.

Attach an external case/ambient temperature probe if thermal modeling is intended; no documented internal temperature readout is available in the reviewed API. Log temperature against the same reference time and do not substitute November Arduino temperatures.

## Windows acquisition commands — operator executes later

Use a trusted Windows build of the [Blog fork](https://github.com/rtlsdrblog/rtl-sdr-blog) with matching architecture DLLs, and record its source/build identity. Follow the [manufacturer's Windows setup instructions](https://www.rtl-sdr.com/rtl-sdr-quick-start-guide/) only as a separate operator task. Do not replace drivers or EEPROM settings as part of this offline stage.

The reviewed [recorder](https://raw.githubusercontent.com/rtlsdrblog/rtl-sdr-blog/master/src/rtl_sdr.c) supports the flags below. Device index0 must be verified by the operator.20.7dB is a supported R82xx gain value in the reviewed library, unlike assuming an exact40.0dB setting was applied historically. Keep `-p 0` and record it to avoid double correction. No direct sampling, software AGC or bias-tee command is used here.

```powershell
Set-Location 'C:\Users\vardh\OneDrive\Documents\HoneywellEKFS'
$rtlPath = (Get-Command rtl_sdr.exe -ErrorAction Stop).Source
$testPath = (Get-Command rtl_test.exe -ErrorAction Stop).Source
Get-FileHash -Algorithm SHA256 -LiteralPath $rtlPath
Get-FileHash -Algorithm SHA256 -LiteralPath $testPath
$calDir = Join-Path (Get-Location) ('RTL_cal_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
New-Item -ItemType Directory -Path $calDir -ErrorAction Stop
# Separate counter-stream transport test; operator stops it with Ctrl+C.
& $testPath -d 0 -s 2400000 -b 262144 *> "$calDir\transport_test.txt"
# Optional host-clock-relative rate benchmark, if verified in this build:
& $testPath -d 0 -s 2400000 -p10 *> "$calDir\host_rate_test.txt"
# Stop with Ctrl+C. Neither command supplies a calibrated UTC anchor.
```

For warmup, record continuously from cold start for at least30minutes and examine the reference rather than assuming30minutes guarantees stability. It produces about8.64GB in30minutes at the proposed rate. Leave the unit in the intended USB/power/thermal environment. Use an unlimited acquisition and stop manually; this avoids the recorder's32-bit finite-sample-count limit for a30-minute2.4MS/s capture.

```powershell
[DateTimeOffset]::UtcNow.ToString('o') | Set-Content "$calDir\host_before.txt"
& $rtlPath -d 0 -f 1625800000 -s 2400000 -g 20.7 -p 0 -b 262144 -n 0 "$calDir\cold_warmup.iq" 2> "$calDir\cold_warmup.stderr.txt"
# Operator Ctrl+C after >=30min; host times bound process activity only.
[DateTimeOffset]::UtcNow.ToString('o') | Set-Content "$calDir\host_after.txt"
Get-Item -LiteralPath "$calDir\cold_warmup.iq" | Select-Object Length
Get-FileHash -Algorithm SHA256 -LiteralPath "$calDir\cold_warmup.iq"
# Independent warmed validation capture: 1.44e9 complex samples, 2.88GB nominal.
& $rtlPath -d 0 -f 1625800000 -s 2400000 -g 20.7 -p 0 -b 262144 -n 1440000000 "$calDir\validation.iq" 2> "$calDir\validation.stderr.txt"
Get-FileHash -Algorithm SHA256 -LiteralPath "$calDir\validation.iq"
```

Record supported gain/readback, exact resampler rate report, exit status, short-write/disconnect messages, USB topology/load, serial and reference state. Opening a new process resets buffers and does not preserve sample epoch. Associate each file independently with recorded RF markers. Add a separate cold-start repeat on another occasion to test calibration transfer. Do not retune or change PPM within a calibration segment; if changed, create a new segment and manifest.

## Offline processing and schemas

Create a tone-window JSON with `nominal_fs_hz=2400000`, `center_hz=1625800000`, `window_samples=240000` (0.1nominal seconds), `start_complex_samples` chosen at regular epochs, `reference_rf_hz=[1625400000,1626200000]`, and `search_hz=10000`. Samples are complex I/Q pairs, not bytes. Include windows during cold start, warmup and validation; preserve rejected/low-SNR/overloaded windows and reasons separately. The extractor handles CW, not modulated marker decoding.

```powershell
python -B tools/rtlsdr_v3_calibration.py tones --iq "$calDir\cold_warmup.iq" --spec "$calDir\tone_windows.json" --output "$calDir\tone_estimates.csv"
# Populate sigma_hz/full covariance and freeze chronological splits independently.
python -B tools/rtlsdr_v3_calibration.py fit --observations "$calDir\reference_observations.csv" --manifest "$calDir\reference_manifest.json" --output "$calDir\reference_fit.json"
python -B tools/rtlsdr_v3_calibration.py anchors --spec "$calDir\marker_anchors.json" --output "$calDir\marker_clock_fit.json"
```

CSV columns: `relative_s,nominal_if_hz,reference_rf_hz,sigma_hz,split` with split `train` or `validation`. Manifest requires `independent_reference:true`, descriptive `reference_evidence`, `capture_sha256`, `center_hz`, `nominal_fs_hz`, `sample_continuity_verified:true`; optional `measurement_covariance_hz2` is the full ordered covariance. These are evidence declarations, not measurements created by checking a box. Marker JSON fields are `sample_indices`, `elapsed_reference_s`, `sigma_s`, `nominal_fs_hz`, and optionally a separately established `absolute_UTC_origin`. Tool output remains explicitly conditional until absolute origin/latency/continuity are verified. Templates under `docs/stage98/` deliberately contain no calibration values.

The covariance budget must include reference accuracy and aging/lock, shared generator errors, estimator bias versus SNR/trim, phase-filter correlation, sample discontinuities and reference-path effects. A0.8MHz tone separation with1Hz independent uncertainty on each tone gives about1.8ppm single-pair scale uncertainty by error propagation; that illustrative calculation is not expected performance. Longer averaging helps only the random component. Calibrated marker intervals may constrain sample rate better. Preserve common reference covariance; do not treat each tone as an independent absolute standard.

Freeze calibration on the training interval. Check chronological holdout and the independent validation file using frozen coefficients and matched elapsed-time convention; retain residuals without refitting. The guarded correction function rejects different-capture application: transfer requires explicit independent validation/authorization and a new capture-bound artifact, not a silent hash edit. Repeat at different SNR/gain/temperature and compare phase/ML estimates to the known RF, then validate a complete blind satellite-position experiment against independently surveyed antenna coordinates. Establish acceptance tolerances from the actual nuisance-projected geometry and a complete500m error budget; no fixed phase-fit RMS alone passes it.

## Operator checklist

- Verify serial/model, driver hashes, settings, reference calibration/lock and no unintended bias tee.
- Verify attenuation/non-clipping, RF marker timing/path delay and timestamp epoch identity.
- Log cold start/warmup/temperature; test transport and monitor losses during RF recording.
- Hash original IQ and metadata; retain sample indices and all warnings.
- Freeze training/validation splits and total covariance; reject extrapolation and undocumented transfer.
- Validate on a separate recording and survey before claiming calibrated positioning.

External clock modification is a separate engineering option: isolate the onboard clock and use the V3's CLK pads/selector with a suitable28.8MHz source and verified electrical levels. A10MHz standard needs appropriate clock synthesis/distribution; it cannot simply be plugged into the stock V3. This requires hardware changes and does not add hardware UTC timestamps. Direct PPS wiring likewise has no supported stock timestamp path. No such modification is proposed as an existing capability or performed here. [Manufacturer clock-pad guide](https://www.rtl-sdr.com/rtl-sdr-blog-v-3-dongles-user-guide/).
