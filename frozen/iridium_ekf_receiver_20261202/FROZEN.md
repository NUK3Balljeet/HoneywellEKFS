# Frozen live EKF receiver, 2026-12-02

Vardhan froze this exact version on 2026-12-02 (Astra's Challenge 6 handoff, reviewed by Claude the same day). Use it unchanged for the next blind roof test. Any change after today is a new version and needs its own blind test.

## How to identify it

- Handoff zip SHA-256: `1352f6a37d55c999fd023787eb7b86ce6ccf563efdadac142fc8a41cc2b02d91`
- Every file inside is listed with its SHA-256 in `SHA256SUMS.txt` (all 154 checked OK on 2026-12-02).
- Key receiver files:
  - `run_receiver.py`, `analysis/stationary_filter.py`, `analysis/stationary_inputs.py`, `analysis/stationary_pilots.py`, `analysis/stationary_tones.py`, `analysis/slot_clock.py`, `analysis/broadcast_orbit.py`, `analysis/satellite_integrity.py`, `clock_solution/clock.py`
- Git tag in github.com/NUK3Balljeet/HoneywellEKFS: `ekf-frozen-20261202`

## Run it on a new recording

```
python -m pip install -r requirements.txt
python run_receiver.py "path/to/decoded recording" --orbits "path/to/iridium_omm.csv" --output fixes.csv
```

No tuning options. Score only afterwards, with the site position kept out of the receiver's inputs:

```
python analysis/score_filter.py <run> fixes.csv
```

## Scores at freeze time (development data, not a blind test)

| Run | Worst error, last 10 min | Final | Inside 95% ellipse | Verdict |
|---|---:|---:|---:|---|
| Nov 30 roof | 491 m | 416 m | 100% | PASS (by 9 m) |
| Nov 29 roof | 830 m | 671 m | 100% | FAIL |

Both runs were used to build it. See `REVIEW.md` for the full review.

## What the GitHub copy leaves out

The repo is public, so the `runs/` folder (raw decoded recordings, about 24 MB) is left out of GitHub. The full zip, recordings included, is on the desktop and in the project files.
