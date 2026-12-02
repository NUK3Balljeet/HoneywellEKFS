# Challenge 6: make the live filter converge under 500 m and stay there

Paste this whole file into a coding or research assistant (Claude Code, Codex, Antigravity, ChatGPT) or give
it to a teammate. It's self-contained. Paths refer to repo `github.com/NUK3Balljeet/HoneywellEKFS` at commit
`c277b260` (11-29 11:15 PM CT) and to the folders in this bundle. Written 2026-12-02.

---

## 1. The puzzle

We navigate using Iridium satellites instead of GPS. An RTL-SDR on a roof hears Iridium Ring Alerts (IRAs).
A filter turns their Doppler into a position. The project's customer requirement (C4, `docs/REQUIREMENTS.md`) is:

> **Navigation Console must achieve horizontal position accuracy of less than 500 meters**, updating position
> every 1 second (C5), with signals processed within 200 ms (C3).

**The data can do it. Our filter can't.** Batch fits over the same recordings land 0.44 to 1 km from the roof.
The recursive filter that's supposed to run live never gets there:

| Run | Live filter (as recorded) | Batch fits of the same data (not filters) |
|---|---|---|
| 11-30, 40 min, 9 satellites | Ends **6.0 km** off (5.6 km E, 2.3 km N). Never under 1 km after its first minutes. Claims σ ≈ 830 / 400 m, so the error sits outside its own 95% ellipse 90% of the time. Outputs only when a Doppler arrives (gaps up to 6.5 s). And this is **with** the roof fed in as truth for calibration. | 0.44-1.0 km |
| 11-29, 39 min | **No position at all.** Stuck in `CALIBRATING_EFFECTIVE_OFFSETS qualified=1/3` for the whole run. | 0.6-1.7 km |
| 11-25, 15 min, site unknown | Ends 1.7 km from the ±1.5 km site estimate | about 1.5 km from the estimate |

(`baseline/live_ekf_scores.json`, reproduced with `analysis/score_filter.py`.)

**The question:** what makes a causal filter on this data converge under 500 m on 11-30 and 11-29, stay there,
report an honest uncertainty, and output once a second, without ever being told where it is?
**Stretch goal:** under 200 m.

**We think there's a clean answer we're missing.** A filter and a batch fit on the same measurements should
end up close to each other. A 6 km gap, and a filter that never starts on 11-29, point to something structural
in how the filter is set up (what it's allowed to start from, what it treats as known, how it handles one
satellite at a time). We don't think it's a tuning problem. Find it.

## 2. What doesn't count (and why)

The answer has to be a live-capable filter that works GPS-denied with no truth fed in. All of the following are
ruled out, already tried, or are our own ideas that haven't been proven yet. **Don't submit any of them, or a light
variation of one, as the answer:**

| Ruled out | Why |
|---|---|
| GPS, GNSS, network time, or a known/surveyed position anywhere in the method | It's the thing we're replacing. Truth is for scoring only. |
| The known-position transmitter calibration (`transmitter_calibration_first`, `assume_calibration_position_exact_for_test`, the `transmitter_calibration*.csv` files) or any "learn offsets at the roof, then navigate" | Uses truth. The 11-30 live run used it and still ended 6 km off. |
| Initializing the filter at or near the roof, or with a prior built from any of our earlier fixes | Uses truth (directly or second-hand). Start from a cold, honest prior (e.g. "somewhere in the Twin Cities, ±20 km", or from the first satellites heard). |
| A batch least-squares fit over the whole run, or re-running one every second over all data so far, presented as the filter | Not a live filter. Its compute grows with run length and breaks C3 (200 ms per update). This includes our `clock.py` and the chained-pass and common-clock batch solvers. A short fixed-lag window inside a filter is fine if per-update compute stays bounded. |
| Only feeding the paging clock into the existing live filter | The paging clock (`clock_solution/`) is your **starting point**, not the answer. You must use it. The 11-30 live run had the PC clock 0.52 s fast (about 3 km of error), but plugging in the clock alone isn't the fix we're after. |
| Only lowering `tx_calibration_min_satellites` / the "qualified" target from 3 to 2 so 11-29 gets out of `CALIBRATING` | Our own untested idea. Getting out of `CALIBRATING` doesn't make the filter converge, and the calibration stage still uses truth. |
| One shared transmit offset (about −114 Hz) in place of per-satellite offsets | Our own untested idea, from comparing Doppler with burst timing. It hasn't been proven in a filter. |
| Adding burst-timing pseudoranges with one common receiver clock as a filter measurement | Our own untested idea (batch version gets ~700 m, stuck north). Not proven in a filter. |
| Porting the one-pass-at-a-time chained solver into the filter (per-satellite offset state reset at each new satellite, shared drift state, no two-satellites-at-once gate) | Our own untested idea. Not proven in a filter. |
| Only tuning Q, R, gating thresholds or the initial covariance | Tuning alone isn't the answer. Inflating the covariance until the error "fits" isn't convergence either. Tuning is fine as part of a real fix if every value is fixed before scoring and the same on all runs. |
| Removing a constant north (or any) bias, or picking settings per run by looking at the error | Uses truth. 11-30's error is east-north and 11-29's batch error is mostly east, so no single shift fits anyway. |
| Reporting the best moment of the run, or the final point only | Convergence means it gets under the line and **stays** there for the whole scoring window. |
| A fresher or different TLE on its own | Already tried in batch: it moves the answer by about 100 m, not km. |
| IMU or barometer aiding | The antenna doesn't move and height is already fixed at 336 m. They add no horizontal information here. |
| New recordings, warming up the dongle first, a TCXO dongle, a better antenna, ground plane, LNA, second SDR, waiting for descending passes, or any other new hardware or experiment | Separate work. This challenge is about the data we already have. |

If your idea is close to one of these, say exactly what makes it different and why that difference matters.

## 3. What we know

- **Where the filter lives.** Live stationary estimator: `code/LEO_INS_EKF/src/LiveStationary.cpp`,
  `include/LiveStationary.h`, config `config/StationarySettings.h` and the `.ini` files. The full navigation
  ESKF is `src/NavigationEKF.cpp` (Doppler model at `linearizeDoppler`, about line 388). Its full math is
  written out in `docs/EKF_COMPLETE_EQUATIONS_20261120.md` (section 25 covers the stationary/no-IMU mode).
- **States today (stationary mode):** position (height pinned at 336 m), receiver oscillator offset ε and drift
  ε̇, and per-satellite "effective offsets" that come from the calibration stage. The filter won't start until
  that stage has "qualified" 3 satellites, which on 11-29 never happens.
- **One satellite at a time.** Our antenna mostly hears one satellite at a time, all from the west side on 11-29.
  On 11-30 every usable pass was ascending (south to north). Anything that needs two satellites at once rarely
  gets fed.
- **Per-satellite carrier offsets** are hundreds of Hz to about 1 kHz each and unknown at start. An unknown
  offset per satellite plus a drifting receiver crystal soaks up a lot of the information in each pass.
- **Receiver crystal.** The RTL-SDR crystal drives both sample clock and LO. It wanders (about 0.06-0.09 ppm,
  100-150 Hz at 1626 MHz, on 11-25) and rises about 300 Hz in the first ~8 minutes of 11-30 while it warms up.
- **Clock.** Solved: IMS paging headers give the receiver clock to a few ms (`clock_solution/`). 1 ms of clock
  error is about 6.5 m. 11-30: b = +0.523 s, 11-29: b = −0.260 s from 260.6 s on, 11-25: b = −0.272 s.
- **Orbits.** Public TLEs, typically off by up to about 1 km along track. Batch fits hit a floor around
  0.5-1 km that's tied to this and to same-direction passes (challenge 1). So **500 m is reachable on the
  evidence we have, 200 m may not be.**
- **Synthetic generator.** `clock_solution/evaluate.py` simulates 11-30 Doppler with SGP4 at the roof. A good
  base for testing a filter where the truth is known.

## 4. Why it's hard

- A batch fit sees every pass at once. A filter has to commit early, with one satellite heard and its offset
  unknown, and has to be able to recover when the second satellite disagrees. Done carelessly it either locks
  onto a wrong answer (a single pass has a mirror solution on the other side of the ground track,
  hundreds of km away) or never commits.
- Unknown per-satellite offsets, crystal drift and along-track position all look alike over one pass. If the
  filter's model of them is wrong, the covariance shrinks while the error doesn't, which is what 11-30 shows.
- No truth is allowed to bootstrap it. That rules out the calibration stage the current design depends on.
- Two roof runs and one run at an unknown site isn't much data to tell a real fix from a lucky one.

## 5. Data in this bundle

| Run | Folder | Clock (paging) | Use |
|---|---|---|---|
| 11-30 5:04 PM, 40 min | `runs/windows_live_20261130_170414_f72465/` | b = +0.523 s | Roof. **Main run.** 9 working satellites. |
| 11-29 9:25 PM, 39 min | `runs/windows_live_20261129_212524_19f522/` | b = −0.260 s **from 260.6 s on** | Roof. Don't use the first 260 s (about 56 ms of samples lost at startup). West-side satellites only. |
| 11-25 10:20 PM, 15 min | `runs/windows_live_20261125_222033_2e679e/` | b = −0.272 s | Site unknown (about 44.999, −93.258 ± 1.5 km, `site_1125/`). Consistency only. |

Orbits: `tle/tle11_26_26` (11-25), `tle/tle11_29_26` (11-29), `tle/tle11_30_26.csv` (11-30, same day).
The IRA files (`decoded_ira_review.csv`, `iridium_ira.jsonl`) carry the carrier frequency per burst. The
paging headers are in `decoded_ims_review.csv`. See `README.md` for every file.

Satellite handling (apply everywhere):
- Drop spares: period not about 100.4 min (e.g. NORAD 43478/43482/43928).
- Iridium 105 and 166 share one slot about 50 km apart. Count them as one.
- Radio ID 88 is NORAD **42961**, not 56729.
- Roof sky: a building blocks roughly 48-138° azimuth.

## 6. Rules

- No GPS, GNSS, network time or known position in the method. Truth is for **scoring only**.
- **Causal:** each output may only use measurements with time ≤ that output's time. Replaying the recorded
  files in time order is fine (that's how we'll test it).
- **Bounded:** per-update compute must not grow with run length. State how long one update takes.
- **1 Hz:** an output every second, including between measurements (propagate the state).
- **Same settings on every run**, fixed before scoring.
- Start from the paging clock in `clock_solution/`. If you change pipeline code, keep the old behavior behind
  a setting. Python is fine for the answer; a C++ port into `LiveStationary.cpp` is a bonus.
- Don't invent constants, orbit accuracies or signal formats. Cite them or mark unknowns with `TODO`.
- An honest "a causal filter can't get under 500 m on 11-29 with this data, here's the floor and why" is a valid
  answer for that run, if the numbers show it.

## 7. How we'll judge an answer

Write each run's outputs as a CSV (`time_s, lat_deg, lon_deg, sigma_e_m, sigma_n_m[, cov_en_m2]`) and run
`python analysis/score_filter.py 1130 your_1130.csv` (same for 1129, 1125). The scoring window is the **last
10 minutes** of each run.

### 7.1 Real data, no truth in the method

| Check | Pass |
|---|---|
| 11-30: every output in the last 10 min within **500 m** of the roof | required |
| 11-29 (from 260.6 s): same | required (or an honest floor, see section 6) |
| Every output in the last 10 min inside the filter's own 95% ellipse | ≥ 95% of outputs |
| Output gaps in the last 10 min | ≤ 1.5 s |
| Time to converge (first time after which it stays under 500 m) | report it; sooner is better |
| Stretch: same as the first two rows with **200 m** | report it |
| 11-25: final fix vs the ±1.5 km site estimate | report it |
| Leave one satellite out on 11-30 | every final fix still under 500 m |
| Start the filter 5 and 10 min late on 11-30 | still converges under 500 m |
| Wrong start: initial guess 20 km off in any direction | still converges, doesn't lock onto the mirror solution |

### 7.2 Synthetic

Simulate 11-30 with SGP4 at the roof (`clock_solution/evaluate.py` as a base), 20 Hz Doppler noise, random
per-satellite carrier offsets (σ 500 Hz), crystal drift including a 300 Hz warm-up ramp in the first 8 min, and
random ±1 km along-track orbit error per satellite (the solver keeps the published TLE).

| Case | Pass |
|---|---|
| No orbit error | under 200 m in the last 10 min |
| ±1 km along-track per satellite | under 500 m in the last 10 min in at least 90% of 50 draws |
| Covariance honesty across draws | error inside the 95% ellipse in about 95% of draws |

## 8. What to send back

- The idea in one paragraph, in plain words, and why it isn't one of the ruled-out approaches.
- Why the current filter fails (6 km on 11-30, no output on 11-29), with numbers.
- Changed or added files, one line each, and the command that produces each run's output CSV.
- The score tables above (paste `score_filter.py` output).
- A plot of error and claimed 2σ against time for 11-30 and 11-29.
- Time per update, and the minimum satellites, passes and minutes it needs to converge.
- Anything you couldn't do, and why.
