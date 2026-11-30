# Stage 5: ECEF satellite Doppler and receiver frequency states

Implemented November 14, 2026. This stage adds receiver fractional frequency
offset/drift, a multi-carrier ECEF Doppler model, analytic lever-arm Jacobians,
persistent transmitter-frequency uncertainty, synthetic carrier/orbit scenarios
and local observability diagnostics. It contains **no SDR acquisition, real
carrier-frequency catalog, TLE parsing or SGP4 integration**.

## 1. State extension and compatibility

The original `NominalState` (16 scalars) and `NavigationError` (15 components)
remain valid. New frozen subclasses in `state.py` are:

```text
OscillatorState = [r_e(3), v_e(3), q_eb(wxyz,4), b_a(3), b_g(3), y_rx, d_rx]
                  18 nominal scalars
OscillatorError = [dr_e(3), dv_e(3), dtheta_b(3), dba(3), dbg(3), dy_rx, dd_rx]
                  17 error components
```

`y_rx` is fractional receiver frequency error (dimensionless), with the sign
defined by the measurement equation below; `d_rx=dy_rx/dt` has units s^-1. This
is **not** receiver time offset, oscillator phase, or GNSS pseudorange clock
bias. A transmitter/measurement epoch uncertainty is a separate problem and is
not solved by adding these two states.

Use `OscillatorState.from_navigation(old_state, frequency_offset,
frequency_drift)` for explicit initialization. As before, position and velocity
are ECEF, velocity means derivative in rotating ECEF, biases are in body axes,
and unit Hamilton quaternions actively rotate body to ECEF. The attitude error
remains right-multiplicative: `q_true=q_nominal ⊗ Exp(dtheta_b)`.

Shared prediction, F/G, covariance propagation, correction, injection and reset
now select dimension 15 or 17 from the state type. Covariance shape and H width
must agree; inconsistent combinations raise. No navigation or oscillator states
are dropped during a correction. Stage 1–4 public behavior/tests are retained.

`MeasurementPrediction` accepts m-by-15 or m-by-17 H. Existing magnetic and
barometric model APIs still return 15-column navigation Jacobians. For generic
Stage 3 updates on an oscillator state, explicitly use
`oscillator.lift_prediction(prediction)` or `lift_model(model)`, which appends
two zero clock-sensitivity columns. A mismatched 15-column H is not silently
accepted by the 17-state correction engine. The barometer tracker performs this
explicit zero extension internally because its model has no clock sensitivity.

## 2. Receiver oscillator dynamics and noise

Chosen stochastic model:

```text
dy_rx = d_rx dt + sigma_y dW_y
dd_rx = sigma_d dW_d
```

The two Brownian sources are independent of one another and of IMU/bias noise.
Nominal prediction has `y_next=y+d*dt`, `d_next=d`. The continuous F/G extension
is block-diagonal with respect to the previous navigation dynamics:

```text
F_clock = [[0,1], [0,0]]
F17 = block_diag(F15, F_clock)       G17 = block_diag(G15, I2)
Qc14 = diag(Qc_IMU_12, sigma_y², sigma_d²).
```

There is no deterministic feedback from the receiver oscillator into inertial
mechanization. Measurement corrections can create navigation/clock covariance,
which prediction and reset retain.

`FrequencyNoise` requires a navigation `ProcessNoise` and explicit amplitudes:

| Parameter | Units | Exact unit tag |
|---|---|---|
| offset random-walk amplitude sigma_y | s^-1/2 | `1/sqrt(s)` |
| drift random-walk amplitude sigma_d | s^-3/2 | `1/s/sqrt(s)` |

The convention is `E[w(t)w(t').T]=Qc delta(t-t')`; amplitudes are not sample
standard deviations. Negative/nonfinite/nonrepresentable values and mismatched
units raise. Explicit zeros are allowed. There are no receiver stability or
noise defaults in this class. The model must eventually be selected from
independent oscillator/reference characterization; it is not a claim about
Allan deviation, colored clock noise, oscillator aging or the existing hardware.

Van Loan propagation uses the full 17-state F (34-by-34 exponential). Its clock
subblock has the analytical solution

```text
Phi_clock = [1 dt; 0 1]
Qd_clock = [sigma_y² dt + sigma_d² dt³/3,  sigma_d² dt²/2]
           [sigma_d² dt²/2,                sigma_d² dt  ].
```

The existing variable-dt/gap policy remains: finite positive dt, default 1 s
maximum call interval, default 0.01 s internal steps; RK4 nominal and midpoint
frozen-coefficient covariance integration. These are numerical choices, not
verified sensor/clock rates.

## 3. Measurement definition and required satellite metadata

For satellite/channel i, the supplied signed observable is received carrier
minus the specified nominal carrier after accounting for receiver tuning/channel
commands. It is in Hz, not radians/s, range rate, or ambiguous IQ FFT-bin index:

```text
d_i = r_sat_i - r_antenna
rho_i = ||d_i||
u_i = d_i/rho_i
w_i = v_sat_i - v_antenna

h_i = -(f0_i/c) u_i.T w_i + f0_i (y_tx_i - y_rx)
z_i = h_i + measurement_noise_i.
```

Closing motion produces positive Doppler. This convention must be validated
against a real SDR's mixer/estimator sign rather than guessed. c is exactly
299792458 m/s in SI; see [BIPM defining constants](https://www.bipm.org/en/measurement-units/si-defining-constants).

`SatelliteState` requires satellite ID, constellation label, ECEF position (m),
ECEF velocity (m/s), carrier f0 (positive Hz), nominal transmitter fractional
offset, transmitter uncertainty key, timestamp and provenance. There are no
default Iridium/ORBCOMM frequencies or assumptions that constellation membership
identifies a particular emitter. Position/velocity must be in the same ECEF
frame and at the same supplied epoch as receiver observations. The timestamp
must already share the navigation clock/epoch. Inputs are explicit and finite;
metadata describes a verification claim, not proof of actual signal association.

One receiver oscillator state is shared across all carrier frequencies. Its Hz
contribution scales with each f0. That is valid only for hardware/carrier paths
sharing the modeled reference. Independent SDR LOs need additional states or
external calibration. Receiver tuning, sample-rate error, transmitter frequency
assignment and nominal carrier identity are not interchangeable nuisance terms.
In particular, sample-rate error can introduce effects beyond a common additive
fractional-frequency term; see the primary study
[Effect of Sampling Rate Error on GNSS Velocity and Clock Drift Estimation](https://www.ion.org/publications/abstract.cfm?articleID=102652).

## 4. Antenna lever arm and rotational velocity

Let l_b be the independently measured IMU-origin-to-antenna lever arm in body
meters. R is body-to-ECEF, Omega is Earth rotation in ECEF, and
`w_ib = gyro_measurement - b_g` is the inertial body rate in rad/s:

```text
t = R l_b
r_a = r_e + t
v_a = v_e + R (w_ib × l_b) - Omega × t
    = v_e + R ((w_ib - R.T Omega) × l_b).
```

The last term is essential: an Earth-fixed body with gyro input `R.T Omega`
has zero rotational antenna velocity. Using inertial gyro rate directly as
body/ECEF rate gives a spurious term. Tests cover both stationary Earth-fixed
and deliberately rotating bodies, including amplified Earth rotation.

The rate supplied to a Doppler model is the gyro **measurement**, including the
bias currently represented by the state; the model subtracts b_g. For nonzero
lever arm, a rate and explicit rate sample covariance are mandatory. No rate is
needed when l_b is exactly zero, and all corresponding terms vanish.

## 5. Analytical Doppler Jacobians

Define row vectors and lever-arm derivatives

```text
k = f0/c
A = k w_i.T (I-u_i u_i.T)/rho_i       # dh/dr_a, Hz/m
B = k u_i.T                          # dh/dv_a, Hz/(m/s)
L = -R [l_b]x                        # dr_a/dtheta_b
V = -R [w_ib × l_b]x + [Omega]x R [l_b]x
                                      # dv_a/dtheta_b
E = R [l_b]x                         # dv_a/db_g.
```

Then, in the existing navigation/error ordering,

```text
H_i = [ A, B, A L + B V, 0_1x3, B E, -f0, 0 ].
```

The accelerometer-bias derivative is zero instantaneously. Attitude and gyro
bias matter through a nonzero lever arm; with zero lever arm those instantaneous
columns vanish. Drift has zero instantaneous derivative because z observes y,
not dy/dt; drift becomes constrained through time propagation of y. A transmitter
fractional-offset error has derivative `+f0`. Different carrier frequencies
scale these sensitivities, not separate receiver clocks.

The code numerically checks **all 17 columns** at three step sizes, perturbing
quaternions on their right manifold. Tests include nonzero lever arm, attitude,
velocity, gyro bias and amplified Earth rotation. Sign tests use independent
closed-form approaching/receding examples.

### Gyro uncertainty in rotational antenna velocity

Derivative with respect to the supplied gyro sample is `D_rate = -B E`. A
separate independent rate covariance gives

```text
R_rate = D_rate Q_gyro_sample D_rate.T.
```

This is a **full multi-satellite covariance** because the same rate sample is
used for every row. Q_gyro_sample is rad²/s², not a continuous noise density.
If the same noisy sample was used in IMU propagation, its error is correlated
with the state error and the ordinary independent-R correction is insufficient.
Nonzero lever-arm rate noise is therefore rejected unless the caller explicitly
asserts `gyro_noise_independent=True`. That assertion must be justified by the
actual rate estimator/data path. Zero covariance is permissible for an exact
synthetic rate, not evidence of a perfect real gyro. General process/measurement
noise cross-correlation is a remaining limitation.

## 6. Correction and persistent frequency uncertainty

Known/fixed transmitters with negligible verified uncertainty can use the
existing Stage 3 `CorrectionEngine` directly with `DopplerModel.predict`, and
then transport the existing barometer cross covariance via its standard hook.
Tests prove that this update agrees with the transmitter-zero-variance Schmidt
path. No uncertainty is implicitly set to zero in the transmitter tracker API.

For uncertain transmitters, `DopplerTracker` attaches an explicit covariance
block to the **existing** barometer tracker. Nuisance variables are

```text
eta = [reference_pressure_error_Pa, barometric_bias_error_m,
       transmitter_fractional_errors_1 ... J].
```

Each declared transmitter key can represent an individual satellite/channel or
a genuinely shared reference group; grouping is a physical assumption that
requires evidence. A supplied J-by-J covariance can include transmitter
correlations. All transmitter means are in the supplied satellite predictions;
their errors remain fixed, zero-mean uncertain nuisances over the experiment.
They are not re-drawn or added as independent R at every measurement. Fixed
transmitter means/covariance must remain defined consistently for the run.
Transmitter drift/aging noise is not yet modeled.

With n=17, C=Cov(delta_x,eta), Sigma=Cov(eta),

```text
P_joint = [ P    C     ]       # dimension 19+J, not just 17
          [ C.T  Sigma ]
H_joint = [ H_navigation  H_nuisance ]
H_nuisance[:,0:2] = 0          # instantaneous Doppler has no pressure/bias term
H_nuisance[i,tx_key_i] = f0_i
S = H_joint P_joint H_joint.T + R_carrier + R_rate
K_nav = P_joint[0:17,:] H_joint.T S^-1
K_joint = [K_nav; zeros].
```

Stable diagonally scaled Cholesky solves compute the vector gain and NIS;
singular/nonpositive/ill-conditioned S is rejected. Joint covariance undergoes
Joseph update and `diag(J_reset_17,I_nuisance)` congruence. Nuisance means and
Sigma are held (Schmidt); navigation means and C change. The result uses the
existing `Correction` data contract and the same `inject_error`/`reset_jacobian`
operations as the ordinary engine. It does not apply an independent-R 17D
Joseph formula while silently dropping correlated nuisances.

This is a conservative nuisance filter, not a claim that transmitter errors
are observable/estimated. Finite transmitter priors are required. A completely
unknown/unbounded transmitter error cannot honestly be represented by an
infinite covariance or by setting its variance to zero. The measurement-only
observability checks below expose the missing gauge; prior-constrained output
must not be advertised as a uniquely determined Doppler solution.

## 7. Preserving the Stage 4 barometer covariance

Stage 4 previously had 15 navigation errors plus two barometric nuisances, i.e.
an internal 17-by-17 joint matrix. Stage 5's **navigation** error is now 17; the
joint barometric matrix alone is 19-by-19, and transmitter blocks enlarge it.
Confusing those two meanings of 17 would discard real cross-covariance.

For a running Stage 4 tracker:

```python
augmented_state = OscillatorState.from_navigation(old_state, initial_y, initial_d)
P17 = barometer_tracker.extend_receiver_clock(clock_prior_2x2)
doppler_tracker = DopplerTracker(
    barometer_tracker, transmitter_keys, transmitter_covariance,
)
```

`extend_receiver_clock` preserves old P, C, Sigma, epoch and observation IDs,
appending an explicitly independent clock prior and zero initial clock/nuisance
cross terms. A correlated initial clock prior requires a separately derived
initialization; this convenience migration does not support it. Attaching the
transmitter bank preserves all old blocks and adds an independent prior relative
to them; correlations **within** the transmitter block are supported. A second
bank attachment is rejected so callers cannot accidentally reset frequency
uncertainty each epoch.

After every augmented IMU prediction, call the existing
`barometer_tracker.transport_prediction(prediction,dt)`; it transports **all**
C rows/columns with Phi. For ordinary independent-noise magnetic/other updates,
pass the 17-column H and actual R to
`transport_navigation_correction(result,H_prior,R)`. Its cross transport is
`C_new = J_reset (I-KH) C`. DopplerTracker and the tracker's own barometer update
already update the full joint matrix; do not call that hook a second time.

Tests start with a nonzero reference-pressure/navigation cross covariance,
migrate the run, apply Doppler, verify its exact transformed pressure cross
block (including new clock correlations), and then successfully apply another
barometer update. Reconstructing a tracker from only returned P would lose C;
retain the same tracker throughout the run. Initial independence assumptions
and all Stage 4 timing/transport requirements still apply.

## 8. Observation batches, missing links and identity

`prepare_batch(satellites, acquisitions, values_hz, covariance_hz2, unit="Hz")`
accepts independent acquisition metadata for each carrier integration. It drops
missing/nonfinite, explicitly invalid or nonfresh rows, retains the corresponding
full covariance submatrix, and returns a `DopplerBatch`. If all links are absent,
it returns None and the update is a no-op. Remaining rows must be synchronous
with the supplied satellite epochs. A real carrier measurement should be
timestamped at a validated effective epoch, normally its integration midpoint;
long-window averaging is not implemented in this instantaneous model.

DopplerTracker records **individual carrier acquisition IDs**, not just a batch
ID. Any overlap with previous processed carriers rejects the entire vector as
a duplicate; rearranging a vector or changing its subset cannot fuse a cached
carrier twice. Gate rejections consume their carrier IDs. An overlapping rejected
batch does not consume unrelated new carriers, which can be explicitly rebuilt
into a fresh-only batch. Missing rows are not fabricated measurements.

Measurement validity/epoch mismatches are no-ops; structural model/covariance
errors raise without committing an update. Raw measurement covariance can be
correlated across carriers. The model must use the exact selected satellite
objects/order of its batch, preventing accidental H/z row misassociation.
Association correctness and clock alignment still require upstream evidence.

## 9. Synthetic data and experiments

`synthetic_doppler.CircularSatellite` supplies ideal central-gravity circular
inertial trajectories converted to ECEF with the Earth-rate velocity term.
Finite differences of ECEF position verify velocity. This is a synthetic orbit
generator only, not an ephemeris predictor for actual spacecraft.

`simulate_epoch` computes carrier truth independently of production Doppler
prediction, using a separate SciPy rotation path for antenna geometry. It adds
correlated Gaussian carrier noise, supplied persistent transmitter errors,
Bernoulli dropouts and a configurable spherical-Earth elevation mask.
Receiver truth includes explicit fractional offset/drift. Transmitter errors
are drawn once per synthetic run and retained. `oscillator_truth_step` also
supports the chosen receiver diffusions using independent Brownian increments
and a Brownian-bridge term, rather than sampling production Qd. A 4,000-draw
clock covariance test compares that truth to the analytical clock diffusion.

All synthetic carrier frequencies, noise amplitudes and priors are fixtures.
The tests use two arbitrary constellation labels and different carriers; none
is a verified Iridium/ORBCOMM frequency or stability specification.

Two end-to-end tests simulate 30 epochs over 6 s with dt=0.15/0.25/0.20 s,
eight above-horizon circular satellite trajectories, 20% independent link
dropout probability and 0.1 Hz carrier-noise SD. Actual persistent transmitter
errors have synthetic SD 3e-10 with matching nuisance priors. Receiver truth
starts at y=2e-7, d=3e-9 s^-1, while the estimate starts at zero. IMU inputs
are exact synthetic inverse dynamics; Doppler is noisy. Initial velocity error
is approximately 0.7874 m/s, and initial vertical error is 0.5 m. Pressure
reference variance is 25 Pa² and pressure updates are interleaved with IMU and
Doppler. True state values generate the synthetic IMU/carrier/pressure inputs
and score errors; they are not passed as direct position/velocity/clock updates.

| Seeded scenario | Accepted epochs | Dropped links / 240 | Final velocity error (m/s) | Absolute y error | Absolute d error (s^-1) | Final position error (m) |
|---|---:|---:|---:|---:|---:|---:|
| Stationary | 30/30 | 46 | 0.074087 | 2.50842e-10 | 2.80780e-12 | 1.020902 |
| Moving, ECEF v=(12,-3,1) m/s | 30/30 | 53 | 0.071605 | 1.95973e-10 | 4.15455e-12 | 1.874676 |

These are short seeded software regressions with exact synthetic orbit/IMU
models, an informative initial prior and barometric aiding. They are **not**
experimental accuracy, a 500 m performance demonstration, position convergence
from an unknown region, or an ensemble navigation consistency result. Poorer
geometry/prior/model error can behave very differently.

## 10. Observability and ambiguity

`observability.analyze` computes a local finite-horizon matrix

```text
O = stack_k( R_k^-1/2 H_k Phi(k,0) diag(state_scales) ).
```

State scales are mandatory finite positive SI magnitudes; SVD reports singular
values, rank and right nullspace at an explicit relative threshold. Measurement
covariances must be positive definite for whitening. The transitions map the
same initial error to each measurement epoch. Priors are not inserted into this
measurement-only calculation. It diagnoses a particular linearization, not
global/nonlinear identifiability or guaranteed practical accuracy.

Important structural results:

- Each instantaneous Doppler is one scalar. With zero lever arm, instantaneous
  attitude/accelerometer-bias/gyro-bias and receiver drift columns are zero.
- Receiver velocity and common frequency offset are coupled through
  `(f0/c) u.T delta_v - f0 delta_y`. Diverse LOS geometry is needed to separate
  them. The tested eight-satellite velocity/offset submatrix has scaled rank 4/4.
- Position enters through LOS change, with sensitivity proportional to transverse
  relative velocity/range. It is often much weaker than velocity/frequency;
  satellite motion over time and good initialization matter.
- Drift is absent instantaneously, but `y(t)=y0+d0*t` makes offset/drift separable
  over multiple epochs if the remaining geometry/frequency terms are constrained.
  The isolated temporal clock test has rank 2.
- With free transmitter offsets, `delta_y_rx=a` and **every**
  `delta_y_tx_i=a` leave every measurement unchanged. This exact common-frequency
  gauge persists across time. Different f0 values do not break it. If a free
  offset is allowed for every satellite at one epoch, transmitter errors can
  absorb every Doppler residual and destroy an ordinary instantaneous solution.
  Free transmitter drifts would introduce further temporal ambiguities.
- Finite transmitter priors and other aiding constrain these gauges externally;
  a small posterior covariance is then partly prior-driven evidence, not
  proof that Doppler alone determined the state.

The tested instantaneous navigation-plus-eight-transmitter Jacobian has rank
8/25. Its explicit common-frequency null vector is numerically verified. Over
6 s of stationary synthetic motion, using full propagated 17-state INS error
dynamics, the local known-transmitter matrix has rank **13/17** at relative
threshold 1e-7. Adding eight free persistent transmitter columns yields rank
**20/25**, still with the verified gauge. These ranks count different state
spaces and must not be interpreted as extra navigation information from adding
unknown transmitters.

For that calculation scales are position 1000 m, velocity 10 m/s, attitude
0.1 rad, accelerometer bias 0.01 m/s², gyro bias 0.001 rad/s, y=1e-6,
d=1e-8 s^-1; transmitter scales are 1e-6. Carrier covariance is 0.01 Hz² per row.
Known-transmitter singular values are approximately

```text
9.626e4, 2.269e3, 2.012e3, 1.660e3, 6.209e2, 3.101e2,
2.474e2, 1.826e2, 1.459e2, 8.590, 2.424, 1.979, 0.4754,
5.128e-5, 7.554e-14, 2.832e-15, 1.316e-15.
```

There are weak/unobservable directions on this horizon. Extending a stationary
simulation until it looks smooth is not an observability proof. Maneuvers,
longer geometries and actual carrier/clock uncertainties require further
singular-vector, initialization and independent-truth studies.

## 11. Python API and integration sequence

New modules are `oscillator.py`, `doppler.py`, `synthetic_doppler.py` and
`observability.py`; `tests/test_doppler.py` exercises the new behavior. Necessary
dimension-aware extensions are in the existing `state.py`, `ins.py`,
`error_dynamics.py`, `covariance.py`, `measurement_update.py` and Stage 4
`sensor_measurements/barometric.py`. The original 85 tests and all recorded
datasets/sketches/dashboards are retained. No new dependency beyond existing
NumPy/SciPy is introduced. New classes are imported from their modules explicitly.

Typical order after one-time clock/transmitter initialization:

```python
prediction = predict_with_covariance(state, P, imu, dt, frequency_noise)
barometer_tracker.transport_prediction(prediction, dt)
state, P = prediction.state, prediction.covariance

# Upstream supplies timestamped/identified carrier observations and satellite
# ECEF states. prepare_batch removes absent/nonfresh links, preserving R rows.
batch = prepare_batch(satellites, acquisitions, values_Hz, R_Hz2, unit="Hz")
model = None if batch is None else DopplerModel(
    batch.satellites, timestamp_s=t, lever_arm_b_m=verified_lever_arm,
    gyro_measurement_b_radps=rate, gyro_covariance_rad2ps2=rate_covariance,
    gyro_noise_independent=independent_rate_estimate,
)
result = doppler_tracker.update(state, P, batch, model, state_time_s=t)
state, P = result.state, result.covariance
# No extra transport_navigation_correction: DopplerTracker already did it.

# A subsequent barometer_tracker.update(...) keeps and uses the same joint C.
# Magnetic updates use lift_model(...) plus the ordinary external-correction hook.
```

Do not recreate a bank each epoch, discard the tracker after extracting P,
reuse an integrated carrier sample under a new acquisition ID, or combine
unmodeled independent receiver references into one y_rx state. Transmitter
associations and frequency provenance are required for real observations.

## 12. Tests and results

New checks cover state/error round trips, additive frequency injection and
attitude/clock covariance reset; exact clock Phi/Qd; independent clock stochastic
sampling; invalid noise units/nonfinite values/dt; legacy model lifting;
approach/recede and clock signs; all 17 Doppler Jacobian columns; antenna
Earth/body rotation; correlated rate noise and reuse guard; ECEF synthetic orbit
velocity; correlated/noisy carrier dropouts; metadata/identity/frequency errors;
17D Schmidt equivalence to the correction engine when transmitter uncertainty
is zero; preservation of existing pressure cross covariance; persistent/shared
transmitter uncertainty; NIS, missing/stale/overlapping/singular observations;
instantaneous and temporal observability; and stationary/moving integration.

The full suite passed **108 tests in 25.260 seconds**: all 85 unchanged Stage 1–4
tests and 23 new Stage 5 tests. No unresolved test failures remain. Both original
15D propagation Monte Carlo ensembles still pass their existing NEES/coverage
bounds. The new test module recorded 102 expected roundoff-scale covariance
warnings, with minimum scaled eigenvalue approximately -1.78677e-16, and verified
that no unexpected warning occurred. Values remain unmodified; the previous
Stage 2 rank-deficient-Qd warnings also remain visible. No substantial covariance
defect was repaired or hidden.

Final SHA256 verification found only the six shared implementation files listed
in section 11 changed among the 118 pre-existing files. All original tests,
datasets, Arduino/vendor files, dashboards and prior documents are unchanged.
Six files were added: this document, the new test file and four new modules.

To reproduce:

```powershell
python -m pip install -e .
python -m pip install -r requirements-covariance.txt
python -B -m unittest discover -s tests -v
```

This environment uses Python 3.14.7, NumPy 2.5.4 and the existing temporary SciPy
1.18.1 installation. Tests run with approved access and
`PYTHONPATH=%TEMP%\honeywell-stage2-python-deps` because that directory is not
readable in the ordinary sandbox. The new test module records and summarizes
expected covariance-roundoff warnings instead of printing each one; unexpected
warnings fail teardown. Production symmetry/PSD rejection and warning behavior
are unchanged: no eigenvalue clipping, artificial jitter or covariance repair.

## 13. Remaining limitations and evidence needed

The equation is a first-order, simultaneous-epoch, instantaneous carrier model.
It neglects transmit/reception light time, time-tag uncertainty, averaging over
RF windows, propagation/atmospheric Doppler, relativity, multipath, interference,
satellite acceleration over an observation window and transmitter drift/aging.
Those effects need an explicit experimental/error budget before field accuracy
claims. Supplied satellite states are deterministic here; orbit prediction
uncertainty and temporal correlations are not silently added to independent R.

Analytic circular orbits are not substitutes for validated ephemerides. SGP4/TEME
conversion, archived TLEs, UTC/UT1 mapping, RF channel identification and absolute
time provisioning during GNSS denial remain future integration work. Neither
receiver phase/time offset nor sample-rate calibration is estimated in this stage.

One common receiver frequency reference, independently characterized diffusion,
credible transmitter priors, trustworthy acquisition IDs and compatible units
are essential assumptions. The nuisance filter holds transmitter/barometer means
fixed, and its innovations need not be temporally white. Real transmitter prior
quality cannot be inferred from metadata alone. Rate/noise correlation for a
shared IMU sample with nonzero lever arm remains unsupported and guarded.

No full 17-state navigation Monte Carlo consistency claim is made: the new clock
diffusion ensemble and the existing 15D propagation ensembles cover limited
synthetic models, and the two seeded aided navigation runs are not ensembles.
The 6 s rank deficiency and transmitter gauge explicitly prevent claiming a
general complete position/velocity/heading solution. No actual 500 m accuracy
or <200 ms end-to-end latency is demonstrated. No datasets were relabeled as
calibrated and no hardware was exercised.
