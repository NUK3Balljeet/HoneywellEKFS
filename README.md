# HoneywellEKFS

UMN senior design (Honeywell sponsor): IMU noise characterization (BNO055 Allan variance)
and Iridium pseudorange work feeding the EKF/INS navigation filter.

## Layout

| Folder | What's in it |
|---|---|
| `src/honeywell_nav/` | Python package (sensor calibration, recorded-sensor helpers) |
| `tools/` | `capture_allan.py` (24 h IMU logger), `probe_ready.py`, `run_capture.ps1` |
| `tests/` | `test_capture_allan.py` |
| `firmware/HoneywellAllan/` | Arduino Uno sketch for the BNO055 (AMG mode, 25 Hz) |
| `analysis/allan_24h_run2/` | Run 2 (Nov 22-23, 2026) Allan analysis: script, `FINDINGS.md`, plots, `summary.json` |
| `analysis/allan_corrected/` | Temperature / warm-up / clock-corrected Allan results |
| `iridium/pseudorange/` | Pseudorange check, combined solve, results, next-test plan PDFs |
| `iridium/replay/` | Offline pass-replay HTML (the Windows app zip is kept locally only) |
| `docs/` | Capture README, code walkthrough, run notes, Iridium fix notes, GitHub setup notes |
| `data/` | Raw IMU recordings, snapshots and logs. **Not in Git** (too big); kept on the local PC / OneDrive |

## Added from laptop OASIS (EKF / Iridium development)

| Where | What's in it |
|---|---|
| `src/honeywell_nav/` | Full navigation package (EKF state, Doppler, orbits, acquisition, simulation) |
| `tools/`, `tests/` | Analysis/acquisition tools and the unittest suite (`python -B -m unittest discover -s tests -v`) |
| `firmware/` | HoneywellAcquisition, HoneywellTiming86, ENOCH_V3_ReferenceGuard, HoneywellAllan sketches |
| `*.md` at the root | Stage-by-stage design and results notes (start with `PROJECT_AUDIT.md`, `FINAL_EKF.md`) |
| `docs/<stage>/` | Small evidence outputs per stage (files over 1 MB are kept locally) |
| `analysis/allan_run1/`, `allan_run3_4.72h/`, `allan_summaries/` | Allan run 1 and run 3 results (raw IMU CSVs kept locally) |
| `deliverables/` | Allan variance handoff package (without the raw data) |
| `iridium/pass_replay/` | Pass-replay analysis scripts, clock-error test plan, app source (no Electron binaries) |
| `early_bench/` | Early dashboards, loggers and Arduino sketches from the first bench tests |

## Key results (Allan run 2)

See `analysis/allan_24h_run2/FINDINGS.md` and `analysis/allan_corrected/CORRECTED_RESULTS.md`.
Conventions: ARW/VRW = ADEV at τ = 1 s; bias instability = min ADEV / 0.664.

## Running the capture

See `docs/ALLAN_CAPTURE_README.md`.
