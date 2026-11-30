# Stage 3: General ES-EKF measurement correction

This stage adds a sensor-independent correction engine for the existing
15-dimensional ECEF navigation error. It implements innovation, NIS gating,
Kalman gain, Joseph covariance update, nominal-state injection and covariance
reset. No magnetometer, barometer, Doppler, satellite identification or hardware
model is implemented. All pre-existing source, tests, documents and datasets
remain unchanged.

## 1. Coordinates, assumptions and measurement linearization

The nominal state and ordering are unchanged:

```text
x = (r_e, v_e, q_eb, b_a, b_g)                 # 16 stored scalars
delta = (delta_r_e, delta_v_e, delta_theta_b, delta_b_a, delta_b_g)  # 15
q_true = q_nominal ⊗ Exp(delta_theta_b)
```

Hamilton quaternions are scalar-first and actively rotate body vectors into
ECEF. Position/velocity errors are additive in ECEF; biases and local attitude
errors use body axes. Error-state units are m, m/s, rad, m/s² and rad/s,
respectively. Additive errors are true minus nominal. The error prior mean is
assumed zero because prediction advances the nominal state and every successful
correction injects its estimated error. There is no API for a separate nonzero
prior error mean.

For a measurement `z = h(x_true) + nu`, the caller supplies

```text
h0 = h(x_nominal)
H = d h(x_nominal boxplus delta) / d delta | delta=0    # m-by-15
r = z - h0
S = H P H.T + R.
```

`boxplus` means additive injection of position/velocity/bias and right quaternion
injection. H is **not** a derivative with respect to the 16 nominal coordinates,
nor a left/global attitude Jacobian. Its ith row has the ith measurement unit
per error-coordinate unit. R has entries with units `unit_i * unit_j` and can
contain full within-observation correlation.

Assumptions are a valid first-order linearization, a small local attitude error,
and zero-mean measurement noise independent of the prior state error. R must be
finite, symmetric and PSD. A singular R is allowed only if S is positive
definite. Prior/measurement cross-covariance, correlated observations across
separate calls, nuisance noise states, and robust/non-Gaussian corrections are
not implemented. New measurements must be linearized at the current nominal
state; a callback is evaluated on each valid update to support that contract.

## 2. Stable gain, NIS and gating

The gain and normalized innovation squared are

```text
K = P H.T S^-1
NIS = r.T S^-1 r.
```

The code never forms an explicit inverse. It first checks S and scales by its
positive standard deviations `D=diag(sqrt(diag(S)))`. Set
`C=D^-1 S D^-1`, `u=D^-1 r`, `B=P H.T D^-1`. Cholesky solves give

```text
C y = u                 NIS = u.T y
C X = B.T               K = X.T D^-1.
```

This scaling avoids interpreting a change from meters to a much larger/smaller
unit as intrinsic statistical ill-conditioning. The implementation checks the
eigenvalues and condition number of C, not the raw mixed-unit S. The configurable
default maximum condition number is 1e12. This is a numerical policy, not a
sensor specification. Nonpositive diagonal, singular/indefinite S, excessive
scaled condition number, or nonfinite solve results raise
`InvalidInnovationCovariance`. Arithmetic overflow also fails explicitly.
There is no pseudoinverse, jitter, redundant-row removal or silent regularization.

Cholesky factorization and solves use
[SciPy cho_factor](https://docs.scipy.org/doc/scipy/reference/generated/scipy.linalg.cho_factor.html)
and [cho_solve](https://docs.scipy.org/doc/scipy/reference/generated/scipy.linalg.cho_solve.html).

By default a whole observation is accepted if
`NIS <= chi2.ppf(0.99, measurement_dimension)`. The dimension is the full scalar
or vector observation size; singular S is rejected rather than reinterpreted as
a lower-rank chi-square statistic. Use `NisGate(confidence=p)` to configure the
confidence, `NisGate(threshold=t)` for an explicit nonnegative NIS cutoff, or
`gate=None` to disable statistical gating. Exactly one gate parameter is required
when constructing a gate. Quantiles use
[SciPy's chi-square distribution](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.chi2.html).

NIS is a dimensionless joint statistic, not one limit per component. A rejected
vector is never partially fused. A gate rejection returns the unchanged nominal
state and a copy of the unchanged P, with NIS, threshold, r, S and gain available
for inspection. A configured confidence describes a nominal Gaussian null test,
not evidence that an actual sensor has that outlier rate. Gating changes the
accepted residual distribution; low residuals after rejection do not prove
calibration, accuracy or consistency.

## 3. Joseph covariance and nominal injection

For accepted observations:

```text
delta_hat = K r
A = I - K H
P_posterior_old_chart = A P A.T + K R K.T.

r_new   = r_old + delta_hat_r
v_new   = v_old + delta_hat_v
b_a_new = b_a_old + delta_hat_ba
b_g_new = b_g_old + delta_hat_bg
q_new   = normalize(q_old ⊗ Exp(delta_hat_theta)).
```

Joseph form is used even when the gain is exact, avoiding subtractive covariance
updates. No attitude component is added directly to the four quaternion scalars.
The immutable Stage 1 `NominalState` constructor normalizes the quaternion and
copies arrays. Accepted corrections produce a new nominal state. A correction
whose attitude norm is at least pi raises before committing state/history, to
avoid leaving the local principal attitude chart. This is not a guarantee that
every smaller correction is adequately linear: the ES-EKF remains a small-error
method and may be inaccurate well before that boundary.

## 4. Exact local covariance-reset Jacobian

The old attitude error has been estimated as `a=delta_hat_theta`. The new
attitude error satisfies

```text
Exp(delta_theta_new) = Exp(-a) Exp(delta_theta_old)
delta_theta_old = a + epsilon
delta_theta_new = Log(Exp(-a) Exp(a + epsilon)).
```

Its derivative with respect to epsilon at zero is the SO(3) **right Jacobian**:

```text
J_r(a) = I - (1-cos(theta))/theta² * [a]x
             + (theta-sin(theta))/theta³ * [a]x²
theta = ||a||.
```

The small-angle limit is
`I - 1/2[a]x + 1/6[a]x² + ...`, not a left-Jacobian sign and not the inverse
right Jacobian. For theta < 1e-3 the implementation evaluates the scalar
coefficients by Taylor series through theta^4. Otherwise it uses
`2*sin(theta/2)^2/theta²` for the first coefficient and the direct second
coefficient. The reset follows directly from the exponential-map convention;
see [Solà's quaternion/error-state reference](https://arxiv.org/abs/1711.02508)
for the local error/injection framework.

All additive coordinate derivatives are identity because their errors subtract
the injected correction. ECEF axes and physical body sensor axes do not change
under nominal quaternion injection. Hence

```text
J_reset = diag(I3, I3, J_r(a), I3, I3)
P_new = J_reset P_posterior_old_chart J_reset.T
error_mean_new = zeros(15).
```

The full matrix congruence transforms **all attitude cross-covariances**, not
just its 3-by-3 diagonal block. `Correction.injected_error` retains delta_hat
for diagnostics, while `Correction.error_mean` is a zero `NavigationError`.
For nonlinear coordinate resets, treating the new mean as zero and transforming
covariance by a Jacobian are first-order Gaussian approximations; the exact
finite-angle derivative does not make the full posterior distribution exact.

Inputs, Joseph output and reset output use Stage 2's checked covariance policy:
row-scaled symmetry/PSD validation, roundoff symmetrization, explicit warnings
for tolerated tiny negative eigenvalues, and rejection of substantial defects.
No clipping, artificial covariance floor or silently discarded cross term is
introduced. A zero posterior mode is valid when an exact linear observation has
zero measurement noise and S is nevertheless positive definite.

## 5. API and observation lifecycle

All implementation is additive in
`src/honeywell_nav/measurement_update.py`. Imports are explicit so the original
package exports and Stage 1 NumPy-only import behavior stay unchanged. It reuses
the existing quaternion/state/covariance helpers and existing Stage 2 SciPy
dependency; no new dependency is required.

### Types

- `Measurement(value, covariance, units, observation_id, timestamp_s, valid=True,
  invalid_reason="")` stores one acquisition. Scalars are represented internally
  as a length-one vector and 1-by-1 covariance; vector covariance is explicitly
  m-by-m. Each component requires a nonempty unit label. Numeric arrays are
  copied and made read-only. For `valid=False`, provide a reason; numeric payloads
  may be None and are discarded without interpretation.
- `MeasurementPrediction(value, jacobian, units)` holds the callback's h(x),
  finite m-by-15 H and unit labels. A scalar H may be passed as a length-15 row.
  All value/H dimensions and component unit labels must match the measurement.
- `NisGate` specifies confidence or direct threshold as described above.
- `Correction` returns state, covariance, zero error mean, injected error,
  accepted flag, reason, duplicate history and available innovation/gain/reset
  diagnostics. `reset` is None when no injection occurs. Returned diagnostic and
  covariance arrays are owned results and may be modified without changing inputs.
- `CorrectionEngine` retains observation-ID history and exposes `update(...)`.
  It does not own the navigation state or covariance: pass the returned state/P
  to the next operation. One instance belongs to one chronological event stream.
- `correct(...)` is the pure mathematical entry point. If using it directly,
  carry `seen_observation_ids=result.seen_observation_ids` across **all** returned
  results. Its default empty history is not global storage; forgetting to carry
  history allows repeated use. Prefer `CorrectionEngine` for ordinary use.

### Units and epochs

Unit labels are exact adapter contracts, not a general dimensional algebra
library. `m` versus `km` or `rad` versus `deg` is a mismatch and raises; no
conversion is guessed. Generic labels are permitted for synthetic or future
measurement spaces. The engine cannot detect a numeric value incorrectly
labeled with the same unit as the model. R off-diagonal entries have mixed
component units, and H must be supplied in compatible units per error coordinate.

Every update requires an explicit `state_time_s`; it must be in the same clock
and epoch as `timestamp_s`. The configurable default matching tolerance is 1e-6 s
(a comparison policy, not a measured timing accuracy). A mismatch skips the
observation with `timestamp_mismatch`. The engine does not propagate to an epoch,
map clocks, buffer history, replay delayed measurements, or apply stale data to
the present state. Those tasks remain caller responsibilities in later stages.

### Missing and repeated observations

`measurement=None` returns `missing` and does not evaluate the model. Explicitly
invalid, duplicate and time-mismatched observations also bypass model evaluation.
Observation IDs must identify unique acquisitions across sources and boot epochs,
for example `source:boot_epoch:sequence`; sensor name or payload equality alone
is not an acquisition ID.

Accepted, invalid, time-mismatched and NIS-rejected observations are recorded in
history. Repeated IDs return `duplicate` and do not reduce covariance. In
particular, a gated observation is not retried against successively changing
state estimates. Distinct IDs with identical numerical values can be separate
independent acquisitions and are permitted; the caller must not relabel cached
or correlated data as fresh observations. Missing None has no ID to record.

Malformed dimensions/units/models, invalid covariance, failed solves and
out-of-chart injection raise. State/P inputs are never mutated, and the engine
commits history only after a complete returned result. These errors therefore
leave history unchanged and allow a corrected input to be submitted explicitly.
An observation already skipped for timing is consumed by this synchronous
engine; future delayed-update replay must manage event/state history explicitly.
History currently grows for the lifetime of an engine and is not thread-safe.
There is no implicit history eviction that might accidentally permit reuse.

### Minimal synthetic example

```python
import numpy as np
from honeywell_nav import NominalState
from honeywell_nav.measurement_update import (
    CorrectionEngine, Measurement, MeasurementPrediction, NisGate,
)

state = NominalState([6378137, 0, 0], [2, 0, 0], [1, 0, 0, 0])
P = np.eye(15)  # synthetic variances, each in its own state component's SI units²

def toy_velocity_model(current):
    H = np.zeros((1, 15))
    H[0, 3] = 1
    return MeasurementPrediction(current.velocity_e[0], H, "m/s")

observation = Measurement(
    value=2.2, covariance=0.04, units="m/s",  # synthetic R is 0.04 (m/s)²
    observation_id="toy:epoch0:1", timestamp_s=10.0,
)
engine = CorrectionEngine(gate=NisGate(confidence=0.99))
result = engine.update(state, P, observation, toy_velocity_model, state_time_s=10.0)
state, P = result.state, result.covariance
assert result.accepted
assert np.all(result.error_mean.as_vector() == 0)
# Passing the same observation again returns reason='duplicate'.
```

This is a toy mathematical observation, not integration of an actual velocity
sensor. Every real measurement model/H/R needs its own physical derivation,
calibration and finite-difference verification.

## 6. Sequential versus batch behavior

Batch and sequential updates agree for independent linear observations when
residuals are recomputed against the updated nominal state and covariance,
gating is disabled or equivalent, and the coordinates involved remain additive.
Tests compare these cases directly. Correlated rows can be processed
sequentially only after correct joint whitening/conditioning: transform z, h and
H together with the Cholesky factor of R. Tests compare a correlated batch to
its correctly whitened independent scalar sequence.

Arbitrary nonlinear/attitude sequential updates may differ from one batch
because of relinearization and changes of local coordinates. A vector joint NIS
gate is not equivalent to separate scalar gates. Reusing each raw row of a
correlated vector as an independent observation is invalid. The engine supports
the full correlated R within one vector but does not infer cross-call noise
correlations.

## 7. Verification and results

New tests are in `tests/test_measurement_update.py`. Verification includes:

| Test group | Evidence |
|---|---|
| Scalar linear correction | Closed-form innovation, S, gain, posterior variance, injection and zero error mean. |
| Correlated vector correction | Independent linear-system solution for gain and Joseph covariance, including attitude cross-coupling reset. |
| Quaternion injection | All additive groups, right multiplication against independent SciPy Rotation composition, normalization and nonmutation. |
| Reset Jacobian | Central differences of `Log(Exp(-a)Exp(a+epsilon))` for all 15 columns at three step sizes; zero, tiny, and finite rotations up to about 2.13 rad. Independent SciPy rotation implementation; small-angle sign and exact finite-angle special case. |
| Joseph/reset covariance | Exact symmetry, PSD, near-exact observations, valid zero-noise observation, and 16 randomized full-coupling cases over dimensions 1/2/3/5. |
| NIS | Outlier no-op, chi-square dimension-dependent quantiles, direct thresholds, joint vector gating, disabled gating and rejection history. |
| Validity/lifecycle | Missing, invalid, stale and repeated observations; no model call on skipped events; accepted duplicate no covariance reduction; distinct independent acquisition allowed. |
| Sequential/batch | Independent additive linear measurements and properly whitened correlated observations. |
| Numerical scaling | Equivalent component rescaling by 1e-8 and 1e8 leaves state/P/NIS unchanged within numerical tolerance. |
| Failure handling | Singular/nonpositive/ill-conditioned S, invalid units/dimensions/nonfinite metadata, invalid gate/timing settings, atomic failure and input ownership. |
| Regression | All unchanged Stage 1/2 deterministic, Jacobian, covariance and Monte Carlo tests. |

On November 13, 2026, the full suite passed **66 tests in 41.737 seconds**:
all 43 unchanged Stage 1/2 tests and 23 new Stage 3 tests. There are no unresolved
test failures. The only emitted warnings were the previously documented Stage 2
rank-deficient-Qd roundoff eigenvalues (approximately -3.3e-16 and -8.8e-16 in
scaled coordinates), retained without clipping. Both original propagation
Monte Carlo ensembles also passed their existing NEES/coverage bounds.

These are synthetic analytical/numerical correction tests, with regression
coverage of propagation; they do not establish experimental accuracy or general
nonlinear correction consistency. Original-file SHA256 comparison confirms that
all 109 pre-existing files are unchanged. Only this document, the new correction
module and its test file were added.

To reproduce after installing the existing requirements:

```powershell
python -m pip install -e .
python -m pip install -r requirements-covariance.txt
python -B -m unittest discover -s tests -v
```

In this environment Python 3.14.7/NumPy 2.5.4 use the existing temporary SciPy
1.18.1 installation from Stage 2. The command was run with approved access to
that directory because it is not readable inside the normal sandbox:

```powershell
$env:PYTHONPATH="$env:TEMP\honeywell-stage2-python-deps"
python -B -m unittest discover -s tests -v
```

## 8. Limits

This engine implements a zero-error-mean, first-order ES-EKF correction and
local Gaussian reset. It does not establish state observability or real
navigation accuracy. The exact reset derivative does not fix a bad measurement
linearization, incorrect R/H, unmodeled correlation, a large-error prior or
unobservable modes. Small posterior covariance is not evidence of accuracy.

Residuals are ordinary Euclidean `z-h(x)`. Wrapped angles, quaternion-valued
measurements, robust residuals, iterated updates and adaptive R estimation are
not supplied. Future adapters for those cases must implement an appropriate
measurement-space representation and corresponding H/R rather than silently
wrapping residuals while keeping inconsistent Jacobians/covariance.

Only full observations are accepted/skipped; missing components must be
explicitly reduced to a valid subvector and covariance by a future adapter.
There is no delayed/asynchronous scheduling, hardware clock alignment, bounded
duplicate-history lifecycle or persistence across restarts. A future event
pipeline must manage these without relabeling repeated data.

No new stochastic correction-consistency experiment or experimental validation
is claimed here. The prior Stage 2 synthetic propagation Monte Carlo tests are
regressions, not validation of real sensors or repeated nonlinear corrections.
No end-to-end latency or flight processor performance claim is made.
