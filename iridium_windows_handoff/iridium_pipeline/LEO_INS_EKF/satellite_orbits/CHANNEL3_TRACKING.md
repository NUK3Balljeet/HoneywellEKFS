# IRA-initialized Channel 3 Doppler measurements

The main pipeline now connects this C++ stage after orbit processing. Outputs
are in `OUTPUT/channel3/`. Original frequency/decoder outputs and old channel
hypotheses are retained. Python only plots the new C++ decisions.

This implements an **IRA-seeded frequency-continuity association hypothesis**.
It does not decode a satellite ID from a Channel 3 payload, prove that every grey
point belongs to that satellite, calibrate RF frequency, or solve receiver position.

## What the grey points mean

The existing 10-minute `frequency_measurements.csv` has 272 rows with ambiguous
nominal hypotheses `3|4`. They are not all rejected by the signal detector or
outside a Channel 3 threshold. Channel ambiguity and measurement-quality review
are separate decisions. This stage examines **all** precise rows, preserves their
original flags, and requires `quality_category == PASS` before association.
An old unique Channel 3 label is not required. An IRA-relative prediction can
therefore associate a good measurement even outside the old ±50 kHz nominal gate.
Known IRA measurements are explicitly excluded from Channel 3 observations.
That exclusion is applied only once the packet type was actually available;
a final offline packet match is not leaked backward into earlier decisions.

## Frequency math

The package's unchanged nominal-frequency convention gives:

```text
f3 = 1626000000 + 5  * (500000/24) = 1626104166.6666667 Hz
f7 = 1626000000 + 13 * (500000/24) = 1626270833.3333333 Hz
r  = f3/f7
```

For geometric one-way Doppler from the same satellite at the same time:

```text
D3 = -f3 * range_rate/c
D7 = -f7 * range_rate/c
D3 = r * D7
```

Equal offsets in Hz are a good visual approximation, not an exact physical law.
At a 30 kHz Channel 7 shift, the scaling difference is about 3.07 Hz. Furthermore,
the reported RF includes receiver oscillator/sample-clock effects and transmitter
biases. For a simplified common fractional term `a` and common additive LO term `b`:

```text
measured_offset_j = fj*a + b + carrier_specific_error_j
actual_offset3 - r*measured_offset7
    = (1-r)*b + carrier_specific_error3 - r*carrier_specific_error7
```

Consequently, the initial transfer is an association prediction with an explicit
engineering gate, not oscillator calibration or an exact intercarrier correction.
The seed is:

```text
initial_Channel3_offset = r * (measured_IRA_RF - f7)
```

A uniquely packet-matched PASS phase-frequency estimate supplies IRA RF when
available. Otherwise the existing decoder's integer-Hz RF is used and labeled.
Subsequent accepted Channel 3 points and consistent IRA anchors feed a short
least-squares line against their actual reception times. No TLE-derived frequency
or supplied receiver position is used to force the radio trajectory to fit.

The measurement exported for navigation is always:

```text
Channel3_measured_Doppler = measured_Channel3_RF - f3
```

The IRA offset is **not subtracted from that measurement**. Doing so would remove
the common Doppler that position estimation needs. The existing Doppler model
must receive `nominal_frequency_hz = f3`, not f7. SDR center frequency is already
included in the measured RF and is not added/subtracted again.

## Causal procedure

1. Receive a usable IRA header with decoded ID and plausible spacecraft XYZ.
   Surface/beam coordinates cannot initialize a spacecraft identity. Later ground
   packets can refresh an ID already established by a spacecraft-position packet.
2. At that packet's availability time, compare spacecraft XYZ against the same
   frozen GP/TLE snapshot and ECEF transform used by the preceding orbit run.
   Rebuild the ID table chronologically; never read its final retrospective map.
3. Initialize the Channel 3 radio predictor from the IRA frequency. Radio tracking
   can start with a decoded ID while the NORAD association is still tentative.
   Existing NORAD gates and the requirement for repeated independent position
   evidence remain unchanged. A failed orbital match does not fabricate a NORAD ID.
4. Only later Channel 3 reception times can receive this identity. Earlier points
   are retained unassigned; a later IRA never backfills them.
5. Compare available PASS measurements against each active prediction. Use
   two-sided uniqueness within each near-simultaneous batch: one candidate cannot
   feed two satellites, and competing candidates cannot both feed one track.
   Indistinguishable predictions or candidates remain unassigned.
6. Reject large jumps, excessive fitted slopes, known IRA measurements, duplicate
   candidates, stale/out-of-order receptions and measurement-quality review rows.
   Rejections do not update the frequency history or increment the point index.
7. Require three Channel 3 detections spanning at least 0.5 s for radio continuity.
   A long measurement gap ends an episode; a new IRA is needed to reacquire it.
   A confirmed NORAD contradiction quarantines the decoded ID for the session.
8. Export a navigation candidate only after **both** radio continuity and NORAD
   association were confirmed at that time. Propagate the satellite state at that
   Channel 3 measurement's own UTC. Earlier rows are never promoted afterward.
9. Each new episode's first accepted Channel 3 detection has `track_point_index=0`.
   IRA anchors, predictions, missed observations and rejected candidates do not
   increment it. Track ID identifies the episode, decoded ID identifies the
   seeded radio identity, and NORAD identifies the associated catalog object.

## Configurable engineering defaults

Defaults live together in `include/Channel3Tracker.h`:

| Quantity | Initial value | Meaning |
|---|---:|---|
| Base association gate | 5000 Hz | User-requested frequency prediction tolerance |
| Maximum gate | 5000 Hz | Raised from 3000 Hz so it cannot cap the requested base |
| Maximum fitted frequency rate | 600 Hz/s | Reject excessive slope; never clamp it |
| Mature extrapolation growth | 30 Hz/s | Gate growth with time since last evidence |
| Ambiguity margin | 150 Hz | Best/runner-up separation requirement |
| Maximum measurement gap | 120 s | User-requested timeout; longer gaps require another IRA |
| Fit history | 12 points / 20 s | Bounded local fitting window |
| Radio confirmation | 3 detections / 0.5 s | Minimum continuity evidence |

Before a line has at least 0.5 s of history, the gate grows at the configured
maximum rate, since the first IRA alone cannot estimate a slope. Thereafter the
mature extrapolation growth applies, subject to the cap. With both the base and
cap now at 5000 Hz, the effective default is a constant +/-5000 Hz. The growth
parameters remain available if the base/cap are configured differently later.
The separate gap rule is now 120 seconds at the user's request. Exactly 120
seconds remains eligible; a gap greater than 120 seconds requires another IRA.
Frequency, ambiguity, rate and quality checks still apply within that period.
Widening a frequency window cannot reactivate an expired track. These values are provisional association
choices, **not measured sigma, confidence intervals, validated optima or EKF R**.
In particular, a true curve can remain unassigned after a gap over 120 s even if
it looks continuous on the full offline plot. This is exposed, not silently tuned.

## Live API versus the current recording replay

`Channel3Tracker::seed()` and `process()` are causal event APIs suitable for a
future live producer. Call them in nondecreasing **availability time**, supplying
actual reception and availability timestamps. Frequency history is bounded;
session IDs/track summaries and duplicate-detection metadata are retained for
review and should be rotated with sessions in a continuously operating service.

The current main program still processes recorded IQ through its existing offline
branches. The new CLI replays their CSVs chronologically; it is not a new live SDR
driver or a measured real-time throughput result. Old CSVs do not record actual
CPU/decode completion times. Replay uses frequency context-end samples and IRA
burst-end samples plus an explicit **0.150 s assumed allowance**. Missing frequency
context falls back to reception plus 0.150 s. A 0.005 s grouping window collects
near-simultaneous candidates without crossing an intervening IRA event.

Those timing assumptions are exported in the manifest. They must be replaced by
actual availability times in live use. No out-of-sequence EKF mechanism was added:
an acquisition adapter must hand navigation inputs over in chronological reception
order, accounting for processing latency rather than retiming observations.
Packet causality here is conditional on the supplied UTC/orbital model. The old
recording reviews use November orbital data for October recordings, and their
optional fitted UTC came from an offline fit. Those are not a demonstration that
all external information would have been available during the original recording.

## Output files

| File | Contents |
|---|---|
| `channel3_measurements.csv` | One decision per original precise measurement, unchanged RF/time/quality, inferred IDs, rejection reason, prediction residual/gate, causal metadata and point index |
| `ira_seed_events.csv` | Every IRA event, reference-frequency source, position match and seed decision |
| `channel3_track_summary.csv` | Episodes, accepted counts, times, gaps and explicitly final identity status |
| `causal_id_associations.csv` | Chronologically rebuilt position-based ID table |
| `channel3_doppler_observations.csv` | Channel-3-only measurement candidates, same-epoch SGP4 ECEF state and unfilled uncertainty fields |
| `navigation_readiness.txt` | Actual remaining deployment initialization and uncertainty requirements |
| `run_manifest.csv` | Frozen model, timing assumptions and engineering gates |
| `plots/` | RF/offset views, association residuals and causal identity timeline |

The original files are not relabeled or filtered. `accepted=1` means a frequency
association hypothesis passed the operational gates; it is not independently
decoded Channel 3 identity. A later identity conflict stops future use and remains
visible; it does not retroactively repair earlier filter updates.

`channel3Observation()` constructs the existing `DopplerObservation` record with
the correct carrier, offset, satellite and reception time. It deliberately leaves
SDR sigma, transmitter correction/variance and orbit covariance unconfigured.
Existing EKF guards continue to reject missing calibration, UTC or initialization.
All CSV `navigation_ready` fields remain **0**. No receiver-position solution is
claimed from supplied receiver coordinates or curve agreement.
More samples on one Doppler curve do not automatically supply independent
geometry, remove oscillator/transmitter bias or make receiver position observable.
Uncertainty and observability still need validation before these candidates
can be treated as independent navigation information.

## Running and reproducing

Normal main-pipeline runs now automatically create `OUTPUT/channel3/` and its
plots. `--no-plots` still runs this C++ stage; `--no-orbits` omits it.

To process existing results without rereading raw IQ, from the workspace root:

```powershell
$orbit = '.\iridium_pipeline\LEO_INS_EKF\satellite_orbits'
.\iridium_pipeline\bin\channel3_pipeline.exe `
  --recording-folder '.\iridium_pipeline\results\YOUR_RUN' `
  --orbit-folder '.\iridium_pipeline\results\YOUR_RUN\orbits' `
  --sample-rate 2400000 --output '.\iridium_pipeline\results\YOUR_NEW_CHANNEL3_REVIEW'
& .\.venv-plot\Scripts\python.exe "$orbit\plot_channel3.py" `
  '.\iridium_pipeline\results\YOUR_NEW_CHANNEL3_REVIEW'
```

`run_channel3_reviews.ps1` reproduces both existing recordings and their retained
timing variants, checks that source CSV hashes remain unchanged, and runs the
independent C++ output validator when built. It uses each prior orbit review's
frozen snapshot/time interpretation; it does not silently replace that model
with today's newest file. New main IQ runs still select the newest dated snapshot.

`TestChannel3Tracker` stress-tests causality, ambiguity, one-to-one matching,
gaps, outliers, rate limits, duplicate handling, point indexing, original channel
gate bypass, NORAD conflicts and the unchanged EKF uncertainty rejection.
`validate_channel3_outputs` checks real CSV causality, unchanged RF/time/quality,
carrier arithmetic, accepted indices and navigation-readiness flags. Neither
test establishes real transmitter identity or navigation accuracy without truth.
