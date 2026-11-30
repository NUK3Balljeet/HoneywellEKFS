# Historical constellation matching and Stage 9.6 positioning

**All five orbit-derived associations pass the declared catalog-discrimination
screen. The requested multi-satellite static-position experiment was implemented
and run, but reliable receiver-position recovery remains INCONCLUSIVE.**

The ten-minute recording has substantially better position geometry than either
satellite track alone. Its unconstrained-clock blind candidate nevertheless lies
about **80.8 km** from the withheld nominal receiver reference and has **97.16 Hz**
chronological held-out RMS. The five-minute candidate is about **675.7 km** away.
Both primary candidates reach altitude bounds. Neither is an accuracy claim or
an admitted navigation solution.

## 1. Original file, strict parsing and element selection

The stated root file `iridium_constellation_oct29_31_2026.tle` was not present.
The supplied file was found and read in place at:

```text
C:/Users/vardh/Downloads/iridium_constellation_oct29_31_2026.txt
160,058 bytes
SHA256 2bddab56845e0190fda53f395bbaa2788f6748bc4a6b81510ddcb845355c7307
```

Provenance is the user's direct Space-Track payload-only GP_HISTORY download
attestation. No new authenticated download was made. Both two-line TLEs and
named three-line records are parsed through the unchanged strict `TleRecord`:
line lengths, checksums, catalog consistency and SGP4 parsing remain checked.

The file contains **1,021 records**, **956 distinct element pairs** and **105
catalog objects**. The actual element epochs span October 29 through October 31,
2026; the requested November 1 boundary does not imply a November 1 epoch exists.
There are 65 repeated identical pairs and 11 object/epoch groups with differing
element pairs. The strict production archive loader rejects duplicate epochs;
the analysis wrapper preserves all original records, deduplicates identical
element hashes, and retains conflicting variants rather than weakening that
loader or silently discarding differences.

For each object/capture, selection minimizes absolute epoch distance to the
**provisional full recording-window midpoint**. This implements the user's
closest-epoch request and can select a future element. The offline propagator
therefore explicitly sets `allow_future_tle=True`, retaining the three-day age
limit. This is not a production-policy change. Same-distance ties use a
deterministic SHA representative; all closest variants of a winning object are
checked for sensitivity. None of the five winners has an ambiguous closest-set
tie. `catalog.csv` and `selected_elements.csv` preserve provenance and variants.

| Session / winner | Selected epoch UTC |
|---|---|
| Five minute / 43931 | 2026-10-30 22:11:18.862368 |
| Five minute / 42809 | 2026-10-31 01:23:06.925920 |
| Ten minute / 43925 | 2026-10-31 05:38:50.841024 |
| Ten minute / 43927 | 2026-10-30 22:47:50.851104 |
| Ten minute / 42962 | 2026-10-31 03:54:10.541664 |

## 2. Propagation and receiver-free trajectory matching

The existing WGS72 `OrbitPropagator` and archived-EOP TEME-to-ITRS transformation
are reused, including frame-rotation velocity terms. Predictive EOP remain an
explicit diagnostic choice. A shared-epoch propagation path prepares all candidate
objects on a two-second grid spanning each recording plus the ±60-second timing
search. Final winning states/residuals are recomputed with exact SGP4/frame calls.
The geometry caches retain source-file and selected-element hashes.

Only decoded **spacecraft-position** headers enter identity matching. Ground-beam
coordinates are excluded. Raw header BCH/parity validity and payload warnings
remain as established in `IRA_COORDINATE_IDENTITY_INVESTIGATION.md`; no receiver
coordinate or received Doppler frequency enters association ranking.

Each candidate is allowed its own ±60-second shift to make the alternative test
conservative. Its score is RMS 3D ECEF difference from the decoded spacecraft
triples. The same-plane diagnostic uses orbital-plane-normal separation below
3 degrees. The preregistered numerical discrimination screen requires best RMS
below 10 km, second-best RMS above 20 km, a best/second ratio above 5, and no
same-plane competitor below 20 km. These are screening rules, not calibrated
probabilities. Four-kilometer coordinate quantization, broadcast position age,
TLE accuracy and the finite catalog/time envelope remain qualifications.

## 3. Ranked associations and residuals

| Internal ID | Orbit-derived spacecraft / NORAD | SV points | Best RMS / max km | Second NORAD | Second RMS km | RMS margin km |
|---|---|---:|---:|---:|---:|---:|
| 67 | IRIDIUM 167 / **43931** | 18 | 1.796 / 2.963 | 43070 | 2,879.290 | 2,877.495 |
| 71 | IRIDIUM 126 / **42809** | 1 | 2.066 / 2.066 | 24948 | 331.914 | 329.848 |
| 65 | IRIDIUM 173 / **43925** | 9 | 1.836 / 2.802 | 43923 | 127.533 | 125.698 |
| 72 | IRIDIUM 172 / **43927** | 4 | 1.553 / 1.923 | 56728 | 126.684 | 125.131 |
| 99 | IRIDIUM 136 / **42962** | 4 | 1.775 / 2.874 | 43926 | 887.412 | 885.638 |

All five are uniquely distinguishable within the supplied catalog, declared
timing range and numerical screen. ID 71 has only **one** spacecraft triple:
its catalog separation is clear, but it does not have an independently measured
velocity or multi-epoch track validation. This weaker evidence is retained.

Nearest same-plane alternatives also remain separated: 67 versus 42809 has about
3,301 km RMS; 71 versus 42804 about 3,302 km; 65 versus 43923 about 127.5 km;
72 versus 56728 about 126.7 km; 99 versus 43926 about 887.4 km. Thus the nearby
parked/neighboring-plane cases for 65 and 72 are explicitly checked rather than
ignored. No internal-ID arithmetic was used: **65 maps to named IRIDIUM 173**, and
**99 to named IRIDIUM 136**, illustrating why adding 100 would be wrong.

The header has no direct spacecraft velocity field. We therefore also report
differences of decoded-position **interval-average velocity chords**, comparing
them with predicted chords over the identical intervals:

| ID | Chord velocity difference RMS / max, km/s |
|---|---:|
| 67 | 0.771 / 2.032 |
| 71 | Unavailable: one spacecraft triple |
| 65 | 0.369 / 0.601 |
| 72 | 0.123 / 0.164 |
| 99 | 0.175 / 0.297 |

These noisy derivative diagnostics reflect differencing coarse 4 km position
steps, especially over short intervals. They are not SGP4 velocity accuracy or
independently decoded instantaneous velocities. Predicted SI ECEF velocities and
exact position residuals are exported in `matched_state_residuals.csv`.

A joint coordinate-only shift, one per session, gives **+42.408716 s** for five
minutes and **+6.195883 s** for ten minutes, with aggregate SV RMS about 1.83 and
1.89 km. The latter supports the archived analyst's +6.203-second scenario, but
does not establish independent millisecond timing. For the positioning sensitivity
experiments, coordinate timing is refitted using **only headers through the RF
training endpoint**, yielding +42.420423 and +6.231309 seconds. Held-out RF
frequencies never select those timing values.

These are **orbit-derived, catalog-discriminated associations**, not a recovered
operator-issued ID lookup or universal physical identity certificate. They are
sufficient for the requested conditional offline experiment; production admission
still requires the existing timing/calibration/covariance evidence.

## 4. Multi-satellite geometry

The five-minute pair is almost in the same orbital plane: the selected
43931/42809 plane normals differ by only **0.0041°**. The added ID 71 contributes
only two strict RF observations. It therefore adds little practical diversity
after its own frequency intercept and common clock uncertainties are included.

Ten-minute IDs 65/72 are also nearly coplanar, about **0.128°** apart, while ID 99
is in a plane about **31.6°** away. This is actual useful geometry diversity.

At the primary blind candidates, position singular values after projecting out
UTC shift, all transmitter-related intercepts and common frequency drift are:

| Session | All-satellite position sensitivities, Hz/km |
|---|---|
| Five minute | 10.637, 0.03138, **0.0000231** |
| Ten minute | 4.094, 1.456, **0.004228** |

For comparison, ten-minute ID 72 alone gives about 0.891, 0.000219 and 0.00000547;
ID 99 alone about 1.208, 0.000408 and 0.00000718. The combined geometry improves
the weak position direction by hundreds of times under this model. At relative
threshold 1e-7, the five-minute scaled design has rank **6/7**, and the ten-minute
design **8/8**. Expanding separate RX/TX constant-frequency states adds an exact
gauge null in both cases. These are scaled local sensitivity diagnostics with
unit-Hz numerical weights, not calibrated position sigmas or global uniqueness.

## 5. Blind stationary receiver experiment

The unchanged Stage 9.5 `Fit` machinery, `StaticCoarseModel` / production coarse
measurement kernel, covariance checks and observability modules are reused.
The EKF is not rebuilt or modified. Each recording has its own stationary ECEF
receiver, UTC shift and clock history; the two captures are never merged.

For each session the frequency model is:

```text
received_minus_nominal = SGP4_Doppler(position, time + shift)
                      + b_satellite + d_common*(time - training_mean_time)
b_satellite = f0*(transmitter_offset - receiver_constant_offset)
```

Each satellite retains a persistent unconstrained intercept; transmitter offsets
are not silently zeroed or treated as independent white noise. RX and TX
constants cannot be individually estimated on this carrier. `satellite_intercepts_hz`
contains their identifiable combined terms. The inherited scalar offset field
is the first/reference satellite intercept, **not a separately calibrated receiver
oscillator estimate**. Common receiver drift assumes constant transmitter offsets;
that assumption is tested with a separately labeled post-freeze trend diagnostic.

The first floor(2N/3) chronological frequencies train, the remainder validate:
**24/13** for five minutes and **20/11** for ten minutes. The latter holdout is
late ID-65 data, a demanding extrapolation beyond its short training segment.
No frequency outliers are dropped based on orbital residuals.

There are **194 starts per model per session**: 144 equal-area globe/time starts
plus 50 signal-derived starts around the median training-period beam-ground
coordinates (a ±4° grid, initialized at zero or training-SV-fitted time). These
additional starts use received information, not the receiver reference, and impose
no beam-center constraint. The original globe-only pilot missed the ten-minute
visible basin; that failure remains in `docs/stage96_multisatellite/`. The final
augmented search is explicitly documented, not represented as globe-only recovery.

Primary UTC shift remains free in ±60 seconds. Height spans -1,000 to +10,000 m
WGS84 ellipsoidal, a generic terrestrial envelope rather than an independent
altitude measurement. Unit-Hz weights are a numerical objective, not calibrated
total RF covariance. Static ECEF position is an experimental assumption, not
independently verified motion truth.

Both sessions' results, sensitivities and Jacobians are frozen and hashed in
`blind_results.json` **before** receiver coordinates are first read for evaluation.
The two distinct reference locations are taken from the original recording note;
their horizontal uncertainty and true ellipsoidal height are unknown.

| Primary blind candidate | Five minute | Ten minute |
|---|---:|---:|
| Latitude | 38.935200° | 45.711342° |
| Longitude | -93.917483° | -93.306751° |
| Height | +10,000 m, upper bound | -1,000 m, lower bound |
| UTC adjustment | -60 s, lower bound | +17.882537 s |
| Exact training RMS | 6.971 Hz | 12.430 Hz |
| Exact chronological holdout RMS | 14.405 Hz | 97.161 Hz |
| Approximate surface difference to withheld nominal reference | **675.7 km** | **80.8 km** |

These are numerical candidates, not identified navigation solutions. The distance
comparison uses a WGS84-radius surface arc and is descriptive; unknown reference
height prevents defensible 3D/altitude error. The five-minute fit retains multiple
spatial representatives; the ten-minute search finds one main visible basin, but
its height bound, held-out failure and assumption sensitivity prevent a reliable
unique-position claim.

Sensitivity is material. Fixing drift to zero moves the reference differences to
about 116 km and 166 km. Fixing the training-SV time places horizontal candidates
roughly 14 km from each reference, but pushes height to +10 km and leaves ten-minute
holdout around 106 Hz. These timed results are explicitly conditional scenarios,
not independently verified UTC/height recovery. Fixed-height and equal-transmitter
offset scenarios are exported; neither assumption is independently calibrated.

## Post-freeze known-location diagnostics

The references are used only after frozen blind estimation. At the documented
location, hypothetical zero ellipsoid height and training-SV-fixed time:

| Diagnostic | Five-minute train / holdout Hz | Ten-minute train / holdout Hz |
|---|---:|---:|
| Per-satellite intercepts, common drift | 9.144 / 11.292 | 41.954 / 58.569 |
| Separate per-track linear trends | 9.058 / 11.285 | 18.365 / 31.855 |

Allowing separate trends improves the ten-minute frequency fit but does not
calibrate transmitter versus receiver drift or establish positioning accuracy.
The common-drift frequency model has appreciable mismatch even when position is
conditioned on the note. Possible contributions include nonconstant receiver/TX
frequency errors, sample-clock behavior, unmodeled motion, extraction bias and
orbital/coordinate timing errors; these data do not isolate a physical cause.
The 250 m height scenario is also exported as a hypothesis, not a surveyed datum.

## Outcome and reproducibility

**PASS:** orbit-derived discrimination of all five decoded identities in the
provided catalog/time envelope, including same-plane alternatives.

**INCONCLUSIVE / receiver recovery not demonstrated:** model-dependent blind
position candidates, bound solutions and poor ten-minute extrapolation prevent
claiming unique geographical position or accuracy. Position covariance remains
unavailable because total frequency, timing and orbit uncertainty are uncalibrated.
No fitted RMS is interpreted as a position sigma.

Historical elements are no longer the principal missing item. The next work is
independent UTC/sample-clock and integration timing evidence, receiver/TX frequency
stability and shared-error characterization, independent motion/height evidence
where used, and validation of an appropriate clock/transmitter model on separate
data. Additional well-distributed simultaneous observations would strengthen
geometry and validation; additional identity labels alone do not solve calibration.

```powershell
python -B tools/match_iridium_constellation.py --tle C:/Users/vardh/Downloads/iridium_constellation_oct29_31_2026.txt --output docs/constellation_repeat
python -B tools/run_multisatellite_static_positioning.py --matches docs/constellation_repeat --output docs/multisatellite_repeat
python -B tools/summarize_constellation_stage96.py --matches docs/constellation_repeat --fits docs/multisatellite_repeat --output docs/multisatellite_diagnostics_repeat
$env:PYTHONPATH = "$PWD\.audit_dependencies;$PWD\src"
python -B -m unittest discover -s tests -v
```

Fresh output directories are required. Authoritative artifacts are
`docs/stage96_constellation/`, `docs/stage96_multisatellite_release/` and
`docs/stage96_multisatellite_diagnostics/`: complete candidate rankings, source
catalog/selection/cache hashes, exact matched states, velocity-chord diagnostics,
associations, multistart and sensitivity CSVs, chronological frequency residuals,
observability JSON, frozen blind/evaluation separation and plots.

**398 tests passed**, including eight new tests for strict mixed-format parsing,
duplicate/conflict retention, nearest/future epoch selection, all five margins,
transmitter nuisance estimation, finite-difference Jacobians, visibility refusal
and reference-read ordering. Source recordings, original elements, existing
navigation software and firmware remain unchanged. No COM port or firmware action
was performed and zero observations were admitted to the production EKF.
