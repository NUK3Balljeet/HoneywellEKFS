# Stage 2: ECEF error dynamics and covariance propagation

Implemented and tested November 13, 2026. This stage adds a 15-dimensional
continuous linearization, explicitly configured process noise, matrix-exponential
discretization, and nominal/covariance prediction along the existing Stage 1
trajectory. No sensor calibration values are inferred from CSVs. No corrections,
satellite processing, magnetic updates, clock states or hardware integration are
implemented. All pre-existing files, including the Stage 1 source and tests,
are preserved; the new functionality is in additive modules.

## 1. State and physical assumptions

Nominal state remains `(r_e, v_e, q_eb, b_a, b_g)`, with 16 stored scalars.
Position and velocity are in rotating ECEF; velocity is `dr_e/dt`. `R=R(q_eb)`
actively rotates body vectors into ECEF. Hamilton quaternions use scalar-first
order. The navigation error is ordered

```text
delta_x = [delta_r_e, delta_v_e, delta_theta_b, delta_b_a, delta_b_g].
r_true = r + delta_r; v_true = v + delta_v
b_a_true = b_a + delta_b_a; b_g_true = b_g + delta_b_g
q_true = q ⊗ Exp(delta_theta_b)
R_true = R Exp([delta_theta_b]x).
```

Each group has three components. All additive errors are true minus nominal.
`[u]x v = u × v`; `Exp` uses a full rotation vector in radians. This is the
local/right error convention documented in Stage 1, consistent with the selected
conventions in [Solà's error-state reference](https://arxiv.org/abs/1711.02508).

As in Stage 1, Earth rotation `Omega=[0,0,omega]` is constant in ECEF, and
effective gravity is central gravitation plus centrifugal acceleration:

```text
g_eff(r) = -mu*r/||r||^3 - Omega × (Omega × r).
```

No J2, gravity anomalies, tides, polar motion, uncertain Earth constants,
scale-factor/misalignment errors, thermal model or correlated sensor noise is
included. Gravity is deterministic and position-dependent, not an additional
estimated state. The derivation applies specifically to this existing gravity
model. Changing the model requires changing and retesting its gradient.

## 2. Nonlinear dynamics and stochastic input definition

Define body specific force and inertial body rate after nominal bias removal:

```text
f = accelerometer_measurement - b_a
w = gyroscope_measurement - b_g
W = [Omega]x

r_dot = v
v_dot = R*f + g_eff(r) - 2*W*v
R_dot = R*[w]x - W*R
q_dot = (q⊗[0,w] - [0,Omega]⊗q)/2
b_a_dot = 0; b_g_dot = 0    (nominal means).
```

Accelerometer input is specific force in m/s², not gravity-subtracted linear
acceleration. Gyro input is body relative to inertial space in rad/s, not body
relative to ECEF. The stochastic measurement model is

```text
a_meas = f_true + b_a_true + n_a
gyro_meas = w_true + b_g_true + n_g
b_a_true_dot = w_ba
b_g_true_dot = w_bg.
```

Thus `f_true = f - delta_b_a - n_a` and
`w_true = w - delta_b_g - n_g`. Bias means stay constant in nominal prediction
while bias uncertainty grows. White noise is a continuous generalized process;
these expressions are interpreted as stochastic differential equations, not
finite-amplitude noise samples at an instant. At first order the error SDE is
linear with additive diffusion; higher-order multiplicative-noise drift terms
are outside this first-order ES-EKF model.

## 3. Derivation of every F block

Let `D = partial g_eff / partial r` and `A=[w]x`. To first order:

```text
delta_r_dot     = delta_v
delta_v_dot     = D*delta_r - 2*W*delta_v
                  - R*[f]x*delta_theta - R*delta_b_a - R*n_a
delta_theta_dot = -A*delta_theta - delta_b_g - n_g
delta_b_a_dot   = w_ba
delta_b_g_dot   = w_bg.
```

The complete 5-by-5 block matrix (every block is 3-by-3) is

```text
       dr      dv       dtheta     dba    dbg
F = [  0       I        0          0      0   ]
    [  D      -2W      -R[f]x     -R      0   ]
    [  0       0       -[w]x      0     -I   ]
    [  0       0        0          0      0   ]
    [  0       0        0          0      0   ].
```

The nonzero blocks arise as follows:

- `F_rv=I`: differentiation of the additive position error.
- `F_vr=D`: spatial variation of the complete effective gravity, including
  centrifugal acceleration exactly once.
- `F_vv=-2W`: the ECEF Coriolis acceleration.
- `F_vtheta=-R[f]x`: `R Exp([delta_theta]x) f` differs from `R f` by
  `R(delta_theta × f) = -R[f]x delta_theta`.
- `F_vba=-R`: a positive true accelerometer bias reduces true force inferred
  from a fixed measurement.
- `F_thetatheta=-[w]x`: rotation of the local error coordinates by the
  bias-corrected **inertial** body rate.
- `F_thetabg=-I`: the corresponding reduction in true body angular rate.
- All other blocks are zero for this state definition and constant-bias-mean
  model. Bias random walk is diffusion, not deterministic bias decay.

For `rho=||r||`, `u=r/rho`, differentiating gravity gives

```text
D = -(mu/rho^3)*(I - 3*u*u.T) - W*W.
```

The second term is positive outward in the equatorial plane. There is no
additional centrifugal term elsewhere in F. ECEF position-error coordinates do
not themselves acquire a transport-rate cross product beyond `dr_dot=dv`.

### Why Earth rotation cancels from the local attitude-error equation

For `E=R_nominal.T R_true`, use the exact nonlinear rotation equations:

```text
E_dot = (-[w]x R.T + R.T W) R_true
        + R.T (R_true [w_true]x - W R_true)
      = -[w]x E + E [w_true]x.
```

The two Earth-rate terms cancel. Substituting `E≈I+[delta_theta]x` gives the
attitude-error equation above. Using `-[w-R.T Omega]x` in this block would leave
an erroneous Earth-rate term. Earth rotation still affects R along the nominal
trajectory, the velocity Coriolis block and the gravity gradient. Tests amplify
Earth rate to expose sign/cancellation errors and also check finite differences
of the actual Stage 1 nonlinear propagator.

## 4. G, Qc and explicit noise units

With noise ordered `eta=[n_a,n_g,w_ba,w_bg]` (12 components),

```text
delta_x_dot = F delta_x + G eta

G = [ 0    0    0    0 ]
    [-R    0    0    0 ]
    [ 0   -I    0    0 ]
    [ 0    0    I    0 ]
    [ 0    0    0    I ].
```

Sensor noise enters with minus signs under the selected measurement/error
convention. Random walks of the true biases enter positively. Each source and
each body axis is independent in the configuration supported here:

```text
E[eta(t) eta(t').T] = Qc delta(t-t')
Qc = diag(sigma_a^2[3], sigma_g^2[3], sigma_ba^2[3], sigma_bg^2[3]).
```

| Source | Exact API unit string for amplitude | Equivalent amplitude units | Qc diagonal units |
|---|---|---|---|
| Accelerometer measurement | `m/s^2/sqrt(Hz)` | m/s^(3/2) | m²/s³ |
| Gyroscope measurement | `rad/s/sqrt(Hz)` | rad/s^(1/2) | rad²/s |
| Accelerometer bias RW | `m/s^2/sqrt(s)` | m/s^(5/2) | m²/s⁵ |
| Gyroscope bias RW | `rad/s/sqrt(s)` | rad/s^(3/2) | rad²/s³ |

`NoiseDensity` accepts a scalar (isotropic) or three amplitudes in body-axis
order. `ProcessNoise` requires all four explicitly unit-tagged sources; there
are **no default sensor amplitudes**. Explicit zeros are allowed. Unsupported
units, mismatched source units, negative/nonfinite values, incorrect shapes and
nonrepresentable squares raise. No implicit degrees/radians, g/SI or hours/seconds
conversion is performed. Values already mislabeled as SI cannot be detected;
users must establish calibration and conversion provenance.

The definitive amplitude convention is the delta-covariance equation above:
an integrated source over h has covariance `sigma² h`, and an interval-averaged
white sensor sample has covariance `sigma²/h`. Per-sample SD must not be supplied
as density. Manufacturer one-sided/two-sided spectral conventions may introduce
a factor of two and must be converted to this convention explicitly; the
`sqrt(Hz)` label alone is not evidence of that conversion. Bias RW amplitudes
describe changes in bias per square root of elapsed seconds, not sensor
measurement density. No unverified CSV statistic or sensor specification is
used in production code. All nonzero values in tests are synthetic fixtures.

## 5. Phi, Qd and covariance propagation

For a frozen linearization over h, with `L=G Qc G.T`,

```text
Phi = exp(F*h)
Qd  = integral_0^h exp(F*s) L exp(F.T*s) ds
P_next = Phi P Phi.T + Qd.
```

`covariance.discretize` evaluates the Van Loan block exponential:

```text
exp(h * [ F    L  ]) = [ Phi    B ]
        [ 0   -F.T]     [ 0      C ]
Qd = B Phi.T.
```

It uses [SciPy's `scipy.linalg.expm`](https://docs.scipy.org/doc/scipy/reference/generated/scipy.linalg.expm.html),
not a first-order `I+Fh` approximation. The implementation supports a general
n-state F and n-by-m G for analytical tests; the navigation model is n=15, m=12,
so the Van Loan matrix is 30-by-30. Frozen-coefficient discretization is exact
apart from floating-point matrix-exponential error. Do not confuse this with an
exact solution of the time-varying nonlinear trajectory.

`predict_with_covariance` follows the held-input Stage 1 nominal dynamics:

1. Validate dt and covariance. Use Stage 1's equal partition
   `count=ceil(dt/max_step_s)`, `h=dt/count`.
2. From each substep's initial state, use Stage 1 RK4 to evaluate a nominal
   midpoint. Recompute F/G there, including gravity gradient, R, force and rate.
3. Freeze those coefficients for that h and evaluate Van Loan.
4. Advance the nominal endpoint using Stage 1 RK4 over the same h.
5. Compose `Phi_total_new=Phi_step Phi_total` and
   `Q_total_new=Phi_step Q_total Phi_step.T+Q_step`.
6. Return the nominal endpoint, aggregate Phi/Qd and
   `P_end=Phi_total P_start Phi_total.T+Q_total`.

Nominal integration retains fourth-order RK4 accuracy for the held input.
Midpoint-frozen **time-varying covariance** integration is second order; tests
require approximately fourfold error reduction when halving the maximum step.
The aggregate Qd includes all intermediate cross-covariance transport, not just
the last substep's noise. Bias covariance couples into velocity/attitude and
position uncertainty even though nominal biases stay constant.

Default maximum internal step is 0.01 s and maximum accepted call interval is
1 s, matching Stage 1. dt must be finite and strictly positive. Limits are
configurable numerical/gap guards, not verified hardware specifications.
Generic `discretize` checks positive dt but does not impose the navigation gap
limit. Extreme/overflowing dynamics fail rather than being repaired. A changed
call partition can yield small second-order covariance differences, including
when floating-point division makes `ceil(0.07/0.01)` equal 8. Identical substep
replay agrees to roundoff. Substeps never recover missing IMU information.

## 6. Symmetry, PSD and failure policy

`checked_covariance` checks dimensions and finiteness before processing input P,
Qc, Qd and output covariances. It applies a diagonal congruence scaling with
`s_i=sqrt(max_j |P_ij|)` (zero rows use scale 1). Symmetry and eigenvalue tests
use `S^-1 P S^-1`, reducing the chance that a large position variance masks a
negative gyro-bias variance. This scaling does not change mathematical inertia
(counts of positive/zero/negative eigenvalues). It is a numerical check, not a
change of the returned covariance units.

The default tolerance is `1e-10 * max(1, ||scaled_matrix||_2)`. Greater symmetry
defect or a minimum eigenvalue below the negative tolerance raises `ValueError`.
Matrices within the symmetry tolerance are averaged with their transpose. A
negative scaled eigenvalue within tolerance emits `RuntimeWarning` and remains
unclipped. Singular and all-zero PSD matrices are legitimate; there is no
Cholesky requirement, artificial diagonal jitter, eigenvalue clipping or silent
repair. Arithmetic overflow/invalid products fail. This tolerance is a numerical
policy, not a statistical confidence bound; severely ill-conditioned covariance
models still require review.

The test suite intentionally produces rank-deficient Qd (15 state dimensions,
12 instantaneous driving sources and F=0). Floating-point arithmetic produced
scaled minimum eigenvalues about −3.3e−16 and −8.8e−16 in that case. These are
reported as warnings rather than hidden. Separate tests prove that substantial
negative modes and asymmetric inputs are rejected, even across radically
different variances, and that warned tiny negative modes are not clipped.

## 7. Files, dependencies and use

New files:

- `src/honeywell_nav/error_dynamics.py`: skew, analytic gravity gradient and F/G.
- `src/honeywell_nav/process_noise.py`: unit-tagged amplitudes and Qc.
- `src/honeywell_nav/covariance.py`: validation, Van Loan, propagation and
  combined nominal/covariance prediction.
- `tests/test_error_dynamics.py`: 20 new tests, including independent synthetic
  nonlinear stochastic trials.
- `requirements-covariance.txt`: additive NumPy/SciPy requirements.
- `ERROR_DYNAMICS.md`: this document.

The original `pyproject.toml`, package exports, Stage 1 sources, tests and docs
remain unchanged. Covariance functionality is imported explicitly from its new
module so basic Stage 1 use does not require SciPy. To use the package:

```powershell
python -m pip install -e .
python -m pip install -r requirements-covariance.txt
python -B -m unittest discover -s tests -v
```

For a fresh checkout the tests add `src` to their Python path, so the editable
install is optional for running tests. Requirements specify compatibility ranges,
not a reproducibility lock. For the actual run here SciPy 1.18.1 was installed
into `%TEMP%\honeywell-stage2-python-deps` to avoid changing the shared Python
installation, and that directory was added to PYTHONPATH:

```powershell
$env:PYTHONPATH="$env:TEMP\honeywell-stage2-python-deps"
python -B -m unittest discover -s tests -v
```

The Codex sandbox could not read that temporary dependency installation, so the
test command ran with the approved dependency access. Python was 3.14.7 and
NumPy 2.5.4. No existing project file was changed to accommodate the environment.

Example API use (assuming an existing `state`, `imu`, and 15-by-15 `P`):

```python
from honeywell_nav.process_noise import (
    NoiseDensity, ProcessNoise, ACCEL_UNIT, GYRO_UNIT,
    ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT,
)
from honeywell_nav.covariance import predict_with_covariance

# Explicit ZERO sources illustrate the API only. Supply independently validated
# SI amplitudes for meaningful stochastic predictions; zeros are not hardware specs.
noise = ProcessNoise(
    NoiseDensity(0.0, ACCEL_UNIT), NoiseDensity(0.0, GYRO_UNIT),
    NoiseDensity(0.0, ACCEL_BIAS_UNIT), NoiseDensity(0.0, GYRO_BIAS_UNIT),
)
result = predict_with_covariance(state, P, imu, 0.02, noise)
next_state, next_P = result.state, result.covariance
# result.phi and result.qd map the entire 0.02-second call.
```

## 8. Verification results

The full suite passed **43 tests in 15.935 seconds**: all 23 unchanged Stage 1
tests plus 20 Stage 2 tests. There are no unresolved test failures. Coverage:

| Check | Evidence |
|---|---|
| Complete continuous F | Central differences of all 15 nonlinear error directions at three perturbation scales; nontrivial pose/bias and amplified Earth rate. |
| Complete continuous G | All 12 noise directions, three amplitudes, independently evaluated nonlinear error dynamics. |
| Gravity gradient | Three finite-difference spatial step sizes, including centrifugal derivative. |
| Discrete transition | All columns checked against right-manifold perturbations propagated through the actual Stage 1 nonlinear RK4 predictor. |
| Earth-rate convention | Explicit cancellation check for local attitude block; Coriolis block and bias signs checked. |
| Van Loan | Independent 32-node Gauss–Legendre integration using a Taylor-series exponential; analytical integrated-Wiener solution; small-dt limit and F=0. |
| Uncertainty growth | Position variance `sigma_a²*t³/3`, position/velocity covariance `sigma_a²*t²/2`, velocity variance `sigma_a²*t`; bias variance `sigma_b²*t`; coupled bias cross terms and position `sigma_ba²*t⁵/20`. |
| Deterministic limit | Qc=0 gives Qd=0 exactly and P transport by Phi; zero P/noise remains zero; nominal endpoint equals Stage 1. |
| Variable dt | Frozen-coefficient semigroup over irregular intervals; identical-substep replay and changed call partitions; second-order time-varying covariance refinement. |
| Numerical validity | Symmetry, PSD, singular matrices, mixed-scale bad covariance, nonmutation, tiny-negative warning/no clipping, malformed/nonfinite/negative noise, unit errors and invalid time/step inputs. |
| Stochastic consistency | Two independently generated 6,000-trial nonlinear ensembles, distinct seeds and truth timesteps; NEES, whitened variances/off-diagonal covariance, means and coverage. |

### Independent nonlinear Monte Carlo experiment

The ensemble simulator does not sample Qd or call production F/G/Phi. It uses
rotation matrices with its own Rodrigues formula, independent Gaussian sensor
increments scaled by `sqrt(dt)`, independent bias-walk increments, analytical
central/centrifugal gravity and a separate stochastic time integrator. Position
and velocity share each interval's acceleration increment; gyro noise perturbs
body rotation and thus force direction. Error is evaluated against a separate
noiseless trajectory from that simulator, with local SO(3) attitude error. This
avoids deterministic integration mismatch masquerading as stochastic error.
The separate Stage 1 trajectory/transition tests check deterministic compatibility.

The scenario lasts 0.3 s at a nontrivial terrestrial pose, with nonzero velocity,
force and gyro rate and actual default Earth rotation. Initial error/P is zero.
Synthetic isotropic amplitudes are 0.03 m/s²/sqrt(Hz), 0.001 rad/s/sqrt(Hz),
0.004 m/s²/sqrt(s), and 0.0002 rad/s/sqrt(s), respectively. These are test
parameters only. Nominal/covariance maximum step is 0.002 s. Each trial has
15-dimensional endpoint error. With 6,000 independent trials the 99.9% confidence
interval for mean NEES under the linear-Gaussian null is
`chi2_ppf([0.0005,0.9995],90000)/6000 = [14.768416,15.233768]`.

| Seed | Truth dt (s) | Trials | Mean NEES | Fraction inside 95% ellipsoid | Largest whitened variance defect | Largest absolute whitened off-diagonal covariance |
|---|---:|---:|---:|---:|---:|---:|
| 2101 | 0.002 | 6000 | 14.976680 | 0.9505 | 0.03313 | 0.03129 |
| 2102 | 0.001 | 6000 | 15.050214 | 0.9478 | 0.01713 | 0.03297 |

Both ensembles satisfy the selected NEES bounds, per-coordinate whitened mean,
variance/off-diagonal checks, and coverage bounds. Distinct seeds at two truth
steps provide a discretization-sensitivity check, not a formal stochastic
convergence study. Finite-noise SO(3) dynamics are nonlinear; chi-square tests
are justified here as a small-error approximation. This is evidence of covariance
agreement **for these short synthetic cases**, not a universal consistency proof.

During development, the G test's independent reference was regrouped to subtract
common gravity terms before adding tiny perturbations, avoiding cancellation
under artificially amplified Earth rotation. Variable-partition tolerances
account for the existing Stage 1 ceil partition and the documented second-order
covariance approximation; identical partitions are checked separately at
roundoff precision. Production Jacobian signs were not adjusted to fit data.

## 9. Remaining limitations

- First-order, small-error Gaussian covariance propagation only; no measurement
  correction/injection/reset, observability proof or bounded navigation error.
- The same simplified gravity, constant Earth rate, bias means and held IMU
  assumptions as Stage 1. No clock, scale-factor, alignment or thermal states.
- Noise amplitudes need independent calibration. Unit tags do not validate
  numerical provenance, PSD convention or real sampling/filter bandwidth.
- Tests cover independent white body-axis sources and Brownian bias drift,
  not correlated colored noise, vibration aliasing, missing measurements,
  temperature transients, saturation or fused BNO data correlations.
- The Monte Carlo experiment is short and begins with zero initial error.
  Large initial errors, long trajectories, severe ill-conditioning and other
  dynamics require additional independent ensembles and linearization studies.
- Frozen midpoint F/G has second-order global accuracy; smaller numerical steps
  cannot recover dynamics absent from input samples. There is no clock mapping,
  timestamp repair or asynchronous measurement machinery.
- Matrix exponentials, eigenvalue checks and midpoint state evaluations have
  not been profiled on target flight hardware. No <200 ms deadline claim is made.
- Original hardware/firmware/calibration gaps remain unresolved. No experimental
  navigation accuracy or experimental covariance consistency is demonstrated.
