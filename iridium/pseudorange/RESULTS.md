# Iridium pseudorange feasibility (2026-11-26)

Inputs, all read-only from Drive: decoded_ira_review.csv and capture.utc_model.json for each run, and TLE tle11_24_26.
Truth: 44.98737 N, 93.23177 W, height 279 m.
Method: take each ring alert's arrival time (the decoder's unique-word correlation), subtract the light time predicted from SGP4 with Sagnac correction, and fold by the 90 ms Iridium frame. Then fit one common clock offset and one drift.
Script: pseudorange_check.py, run as `python3 pseudorange_check.py <ira.csv> <sample_zero_ns> [repair]`, with tle.txt in the working directory.

| Run | IRAs used | Timing scatter | Pseudorange fix |
|---|---|---|---|
| 11-25 10:20 PM (sats 22/7/74 = NORAD 43479/43480/43249) | 249 | 2.1 us RMS, drift -0.572 us/s, per-sat offsets agree within 0.2 to 3 us | E +11 m, N +275 m (formal 1-sigma 250/112 m). Converges from 25 km away |
| 11-24 9:06 PM | 72 | ~23 ms (scrambled by drops) | Drop-repaired solution is nonsense (tens of km) |
| 11-24 8:46 PM | 22 | ~20 ms | nonsense |
| 11-24 4:34 PM | 26 | ~27 ms | nonsense |

Sensitivities on 11-25:
- Time stamp +0.276 s gives E -1491 m, N +2001 m.
- Time stamp -0.276 s gives E +1524 m, N -1455 m.
- Solving for the time offset gives +0.128 s, E -690 m, N +1078 m. It is correlated with position, so not trustworthy.
- Using sats 22 and 7 only gives E -2257 m, N +613 m. The geometry is weak.

On the 11-24 runs, the drops are exact 94-sample (46.4 us) chunks: jumps between bursts are integer multiples of 46.4 us. A repair is possible in principle, but it absorbs the position signal.

Not checked: the Oct-30 rtl_sdr captures, which are 2.4 MS/s, have a start time known only to the minute and unverified continuity, and are not decoded with precise burst times. Also not checked: Pi run 162, which is one satellite over a 51 s arc.

## Combined Doppler + pseudorange solve (combined_solve.py)

Doppler data: navigation_doppler_observations.csv, 616 points after dropping 2 outliers. It covers sats 43249 and 43480 from 607 s onward. Transmit-frequency offsets are left free, with no truth calibration.

| Solve | E (m) | N (m) | Time offset |
|---|---|---|---|
| PR only | +11 | +275 | fixed |
| Doppler only | -8912 | +982 | fixed |
| PR + Doppler | -3450 | +1240 | fixed |
| PR only, solve time | -688 | +1078 | +0.128 s ±0.020 |
| Doppler only, solve time | -8941 | +909 | +0.011 s ±0.044 |
| PR + Doppler, solve time | -3301 | +1205 | +0.049 s ±0.012 |

- Doppler without truth-calibrated offsets is weak east-west, and it leaves ±50 Hz systematic residuals that look like SDR crystal drift. Adding it degrades the PR fix.
- The time-offset estimates disagree with each other, so this run can't recover the PC clock error.
- Idea: the same crystal drives the sample clock and the LO, so the PR clock drift could correct Doppler. Untested.

## Crystal-linked Doppler (xtal.py, joint2.py)

The clock rate ε(t) comes from a Legendre polynomial clock fitted to the pseudoranges. The Doppler model adds α·ε(t)·f.

- **The link is real.** With α left free, the fit chooses about -1 (-0.81 at degree 4, -1.38 at degree 6). Using α = -1, Doppler residuals drop from 27 Hz to 11-15 Hz. The crystal rate wanders by about 0.06-0.09 ppm (100-150 Hz at 1626 MHz) during the run.
- **Joint PR + Doppler + crystal link (degree 6):**

| Time shift | E (m) | N (m) | Total (m) |
|---|---|---|---|
| fixed 0 | +328 | +1218 | 1262 |
| fixed +0.276 s | +677 | +464 | 821 |
| solved, +0.147 s | +514 | +817 | 965 |

- **The solved time shift depends on the polynomial degree:** degree 4 gives +0.10 s (1.7 km), and degree 8 gives +0.265 s (461 m). That last value is close to the logged 0.276 s, but the result isn't robust.
- **The joint solve does not beat PR alone (275 m).** Orbit (TLE) errors leak into the clock polynomial.
