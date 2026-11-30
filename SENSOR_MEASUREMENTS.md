# Stage 4: Magnetic-vector and relative-pressure measurement models

Implemented November 13, 2026. The additions use the existing ECEF nominal
state and 15D right-multiplicative navigation error. Existing files and datasets
are preserved. This stage provides mathematical adapters and synthetic tests,
not Arduino acquisition, a global geomagnetic coefficient evaluator, sensor
calibration from project logs, or SDR/satellite integration.
  
## 1. Scope and units

The BNO055 model accepts only a three-axis magnetic vector, explicitly in
**tesla (T)**, with covariance in T². It does not accept BNO fused Euler heading,
quaternion, gravity or linear acceleration as magnetic observations. Convert
microtesla by 1e-6 and covariance by 1e-12 before calling it. Confirm whether the
selected device mode already applies calibration before applying external
corrections. The [Bosch BNO055 datasheet](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bno055-ds000.pdf)
is the hardware reference; bundled project firmware/mode provenance remains
unresolved, as recorded in PROJECT_AUDIT.md.

The DPS310 adapter accepts only **pascals (Pa)** and pressure variance in Pa².
An existing hPa field must be multiplied by 100 and its variance by 10000.
It consumes externally compensated pressure, not raw pressure-register counts.
The [Infineon DPS310 datasheet](https://www.infineon.com/assets/row/public/documents/24/49/infineon-dps310-datasheet-en.pdf?fileId=5546d462576f34750157750826c42242)
defines the hardware behavior; no unverified limits, noise density, conversion
rate or oversampling setting are inserted as production defaults.

Sensor validity bounds, field reference, calibration, mounting, reference pressure
and its uncertainty are explicit inputs. Nonzero values in tests are synthetic
fixtures, not recommended BNO055/DPS310 operating parameters.

## 2. Acquisition identity and freshness

`Acquisition(source, epoch, conversion_id, timestamp_s, fresh, valid=True,
reason="")` describes one actual conversion. The generated observation ID
encodes all three identity components without delimiter ambiguity. `epoch`
must distinguish resets. `conversion_id` must identify a sensor conversion,
**not** a serial row, host poll, plot tick or retransmission.

`fresh=False` rejects a sample before preparing a numeric measurement. An ID
already processed is rejected as a duplicate even if its payload is unchanged
or a caller erroneously asserts freshness again. Equal-valued measurements with
different true conversion IDs are allowed; freshness must not be inferred from
changes in pressure/vector values.

Software cannot establish genuinely fresh hardware data merely from a Boolean.
A future driver must verify the conversion-ready flag/counter and its time
semantics. The existing V5 `baro_new` producer is missing, so that flag is **not
yet independently validated**. These adapters establish a strict input contract,
not proof that historical rows satisfy it.

Missing/nonfinite vector or pressure values are invalid measurements; invalid
configuration, units, covariance or shapes raise. Explicitly invalid acquisitions
require a reason. Stage 3's engine handles magnetic observation IDs, validity,
NIS and timestamp matching. The barometer tracker applies the same no-op and
consumed-ID policies, with its own history. A delayed pressure/magnetic acquisition
is rejected when its timestamp does not match the state epoch (default tolerance
1e-6 s). No asynchronous replay or clock alignment is implemented here. Rejected
and invalid acquisitions are consumed and cannot be retried under a changed state.

## 3. Magnetic reference and calibration

### Field reference

`LocalMagneticReference` represents a bounded, externally established local map:

```text
m_e(r) = m_e0 + D_m (r - r0)       [T]
D_m = partial m_e / partial r     [T/m].
```

Position r0, field m_e0, full ECEF gradient D_m, map radius, validity-time interval
and provenance are mandatory. Prediction rejects positions/times outside that
domain. A zero gradient is an explicit **locally constant ECEF field**
approximation, not a claim that the real field has no spatial variation.

`from_ned(...)` rotates an externally supplied north/east/down field into ECEF:

```text
m_e0 = C_e_n(latitude_geodetic, longitude) m_ned.
```

NED north is true geodetic north; down is opposite geodetic up. It is not a frame
aligned with magnetic north, and no declination correction is applied twice.
Angles are radians, field is T and height is WGS84 ellipsoid height. NOAA WMM
outputs can supply north/east/down components and must be converted from nT
to T. Model version, date, location/height, field and derivative provenance must
be archived. See [NOAA's WMM definition](https://www.ncei.noaa.gov/products/world-magnetic-model)
and [its accuracy/limitation discussion](https://www.ncei.noaa.gov/products/world-magnetic-model/accuracy-limitations-error-model).

This implementation does **not** download coefficients or compute WMM globally.
For deployment, independently evaluate and validate a suitable WMM/IGRF field
or local survey, then supply the bounded local map. D_m must be the derivative
of the complete **ECEF** field, including any changing local NED basis; simply
rotating a NED derivative without those terms is generally insufficient.
Temporal variation is neglected only within the explicitly chosen validity
window. A provenance string documents a verification claim; software does not
verify the physical survey itself.

### Mounting and iron corrections

`MagneticCalibration(C_bs, hard_iron_t, soft_iron, verification)` defines:

```text
z_b = C_bs S (m_sensor - b_hard)
T_cal = C_bs S
R_b = T_cal R_sensor T_cal.T.
```

C_bs actively rotates sensor axes into body forward/right/down and must be a
proper orthogonal rotation (determinant +1). S is the dimensionless **correction**
matrix, not the raw distortion matrix. Hard-iron offset is in the original
sensor axes in T and is subtracted before S and mounting rotation. S must be
finite, nonsingular, orientation-preserving and numerically conditioned
(condition limit 1e6). This is a numerical guard, not a sensor specification.
Offsets, S and mounting must all describe the same device mode/configuration.

No calibration values are estimated from CSV files. Calibration/reference
parameters are treated as independently verified, fixed values in this model.
Their residual systematic uncertainties are **not** turned into independent
white R on every update. If those uncertainties are material, extend the shared
nuisance-state model or disable fusion; repeated fixed errors cannot honestly
be averaged away. The current magnetic model has no nuisance calibration/field
state and its results are conditional on the supplied reference/calibration.

## 4. Magnetic prediction, Jacobian and interference

Let R=R(q_eb) actively map body to ECEF. The calibrated measurement is in body
axes, and the prediction/Jacobian are

```text
h_m(x) = R.T m_e(r)
H_m = [ R.T D_m   0   [h_m]x   0   0 ]     # 3-by-15.
```

The attitude sign follows the right error:
`R_true.T m = Exp(-delta_theta) R.T m ≈ h_m + [h_m]x delta_theta`.
Velocity/bias columns are zero; mounting is already applied to the observation
and R_b. All columns are tested numerically by manifold perturbations at three
step sizes, including a synthetic nonzero trace-free field gradient.

`MagneticChecks` requires user-selected minimum/maximum calibrated magnitude
and maximum magnitude error from the reference, all in T. `prepare(...)` rejects
out-of-range or inconsistent magnitudes and accepts an external interference
flag. These bounds require environmental and motor-current tests; no global
field bounds are assumed. The valid prepared vector then goes through the
existing Stage 3 joint 3D NIS gate and Joseph/right-reset correction.

Magnitude checks do not detect all disturbances. A wrong-direction field with
correct norm is explicitly tested: it passes magnitude screening but is rejected
by NIS for the tested prior. A broad prior, coherent disturbance or incorrect
calibration can still defeat the gate. Disturbance-free status is not proven
by passing these checks.

A single vector has a rank-two attitude Jacobian: rotation about the measured
field is unobservable. Tests verify that null direction. Heading information
requires another independent reference/dynamic constraint and usable horizontal
field; a frozen BNO fused attitude is not such evidence. A locally constant
field provides no horizontal-position sensitivity at all.

## 5. Relative pressure law and local height datum

`PressureReference` specifies positive nominal p0 in Pa, its variance in Pa²,
an ECEF origin r0, a verified unit geodetic-up vector u, a datum height h0/name,
local radius and provenance. It must come from an independent, stable reference
capture or atmospheric reference with a defensible uncertainty. Datum and origin
are treated as fixed; their material uncertainty must be modeled separately.

`PressureAltitudeLaw` defaults to the same standard-atmosphere approximation
used in the project audit, with configurable A=44330 m and k=0.1903:

```text
ell(p,p0) = A (1 - (p/p0)^k)
z_h = h0 + ell(p,p0)
h_nav(x) = h0 + u.T (r_e-r0)
H_nav = [ u.T   0   0   0   0 ].
```

Pressure is positive. `expm1(k log(p/p0))` is used to avoid cancellation near
p=p0. The inverse pressure law exists for `ell < A`. The height equation is a
**local tangent-plane approximation**, not a global ellipsoid/geoid conversion.
The local radius must bound terrain/curvature and atmospheric-model errors
within the mission budget. The curvature term is of order horizontal-distance²
over twice Earth radius. The pressure sensor is assumed collocated with the
navigation point, or corrected externally for a known lever arm.

A and k describe an approximate atmospheric relation, not DPS310 specifications.
Actual lapse rate, humidity, temperature, weather and rotor wash can invalidate
it. DPS310 die temperature is not automatically an ambient-column temperature
measurement. Relative pressure altitude is not an independently known absolute
ellipsoid or MSL height, even when the chosen datum is labeled with one.

Sensitivity and independent-noise variance are

```text
dell/dp  = -A k (p/p0)^k / p       [m/Pa]
dell/dp0 = +A k (p/p0)^k / p0     [m/Pa]
R_independent = (dell/dp)^2 sigma_p^2   [m²].
```

These are first-order uncertainty transforms; they require small pressure noise
and reference uncertainty. Pressure covariance is caller-supplied and cannot be
deduced from the logged stationary statistics without calibration. User-configured
`PressureChecks` supply deployment-valid positive pressure bounds. Missing,
nonpositive, out-of-bounds and nonfinite pressure are rejected. Cached or stale
records are never treated as independent measurements.

## 6. Shared reference uncertainty and optional bias

Naively adding `(dell/dp0)^2 sigma_p0²` to independent R at every update is wrong:
one uncertain pressure reference is shared across the entire run. It would allow
the filter to average away the same fixed error repeatedly.

`BarometerTracker` therefore uses a **Schmidt nuisance covariance** alongside
the public 15D navigation error. Define unestimated nuisances

```text
eta = [delta_p0_true, delta_b_height]      # Pa, m
Sigma = Cov(eta), C = Cov(delta_nav, eta)
P_joint = [ P    C     ]                  # internally 17-by-17
          [ C.T  Sigma ].
```

The navigation state/error definition is not enlarged; nuisance means are held
fixed. Initial C=0 assumes the navigation prior is independent of reference
pressure and barometric bias. Do not initialize navigation from the same noisy
reference and then assert independence. Nonzero initial cross-covariance is not
currently exposed by the constructor.

Let d0=dell/dp0 evaluated at measured p and nominal p0. The measurement was
computed using nominal p0, while physical relative height uses true p0. Thus

```text
z_h ≈ h_nav + b_mean - d0 delta_p0_true + delta_b_height + noise
H_eta = [-d0, 1]
H_joint = [H_nav, H_eta]
r = z_h - h_nav - b_mean
S = H_joint P_joint H_joint.T + R_independent
K_nav = (P H_nav.T + C H_eta.T) / S
K_joint = [ K_nav ; 0 ; 0 ].
```

The negative reference-error sign is numerically tested. S is scalar, and the
gain and NIS are evaluated with linear solves, not an explicit inverse. S must
be finite and positive. Scalar NIS uses configurable `NisGate` with default
confidence 0.99. The full 17D covariance undergoes Joseph form, followed by
`diag(J_reset_navigation,I2)` congruence. The returned `Correction` contains the
15D navigation covariance, zero error mean and usual diagnostics. Its gain is a
Schmidt gain; the old independent-R 15D Joseph formula must not be substituted.

Reference mean/variance remain fixed. Optional external `bias_mean_m` is
subtracted in the innovation; `bias_variance_m2` models residual persistent bias.
A configurable `bias_rw_m_per_sqrt_s` supplies slow drift:
`Sigma_bias_next = Sigma_bias + sigma_bias_rw² dt`. The reference pressure error
is constant. Bias is **not estimated online**; its mean remains the externally
specified value. This is an uncertainty-aware slowly varying bias model without
claiming an observable bias estimate in the 15-state navigation filter.
Schmidt filtering is conservative relative to an optimal jointly estimated
navigation/nuisance filter. Its innovations need not be temporally white; the
NIS gate is a nominal marginal Gaussian diagnostic, not a consistency proof.

### Mandatory covariance transport

Once barometric nuisance cross-covariance exists, every navigation operation
must transport it. Otherwise later barometric updates would be inconsistent.

For Stage 2 prediction:

```text
C_next = Phi C
Sigma_bias_next = Sigma_bias + sigma_bias_rw² dt.
```

For independent-noise Stage 3 corrections such as the magnetic vector:

```text
C_next = J_reset (I - K H) C.
```

Call `tracker.transport_prediction(prediction,dt)` after each IMU prediction,
using the actual prediction dt. Call
`tracker.transport_navigation_correction(result,H_prior,R_used)` after each
external navigation correction. H is the one evaluated **before** injection;
R is the exact measurement covariance used in that correction. For skipped
updates the method leaves cross covariance unchanged. Do not call the transport
hook again on the tracker's own barometer correction.

The tracker checks prior/output navigation covariances, innovation covariance,
joint PSD and time progression to detect omitted/mismatched operations. Numerical
comparisons are guards, not proof of correct clock or state provenance. Do not
mutate tracker arrays or run operations concurrently. Reconstruction from only
the returned 15D P would discard C/Sigma; retain the tracker for the full run.
It owns observation history and uses the same consumed-ID semantics as Stage 3.

Directly sending `BarometerModel.prepare` to the ordinary Stage 3 engine is
appropriate **only when reference/bias uncertainty and cross-covariances are
zero**. For uncertain shared errors use the tracker. Preparing an observation
intentionally includes only independent pressure variance, not repeated R inflation.

## 7. API files and integration order

New package `src/honeywell_nav/sensor_measurements/` contains `common.py`,
`magnetic.py`, `barometric.py` and an explicit-import `__init__.py`.
`tests/test_sensor_measurements.py` contains the sensor tests and a complete
synthetic prediction/correction loop. No dependency is added beyond Stage 2.

A normal synchronous loop, with verified configurations and acquisition inputs:

```python
prediction = predict_with_covariance(state, P, imu, dt, process_noise)
tracker.transport_prediction(prediction, dt)
state, P = prediction.state, prediction.covariance

measurement = magnetic.prepare(
    state, magnetic_acquisition, raw_field_T, raw_R_T2, unit="T",
    interference_detected=external_interference_flag,
)
H_prior = magnetic.predict(state, t).jacobian if measurement.valid else None
result = magnetic_engine.update(
    state, P, measurement, lambda x: magnetic.predict(x, t), state_time_s=t,
)
tracker.transport_navigation_correction(result, H_prior, measurement.covariance)
state, P = result.state, result.covariance

result = tracker.update(
    state, P, pressure_acquisition, pressure_Pa, pressure_variance_Pa2,
    unit="Pa", state_time_s=t,
)
state, P = result.state, result.covariance
```

`magnetic_engine` is the original `CorrectionEngine`; initialize the barometric
tracker once with the same initial P and state time. Models must have a domain
valid for the trajectory and current epoch. All acquisition inputs in the test
loop are synthetic. The example order is not an asynchronous scheduling system.

## 8. Tests and synthetic experiment

The new tests cover:

- NED/ECEF reference transformation and magnetic vectors at identity, 90-degree
  and nontrivial orientations, checked against independent SciPy rotations.
- All 15 magnetic Jacobian columns at three perturbation scales, including
  spatial gradient and right-attitude sign.
- Hard-/soft-iron and mounting behavior and full covariance transformation.
- Magnitude/external-interference checks, correct-norm wrong-direction NIS
  rejection, expired/out-of-domain maps and invalid calibration/units.
- Magnetic missing/nonfinite/cached/duplicate/delayed observations and the
  rank-two attitude/null-direction check.
- Pressure-height values and inverse, both pressure sensitivities, all 15
  local-height Jacobian columns, and the shared-reference sensitivity sign.
- Reference/bias contribution to S, known-reference equivalence to the Stage 3
  engine, and shared uncertainty retention over 100 fresh acquisitions.
- Pressure missing/invalid/unit/covariance cases, cache/ID/delay policy, NIS
  rejection, local-domain enforcement and optional known bias mean.
- Bias random-walk growth, mandatory covariance transport and a combined
  IMU/magnetic/barometric sequence with reference cross-covariance maintained.

The 100-reading reference test matches an independently implemented **scalar
Schmidt recurrence**, and also verifies its covariance is no smaller than the
optimal joint-filter bound. During development an initial test incorrectly
expected equality to that joint-filter bound, which estimates nuisances; it
was corrected to test the selected unestimated-nuisance algorithm. This is a
deliberate conservatism, not a numerical covariance floor or R/N adjustment.

In the synthetic stationary experiment, a known ideal IMU drives prediction at
50 Hz for 0.40 s. Initial navigation has 0.8 m vertical displacement and a
0.04 rad heading-like perturbation; truth has a nontrivial orientation. Twenty
magnetic vectors and twenty independently identified pressure conversions are
processed, with synthetic calibration, field, measurement noise covariances and
reference variance. Measurements are noise-free; configured uncertainty is not
a claim that random noise was simulated.

Observed vertical error falls from 0.800000 m to approximately 0.000103 m, and
magnetic-vector residual from 8.88085e-7 T to 2.96256e-11 T. These numbers are
deterministic regression results under exact synthetic inputs and a short
trajectory. They do **not** demonstrate experimental accuracy, full-attitude
observability, long-term convergence or covariance consistency.

The full regression run passed **85 tests in 9.611 seconds**: all 66 unchanged
Stage 1–3 tests plus 19 new sensor tests. There are no unresolved test failures.
Both existing propagation Monte Carlo ensembles also passed their previous
NEES/coverage checks. The only emitted warnings were the previously documented
Stage 2 rank-deficient-Qd roundoff eigenvalues (approximately -3.3e-16 and
-8.8e-16 in scaled coordinates); they remain reported and unclipped.

SHA256 comparison confirmed all 112 pre-existing files are unchanged. Only the
new sensor package, its test module and this document were added. No recorded
CSV was rewritten or used to infer calibration. To reproduce:

```powershell
python -m pip install -e .
python -m pip install -r requirements-covariance.txt
python -B -m unittest discover -s tests -v
```

The current environment uses Python 3.14.7, NumPy 2.5.4 and the existing temporary
SciPy 1.18.1 installation. As in Stages 2/3, tests run with approved access to
that otherwise sandbox-unreadable dependency directory and
`PYTHONPATH=%TEMP%\honeywell-stage2-python-deps`.

## 9. Required physical calibration and verification before real use

1. Recover acquisition firmware and register/mode configuration. Verify BNO
   vector units, axis remap, internal auto-calibration and offset application;
   verify DPS310 compensation, readiness and timing. Confirm the serial values
   map to these APIs without silent scaling or double calibration.
2. Survey sensor-to-body mounting independently using known body orientations
   and axis motions; record the proper rotation, handedness, alignment uncertainty
   and sensor IDs. An ellipsoid magnetic fit alone does not establish mounting.
3. Acquire diverse three-dimensional magnetic orientations in a controlled field,
   fit hard-iron and correction S, and verify on held-out orientations. Repeat
   with the installed airframe, wiring and electronics. Record firmware/mode,
   temperature, calibration version and fit uncertainty. Do not fit the audit's
   uncalibrated frozen-attitude stationary run as though it were a verified truth.
4. Establish an independent, dated field reference and gradient/domain from a
   validated geomagnetic implementation or survey. Check units, geodetic versus
   magnetic north, NED signs, ellipsoid height and local disturbances. Evaluate
   reference and calibration uncertainty before deciding they are negligible.
5. Run motor/current/power-state sweeps to characterize interference and choose
   magnitude/NIS policies. Same-norm direction changes, hysteresis and nearby
   ferromagnetic objects require testing; passing magnitude checks is insufficient.
6. Characterize pressure accuracy, noise/correlation, filter delay and warm-up.
   Verify conversion identity/freshness with independent timing. Define p0/h0
   from a stable independent capture and height datum with uncertainty. Avoid
   counting a pressure sample once in the reference and again as an independent
   measurement. Confirm initialization is independent of the nuisance prior.
7. Compare pressure-relative height with independent surveyed height changes
   across temperatures, weather and rotor wash. Establish atmospheric-law/domain
   errors, bias mean/variance/drift and any required lever-arm correction. Noise
   and pressure-reference variance must come from those controlled experiments.
8. Conduct time-aligned stationary and moving truth experiments and stochastic
   consistency studies before accuracy claims. Neither sensor supplies absolute
   horizontal position by itself, and shared reference/bias uncertainty can limit
   absolute altitude even after many updates. GNSS, if used, remains separate truth.

## 10. Remaining limitations

Magnetic reference/calibration uncertainty is conditional/fixed here; a field-map
lookup is supplied externally rather than generated globally. Local spatial and
temporal approximations need a mission-specific error budget. BNO field outputs
may have internal calibration/fusion dependencies that must be verified before
combining them with the IMU pipeline. No fused attitude is used as an independent
observation in this implementation.

Barometric reference/bias are modeled as unestimated nuisances; nonzero bias is
not learned by the 15-state filter. Atmospheric nonlinearity, colored noise,
wind/rotor wash and datum uncertainty need further modeling/experiments.
Reference and pressure uncertainty transforms are first order. Maintaining the
17D joint covariance and transport hooks is mandatory and costs additional
computation. There is no general nuisance-management framework for arbitrary
shared magnetic/clock parameters yet.

Freshness and independent acquisitions require trustworthy producer metadata.
No existing CSV is certified suitable for fusion, no real hardware was exercised,
no asynchronous replay is implemented and no real-time deadline is demonstrated.
The Stage 1 gravity approximation and Stage 2/3 linearization limitations remain.
This stage claims analytical/numerical test agreement only, not real navigation
accuracy or new general covariance consistency.
