# Validation of the delivered package

## User-selected 120-second track timeout — 2026-11-19

The main Channel 3 default now allows up to 120 seconds between accepted evidence;
the 5000 Hz frequency gate and other association checks are unchanged. Exactly
120 seconds remains eligible, and a larger gap requires a new IRA seed. All
**119 named checks in 11 suites** and the updated eight-case main-workflow smoke
test passed. Four real-recording CSV replays passed C++ audits and source-hash checks.
The 10-minute result increases from 367 to 410 radio associations and from 265 to
300 causal NORAD-associated Doppler candidates; the extra 43 radio points keep
ID 99 in one episode. No previous accepted decoded IDs were lost or relabeled.
The 5-minute result increases from 147 to 151, with its NORAD-candidate counts
unchanged. Results and plots:
`LEO_INS_EKF/satellite_orbits/results/channel3_gate5000_timeout120_20261119/README_RESULTS.md`.

## User-requested 5000 Hz association allowance — 2026-11-19

The Channel 3 base allowance and cap are now both 5000 Hz, replacing the 300 Hz
base / 3000 Hz cap. The separate 10-second track timeout was retained. All four
recording/timing replays have unchanged association counts, confirming that the
highlighted Satellite 99 gaps come from track expiration rather than insufficient
frequency width. The new sparse-point gate test passes; all **118 named checks
in 11 CTest suites** and the updated main-workflow smoke test passed.
Longer timeouts were explored only as labeled diagnostics and were not promoted
to the main default. Results and plots are in
`LEO_INS_EKF/satellite_orbits/results/channel3_gate5000_20261119/README_RESULTS.md`.

## IRA-seeded Channel 3 stage — 2026-11-18

The main run now also launches `channel3_pipeline.exe` and `plot_channel3.py`.
The original IQ/frequency/decoder calculations are unchanged. The new causal
tracker uses IRA identity/frequency seeds, preserves all original quality flags,
and writes Channel-3-only Doppler candidates and same-epoch satellite states.
It does not initialize or run an unconfigured receiver-position EKF.

All **117 named checks in 11 CTest suites passed**, including 20 new tracker
stress tests. The updated eight-case main-workflow smoke test passed in
`tests/results/connected pipeline 733aa955/`. Both build launchers were exercised.
The four replay variants passed independent C++ CSV audits and source hash checks.
The 10-minute nominal replay exports 367 radio associations, including 189 formerly
ambiguous rows, and 265 causally NORAD-associated Doppler candidates. The fitted
5-minute replay exports 147 radio associations and 138 NORAD-associated candidates;
its nominal-UTC variant exports zero NORAD-associated candidates, preserving the
existing timing/orbit mismatch. All `navigation_ready` fields remain 0.

The complete results, limitations and plot links are in
`LEO_INS_EKF/satellite_orbits/results/channel3_ira_seeded_20261118/README_RESULTS.md`.
The main workflow still processes recordings; the new causal API is not a claim
of a connected live SDR receiver or validated real transmitter identity.

## Connected main pipeline — 2026-11-18

The main C++ entry point now runs the existing orbit CLI and the orbit PNG/HTML
plotters after its original frequency/decoder stages. Missing UTC and receiver
metadata are requested before any result folder is created. The original DSP,
decoder, packet matching, frequency equations and orbit association gates were
not changed. An explicit empty decoded CSV is now distinguished from catalog-only
mode, preventing accidental whole-catalog plotting after zero packet decodes.

Both `build.ps1 -Tests` and `build.cmd ... tests` succeeded, including the existing
known-answer tests. All ten CTest suites passed. Eight additional connected-workflow
checks passed using the existing 32-ms real-IQ fixture:

- Full main invocation generated the original outputs, orbit CSVs, PNGs and HTML.
- All four interactive metadata prompts worked.
- `--no-plots` retained C++ orbit processing while omitting graphs.
- `--no-orbits` omitted orbit processing and its metadata prompts.
- Invalid/missing UTC and invalid latitude were rejected before creating outputs.
- The PowerShell wrapper correctly forwarded zero-valued coordinates and height.
- Space-containing output paths worked across the C++/Python child processes.
- A failed requested child stage left the run incomplete with no completion marker.

The retained test results are in `tests/results/connected pipeline cc5557c0/`;
`checks.txt` lists the eight reported test groups. The original core tests recover
the fixture's known IRA header when supplied directly to the tested demodulator;
the full streaming detector did not reacquire an IRA packet from this short clip.
The connected test therefore verifies the zero-decode path, including zero associated
trajectories, rather than claiming a new positive satellite-identification result.
Prior full-recording orbit-association results remain documented in
`LEO_INS_EKF/satellite_orbits/results/review_20261117/README_RESULTS.md`.

The connection used the operator's already-present `tle11_18_26`, selected by the
existing newest-filename-date procedure. No orbital files were modified or downloaded.
UTC was forwarded unchanged; automatic time fitting was not enabled. Approximate
EOP and unverified timing/orbit accuracy remain explicit in the orbit outputs.
Run `tests/test_connected_pipeline.ps1` to repeat the workflow checks in a fresh folder.

## Earlier full-recording validation

Recording: `capture_ira_10min.iq`, unsigned 8-bit interleaved IQ, 2.4 MS/s,
center 1,625,800,000 Hz; user-specified requested gain 40 dB.
File SHA-256: `48ff29015620003be79ddeab95d328bec38853bbff1a7c4bfcd6d95f4e85e6ae`.

## Full 600-second execution

The single C++ entry point processed the entire 2,880,000,000-byte recording,
launched both C++ stages, joined their outputs and launched only the plotting
Python program. Both stages reported 1,440,000,000 complex samples processed.
The run completed with `run_settings.json: complete=true` and `COMPLETE.txt`.

| Result | Count |
|---|---:|
| Coarse frequency candidates | 3,632 |
| PASS precise measurements | 535 |
| Review precise measurements | 9 |
| Rejected frequency candidates | 3,088 |
| PASS uniquely Channel-7-compatible measurements | 44 |
| Demodulated RAW frame records | 973 |
| IRA header candidates | 42 |
| IRA headers passing this decoder's ID-usability policy | 40 |
| IRA headers held for review | 2 |
| IMS acquisition records | 44 |
| Decoded message bodies | 0 |
| Precise measurements with a unique usable packet-ID match | 33 |
| PNG figures, including ten 60-second windows | 19 |

`validate_outputs.exe` verifies unique IDs, one-to-one packet matching, parity
conditions for attached IDs, unchanged measurement values in hypotheses, offset
arithmetic, activity-count reconciliation, coordinate scaling, WGS-84-based
classification, completion state and nonempty plot files.

All **544 precise output records** matched the previous relaxed-30-Hz run exactly
in timestamp, FFT frequency, phase frequency, estimator disagreement, SNR, phase
RMS and quality flag. ID annotations did not change or remove those measurements.

The new C++ RF branch and the older native adapter recovered 39 common IRA
records. **All 39 common headers agreed** on satellite ID, beam ID, encoded XYZ
and interval. The new branch recovered three additional IRA candidates and did
not recover two previously decoded candidates. This is a change in decode
selection, not demonstrated universal improvement in recall. It is consistent
with the corrected input-rate filter and scalar/floating-point implementation
changing borderline symbol decisions. Candidate/review flags remain essential.
Neither implementation has transmitted ground truth for every weak packet.

## C++ known-answer tests

`build.cmd C:\msys64\ucrt64\bin\g++.exe tests` builds all processing sources as
C++20 and runs `test_core.exe`. The clean build completed successfully.

- Explicit byte-decoding tests passed for u8, s8, s16le and f32le.
- Quoted CSV fields, embedded quotes and empty fields passed.
- Known noiseless FFT/phase tones passed at 1, 2, 2.4 and 2.56 MS/s: phase error
  ≤0.01 Hz and interpolated FFT error ≤1 Hz in those controlled cases.
- A real IRA packet, independently checked against saved expected fields,
  passed RF/downmix/demodulation/packet decoding at 1, 2, 2.4, 2.56 and 2.500001
  MS/s. For rate tests its narrow modulation was resampled/remodulated by the
  C++ test fixture generator; these are controlled regressions, not five separate
  real SDR recordings.
- The expected ID 72, beam 33 and raw XYZ (-406,-1173,1286) were recovered at all
  five rates. WGS-84 height matched the saved 782.290594856-km value.
- One- and two-bit BCH header corruptions recovered the expected fields. A data
  error plus bad parity produced an explicit header-parity failure flag.

## Operational checks

- A short recording selection with no decoded packets completed and generated
  empty-data graphs without exceptions.
- Settings-file resolution and an output path containing spaces and `&` passed.
- Reusing an existing output folder returned failure without overwriting it.
- Main RF, carrier-offset, ID, estimator-agreement, activity, quality, phase-fit
  and representative time-window figures were visually inspected. Empty windows
  explicitly say that no measurements were reported; local-window legends count
  only the plotted interval.
- Channel 4 hypotheses are retained in data and hidden in the default offset
  figure. The underlying ambiguous measurements remain represented through their
  other hypotheses. IDs are attached only to matched packet observations.
- Original recordings, original decoder ZIP, previous result folders and existing
  processing code were not modified.

## Limits of these results

This validates one full recording plus controlled core tests. It does not measure
packet recall, validate every encoding/device/sample rate, prove every corrected
header classification, establish UTC/frequency calibration, or demonstrate live
SDR operation. All 44 IMS records in this recording were acquisition headers;
complete pager message decoding/assembly remains unproven and is not represented
as verified output. No decoded ID is inferred for an entire curve.

Recheck a new run with:

```powershell
.\bin\validate_outputs.exe .\results\your_run
```

The validator expects graphs to have been generated. For the historical numerical
regression it additionally accepts a previous precise-frequency CSV and an
optional previous IRA CSV. Those historical files are not runtime dependencies.
