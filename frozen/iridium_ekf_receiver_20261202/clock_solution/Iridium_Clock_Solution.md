# Recovering the Iridium receiver clock from paging headers

**November 30 result.** The paging headers give a receiver clock **0.523 s fast**. Applying that correction before fitting the frequencies of identified ring alerts places the receiver **964 m from the stated roof**. Using only the orbit file shipped with the challenge gives **876 m**. Windows logged **0.537 s fast**. A second calculation using the geometry of overlapping ring alerts gives **0.629 s fast** and a **144 m** roof error, but its accuracy depends strongly on relative transmitter delays. Both results come from the recording itself. This is a retrospective evaluation. I compared candidate methods against the published scores during development. An untouched capture would be an independent validation.

## The idea

An Iridium paging receiver has to know which part of a paging cycle it is listening to. The existing decoder already writes that information into three columns of `decoded_ims_review.csv`. A header such as block 3, acquisition group, frame 16 labels a particular instant in a **194.4-second** cycle. The receiver can compare that label with its own timestamp before it knows its position. Satellite light travel takes milliseconds, so it cannot explain a half-second discrepancy. Once the clock is corrected, fit the ring alerts’ carrier frequencies for position at the known height. The satellite IDs come from the radio records. The fit estimates a separate constant carrier offset for each transmitter and a common linear receiver-frequency drift. It reads no IBC, UTC counter, paging text, known-site calibration, Windows phase offset, or surveyed coordinates. It can operate without constructing a 90 ms pseudorange.

**The open question is where the paging cycle starts in UTC.** The published sources identify the paging hierarchy and the Era 3 UTC epoch separately. I could not verify an operator specification that puts the first frame of the first acquisition block at tick zero of that epoch. The estimates below assume that alignment. Agreement with the recorded clock checks supports it. The absolute uncertainty remains uncalibrated. A different fixed alignment would shift every clock estimate by the same amount. If the challenge excludes every use of a transmission schedule tied to UTC, the overlapping-track experiment below is the applicable result.

## Measurement and reconstruction

Let true UTC equal stamped UTC minus `b`. Positive `b` means the PC was fast. Keep complete IMS acquisition headers with block `B` from 1 to 9 and frame `F` from 1 to 48. The label within the superframe is `j = 240(B − 1) + (F − 1)`. The candidate receive phase, in seconds, is

```text
p = wrap_to_half_period(stamp − Era3 − 0.090 × j, 194.4)
p = b + paging alignment + signal-marker delay + slant range / c
```

The nominal epoch is 2025-02-14 18:14:17 UTC. The group always has 48 frames and the block has five groups in the published paging design. Each accepted header identifies one of 2,160 frame positions. A rough clock within half a cycle selects the cycle on these recordings. In the synthetic test an unconstrained Doppler fit selects the cycle. Neither operation sets the PC clock. The general case of a receiver with an unknown date or arbitrary integer-cycle ambiguity is outside this result.

For each usable interval, take the circular median receive phase. Bound slant range using the supplied orbital radii, the horizon and the ellipsoid. Allow the detected timing marker to lie anywhere within the documented 20.32 ms simplex slot. Subtract the midpoint of these combined delay bounds. On November 30 the measured median is **+539.585 ms** and the conditional clock interval is **+508.241 to +537.022 ms**. This interval assumes the stated paging alignment, a visible direct path, correct frame identification and the hypothesized marker window. Unknown common equipment or transmitter delays can shift it. The RF position uses a fixed 336 m ellipsoidal height, retarded-time geometry, a rotating Earth, and SGP4 orbits. The cold horizontal starting point is inferred from observed satellite directions. UT1 is approximated by UTC with zero polar motion.

Paging format and frame structure are described in the [decoder format guide](https://github.com/muccc/iridium-toolkit/blob/master/FORMAT.md), [paging system patent](https://patents.google.com/patent/US5613194A/en), [Iridium technical manual](https://www.icao.int/safety/acp/Inactive%20working%20groups%20library/ACP-WG-M-Iridium-4/IRD-SWG04-WP04-Iridium%20Tech%20Manual%20-%20051706.pdf), and [Era 3 epoch reference](https://docs.groundcontrol.com/iot/rockblock/user-manual/iridium-time).

## Real recordings

The clock and position estimates below use the paging headers and RF frequencies only. A contiguous-block jackknife deletes one 194.4 s interval at a time from both inputs. Its σ and clock–north correlation describe **repeatability within the recording**. They exclude common protocol, orbit and hardware errors. There is no measured total absolute σ or total correlation from these three runs.

| Recording | Usable paging headers | Estimated b | Windows startup b | Repeatability σ | Corr(b, north) | Latitude, longitude | Roof error |
|---|---:|---:|---:|---:|---:|---|---:|
| Nov 25 | 154 | −0.27244 s | −0.276 s | 0.155 ms | +0.377 | 44.99640, −93.28875 | Unknown site |
| Nov 29, first acquisition group | 1 | −0.20196 s | −0.180 s | Undetermined | Undetermined | Single header | — |
| Nov 29, stable portion | 405 | −0.25986 s | Startup only | 0.408 ms | +0.128 | 44.97252, −93.21234 | 613 m |
| Nov 30 | 815 | +0.52263 s | +0.537 s | 0.434 ms | +0.470 | 44.98040, −93.22154 | 964 m |

The November 30 RF fit used 1,427 identified ring alerts. The archive yielded 11 NORAD labels. Nine contributed repeated carrier observations, which carry position information after per-satellite RF offsets are fitted. The data associate radio ID 88 with NORAD 42961 in 158 confirmed spacecraft-position matches. No position coordinates from those messages enter the solve. The processing drops off-period spares and counts the 105/166 slot once. The recovered November 30 OMM file came from the local project checkout. The November 25 calculation uses the November 26 elements. The roof was never established as the November 25 receiver site.

**November 29 violates the single-offset assumption.** The first valid labelled arrival has a receive phase of −185.007 ms. The stable section has a median of −242.909 ms, a change of 57.902 ms. The ring alerts independently show the timing change. On radio ID 103, beam 38, consecutive 4.320 s alerts occur at 38.609679 and 42.925675 sample seconds, an interval short by **4.004 ms**. A spacecraft moving at 7.4 km/s can change the light time by only about **0.107 ms** in one such interval. The RF records establish a timing discontinuity or changing timing error. Its hardware or software cause is unresolved. The stable-segment rule compares the paging phase with the final superframe, then excludes one additional cycle after the last gross disagreement. It selects data from 260.628 s onward. The startup estimate has one observation and differs from the logged value by 22 ms.

## Real timestamp shifts

This test recreates the sensor input on disk with the minimum required columns and rewrites the sample-zero UTC in integer nanoseconds. It rebuilds the orbit table, satellite-derived position seed and fit for every shift. Relative sample times retain their original intervals. Logs, surveyed positions, live filter outputs, stored ECEF satellite positions, and known-site calibration files are absent from this replay.

| Timestamp shift | Nov 25 estimated b | Nov 25 position movement | Nov 30 estimated b | Nov 30 position movement |
|---:|---:|---:|---:|---:|
| −0.6 s | −0.87244 s | 0.0005 m | −0.07737 s | 0.0003 m |
| −0.3 s | −0.57244 s | 0.0027 m | +0.22263 s | 0.0003 m |
| 0 | −0.27244 s | 0 | +0.52263 s | 0 |
| +0.3 s | +0.02756 s | 0.0020 m | +0.82263 s | 0.0001 m |
| +0.6 s | +0.32756 s | 0.0030 m | +1.12263 s | <0.0001 m |

Both runs pass the ±0.1 s shift tolerance. The largest clock-shift error was 0.21 microseconds. The small position movements measure numerical reproducibility. The absolute position errors, sampling uncertainties and correlations are those in the real-run table. A deliberate +90 ms change to the *assumed protocol epoch alone* moved the estimate by −90 ms. This illustrates exactly which error a successful timestamp-shift test cannot detect.

## Synthetic challenge

The generator propagates the recovered November 30 elements at the actual 3,042 Channel 3 measurement times. It uses a stationary rooftop receiver, independent 20 Hz Gaussian measurement noise, and one random constant carrier offset per satellite (2,000 Hz standard deviation, a simulation choice). The position seed is 5 km south. There is no Gaussian time prior. Simulated IMS acquisition headers use the observed labels and nearly the observed times, geometrical path delays, independent 2 microsecond timestamp noise and a randomly drawn in-slot delay for each transmitting satellite. The transmitter for a simulated header is selected by shortest range among recorded spacecraft. The experiment assumes the Era 3 alignment and tests recovery under that model. It cannot establish the real-world alignment.

For the timestamp-injection table the physical events and noise realization are held fixed, so each row tests the effect of changing the clock alone. The RF fit uses the simulated Channel 3 tones and estimates per-transmitter offsets and common frequency drift. Across **64 independent realizations**, the paging-clock standard deviation is **4.07 ms**, its RMS error is **4.71 ms**, the largest absolute clock error is **10.06 ms**, and the clock–north correlation is **−0.681**. The 95th percentile horizontal error is **156 m**. The challenge specifies position *relative to the zero-injection case* for this test.

| Injected b | Estimated b | Clock error | Position error from simulated roof | Movement from zero case | North error with correction off |
|---:|---:|---:|---:|---:|---:|
| −1.00 s | −1.00254 s | −2.54 ms | 93.1 m | <0.001 m | −6,613 m |
| −0.60 s | −0.60254 s | −2.54 ms | 93.1 m | <0.001 m | −4,009 m |
| −0.30 s | −0.30254 s | −2.54 ms | 93.1 m | <0.001 m | −2,057 m |
| −0.10 s | −0.10254 s | −2.54 ms | 93.1 m | <0.001 m | −755 m |
| −0.05 s | −0.05254 s | −2.54 ms | 93.1 m | <0.001 m | −429 m |
| 0 | −0.00254 s | −2.54 ms | 93.1 m | 0 | −104 m |
| +0.05 s | +0.04746 s | −2.54 ms | 93.1 m | <0.001 m | +222 m |
| +0.10 s | +0.09746 s | −2.54 ms | 93.1 m | <0.001 m | +547 m |
| +0.30 s | +0.29746 s | −2.54 ms | 93.1 m | <0.001 m | +1,849 m |
| +0.60 s | +0.59746 s | −2.54 ms | 93.1 m | <0.001 m | +3,801 m |
| +1.00 s | +0.99746 s | −2.54 ms | 93.1 m | <0.001 m | +6,405 m |

All 11 label-assisted cases pass the clock, 3σ and relative-position thresholds. Switching off the correction gives **6.51 m/ms** of north displacement. The single-pass test retains NORAD 42811, with 723 tones. It returns **no qualified fix**, a geometry-only clock σ of **15.67 s**, north σ of **103 km**, and correlation **−0.9999999**.

**Doppler-only interpretation of the synthetic test.** All November 30 tracks were ascending. Even with the correct SGP4 model, independent RF noise and no orbit errors, the formal clock σ is **55.6, 111.3 and 166.9 ms** for 10, 20 and 30 Hz noise respectively. At 20 Hz the clock–north correlation is **−0.9988**. The fixed random realization misses the injected time by **114.6 ms** and the noiseless truth position by 649 m with free clock and per-transmitter offsets. It fails the 50 ms clock requirement. Any interpretation of the test supplying only Doppler must count this as a failure. More same-direction satellite IDs alone do not fix it.

## Orbit-geometry cross-check without a paging epoch

At a time when two satellites are audible, bracket a burst from one by two bursts from the other. Use the ring alerts’ existing relative frame timing to form a range difference. Linearly interpolate the two bracketing ranges to the middle event, with a maximum bracket of 21.6 s. A common timing offset and its local slope cancel. Fit the remaining differences across satellite pairs for latitude, longitude and clock. This method still uses the previously available 90 ms range observable. Its additional information comes from overlapping tracks and local cancellation of receiver drift. It assumes a shared relative transmit phase between paired satellites.

| Recording | Contrasts | Estimated b | Block σ | Corr(b, north) | Position error |
|---|---:|---:|---:|---:|---:|
| Nov 25 | 8 | −0.456 s | Unavailable | Unavailable | Unknown site |
| Nov 29, stable section | 38 | +0.012 s | 0.098 s | −0.956 | 3.18 km |
| Nov 30 | 88 | +0.629 s | 0.076 s | −0.992 | 144 m |

On November 25 only two spacecraft supply these contrasts, and one of five block deletions loses the fit. On November 30 omitting each spacecraft in turn gives **+0.473 to +0.676 s**. Requiring two confirmed identity matches leaves nine labels and gives +0.662 s and 209 m. The original bundled November 29 orbits give +0.636 s and 337 m. The +0.629 s estimate survives removing the paging records entirely. With the paging-derived clock held fixed, the November 30 contrasts give 745 m.

**The 144 m position is assumption-sensitive.** When every spacecraft gets an independent fitted timing delay, the November 30 free-clock fit moves to **+10.50 s** and **71.6 km** roof error. Fixing the clock to the paging estimate while fitting those delays gives **2.39 km**. These data do not support a robust 144 m accuracy claim. The primary carrier-frequency position in the first table avoids ring-alert transmit-time offsets entirely.

## Minimum geometry and time

One valid labelled header from one satellite gives a conditional clock interval when the era, paging phase and coarse cycle are known. The first such headers arrived at **18.7 s, 1.45 s and 12.7 s** on November 25, 29 and 30. A first header is enough to form the interval. More headers reveal errors such as the November 29 discontinuity. With an unknown whole cycle, require another source of coarse cycle information, such as the unconstrained Doppler geometry used in the synthetic test.

Position needs two independent horizontal sensitivities after eliminating carrier offsets and drift. A satellite with one frequency sample contributes no such sensitivity. Count and duration alone cannot establish the rank or accuracy. In the November 30 replay, the first one-minute prefix with a sub-kilometre RF fix ended at **22 minutes**, with **five repeatedly observed satellites in three planes**. The 23-minute prefix was back over 1 km. The first prefix to remain under 1 km through the end was **37 minutes**, with **eight repeatedly observed satellites in three planes**. These are observed acquisition times scored retrospectively. The synthetic single-pass gate does not establish a universal minimum for other sites or orbital geometry.

## November 29 legacy replay

For the requested comparison, a separate driver feeds the archived confirmed Channel 3 observations and original sample intervals into the project's C++ live calibration and navigation update. With `tx_calibration_min_satellites=2`, calibration froze at **111.660 s** on NORAD 41918 and 41919. Navigation began at **113.730 s**. The original filter accepted **261** updates, rejected **1,370**, and finished at **45.11472, −93.43536**, **23.24 km** from the roof. Lowering the threshold fixes the startup stall. Its known-site calibration is used exclusively in this baseline replay. The paging/RF estimator never loads that calibration. The legacy replay begins after identity association because the source IQ is outside the bundle.

## Reproduction and files

Extract the solution beside the supplied challenge bundle, then run the following from the solution directory. The first argument is the folder containing `runs` and `tle`. The standalone estimator needs Python, NumPy, SciPy and sgp4. Tested versions were Python 3.14.7, NumPy 2.5.4, SciPy 1.18.1 and sgp4 2.27.

```powershell
python clock.py C:\clock_challenge_bundle 1130
python clock.py C:\clock_challenge_bundle 1130 --mode crossing
python evaluate.py C:\clock_challenge_bundle --output results_rerun.json
python verify.py C:\clock_challenge_bundle --output shifts_rerun.json
python legacy_replay.py C:\clock_challenge_bundle C:\Code\HoneywellEKFS new_legacy_output
```

| Added file | Purpose |
|---|---|
| `clock.py` | Standalone paging/RF navigator, SGP4 geometry and overlapping-track diagnostic |
| `evaluate.py` | Three-run results, synthetic injections, block uncertainty and prefix scoring |
| `verify.py` | On-disk timestamp shifts, input isolation and intentional epoch-error test |
| `legacy_replay.py` | Replays the original calibration and EKF using the local Windows project toolchain |
| `tle11_30_26.csv` | Recovered same-day orbit elements, SHA-256 `b1e89d19f0211dca6d161005b487d10f880345d006af5fca4a3f927f850378d5` |
| `results.json` | Full numerical tables and per-satellite sensitivity results |
| `shift_verification.json` | Independent sensor-only shift replay receipts |
| `legacy_summary.json` | Original filter calibration and final-state evidence |
| `Iridium_Clock_Solution.md` | This report |

The original capture files, production code and live settings received no edits. The remaining validation is specific: establish the Era 3 paging-zero convention and marker latency independently, then score a held-out recording. The present evidence supports a half-second correction on November 30. It cannot certify absolute UTC at millisecond precision. Four original test executables passed all 34 checks covering Jacobians, propagation, measurement updates and covariance. The full production CI suite was not run.
