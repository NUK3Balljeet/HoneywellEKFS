# Stage 1: ECEF inertial navigation foundation

This package implements deterministic nominal prediction with synthetic IMU
inputs. It does not estimate biases, propagate covariance, fuse measurements,
read hardware or satellite data, or demonstrate experimental navigation accuracy.
Existing project scripts, sketches, CSVs and the audit are preserved.

## State and conventions

`NominalState.as_vector()` returns 16 scalars in this order:

```text
[r_e(3), v_e(3), q_eb(w,x,y,z), b_a(3), b_g(3)]
```

Position is in ECEF meters. Velocity is its derivative in rotating ECEF,
in m/s, not inertial velocity expressed in ECEF. ECEF x points to the
equator/Greenwich intersection, y to equator/90° east, and z to the north pole.
The intended UAV body axes are forward/right/down; synthetic tests may choose
any explicitly stated body orientation. A future hardware adapter must establish
the actual sensor-to-body transform and sign before using recorded values.

Quaternions are unit Hamilton quaternions in scalar-first order. They actively
rotate body vectors into ECEF: `v_e = R(q_eb) @ v_b`. Composition obeys
`R(q ⊗ p) = R(q) @ R(p)`. The exponential of a **full** rotation vector is

```text
Exp(phi) = [cos(||phi||/2), sin(||phi||/2) * phi/||phi||].
```

The zero limit is `[1, phi/2]`; implementation uses a stable sinc expression.
Normalization preserves sign; q and −q represent the same orientation. The
zero/nonfinite quaternion is invalid. State construction normalizes q and copies
all arrays; stored arrays are read-only to prevent accidental in-place changes.

`NavigationError` defines 15 components, each group containing three:

```text
[delta_r_e, delta_v_e, delta_theta_b, delta_b_a, delta_b_g]
q_true = q_nominal ⊗ Exp(delta_theta_b)
```

Additive errors are true minus nominal. Attitude error is local/body, right
multiplicative. This type defines the future filter's coordinates only; there is
no correction, error covariance, or error dynamics implementation in Stage 1.
The finite-difference test verifies
`d(R(q ⊗ Exp(delta))*f)/d(delta)|0 = -R(q)*[f]x`.
Quaternion conventions follow the explicitly selected form of the
[Solà error-state reference](https://arxiv.org/abs/1711.02508).

`frames.py` provides geodetic-to-ECEF initialization and a NED-to-ECEF rotation.
Angles are geodetic radians and height is WGS84 ellipsoid height, not barometric
or mean-sea-level altitude. NED columns are north, east, down in ECEF. At a pole,
the supplied longitude selects the otherwise ambiguous north/east basis.
No inverse geodetic conversion or TEME conversion is implemented.

## IMU meaning and equations

`ImuSample` contains body specific force in m/s² and angular velocity of the
body relative to inertial space, expressed in body axes, in rad/s. Measurements
include the bias stored in the nominal state. Specific force is what an ideal
accelerometer senses: a stationary supported sensor measures support force,
not zero. It is **not** BNO gravity-subtracted linear acceleration. Synthetic
units do not validate units or axis conventions of the missing V5 firmware.

For constant Earth angular velocity `Omega_e = [0,0,omega]`:

```text
f_b = f_measured_b - b_a
w_ib_b = gyro_measured_b - b_g
w_eb_b = w_ib_b - R_eb.T @ Omega_e

r_dot = v
v_dot = R_eb @ f_b + g_eff(r) - 2 * Omega_e × v
q_dot = 1/2 * q ⊗ [0,w_eb_b]
      = 1/2 * (q ⊗ [0,w_ib_b] - [0,Omega_e] ⊗ q)
b_a_dot = 0; b_g_dot = 0
```

The second quaternion form is evaluated directly. Earth-fixed stationary body
gyro input is `R.T @ Omega_e + b_g`, not zero. For zero gyro input the body is
inertially fixed, so its ECEF attitude rotates opposite Earth rotation.

The default effective gravity is deliberately **central gravitation plus
centrifugal acceleration**:

```text
g_eff(r) = -GM * r / ||r||^3 - Omega_e × (Omega_e × r).
```

Centrifugal acceleration is included once in `g_eff`. The Coriolis term is
separate. Constant Earth rate means there is no Euler acceleration term.
WGS84 constants used are GM = 3.986004418e14 m³/s², omega = 7.292115e−5 rad/s,
ellipsoid a = 6378137 m and inverse flattening = 298.257223563, documented by
[NGA WGS84](https://earth-info.nga.mil/?action=wgs84&dir=wgs84).
The ellipsoid is used for coordinates; it does **not** make the gravity model
ellipsoidal. This first-stage gravity omits J2/higher harmonics, local anomalies,
tides, polar motion and Earth-rate variation. It is insufficient for claiming
real navigation accuracy. `minimum_radius_m=1e6` prevents use near the central
singularity; it is a numerical guard, not an operating altitude specification.

For a stationary synthetic sensor at arbitrary attitude use
`f_measured = -R.T @ g_eff(r) + b_a`. No data-derived bias or noise values are
hardcoded. Biases are constant deterministic states; random walks and thermal
models belong to subsequent stages.

## Integration and time contract

`predict(state, imu, dt)` integrates coupled position, velocity and quaternion
with classical fourth-order Runge–Kutta (RK4). One call holds body IMU values
constant over the entire interval. At every RK stage it recomputes gravity,
Coriolis and force rotation. Stage force rotation uses a normalized quaternion;
the polynomial quaternion stage itself remains part of the RK integration.
The accepted quaternion is normalized after every internal substep.

By default, internal steps are at most 0.01 s and the count is
`ceil(dt/max_step_s)` with equal substeps `dt/count`. These are numerical choices,
not verified sensor rates or a real-time guarantee. `dt` may vary by call but must
be finite, positive and at most the configurable `max_interval_s` (default 1 s).
Long intervals are rejected. Substepping reduces numerical integration error; it
cannot recover unobserved motion, fix aliasing or justify stale-data use. Very
high angular rates may require smaller internal steps and higher-rate inputs.

The caller must provide an already validated interval and a measurement valid
over that interval, e.g. an interval-mean or deliberately held synthetic sample.
An instantaneous end-of-interval sample must not silently be treated as a known
interval mean. This API has no timestamp parser, unwrap, interpolation, clock
mapping, reset handling or gap recovery. No automatic integration across a
missing interval is implied. Specialized multi-sample coning/sculling corrections
are not implemented; RK4 handles the supplied constant-rate/force model only.

## Running and verification

From the project root, without installation or network access:

```powershell
python -B -m unittest discover -s tests -v
```

Only NumPy is required; tests use standard-library unittest. For package use,
install with `python -m pip install -e .`, or put `src` on PYTHONPATH. No install
was required for the audit/development environment. `pyproject.toml` declares a
NumPy compatibility range, not a reproducible dependency lock. The tested
environment is recorded below.

Minimal synthetic stationary example (after installation):

```python
import numpy as np
from honeywell_nav import EarthModel, ImuSample, NominalState, predict
from honeywell_nav.frames import geodetic_to_ecef
from honeywell_nav.quaternion import exp, rotation_matrix

earth = EarthModel()
r = geodetic_to_ecef(np.deg2rad(45), np.deg2rad(-93), 250)
q = exp([0.4, -0.2, 0.6])
state = NominalState(r, np.zeros(3), q)
R = rotation_matrix(q)
imu = ImuSample(-R.T @ earth.effective_gravity(r), R.T @ earth.omega_e)
next_state = predict(state, imu, 0.02, earth=earth)
```

Tests cover stationary ECEF at nontrivial attitude and nonzero bias; analytical
constant velocity and acceleration; constant velocity under rotating-Earth
inverse dynamics; exact constant-body-rate attitude with Earth rotation;
inertially fixed attitude; a rotating-frame free particle's independent analytic
position/velocity; rotating body-force integration; Earth gravity/centrifugal
sign; right-error central differences over three step sizes; Hamilton basis,
composition, vector sandwich, SO(3) orthogonality/determinant and round trips;
WGS84 cardinal positions and NED derivatives; quaternion double cover, zero/small
angles, normalization and fourth-order attitude refinement; state layouts,
input ownership, invalid inputs and gap rejection.

Analytical force/kinematics tests explicitly set gravity and/or rotation to zero
where this makes the reference solution exact. Physical stationary and constant
velocity tests retain the default Earth model. The latter uses inverse-dynamics
force at the true midpoint and consequently has a small input-hold approximation
error. Tests use absolute ECEF tolerances; repeated additions to million-meter
coordinates incur floating-point rounding at tens of nanometers. Passing these
tests establishes numerical behavior under stated synthetic models, not hardware
calibration, filter observability, covariance consistency, latency or 500 m
experimental navigation accuracy. Covariance consistency cannot be tested until
the covariance/noise model is implemented.

### Results

On November 13, 2026, `python -B -m unittest discover -s tests -v` passed
**all 23 tests in 2.585 s**, with Python 3.14.7 and NumPy 2.5.4 on the current
Windows environment. No unresolved test failures remain. Initial absolute
test bounds were adjusted to account for measured RK4 truncation error and
rounding of million-meter ECEF coordinates; the coupled force and attitude
tests also require greater than 14-fold error reduction when halving step size
(fourth-order behavior), rather than relying on a single tolerance alone.

Remaining model limitations are the simplified gravity, interval-held IMU assumption, constant biases and
absent acquisition/time/noise/covariance models described above. Hardware mapping
and V5 firmware provenance from PROJECT_AUDIT.md remain unresolved.
