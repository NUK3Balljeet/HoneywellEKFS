# Stage 9.5 — real static Iridium Doppler positioning

**Assessment: INCONCLUSIVE. Unique receiver position recovery is not demonstrated.**

The real October observations support a close Doppler curve fit at substantially
different receiver positions. The primary blind candidate is approximately
**1,277 km from the withheld documented location**, despite a **10.37 Hz
chronological held-out RMS**. A frequency residual is not a position error or a
position uncertainty. Latitude, longitude and altitude are therefore **unavailable
as an identified navigation solution**. Numerical candidates are exported for
inspection, not admitted to the EKF.

Authoritative artifacts: `docs/stage95_release/`. Earlier `stage95_v1`,
`stage95_v2` and `stage95_final` directories are development iterations.

## Implementation and inputs

Executable: `tools/run_real_static_positioning.py`. It reuses the existing:

- `CoarseProblem.model` for signed ECEF Doppler values and position Jacobians;
- `OrbitPropagator`, strict TLE selection and archived time/frame transforms;
- `checked_covariance`, `clock_covariance` and scaled `observability.analyze`;
- production Doppler conventions, with regression comparisons to `DopplerModel`.

The production coarse solver requires a local position prior, heights and
calibrated covariance. These are absent here. Supplying invented values would
prejudice a blind solution. A small `StaticCoarseModel` view calls its unchanged
measurement kernel with zero ECEF velocity/acceleration and no height rows or
position prior. SciPy multistart least squares supplies the static experiment's
global position/time search. It does not replace the coarse navigation solver,
EKF, covariance transport, orbit propagator or measurement model.

The frozen independent Stage 9.2 frequency file has SHA-256
`3c7fb14d66dc051c4a523760e193927cbb19258926b41264badaec5b01e3dcaf`.
Selection retains all **35** unique protocol-ID-67 observations passing the
pre-existing primary-frequency and autocorrelation screens. No new orbital
residual clipping is applied. They span relative seconds **54.953507–297.860637**,
or 242.907 seconds. The other protocol identifier has only two strict packets,
no independently established NORAD association, and is not silently treated as a
second identified satellite.

The supplied Space-Track GP_HISTORY file is read in place:
`C:/Users/vardh/Downloads/norad_43931_oct29_31_2026.txt`, SHA-256
`f4aa2fe91736ad90e5af51ef5649115adc533aacef9422df9847fff58a540e7f`.
The latest TLE preceding the entire timing search is NORAD 43931 at
**2026-10-30T22:11:18.862368Z**, element hash
`0938cf4835162f48578689ef5155ee7d342797d9f756e1cc3e9d85d5bf84aebd`.
The existing three-day age policy and no-future-TLE policy remain active.
Provenance is the user's direct-download attestation, not a new authenticated
download by this experiment. Predictive archived EOP are explicitly allowed
for diagnostics; their hash and the leap table hash are recorded.

The protocol-ID-67/NORAD-43931 association remains conditional. This is a blind
receiver-position search **given that candidate association**, not blind satellite
identification. No November sensor recording, synthetic RF or later TLE enters it.

## Blind design and nuisance parameters

`policy.json` is written before fitting. The first **23** chronological packets
train; the last **12** validate. The training endpoint is 267.620637 seconds and
holdout begins at 268.880710 seconds. This is late extrapolation within one pass,
not a second independent pass. Holdout values never determine fitted parameters,
initial seeds, masks or primary candidate selection.

For stationary ECEF position r, the unchanged signed model is

```text
D_i = -f0/c * dot((r_sat_i-r)/norm(r_sat_i-r), v_sat_i)
z_i = D_i(t_i + delta) + b + d*(t_i - training_mean_time)
f0  = 1,626,270,833.3333333 Hz
```

Positive Doppler means approach. Positive delta evaluates the orbit later than
the provisional **2026-10-30T23:59:00Z** anchor. The receiver clock's fractional
frequency sign is preserved: b combines f0 times transmitter-minus-receiver
frequency error, and d represents combined linear frequency drift. Separate
constant receiver and transmitter errors cannot be estimated on one carrier:
their columns are exactly opposite. We eliminate the identifiable combined b
and optional d by training-only linear least squares, rather than force a unique
receiver/transmitter calibration.

The primary fit allows unknown b and d. A constant-frequency-only experiment
sets d=0 and is separately labeled a stronger stability assumption. No calibrated
LO, transmitter or sample-clock prior exists. The sample-rate interpretation is
the existing nominal 2.4 Msamples/s; its unknown scale and higher-order frequency
variation remain additional model limitations, not calibrated quantities.

There are **144** initializations: 48 deterministic equal-area globe points,
each with delta initialized at -50, 0 and +50 seconds. No reference coordinates
or fitted Stage 9.3 clock values enter the seeds. Search bounds are global
latitude/longitude, delta ±60 seconds and height -1,000 to +10,000 m WGS84
ellipsoidal. The height interval is a generic terrestrial search envelope, not an
independent height observation. The time interval explores the whole-minute
recording-note hypothesis, not a confidence bound. Relaxed-height scenarios are
also retained. Latitude avoids the exact coordinate singularity at the poles.

Candidate selection uses minimum training RMS among converged candidates with
nonnegative training elevation. That visibility check assumes direct-path
reception; holdout visibility is reported without influencing selection. All
failed/nonconverged starts remain in the CSV; **79/144** primary starts meet the
optimizer's convergence criterion. Convergence on a flat or bounded objective
does not establish position identifiability or global optimality.

Identity numerical weighting minimizes squared Hz residuals. It is **not** a
measurement uncertainty model. Conditional phase-estimator uncertainty and
post-fit RMS are not substituted for calibrated total RF covariance.

Orbit interpolation at a 0.5-second grid accelerates optimization. Primary,
constant-frequency, final sensitivity and known-position predictions are checked
again at exact epochs through existing SGP4/frame calls. The primary maximum
prediction difference is about **0.00010 Hz**. Exact checks do not establish orbit
accuracy and do not resolve the extremely weak position direction.

## Withheld evaluation and numerical results

All blind fits, profiles and observability diagnostics are completed, written to
`blind_results.json`, and hashed **before** `evaluate_reference` first reads the
documented receiver coordinates. The frozen file is checked again afterward.
Known-location fits run only in that evaluation function; their results never
feed back into the blind search.

The documented reference is **44.987777° N, 93.234399° W**. Its horizontal
uncertainty is unknown, and there is no independently supported ellipsoidal
height. Reported horizontal differences are approximate WGS84-radius surface
arc distances to that nominal reference, not certified positioning accuracy.
Three-dimensional/altitude error cannot be evaluated.

| Experiment | Latitude | Longitude | Height | Time shift | Training RMS | Held-out RMS | Horizontal reference difference |
|---|---:|---:|---:|---:|---:|---:|---:|
| Primary blind, offset and drift free | 39.22207° | -106.59757° | -1,000 m, bound | -60 s, bound | 7.120 Hz | 10.368 Hz | ~1,277 km |
| Blind, drift fixed to zero | 46.02627° | -93.10705° | -1,000 m, bound | +60 s, bound | 8.799 Hz | 15.990 Hz | ~116 km |
| Known-location Stage 9.3-style diagnostic, drift zero | 44.987777° fixed | -93.234399° fixed | 0 m hypothesis | +42.339689 s | 9.940 Hz | 10.913 Hz | Fixed by construction |
| Known-location diagnostic, offset and drift free | 44.987777° fixed | -93.234399° fixed | 0 m hypothesis | +42.994297 s | 7.206 Hz | 15.296 Hz | Fixed by construction |

The primary combined offset is approximately **-64.773 Hz** at training-mean
relative time 177.547357 seconds, with drift **+0.96620 Hz/s**. These are conditional
fit parameters, not independent clock calibrations. The known-location fit with
offset **and drift** free is additionally exported in `evaluation.json` for a
matching nuisance-model comparison. The Stage 9.3-style baseline in the table
has fewer free parameters than the primary blind fit.

Allowing drift at the known location lowers training error while worsening late
holdout error. Thus the data do not independently establish a constant oscillator
or the extra fitted drift. Neither baseline chooses the blind model or position.

Two broad spatial branches have nearly equal training residuals: one near
39.2°/-106.6° and another near 38.9°/-93.9° at the search bounds. The latter has
training/holdout RMS about **7.170/12.761 Hz** and a nominal reference difference
around **675 km**. Four representatives separated by more than 10 km appear in
`distinct_candidates`; some are points along a flat family, not four independent
isolated modes. No calibrated likelihood exists to declare any branch excluded.

## Observability and sensitivity

One satellite observed over time is not equivalent to one instantaneous scalar
measurement: changing LOS can produce several position-sensitivity directions.
With perfectly known UTC and frequency, this dataset's local position Jacobian
has three nonzero singular values. It would be incorrect to claim that one
satellite can never provide any static-position information.

The actual nuisance assumptions change that result drastically. At the primary
candidate, the position sensitivities after projecting out the indicated nuisance
columns are:

| Assumed information | Position singular values, Hz per km |
|---|---|
| UTC and frequency known | 140.55, 39.22, 1.148 |
| UTC known; constant frequency unknown | 68.28, 13.99, 0.0773 |
| UTC known; offset and drift unknown | 15.88, 5.282, 0.0248 |
| UTC and offset unknown; drift fixed | 14.21, 0.0773, 0.000417 |
| UTC, offset and drift unknown | **11.27, 0.02481, 0.00001167** |

These are local aggregate Jacobian sensitivities with unit-Hz weights, not
position standard deviations. After merging constant RX/TX offset, the scaled
six-column Jacobian has singular values approximately

```text
897.70, 56.19, 11.66, 1.690, 0.02468, 0.00001154
```

Scales are 1 km for each ECEF position axis, 1 s time shift, 10 Hz constant
offset and 0.1 Hz/s drift. Its numerical rank is 5 at relative threshold 1e-7
and 6 at 1e-9. Formal noiseless local full rank at a tighter threshold is not
practical identifiability. The ratio of largest to smallest sensitivity is
about **78 million**. Splitting RX and TX constants adds an exact null singular
value around 6e-17; that separate frequency ambiguity is structural.

The weakest position direction is predominantly north/south, coupled to time.
Training LOS singular values are approximately 4.468, 1.743 and 0.0289, indicating
restricted directional diversity on this short single-orbit arc. No second
independently identified orbit plane is available.

Fixed-time profiling is more informative than optimizer convergence alone:
as delta varies from -60 to +60 seconds, the refitted latitude changes from
**39.222° to 46.409°**, while longitude stays near -106.6° to -107.0°.
Training RMS changes only from about **7.12037 to 7.12050 Hz**; holdout stays
around **10.3680–10.3686 Hz**. Thus even chronological validation does not reject
this roughly 800 km position/time family. Exact-SGP4 profile checks are retained.

Hypothetical fixed heights -1,000, 0, 1,000, 3,000 and 10,000 m change the primary
branch's training RMS by only about 0.001 Hz. At fixed height, projected horizontal
singular values are about **6.489 and 0.0000603 Hz/km**: height alone does not
remove the timing/horizontal ambiguity. No fixed-height result is promoted as an
independently constrained estimate. Relaxing height permits unrealistic solutions,
including a free-drift candidate near 136 km height with a similarly small
residual, further exposing dependence on search assumptions.

Oscillator sensitivities include zero versus free drift, fixed combined offsets
from -10 kHz to +10 kHz, and hypothetical white-noise/common-clock random-walk
covariances using the existing coarse clock covariance function. They are all
declared scenarios, not inferred hardware specifications. Unmodeled orbit,
identity, sample-clock and extraction correlations provide further uncertainty.
There is **no supported calibrated position covariance, confidence ellipse or
altitude estimate**. No residual-to-position-accuracy conversion is made.

## Minimum additional evidence and observations

There is no defensible universal satellite count that guarantees recovery under
arbitrary unknown transmitter frequencies and timing. The next experiment needs:

1. An independent UTC anchor and sample-clock mapping for the original capture,
   including integration timing and polarity/nominal-carrier verification. The
   known-position +42.35-second fit cannot serve as that independent evidence.
2. A dated protocol-ID-to-NORAD association, applicable orbital uncertainty, and
   independently characterized receiver/transmitter frequency stability and
   total measurement covariance, including shared/temporal errors.
3. If relying on the existing RF alone, rerun with that new evidence and test
   remaining spatial branches. Timing/calibration may improve the problem, but
   the current experiment does not prove they alone guarantee a unique location.
4. For additional RF, the minimum useful next geometry is **one additional
   independently identified satellite or pass with a materially different
   LOS/orbit-plane history**, sampled over time and with supported transmitter
   priors and UTC. Another few points along essentially the same arc do not
   address the demonstrated weak direction. A second geometry is a next dataset
   requirement, not a guarantee; repeat nuisance-projected rank, multistart and
   holdout checks before claiming recovery.

An independently surveyed ellipsoidal height could help a future experiment,
but the current file has no such datum. For orientation only, with verified UTC,
calibrated transmitter offsets and one remaining common receiver offset, an
instantaneous unconstrained 3D position needs at least four independent scalar
Doppler equations with full-rank geometry; fixed independent height reduces the
local unknown count by one. Unknown per-transmitter offsets add unknowns, so
those counts do not apply to the present uncalibrated data and are not a proposed
admission shortcut. Multi-epoch static estimation can use other observation counts.

## Reproduce, artifacts and regression

```powershell
python -B tools/run_real_static_positioning.py --output docs/stage95_repeat
$env:PYTHONPATH = "$PWD\.audit_dependencies;$PWD\src"
python -B -m unittest discover -s tests -v
```

Use a fresh output directory. `--tle` supplies the original historical export;
`--globe-seeds` controls the declared number of global points, with three timing
seeds each. `--reference` is read only after blind output is frozen.

The release directory contains the policy, both multistart CSVs, sensitivity
CSV, frozen blind results, separate evaluation JSON, exact prediction/residual
CSV, observability JSON and three plots (`doppler_fit.png`,
`ambiguity_observability.png`, `timing_position_family.png`). `summary.json`
records input/source hashes and the frozen blind-result hash.

Eight new regression tests cover frozen RF selection, production/coarse model
agreement, analytic versus finite-difference projected Jacobians, training-only
nuisance fitting, global reference-free seeds, exact RX/TX null direction,
training-only candidate selection and evaluation ordering. The full suite has
**373 passing tests**. The preservation check confirms all 60 inventoried RF,
historical-TLE, navigation-source, firmware and Earth-orientation inputs unchanged.
No firmware was flashed, no existing navigation module was edited and no real
measurement was admitted to the production EKF.
