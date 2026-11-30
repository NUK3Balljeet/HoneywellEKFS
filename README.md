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

## Key results (Allan run 2)

See `analysis/allan_24h_run2/FINDINGS.md` and `analysis/allan_corrected/CORRECTED_RESULTS.md`.
Conventions: ARW/VRW = ADEV at τ = 1 s; bias instability = min ADEV / 0.664.

## Running the capture

See `docs/ALLAN_CAPTURE_README.md`.
