# Stage 8.4 — controlled calibration and verification plan

2026-11-16. **Prepared; new physical experiments NOT_RUN. No new calibration values have been measured.** Existing ENOCH V3 firmware/dashboard and the current connection are retained. No upload, reset, EEPROM operation, new COM reader, automatic calibration application or SensorContract bypass is authorized. Original code and datasets remain unchanged; the proposed firmware derivative is separate.

Read [SENSOR_CALIBRATION_CHECKLIST.md](SENSOR_CALIBRATION_CHECKLIST.md) for the next operator action. Results, request templates, prior-recording investigation, compile diagnostics and preservation records are under `docs/stage84_v1`. This plan follows REAL_180S_SENSOR_ANALYSIS.md, HARDWARE_BRINGUP.md and BENCH_TEST_CHECKLIST.md; pending identity/electrical/preservation checks remain pending even while live telemetry works.

## 1. Recording and evidence rules for every experiment

Use the **already connected V3 dashboard**. Record opens a timestamp-named `HoneywellDashboard_yyyyMMdd_HHmmss.csv` beside the script; it offers no filename selector and no automatic duration limit. Stop closes the file without disconnecting. Wait at least two seconds before starting another recording and check that its actual filename is new: the existing dashboard uses `w` mode and could overwrite a same-second file. Do not rename or edit originals. Associate experiment IDs below with the **actual generated filename**, SHA256, raw timestamp range and operator notes in a separate manifest. No predicted future CSV filename is supplied.

For each file record: operator/asset, experiment/pose/role, board/breakout markings, fixture and mounting photographs, positive-axis arrows, support/rest observation and reference equipment, local wall-clock start/stop with timezone and reference clock, recorded Arduino start/end times, observed duration, start/end dashboard Received/Invalid/Bad baro counters, mode and all four calibration flags. Describe disturbances and settling explicitly; capture screenshots at both ends. Record nearby electronics, cables/current, power arrangement and temperature. Preserve failed runs and their labels.

Use an external timer and deliberately stop after the planned duration; retain whatever actual span is saved. The previous intended 180 s file contains 260.996 s, with filesystem metadata agreeing. Record/Stop action times are essential to investigate recurrence. GUI scheduling, dropped queue events, no raw serial/CRC/sequence/boot identity, absent mode history, absent receipt epochs and unknown conversion freshness remain V3 limitations. Raw magnetic vectors here mean `VECTOR_MAGNETOMETER` outputs in nominal µT, not ADC counts; NDOF may already apply internal calibration.

One pose/file, one role/file, and one electronics configuration per calibration fit. Keep training and holdout disjoint. Do not combine observations across a reset, unit/mode/remap change or internal-calibration transition without review. V3 does not archive those complete configuration changes. If flags change, preserve the data and report that fact rather than continuing a supposedly fixed calibration silently. Our tools cannot independently certify the operator's labels or physical evidence.

## 2. Accelerometer: six faces, repeats and holdout

Prerequisite: identify BNO sensor axes from the actual breakout documentation/markings, not fused Euler angles, breadboard shape or assumed body axes. Photograph the assembly and independent orientation reference. A level/indexed fixture gives better evidence than hand-held poses. Move only the safely secured assembly with adequate cable slack; do not change live wiring. If secure motion is not possible, stop for a separately approved mounting/power plan.

**Pose convention:** +X means the marked positive X sensor direction points vertically upward; −X means it points downward. Similarly for Y/Z. A correctly interpreted gravity-responsive specific-force vector is expected to show approximately +g along an upward axis and −g along a downward one. Actual sign/remap is being tested: unexpected signs are reported, never relabelled to force a positive fitted scale. Body-to-sensor mounting is a separate requirement.

| Experiment ID | Motion and planned collection | Role/reference |
|---|---|---|
| ACC_FIT_PX, NX, PY, NY, PZ, NZ | In order +X, −X, +Y, −Y, +Z, −Z: place securely, wait 10 s **before** Record, record 40 s without touching, Stop | One file/pose. Capture at least 30 s verified quiet support within each actual file; independently observe level/alignment and rest |
| ACC_HOLD_NZ, PZ, NY, PY, NX, PX | Repeat faces in reverse order, settling 10 s, recording 40 s each | Separate untouched holdout; do not refit from these samples |
| ACC_HOLD_OBLIQUE_1/2/3 | Three independently supported oblique poses, 10 s settling +40 s recorded each | Required to challenge diagonal model beyond face repeats. Known vectors only if angles independently measured; otherwise norm-only diagnostics |

After each file, report actual filename, counters, calibration state, pose and observed values before advancing. Do not complete all poses without reviewing the first +X result. A preliminary six-face candidate can be calculated with at least three separate holdout captures, but full assessment should include reverse-order repeats and the oblique poses. The operator may stop the session after any file; no missing file is inferred or substituted by an old recording.

### Candidate model and uncertainty

Use only `ax,ay,az`; **not** gravity-subtracted `linear_x/y/z` or fused gravity. For axis i, with pose means m+ and m− on that axis:

```text
measured_i = scale_i * true_force_i + offset_i
offset_i = (m+ + m−)/2
scale_i = (m+ − m−)/(2*g)
candidate_corrected_i = (measured_i − offset_i)/scale_i
```

This estimates six conditional diagonal parameters under near-antipodal, aligned, genuinely static poses, fixed scale/mode/calibration and known g. It does not estimate a full 3×3 distortion or mounting rotation. Off-axis response is retained for diagnosis, not silently fitted away. An offset-independent half-difference helps distinguish scale from additive errors; comparison of corrected norms on holdout tests whether the earlier **9.63618 m/s²** norm can be explained by this candidate. If not, investigate pose errors, internal correction changes, scale/units, temperature and cross-axis effects rather than forcing g.

With provisional latitude 45° N and unverified elevation, the Stage 8.3 sea-level reference is 9.806200 m/s². **It is not a surveyed force reference**. The request requires an explicit gravity value, its uncertainty and evidence; no default is inserted. If only an illustrative gravity is available, the output remains a provisional sensitivity result and its uncertainty remains incomplete. Do not invent a zero reference uncertainty.

The tool partitions each explicit selected hold into complete five-second blocks (minimum four), reports sample scatter and covariance-like block scatter, and does **not** divide by the number of samples/blocks to manufacture independent mean precision. For plus/minus block variances v+,v−, conditional propagation gives var(offset)=(v++v−)/4, var(scale)=(v++v−)/(4g²)+scale²*var(g)/g², cov(offset,scale)=(v+−v−)/(4g). Shared gravity covariance across scales is retained separately. This is a sensitivity calculation, not certified confidence coverage: block correlation, fixture alignment, repeatability, rest uncertainty and internal-calibration systematics still require independent bounds. Known pose-angle uncertainty must be propagated (e.g. perturb measured angles within their independently justified covariance); without that evidence **do not claim a complete uncertainty or EKF-ready calibration**.

On holdout report corrected norm residuals; vector residuals require independently measured force vectors and their evidence. Compare repeat/order/temperature dependence and declared uncertainty budgets fixed before fitting. There is no automatic PASS based on residual size, and no tuning against the holdout. Full known-pose affine calibration remains available in `sensor_calibration.affine_accelerometer` only when independent orientation/reference evidence supports it.

## 3. Gyro signs, axis mapping and frozen-orientation investigation

For each sensor axis X/Y/Z, use a fixture marked with a right-hand positive rotation arrow. Use a safely supported axis that is actually known; without alignment documentation the result is qualitative, not a verified axis map.

| Experiment | Procedure | References and limits |
|---|---|---|
| GYRO_X, GYRO_Y, GYRO_Z | Separate file/axis: rest 10 s; positive indexed rotation about 90° over independently timed ~5 s; rest 10 s; negative return over ~5 s; rest 10 s; repeat once; Stop (about 70 s total) | Actual angles/times and uncertainty, not commanded values, must be recorded. Use a pointer/indexed jig/video timer; manual movement is not constant rate |
| FUSION_RETURN | During these same diagnostic rotations compare raw vectors and Euler changes, then return to starting fixture index | No extra independent fusion measurement is created; record mode/flags before/after |

Record each phase's start/end Arduino ticks where observable and synchronized external event times/uncertainty; GUI timing alone can be delayed. Mean angular rate over a known rotation is angle/independent duration; it is not the instantaneous hand-rotation rate. The nominal logged integral is a trapezoid of deg/s versus **loop-labelled** times; rest offsets and phase-timing uncertainty affect it. Whole-file positive/negative integrals can cancel, so assess each labelled phase separately, not net rotation alone. Candidate scale comparisons require independent angles/rates and bounded timing. No bias subtraction is inferred from fused orientation or assumed rest.

Check dominant gyro axis and sign for positive and negative motion, cross-axis response, acceleration redistribution on tilts and magnetic-vector response. Rotation about gravity need not change acceleration norm/components much. Frozen Euler values in a stationary run alone do not prove firmware failure. If vectors/independent fixture angle clearly change during rotations but all fused angles stay fixed, that is stronger evidence of a fusion/readout/configuration problem; distinguish sensor registers, library reads and serial/UI caching only with separately approved instrumentation. Do not reset, change modes, reload offsets or upload firmware to “fix” the result mid-experiment. A stationary 3/3 gyro flag does not identify bias or remove Earth rotation.

## 4. Magnetometer: broad 3D coverage, holdout and electronics sensitivity

Keep final mounting/cable/power configuration fixed during a fit. Use a nonmagnetic fixture and independently characterize the local field and orientation references if heading is to be assessed. Do not infer hard/soft iron from the single static cluster in November 16 data.

| Experiment | Motion/duration | Required evidence |
|---|---|---|
| MAG_TRAIN | After 10 s settling, record 120 s of slow rotations through broad 3D orientations: positive/negative axis turns and tilted combinations, covering all octants; no impacts | Actual configuration, axis/motion log, interference environment and calibration-state changes |
| MAG_HOLDOUT | Separate 60–90 s collection with different broad 3D trajectory/order; do not use it to refit | Same fixed hardware state, disjoint samples, independent field norm/reference uncertainty |
| MAG_ENV_BASE/A/B/RETURN | Fixed pose, 30 s each, repeated baseline→one electronics state→baseline; change only one documented external factor | No live wiring changes. Record device distance/orientation/current/power state and measured current if available. Do not run propulsion or move energized bare boards |

No mains wires/current source, magnets or high-current fault injection is required. Ordinary external electronics can be characterized at documented distances while the sensor fixture remains fixed. Moving a cable can change both force and magnetic environment: record it as a confounder. If current is unmeasured, report sensitivity to the labelled electronics state rather than a µT/A coefficient.

Use `controlled_calibration.py mag` to run the existing SPD ellipsoid fit on explicitly hash-bound training/holdout selections **after** an independent field magnitude, uncertainty, sample sigma/provenance and reference artifact are available. It fits hard-iron center b and SPD soft-iron correction C such that `norm(C*(m−b))≈B_ref`. The existing routine rejects insufficient rank/diversity and checks directional coverage; broad movement is still not independently verified by a fit. Its optimizer covariance/conditional numerical acceptance assumes fixed B_ref and the supplied isotropic independent sigma; V3 correlation, reference uncertainty and internal correction changes remain additional shared terms. The wrapper preserves reference SD separately, never calls the result admitted, and does not claim full confidence or mounting identification. If independent sigma/field evidence is unavailable, use component/norm/coverage diagnostics only and mark the absolute calibration **INCONCLUSIVE**; do not invent fit inputs.

Compare before/after held-out norm scatter, drift, trajectory dependence and environmental sensitivity. An ellipsoid fit cannot identify mounting rotation, declination, true heading or heading accuracy. BNO internally calibrated vectors can change as NDOF calibration evolves; fit segments must be reviewed for such changes to avoid fitting mixed models.

### Prior recording around 145 s — actual investigation

New artifact `magnetic_145s.json/png` compares [125,145) and [145,165) elapsed seconds, **167 samples each**. Norm means are **51.117908→52.314826 µT**, difference **+1.196919 µT**. Mean vector changes from **(8.834207,10.383982,−49.262725)** to **(8.717814,10.633234,−50.471931) µT**. Nearby identical-window comparisons centered at 105/125/165/185 s change by −0.1025/−0.0040/−0.0579/+0.1032 µT respectively. Thus the 145 s neighborhood has a localized field-level change, beyond the global trend summary.

This is a selected-window descriptive comparison, not a statistical changepoint significance claim or a known interference event. Calibration flags remain unchanged, Euler values stay frozen, and no independent event/current/orientation log exists. Interference, small motion, internal processing or other causes remain hypotheses. Repeating fixed-pose environmental A/B experiments is the next discriminating measurement. No prior sample is removed or corrected.

## 5. Barometer reference guard — separate proposed revision

The Stage 8.3 pressure/altitude inversion reconstructs reference **1393.699766 hPa**. Saved V3 accepts any first positive pressure as its baseline, while the dashboard screens only current pressure/temperature. A positive but invalid startup sample can therefore leave a persistent bad altitude reference even when later pressures look reasonable. The missing startup sample cannot be recovered or claimed observed.

**Original `ENOCH/ENOCH.ino` is unchanged.** Proposed derivative: `firmware/ENOCH_V3_ReferenceGuard/ENOCH_V3_ReferenceGuard.ino`, parent SHA bound in PROVENANCE.json. It is committed in its own local repository on `codex/stage84-reference-guard`, commit `32d0f2b3e94b8cc3fb059172255039c5a7457ea9`, tag `v3-refguard-0.1-draft`; nothing was pushed. This does not replace Stage 8.1 acquisition firmware. It changes only the reference policy and diagnostic version/status emission; BNO/pressure acquisition semantics remain legacy V3 and do not become freshness-verified.

The RAM-only guard:

- Rejects nonfinite pressure/temperature and values outside the existing dashboard software screen (300–1100 hPa, −40–85 °C). This is screening, not calibration or proof of every physically invalid value being detectable.
- Requires five seconds of plausible warmup, then **32 observed-update calls** in a window whose pressure range≤0.05 hPa and sample variance≤0.0004 hPa². These are explicit proposed engineering defaults, not hardware-derived uncertainty or a tuned physical acceptance gate. Real pressure changes can legitimately prevent initialization; it never forces readiness on timeout.
- Does not fill a window on no-update calls, clears pending initialization after an implausible update, leaves the reference immutable once ready, and returns NaN altitude before ready or for invalid current readings. It preserves current reported pressure/temperature values at firmware level; the unchanged dashboard can still blank them in its CSV.
- Emits `DIAG_PRESSURE_REF,ready,reference_hpa,window_sample_variance_hpa2,rejected_count`. The V3 dashboard discards this message; a separately approved raw-byte logging method is necessary to retain it. No conversion IDs or freshness claims are added. No EEPROM is used and no automatic reset/re-zero occurs.

The reference's **shared uncertainty model is separate**: independent instrument/calibration variance, atmospheric/spatial/height uncertainty, initialization-window correlation/effective sample count, timing and common baseline covariance must be supplied. Window sample variance is not variance of an independent mean; do not divide by 32 automatically, set it to zero, or use derived altitude as a second independent pressure observation. See `pressure_reference_uncertainty.template.json`; unknown terms are null and admission is false.

Software guard tests compile and execute the actual C++ header natively. **AVR compilation attempted but BLOCKED:** installed avr-g++ fails even at launch with Windows “Illegal System DLL Relocation”; the captured compile log/manifest has returncode 1. This is a compiler environment failure, not sensor evidence. No successful Uno build or new release HEX is claimed. Resolve the toolchain, compile/review the derivative and preserve original firmware/EEPROM before requesting explicit target-specific upload approval. Do not use this proposed revision on hardware now.

## 6. Offline tools, requests and provenance

`tools/controlled_calibration.py` never opens hardware. `discover` inventories actual matching files with exact paths, sizes, SHA256 and header support; it never selects the newest file or substitutes a historical one. Its output includes old recordings: the operator must identify each new experiment explicitly.

```powershell
Set-Location -LiteralPath 'C:\Users\vardh\OneDrive\Documents\HoneywellEKFS'
$env:PYTHONPATH = "$PWD\src;$PWD\tools;C:\Users\vardh\AppData\Local\Temp\honeywell-stage2-python-deps;C:\Users\vardh\AppData\Local\Temp\honeywell-stage55-python-deps;C:\Users\vardh\AppData\Local\Temp\honeywell-stage6-python-deps"
$Inventory = "docs/stage84_v1/inventory_$(Get-Date -Format 'yyyyMMddTHHmmssfff').json"
python tools/controlled_calibration.py discover --root . --output $Inventory
if ($LASTEXITCODE -ne 0) { throw 'Inventory failed' }
Get-Content -Raw -LiteralPath $Inventory
```

Requests use real CSV paths relative to the request file, exact SHA256, explicit inclusive recorded `start_ms`/`end_ms` selections and actual operator evidence. Settling exclusion is a declared analysis selection; all original data remain intact. Every capture entry requires:

```text
csv, sha256, start_ms, end_ms, pose, role (fit or holdout),
physical_mounting, operator_rest_observation, start_wall_time,
stop_wall_time, configuration
```

Accel top-level fields: `gravity_mps2`, `gravity_sd_mps2`, `gravity_evidence`, `captures`. Optional independently known holdout force vectors require `known_force_mps2` and `independent_orientation_evidence`. Exactly six distinct fit labels `+X,-X,+Y,-Y,+Z,-Z` and ≥3 disjoint holdout captures are required. Same configuration string is necessary, not proof of actual hardware configuration. Clock defects, wrong hashes, overlap/reuse, short holds, nonfinite data and inconsistent pose signs/scales are refused. Reports retain calibration distributions and all off-axis data for review.

Mag top-level fields: `field_norm_ut`, `field_norm_sd_ut`, `sigma_ut`, `independent_reference` (`path`, `sha256`, `description`), `captures`. Field/sigma/reference claims require physical review; a correct hash does not certify the content. Evidence-gated existing `tools/calibrate_acquisition.py` remains available for fully supported reference workflows.

After actual captures/evidence have been supplied and the manifest is complete:

```powershell
$Request = Read-Host 'Full path of completed actual accelerometer manifest'
python tools/controlled_calibration.py accel $Request --output "$Request.candidate.json"
if ($LASTEXITCODE -ne 0) { throw 'Candidate analysis refused; retain all files' }
```

Use `mag` instead of `accel` for a completed magnetic request. `gyro CSV --axis X|Y|Z|unknown --output NEW_JSON` reports nominal integrals, min/max and fused ranges. Supply both `--start-ms ACTUAL_START --end-ms ACTUAL_END` for a labelled rotation phase; these must be actual recorded bounds, not fabricated future times. **Positive/negative phases can cancel** in a whole-file integral. Compare selected-phase results only with independently measured rotations and timing uncertainty. The earlier V3/Stage 8.3 diagnostic tools still provide timeseries plots, histograms, cadence, flags, scatter and exploratory spectral diagnostics. No ordinary SD becomes an EKF process-noise density. Allan deviation remains refused without physical timing/freshness evidence.

Empty templates intentionally contain no files or measured values and are **not executable calibration requests**. Complete them only from operator observations. All outputs have navigation_admitted false; no SensorContract or shared calibration covariance is silently populated.

## 7. What can be checked and what remains unresolved

Codex can independently check file hashes/schema/finite values, observed row/timestamp spacing, explicit interval selections, repeat/frozen outputs, statistical calculations, candidate model rank/conditioning/holdout residuals, software tests and source logic. It cannot independently establish physical pose/angle, stationary conditions, mounting/body axes, true field/pressure/gravity/current, instrument calibration, actual flashed build, transport losses already discarded by V3 or physical conversion identity from loop ticks. These remain independent evidence requirements.

Known accepted software candidate outputs do not equal physical PASS. Use PASS for a narrowly verified acquisition/analysis action, FAIL for an unmet declared criterion, INCONCLUSIVE when evidence is insufficient and NOT_RUN before execution. Each experiment's physical/accuracy assessment is distinct from successful file creation. No real calibration, gyro bias, heading accuracy, absolute altitude or navigation accuracy is claimed at this preparation stage.

## 8. Verification and preservation

All **284 tests pass: 274 previous + 10 new**, including six executions of the actual C++ reference guard and four calibration-workflow tests. Full final log: `docs/stage84_v1/regression_tests_final.txt`. Failed initial native-compiler lookup and AVR compile attempts are retained separately; only the native lookup was resolved. Existing numerical roundoff warnings are retained without covariance clipping. No physical tests were performed.

Before work, 1,053 existing project files were hashed. Final comparison and the November 16 CSV hash are in `preservation_after.json`; originals remain unchanged. Proposed new firmware, tools, tests, plans and results are additive. No installed core/library, source recording, navigation module or existing firmware was changed. No upload/reset/EEPROM operation was attempted.
