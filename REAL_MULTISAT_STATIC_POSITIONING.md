# Stage 9.6 real multi-satellite static positioning readiness

**Full-constellation update:** the later Space-Track file resolved orbit-derived
associations for all five IDs, and the blind multi-satellite experiment has now
been run. See [the completed pipeline and results](CONSTELLATION_MATCHING_AND_STATIC_POSITIONING.md).
The readiness assessment below records the earlier evidence state; its missing-
catalog conclusions are superseded by that follow-up. Receiver recovery remains
inconclusive, with the reasons and numerical results in the new report.

**Assessment: INCONCLUSIVE. Multi-satellite position estimation was not run
because the required independently verified identities and orbital geometry
are not available.** Additional real frequencies were recovered, not merely
inventoried: 31 strict ten-minute observations for IDs 65/72/99, plus 12 from an
undated short capture. This improves the RF evidence but does not establish the
physical ephemerides required to evaluate a position Jacobian.

No latitude, longitude, altitude, position error, covariance, position singular
values or navigation accuracy is reported. No true receiver coordinates were
used to guide extraction, select an identity, or tune a position fit.

## Evidence gate and completed work

The task's positioning phase requires independently supported satellite
identities and applicable historical elements. None of the observed protocol
IDs currently has an independently dated mapping in the reviewed evidence.
ID 67 remains a useful **conditional** 43931 hypothesis; it is not upgraded by
the new archive. For IDs 71/65/72/99, even a catalog number cannot yet be assigned
honestly. Assigning hypothetical satellites and then minimizing position error
would bypass this requirement and risk ground-truth leakage.

`tools/assess_multisatellite_recovery.py` was executed. It builds session-separated
observation tables, compares independently extracted frequencies with archived
logs, retains satellite-specific frequency-nuisance columns and writes explicit
per-observation admission blockers. It does not instantiate EKF measurements or
run a blind optimizer with guessed satellite positions.

| Requested numerical operation | Outcome |
|---|---|
| Independent waveform frequency/protocol recovery | Completed on full ten-minute and short IQ sources; five-minute output preserved |
| Multiple verified NORAD-associated Doppler histories | Not available; mappings missing |
| Common-clock and individual-transmitter nuisance design | Computed separately per capture |
| Orbit-derived position Jacobian/rank/SVD | Unavailable; no certified spacecraft state histories |
| Global blind multistart position fit | Not run under the missing-evidence gate |
| Chronological position holdout and alternate positions | Not run; no justified multi-satellite position model |
| Time/frequency/altitude sensitivity for position | Unavailable; conditional single-satellite results remain in Stage 9.5 |
| Position accuracy/covariance | Unavailable |
| Production EKF admission | Zero observations admitted |

## What can be quantified without guessing geometry

For each capture, the nuisance frequency model is

```text
measured_offset_i = geometric_Doppler_i
                  - common_receiver_offset
                  - common_receiver_drift*(t_i - mean_time)
                  + transmitter_offset[protocol_id_i]
```

The independent transmitter offsets are retained; no common transmitter clock
or zero transmitter error is presumed. The receiver constant-frequency column
is exactly the negative sum of all transmitter-indicator columns. Consequently
the frequency-only nuisance matrix has an exact null direction:

| Session | Nuisance columns | Rank | Smallest scaled singular value |
|---|---:|---:|---:|
| Five minute, IDs 67/71 | 4 | 3 | ~2.07e-15 |
| Ten minute, IDs 65/72/99 | 5 | 4 | ~6.25e-15 |
| Short, ID 43 | 3 | 2 | 0 |

These use the existing `observability.analyze` with numerical unit-Hz weights,
10 Hz constant-frequency scales and 0.1 Hz/s drift scale. They are **not position
observability ranks**, and no calibrated covariance is inferred. Unknown UTC
would require orbit time-derivative columns that cannot be computed without
identified, applicable ephemerides.

The observation timeline also matters. In the ten-minute capture, ID 72 spans
4–199 seconds, ID 99 spans 132–263 seconds and ID 65 spans 486–553 seconds.
Thus there is some overlap between 72 and 99, followed by a substantial gap
before 65. Different protocol IDs alone do not prove independent LOS directions
or stable common receiver frequency across that gap. Extra per-transmitter
unknowns can absorb frequency differences; additional satellites do not
automatically fix the Stage 9.5 ambiguity.

The five- and ten-minute recordings are about 42 minutes apart by the notes.
The notes also list different receiver locations. There is no justified shared
static position, receiver clock offset/drift continuity, calibrated sample-clock
scale or timing origin between them. The short recording is undated. None is
merged with another capture or the November Arduino recording.

## Historical element requirements

Available original Space-Track file:
`C:/Users/vardh/Downloads/norad_43931_oct29_31_2026.txt`, SHA-256
`f4aa2fe91736ad90e5af51ef5649115adc533aacef9422df9847fff58a540e7f`.
Its ten strict records all refer to **43931**, October 29–31, 2026. They cannot
be relabeled as the other observed IDs. Existing SGP4, TLE selection, frame,
age and predictive-EOP policies remain unchanged.

| Object/evidence | Exactly what is available or needed |
|---|---|
| Conditional ID 67 / NORAD 43931 | Applicable October history exists; independent dated association and capture UTC/calibration still needed |
| ID 71, five minute | Dated mapping first; then that catalog object's GP_HISTORY for **2026-10-29 through 2026-10-31**, covering the provisional Oct 30 23:59–Oct 31 00:04 UTC interval |
| IDs 65, 72, 99, ten minute | Separate dated mappings first; then each resulting catalog object's history over **2026-10-29 through 2026-10-31**, covering provisional Oct 31 00:41–00:51 UTC |
| Prediction-only IRIDIUM 126 | Named-object catalog **42809**; October 29–31 history would support exploratory prediction checks, not an automatic ID-71 association |
| Prediction-only IRIDIUM 132 | Named-object catalog **42961**; same dates/purpose; no received-ID mapping established |
| Undated short-file IRIDIUM 140 claim | Named-object catalog **43252**; recover actual acquisition date and validate the dated mapping before specifying a useful element interval |

Catalog numbers for 71/65/72/99 are deliberately null in
`historical_TLE_requirements.json`. An exact GP request for an unidentified
spacecraft cannot be specified without fabricating its identity. Do not substitute
NORAD 165/172/199 or IRIDIUM names formed by adding 100 to protocol IDs.

Once mappings exist, preserve each original two-/three-line Space-Track export
and retrieval provenance, obtain adjacent sets around both sessions, and select
latest-prior elements through the existing strict loader/propagator. The
October 29–31 request dates are deliberate coverage bounds, not an assertion of
verified first-sample UTC. November fixtures and older March/April exports cannot
replace the missing October history.

## Minimum next evidence

1. A dated, independent protocol-ID-to-NORAD mapping for the recovered identities,
   with source and validity interval. The archived 2020 map, ID arithmetic,
   orbital proximity and the known-position Doppler fit do not suffice.
2. Independent capture-start UTC, sample-clock rate/continuity and integration
   timing evidence. The note's `2026-10-31T00:41:06.203Z` is an analyst choice,
   not demonstrated hardware timing. Verify RF polarity and nominal carrier.
3. Applicable original historical elements for the identified spacecraft,
   orbital uncertainty treatment and archived frame/time evidence.
4. Calibrated total frequency covariance, receiver common-clock/temporal error
   handling and separate transmitter frequency priors. Do not use fitted RMS
   as a measurement sigma. An independent ellipsoidal altitude, if used, must
   have a datum and uncertainty; the analyst's 250 m is not that evidence.

With those inputs, fit each stationary capture separately first. Reuse the
existing coarse/Doppler/SGP4/covariance modules; evaluate position Jacobians after
projecting or modeling the complete clock/transmitter/time nuisance space.
Then run globe-wide multistart and chronological holdouts with receiver
coordinates reserved for final scoring. Link sessions only with independently
supported receiver-location and clock models. No universal satellite count
guarantees unique recovery under unconstrained transmitter/timing errors.

## Reproduction, regression and preservation

The three reproducible scripts and exact commands are in
`MULTISATELLITE_ARCHIVE_AUDIT.md` and `MULTISATELLITE_DOPPLER_RECOVERY.md`.
Authoritative machine-readable assessment: `docs/stage96/assessment/summary.json`.

```powershell
$env:PYTHONPATH = "$PWD\.audit_dependencies;$PWD\src"
python -B -m unittest discover -s tests -v
```

Nine added regression tests include bounded redecoding of real raw windows for
each additional ID 65/72/99/43, full-source observation-ID binding, frozen
five-minute provenance, duplicate rejection, session separation, nuisance rank,
undated-short-capture handling and continued admission refusal. The full suite
has **382 passing tests**; log: `docs/stage96/regression_tests.txt`.

All original IQ, documents, archives, measurements, TLEs, firmware and navigation
software were preserved. The assessment rechecks the inventoried raw/source
files and 59 navigation/firmware/measurement/TLE reference hashes. No COM port
was accessed, no firmware was flashed and the production EKF was not modified.
