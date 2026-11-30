# Known-site calibration followed by navigation

The operator authorized a calibration segment at **44.9028829 N, 94.2723412 W,
WGS84 ellipsoidal height 279m**, followed by navigation from the original offset
guess **44.8926320 N, 94.2646352 W, 279m**, position sigma 1000m. Coordinates
were updated on 2026-11-26; the existing 279m height is retained. The antenna
must remain stationary at that site throughout this experiment. These are the
operator-declared coordinates, not a newly measured survey.

## What the equation can identify

The existing shared first-order equation is unchanged:

```text
z_i = measured_RF_i - nominal_carrier_i
    = -(f0_i/c) * range_rate_i(position,time)
      + f0_i * epsilon(time) + b_i + noise_i

b_effective_i = z_i - geometric_Doppler_at_known_site_i
                   - f0_i * receiver_reference_epsilon(time)
```

Calibration uses the current oscillator profile, with
`epsilon_reference(t)=epsilon0+d0*t` relative to this capture's sample zero.
It does not claim that the one-hour HF reference gives exact L-band receiver
error. Geometric Doppler depends on receiver position, satellite state and UTC.
Their errors also appear in the residual. At a common carrier, shifting epsilon
by delta and all b_i by `-f0*delta` leaves predictions unchanged. Consequently
these are **effective satellite-specific frequency corrections conditional on
the receiver/orbit/time assumptions, NOT independently isolated transmitter
oscillator biases**. A synthetic invariance check exercises this ambiguity.
The reported receiver epsilon and the frozen offsets share that chosen frequency
reference; fitting these coefficients does not turn epsilon into an independent
absolute measurement of the receiver oscillator.

Fitting a transmitter coefficient to an EKF residual and subtracting it from
that same measurement would absorb position error. This implementation instead
uses a known-site calibration phase before the navigation filter is initialized.
With `tx_calibration_add_satellites=true`, the SAME known-site reference can
also calibrate new satellites later while the existing EKF continues navigating.
The antenna must remain stationary at the configured site throughout.

## Automatic phases in one recording

1. Acquire and decode normally at 1625.8MHz. Original radio quality, geometric
   association, timing, queue and lag gates are preserved. Only identified,
   radio-confirmed Channel 3 observations enter calibration.
   **Identity policy updated 2026-11-26:** both supplied live INIs explicitly set
   `ira_position_confirmations=1`, as requested by the operator. One eligible
   IRA spacecraft-position packet can confirm the decoded-ID/NORAD match.
   Usable-header, spacecraft-position, distance, runner-up ambiguity and orbit
   age checks still apply. Channel 3 still needs three associated points
   spanning at least 0.5s. This removes the independent repeat-position check;
   it does not lower the three-satellite startup requirement or calibration
   point/holdout thresholds. Later contradictory identity evidence is still a
   conflict. The shared matcher default remains two for historical configs
   that omit the new optional key; the new INIs explicitly select one.
2. For each satellite retain a bounded rolling calibration window of up to
   120s and 4096 observations. Fit a constant effective offset using the first
   70% of elapsed window time. Check that coefficient on later measurements,
   with at least a 10ms gap and no shared original IQ intervals across the
   training/validation split. The held-out observations are not used to fit
   the coefficient.
3. Freeze once at least **three recent satellite tracks** qualify (operator
   requested increasing the minimum from two to three after the latest analysis).
   Each needs at least
   15 points spanning 15s (operator update 2026-11-26), at least ten training
   and ten holdout points, and
   at least five seconds of holdout span. Training and holdout RMS must each
   be at most **10000Hz** with the current supplied settings (operator raised
   this from 100Hz to 2000Hz, then to 10000Hz for now on 2026-11-25).
   Settings take effect on the next run. This is a relaxed consistency check and does
   not fix the conflicting frequency tracks seen in the first live trial.
   All qualifying tracks must have a
   last observation within 30s of the transition. More observations can be
   needed to satisfy all these conditions. In particular, the separate ten-point
   training and ten-point holdout gates still require at least 20 distinct
   observations overall; setting the minimum to 15 does not override them.
   These are engineering test criteria,
   not transmitter specifications or a guarantee of positioning accuracy.
4. Save the coefficients and validation evidence. Start the original EKF
   at the operator's OFFSET initial guess using strictly new observations.
   No calibration observation or overlapping IQ interval is reused in
   navigation, with an additional 10ms sample-index guard at the transition.
   The reference position is never an EKF position observation.
   The receiver-reference mean is propagated only within this capture to the
   navigation start to keep the frequency equation consistent; no UTC across
   days is used for extrapolation. Initial covariance remains the selected
   3ppm / 1e-9/s engineering prior.
5. Keep each frozen coefficient fixed. The supplied live settings enable
   `tx_calibration_add_satellites=true`. An additional, causally identified
   satellite continues or begins its own bounded known-site training and later
   holdout. It must pass the same point/span/RMS/freshness criteria. The first
   three satellites continue navigating during that work. Qualification appends
   one new immutable entry to `transmitter_calibration.csv`; only subsequent,
   independent observations of that satellite enter navigation. The qualifying
   observation itself is retained as calibration evidence, not an EKF input.
   No new coefficient is fitted from the EKF position or innovation, and no
   reference-position observation enters the EKF. Calibration and navigation IQ
   have a bidirectional 10ms guard across all satellites, so observations that
   overlap reserved IQ are logged and excluded from the other purpose.
   Within a simultaneous candidate batch, a confirmed new satellite reserves
   calibration IQ before overlapping navigation candidates. Navigation retains
   its chronological order; this reservation can skip a conflicting update.
6. Unknown/unqualified combinations and expired coefficients remain excluded
   from navigation while original logging continues. Existing coefficients are
   not refitted or automatically renewed. The selected **600s validity** is an
   experimental reuse limit from each satellite's last calibration observation,
   not a measured hardware stability interval.

This is a known-site calibrated experiment. Because the true site contributes
to correction training, navigation there is not an independent demonstration
of unknown-site accuracy. Validation at another site and independent RF/time/
orbit characterization are still needed before claiming general applicability.

The fitted coefficients are explicitly treated as fixed/exact **FOR THIS TEST**.
Their persistent estimation/model errors are correlated. The code does not
incorrectly divide fit scatter by sqrt(N) and add it as independent noise to
every Doppler update. The existing 100Hz measurement sigma remains unchanged;
the separate independent TX residual variance is zero under the declared
experimental fixed-coefficient assumption. Resulting covariance is conditional
and must not be presented as validated absolute positioning uncertainty.

## Configuration and operation

`config/stationary_windows_tx_calibration_first.ini` specifies this experiment.
The current `stationary_windows_live.ini` selects the same mode after validation.
`stationary_windows_live_receiver_only.ini` preserves the previous receiver-only
profile with the explicit zero-transmitter test assumption for a control run.
Use calibration-first settings only when the antenna is actually at the
reference coordinates above.

The terminal shows `CALIBRATING_EFFECTIVE_OFFSETS qualified=X/3` initially.
At transition it prints `CALIBRATION FROZEN`, then begins ordinary position
updates. Later enrollment prints `ADDITIONAL SATELLITE CALIBRATED norad=...`.
Status includes `calibrated_satellites=N additional_pending=M`; a fourth, fifth,
or later satellite joins after its own qualification. Unknown/expired corrections
show a calibrated-satellite waiting reason when they are not being calibrated.
If three recent tracks never qualify, raw IQ is still saved and the launcher returns its
existing no-navigation exit code rather than inventing positions. The recording
duration includes both phases; calibration does not reset the acquisition timer.
This is a calibration/startup requirement, not a requirement for three
simultaneous packets at every navigation update. After the table freezes,
valid measurements from its calibrated satellites are processed as they arrive.
Later additions do not reset the EKF or the capture timer, and do not require
three new satellites to qualify together. Omitting or disabling the new setting
preserves the previous single-freeze workflow for historical configurations.
The native executable has been rebuilt for this feature; configuration changes
are read by the next process.

From the outer extracted directory, for a 15-minute total recording:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\iridium_windows_handoff\RUN_WINDOWS_LIVE.ps1 -Config .\iridium_windows_handoff\iridium_pipeline\LEO_INS_EKF\config\stationary_windows_live.ini -Seconds 900 -AllowUnverifiedHostUtc
```

This uses local orbit data and local calibration files. It does not synchronize
Windows time; the previously documented startup UTC procedure still applies.
There is no internet dependency during calibration/navigation. No actual RF
capture was started as part of implementing this mode.

## New evidence in the result directory

- `channel3_doppler_observations.csv`: all causally confirmed observations,
  original RF, satellite states, precise original sample indices/UTC and flags.
- `transmitter_calibration_observations.csv`: calibration-only apparent offsets,
  current training/holdout counts, RMS and qualification status.
- `transmitter_calibration.csv`: frozen per-satellite/per-carrier offsets,
  validity windows and explicit fixed-coefficient test policy. It is append-only
  when later satellites qualify; original rows and their validity never change.
- `transmitter_calibration_validation.csv`: the frozen training/holdout spans,
  counts, RMS and coefficients, including any unqualified tracks.
- `additional_transmitter_calibration_observations.csv`: only new calibration
  observations after startup; never reused as navigation inputs.
- `additional_transmitter_calibration_validation.csv`: later qualification
  records, activation times and final calibration sample indices. Unfinished
  tracks' earlier startup calibration evidence remains in the original file.
- `transmitter_residual_diagnostics.csv`: geometric Doppler at the PRIOR EKF
  position, receiver frequency term, applied coefficient and the remaining
  apparent TX-plus-model residual. The latter is diagnostic, not a new bias fit.
- `navigation_doppler_observations.csv`, `navigation_settings.ini`,
  `navigation_oscillator_profile.ini`: only the new navigation observations and
  exact frozen initialization/configuration needed for replay. The saved
  navigation settings contain the offset guess and no calibration-site fields.
- Existing raw IQ, position, oscillator covariance, innovation, identity,
  processing/timing and assumptions logs remain available.

Replay `navigation_doppler_observations.csv` using `navigation_settings.ini`.
Use the completed recording's combined `transmitter_calibration.csv`: later
entries have their own activation/expiry times and cannot affect earlier data.
The replay tool accepts explicit fixed-offset tables, checks identity/carrier/
validity and uses the original measured frequencies in the original shared
Doppler equation. It refuses to interpret a calibration-first config as an
ordinary replay; use the frozen files above.

All production processing, fitting and qualification are C++. The 19 nominal /
18 error EKF representation and shared DSP/orbit/filter equations are unchanged;
the new code is an application calibration adapter. Original recordings and
previous results are not modified. Build/test evidence is under
`windows_sdr/validation/tx_calibration_first_20261125/`.
Three-satellite startup plus later-fourth enrollment, bidirectional IQ guards,
immutable initial rows and exact final-table replay are tested under
`windows_sdr/validation/additional_satellites_20261126/`. All 27 native Windows
CTest suites pass (60.52 seconds). This is synthetic/software validation;
no new real SDR capture or position accuracy trial was started.
The subsequent single-IRA identity policy build/test evidence is under
`windows_sdr/validation/single_ira_identity_20261126/`; its live fixture uses
exactly one eligible IRA packet per satellite for startup and later additions.

Orbit and receiver clock errors are recognized contributors to frequency-based
positioning residuals; a known reference station measures combined effects, as
demonstrated in this [primary Iridium FOA study](https://globals.ieice.org/en_transactions/communications/10.23919/transcom.2025EBP3026/_f).
