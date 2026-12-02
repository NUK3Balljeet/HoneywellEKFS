# Review of Astra's live Iridium receiver (Challenge 6)

Claude, 2026-12-02. Independent check of `Iridium_EKF_receiver_handoff.zip`.

## Short answer

Astra's numbers are real. I reran the receiver myself and got the same output, and the official judge gives the same scores: **Nov 30 passes (worst 491 m in the last 10 minutes), Nov 29 fails (worst 830 m).** The receiver is causal, it never sees the roof position, and it is a genuine EKF.

The catch is that Nov 30 passes by only **9 m**, the setup was chosen while both roof scores were visible, and the leftover error is mostly the same north-south timing problem we already expected. So this counts as **one pass and one fail on development data**. It does not show the requirement is met. A fresh recording scored blind is the real test.

![rerun](rerun_error.png)

## What I checked

| Check | Result |
|---|---|
| Deliverables present | All six asks are there: receiver + README with one command, report + official scores + plot, filter description (PDF), settings list, C++ port plan with timing, Nov 29 explanation + next-recording plan. **No C++ was written.** The `code/` folder is unchanged from our bundle, so the port is a plan only. |
| Judge not altered | `score_filter.py`, `REQUIREMENTS.md`, the baseline scores and the challenge text are byte-identical to our bundle. The run data files it ships are identical to ours. |
| Rerun | `run_receiver.py` (the one-command entry, no tuning flags) on both roof runs, using our copy of the judge: **1130: final 416 m, worst 491 m, 100% inside ellipse, max gap 1.0 s, PASS. 1129: final 671 m, worst 830 m, FAIL.** Positions match Astra's archived CSVs to within a millionth of a metre. Runtime 10 s and 3 s for 40-minute runs. |
| Causality (my own test) | I cut every input table off partway through (1130 at 1500 s, 1129 at 1300 s) and reran. Every fix up to the cut was **exactly identical** to the full run. So no fix uses data from later in the recording. |
| Truth leakage | None found. The receiver code never reads the roof coordinates, the old known-site calibration, the old recorded fixes, the oscillator estimates or the archived Channel 3 satellite labels. Roof coordinates appear only in the judge, plots, the simulator and the "wrong start" stress test, which is fine. |
| Different roof point | The judge's reference (44.971789, −93.220045) is about 53 m from the corrected roof point in our notes (44.97198, −93.21943). Against the corrected point: Nov 30 worst 450 m (pass), Nov 29 worst 862 m (fail). Same verdict either way. Worth deciding which reference is the official one. |

## Is it a real EKF?

**Yes, for the position itself.** One state vector holds east/north position, the receiver clock (phase, frequency, drift), one shared "time stamp of the satellite coordinates" offset, and for each satellite its orbit error, carrier offset and timing offset. Each burst updates it with arrival-time and Doppler measurements linearized at the current estimate, one at a time, with a 5-sigma outlier gate. The clock is the only thing that drifts between updates. That is a standard error-state EKF. It does not refit old data.

Two add-ons are not plain EKF:
1. **The 4 km satellite coordinate packets** go in through a "the satellite is somewhere in this 4 km box" update. That is a reasonable non-Gaussian measurement step.
2. **The reported uncertainty ellipse is not the EKF's own.** With the EKF covariance alone only 71% (Nov 30) and 40% (Nov 29) of scored fixes were inside the ellipse, which fails the 95% rule. Astra added a "drop one satellite and see how far the answer moves" inflation plus a ±100 ms timing allowance, and that gets 100%. It does not move the position, only widens the ellipse. It was added after the coverage failure was seen, so the ellipse pass is in-sample. Also note the final Nov 30 95% ellipse is about **730 m by 980 m**, so the receiver itself is saying it cannot promise 500 m.

## Settings fit to the Nov 29 / Nov 30 data

Astra's settings inventory is honest about this. The ones that matter:

- **Which version to ship.** At least seven versions were scored on both roofs. Their Nov 30 worst errors were 478, 490, 491, 506, 507, 512, 524 and 532 m. The shipped one is 491 m. Small, reasonable changes move Nov 30 across the 500 m line both ways, so **the pass is within the noise of the design choices.** Nov 29 never passed with any version (592 m best).
- **The ±100 ms prior on the satellite coordinate timing, centred on zero.** This was widened from 6 ms while both roof scores were visible. It matters most, because Astra's own test shows moving that timing by −100 vs +100 ms shifts the answer about **1.1 to 1.2 km, mostly north-south**, while barely changing how well the data fit. The data cannot pin it down, so the zero centre is effectively a guess.
- **Channel 3 matching windows and gates** (0.80–1.85 ms pilot-to-word window, 100 Hz tolerance, track gates). These were checked on these recordings and the selection log is incomplete.
- **Two-class carrier noise weighting.** Made from these recordings, but it actually made the roof scores slightly worse (478 to 491 m), so it was not tuned toward the roof.
- **Inherited and fine:** 20 km start at 45 N, 93 W, 336 m height, the 500 Hz and 20 Hz values from the challenge, the oscillator noise from the Nov 25 generator profile, radio 88 = NORAD 42961 and the 105/166 shared slot (both given in our challenge), and the Nov 29 260.6 s start cut (also given).

## Nov 29 explanation

Astra's explanation matches ours. All usable passes on both nights went south to north. A shared timing offset then looks just like a north shift, so the filter cannot separate them. Astra measured this directly: the two timing hypotheses give Nov 29 positions **1,081 m apart** with nearly identical fit. That is our ~700 m north floor seen from a different angle.

Astra also points out that Nov 29's actual miss is mostly **west** (−613 E, +273 N), which the timing problem does not explain. Our 12-01 note that the antenna was probably tipped west on Nov 29, plus the blocked east sky, fits that.

The next-recording advice is sensible and matches ours: get **north-to-south passes and an east view** in the same capture, keep the antenna level with a ground plane, freeze the receiver and the scoring rules first, and score a new run blind.

## C++ and the 200 ms limit

The filter itself is fast. In Python the slowest single update was 23 ms and the slowest 1 Hz output was 22 ms, so the filter work fits well inside 200 ms. Two cautions that Astra states openly:
- The receiver **deliberately holds each ring alert for one 90 ms frame** to pair it with its pilot tone, which uses almost half the budget.
- Counting from when the radio burst arrived, some events in the old recordings were **already over 200 ms before the filter saw them** (49 of 4,790 on Nov 30, 416 of 1,667 on Nov 29). That is decoder lag, not filter lag, but it depends on how C3 is read. The team should agree whether C3 starts at decode or at the radio.

The port plan is detailed and sensible (event-by-event comparison against Python, then target-machine timing), but it is all still to do.

## Bottom line for Vardhan

- **Use it.** It is a large, honest step up from the old live filter (6 km and no output at all) to about 0.4–0.8 km with a fix every second, and it is clean on causality and truth.
- **Don't call C4 met yet.** One pass by 9 m and one fail, on the same two runs used to build it, plus a known unobservable north-south timing term, means the honest status is "about 0.5–0.8 km on our current geometry."
- **What would settle it:** freeze this exact version now, then record a new run with descending passes and an east view, and score it blind.

Files: rerun outputs and scripts are reproducible with `run_receiver.py` from the zip. Plot: `rerun_error.png` in this folder.
