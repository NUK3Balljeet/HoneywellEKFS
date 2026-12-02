# Complete mathematical specification of the existing navigation framework

Source audit date: **2026-11-20**. This document describes the existing C++
implementation and its input/output contracts. It does not change the algorithm,
complete missing acquisition connections, or assert a real receiver-position result.

**2026-11-23 update:** oscillator initialization/PSDs now use explicit provisional
RTL-SDR V3 assumptions. See `../OSCILLATOR_PARAMETERS.md`; the 2026-11-20 hash
manifest is historical, not a hash of the revised source.

Read with `AI_DIAGRAM_BRIEF_20261120.md`. Equation labels below are stable diagram
references. All vectors/matrices use SI unless an explicit conversion is shown.

## 1. Scope, implementation status and source map

The estimator is a **19-component nominal / 18-error-state ECEF ESKF**. Its core
is `src/NavigationEKF.cpp`. It is not an EKF over 19 independent quaternion entries.

| Part | Source | Current status |
|---|---|---|
| State/configuration types | `include/NavigationTypes.h`, `NavigationConfig.h` | Implemented |
| Initialization, propagation, F/G/Q, updates/reset | `src/NavigationEKF.cpp` | Implemented and tested |
| Quaternion/SO(3) operations | `src/QuaternionUtils.cpp` | Implemented |
| Gravity, ECEF/geodetic/NED | `src/EarthModel.cpp`, `CoordinateTransforms.cpp` | Implemented |
| Doppler/barometer/magnetic prediction | `src/DopplerModel.cpp`, `BarometerModel.cpp`, `MagnetometerModel.cpp` | Implemented |
| V5 recorded IMU/barometer reader | `src/HoneywellV5CsvInput.cpp`, `include/ArduinoClock.h` | Implemented; no magnetic observations emitted by this adapter |
| Ordered event queue | `src/NavigationInput.cpp` | Implemented; not a hardware driver or thread-safe scheduler |
| Live Arduino/SDR acquisition and synchronized combined EKF feed | Application integration boundary | **Not connected** |
| Production EKF initial state/P0/clock and measurement uncertainty | `config/EKFParameters.example.h` | **Still incomplete** |
| Selected IMU/barometer first-draft profile | `config/HoneywellV5FirstDraft.h` | Active provisional values |
| GP/TLE selection, SGP4/TEME/ECEF, ID matching | `satellite_orbits/` | Implemented outside EKF |
| IRA-initialized Channel 3 association/export | `satellite_orbits/src/Channel3Tracker.cpp`, `channel3_pipeline.cpp` | Implemented causal recording replay/API |
| Main raw-IQ application | `../src/pipeline.cpp` | Runs DSP/decoder/orbit/Channel-3 exports and plots; **does not launch fused navigation** |

The mathematical scope is the complete estimator plus the measurement-production
and timing interfaces that define its inputs. The vendored SGP4 propagator and
radio demodulator/BCH decoder are external algorithm blocks, not hidden EKF
equations. Their complete C++ implementations remain in
`satellite_orbits/third_party/sgp4/` and `../src/radio/` / `../include/message_decoder.hpp`.
This specification gives their necessary inputs, outputs, frame transformations,
frequency equations and acceptance contracts rather than pretending SGP4 is a
single Kepler equation or reproducing a separate protocol implementation.

## 2. Coordinate frames, notation and units

- `e`: rotating Earth-centered, Earth-fixed (ECEF).
- `b`: navigation body axes. The selected V5 profile treats recorded IMU axes as
  body axes; a different mounting requires an explicit upstream transformation.
- `s`: an individual sensor's axes, if different from `b`.
- TEME: SGP4's inertial-like output frame; it is not ECEF or generic J2000.
- PEF: intermediate pseudo-Earth-fixed frame in TEME conversion.
- NED: local north/east/down display frame, not the propagation state frame.
- A hat denotes an estimate. Superscripts `-` and `+` denote prediction and
  correction, not negative/positive frequency.
- `k` indexes **ordered navigation events**, not necessarily one uniform IMU tick.
- `j` indexes sequential measurement updates at the same event.
- `C=C_b^e` rotates a body vector into ECEF: `v_e=C v_b`.
- `r_e` is meters; `v_e=dr_e/dt` is rotating-frame ECEF m/s.
- Angles are radians internally; geodetic interface latitude/longitude are radians.
- RF/Doppler quantities are Hz. Relative power/SNR is not calibrated dBm.
- Height is WGS-84 **ellipsoidal**, not orthometric or pressure altitude.

**K1 — cross-product matrix**

\[
[a]_\times=\begin{bmatrix}0&-a_z&a_y\\a_z&0&-a_x\\-a_y&a_x&0\end{bmatrix},
\qquad [a]_\times b=a\times b.
\]

One reference location is assumed for IMU, antenna and barometer. No lever arm,
antenna phase-center offset, separate pressure-port position, boresight state or
sensor mounting uncertainty is currently estimated by the EKF.

## 3. State and error definition

**S1 — nominal state, 19 stored components**

\[
\hat x=\big[\hat r^{eT},\hat v^{eT},\hat q_b^{eT},
\hat b_a^{bT},\hat b_g^{bT},\hat\epsilon,\hat d,\hat b_h\big]^T.
\]

**S2 — independent error, 18 components**

\[
\delta x=\big[\delta r^{eT},\delta v^{eT},\delta\theta^{eT},
\delta b_a^{bT},\delta b_g^{bT},\delta\epsilon,\delta d,\delta b_h\big]^T.
\]

| Zero-based error indices | Quantity | Dimension | Units |
|---|---|---:|---|
| 0–2 | Position error | 3 | m |
| 3–5 | ECEF velocity error | 3 | m/s |
| 6–8 | Left/global attitude error | 3 | rad |
| 9–11 | Body accelerometer-bias error | 3 | m/s² |
| 12–14 | Body gyroscope-bias error | 3 | rad/s |
| 15 | Effective fractional reported-frequency bias error | 1 | dimensionless |
| 16 | Fractional-frequency drift error | 1 | 1/s |
| 17 | Altitude-bias error | 1 | m |

The quaternion has four stored entries but three independent rotational degrees
of freedom. Hamilton multiplication and mathematical scalar-first `[w,x,y,z]`
are used. Eigen's constructor is scalar-first, but `coeffs()` stores `[x,y,z,w]`.

**S3 — sign convention**

\[
\delta r=\hat r-r_{\rm true},\quad
\delta v=\hat v-v_{\rm true},\quad
\delta b=\hat b-b_{\rm true},\quad
\hat C=\operatorname{Exp}([\delta\theta^e]_\times)C_{\rm true}.
\]

**S4 — covariance**

\[
P=E[(\delta x-E\delta x)(\delta x-E\delta x)^T]\in\mathbb R^{18\times18}.
\]

It contains cross-correlations, not just 18 independent variances. A cross entry
has the product of its row/column state-error units. It is never a 19×19 matrix.

## 4. Time, acquisition and event contracts

There are two different times: physical measurement/reception time and processing
availability/arrival time. Navigation uses the former. Causal association also
needs the latter to prevent borrowing a packet that was not yet decoded.

**T1 — recorded Arduino elapsed time**

\[
u_k=u_{k-1}+\Delta u_k,\quad t_k=(u_k-u_0)/10^6,
\]
\[
\Delta u_k=\begin{cases}
u_{{\rm raw},k}-u_{{\rm raw},k-1},&u_{{\rm raw},k}\ge u_{{\rm raw},k-1},\\
2^{32}-u_{{\rm raw},k-1}+u_{{\rm raw},k},&\text{supported rollover}.
\end{cases}
\]

Actual implementation requires increasing sequence IDs and nonzero device ticks.
A backward tick is accepted as rollover only if previous≥`0xf0000000`,
new≤`0x0fffffff`, and wrapped increment≤1,000,000 µs. Other negative jumps are
rejected as ambiguous. Missing IDs accumulate `seq_k-seq_(k-1)-1`; no samples
are invented. This deliberately does not resolve arbitrary resets/multiple wraps.

**T2 — raw IMU mapping**

\[
f_m^b=[a_x,a_y,a_z]^T\quad({\rm m/s^2}),\qquad
\omega_m^b=\frac{\pi}{180}[g_x,g_y,g_z]^T\quad({\rm rad/s}).
\]

The current V5 reader uses raw acceleration, not `linx/liny/linz`, and performs
the gyro conversion once. It does not subtract biases; the state propagation does.
It does not treat PC receipt times as synchronized UTC and does not emit BNO055
quaternion/gravity/magnetometer measurements as EKF corrections.

**T3 — elapsed interval and UTC**

\[
\Delta t_k=t_{k+1}-t_k\ge0,\qquad
t_{{\rm UTC},i}=t_{{\rm UTC},0}+t_{{\rm recording},i}
\]

The latter is the recording-replay relation, not proof of clock synchronization.
Live inputs need a characterized device/SDR clock-to-UTC mapping and uncertainty;
sample-clock drift must not be silently assumed absent. Nominal 25 Hz IMU and
12.5 Hz barometer rates do not replace actual timestamp differences.

`NavigationInputFrame` contains `EventTime`, optional IMU, optional magnetometer,
optional barometer, and zero or more Doppler observations. Every measurement in
one frame must match its monotonic event time within 1e−9 s numeric tolerance.
Different timestamps require separate frames. Frames are nondecreasing in time;
equal-time frames are allowed. The queue does not independently deduplicate them.

**T4 — forward hold**

\[
u(t)=u_{\rm held}\quad\text{until a newer IMU event is installed},\qquad
t_{\rm target}-t_{\rm held\,IMU}\le0.25\ {\rm s}.
\]

The first held sample must be installed at initialization time before propagation
to a later time. New IMU at `t_(k+1)` does not drive the preceding interval. An
invalid new sample leaves the previous hold in place, still subject to its age.
The 0.25 s hold restriction is unrelated to the **120 s radio identity timeout**.

There is no out-of-sequence update/history replay/fixed-lag smoother. A live
adapter must buffer/reorder delayed observations before advancing past their
reception times, or drop/report them. Relabeling decode-completion time as
reception time would corrupt the measurement model.

## 5. Initialization and currently missing quantities

Supply finite `r0,v0,q0,b_a0,b_g0,epsilon0,d0,b_h0` and a valid timestamp.
`q0` is normalized and must have finite norm≥1e−15. Position must have finite
norm≥1 m under the basic numerical check; operational physical plausibility is
also the caller's responsibility. Known stationary Earth-fixed start permits
`v0=0`, with honest uncertainty. Gravity helps tilt alignment, not an independent
absolute heading or initial position. Sensor orientation must map into body/ECEF.

**P1 — initial covariance alternatives**

\[
P_0^+=\operatorname{diag}(\sigma_{0,0}^2,\ldots,\sigma_{0,17}^2)
\quad\text{OR an explicitly supplied full }P_0^+.
\]

Supplying both any standard deviations and a full covariance is rejected. Missing
values do not become zero. Explicit justified zero variance is distinct from missing.
The active V5 profile overrides initial accelerometer/gyro bias values and fills
only absent accelerometer-bias deviations from its stationary GM variances.

Essential process PSDs must be finite/nonnegative; RW/GM model choices must be
explicit. A GM bias needs positive scalar tau OR a positive 3-axis tau vector,
not both. RW forbids tau/stationary variance metadata. If GM stationary variance
is supplied, its driving PSD must agree with `q_i=2 sigma_i²/tau_i`, to the
implemented relative 1e−10 consistency tolerance.

Initialization validates everything before committing state or covariance.
Currently `exampleParameters()` has no complete initial navigation state and
incomplete P0. Its oscillator profile supplies zero initial frequency-error/rate,
P_epsilon=3e-12, P_d=1e-16, q_epsilon=(1e-7)^2/30 and q_d=(1e-8)^2/30 as
provisional assumptions pending characterization. Doppler NIS/UTC bounds and per-observation SDR/TX/orbit
uncertainty remain absent. Barometer datum/gate and magnetometer setup also remain
unconfigured where required. Actual receiver coordinates used for forward plots
do not automatically populate the EKF initial state.

## 6. Quaternion and SO(3) equations

**Q1 — Hamilton product** for `q=[w,v]`:

\[
[a_0,a_v]\otimes[b_0,b_v]
=[a_0b_0-a_v^Tb_v,\ a_0b_v+b_0a_v+a_v\times b_v].
\]

**Q2 — unit rotation quaternion and matrix**

\[
\mathcal Q(\theta)=\left[\cos\frac{a}{2},\ \frac{\sin(a/2)}a\theta\right],\quad a=\|\theta\|,
\]
\[
C(q)=(w^2-v^Tv)I+2vv^T+2w[v]_\times,\qquad q\leftarrow q/\|q\|.
\]

For `a<1e−8`, the quaternion vector scale uses `1/2-a²/48` to avoid division
by zero. Quaternion multiplication, propagation and injection normalize results.

**Q3 — principal rotation log**, used by utilities/tests:

\[
\operatorname{Log}(q)=2\operatorname{atan2}(\|v\|,w)\frac{v}{\|v\|}.
\]

The input is normalized and its sign is flipped when `w<0`; if `||v||<1e−12`,
the limit `2v` is used. `q` and `-q` represent the same orientation.

## 7. Continuous nominal navigation equations

Define `Omega=[0,0,omega_E]^T`, corrected body inertial angular rate
`omega=omega_m-b_g`, and corrected specific force `f=f_m-b_a`.

**N1 — position, velocity and orientation**

\[
\dot{\hat r}^e=\hat v^e,
\]
\[
\dot{\hat v}^e=\hat C(f_m^b-\hat b_a^b)
+g_{\rm grav}^e(\hat r)-2\Omega\times\hat v
-\Omega\times(\Omega\times\hat r),
\]
\[
\dot{\hat C}=\hat C[\omega_m^b-\hat b_g^b]_\times-[\Omega]_\times\hat C.
\]

The measured gyro is body angular rate relative to inertial space; Earth rotation
is removed on the left. Do not subtract gravity from raw acceleration upstream
and then add it again inconsistently. Effective gravity already includes the
centrifugal term exactly once; Coriolis is the separate `-2 Omega x v` term.

**N2 — sensor bias models**

Random walk truth: `db/dt=w_b`; nominal prediction: `d b_hat/dt=0`.
First-order GM truth and deterministic nominal mean:

\[
\dot b_i=-\lambda_i(b_i-\mu_i)+w_{b,i},\quad
\dot{\hat b}_i=-\lambda_i(\hat b_i-\mu_i),\quad\lambda_i=1/\tau_i.
\]

**N3 — receiver frequency and barometer states**

\[
\dot\epsilon=d+w_\epsilon,\quad\dot d=w_d,\quad\dot b_h=w_h;
\qquad
\dot{\hat\epsilon}=\hat d,\quad\dot{\hat d}=0,\quad\dot{\hat b}_h=0.
\]

Random process noise is propagated in uncertainty, not sampled and added as fake
perturbations to the nominal trajectory. Epsilon is an effective fractional RF
bias, not a clock-time error in seconds. There is no separate time-offset state.

## 8. Gravity and its complete analytic gradient

Constants currently used by the INS:

| Constant | Value |
|---|---:|
| WGS-84 semi-major axis a | 6378137.0 m |
| Flattening f | 1/298.257223563 |
| Earth gravitational parameter mu | 3.986004418e14 m³/s² |
| Earth rotation omega_E | 7.292115e−5 rad/s |
| J2 | 1.082629821313e−3 |
| Speed of light c | 299792458 m/s |

**E1 — central plus J2 gravity**. For `r=[x,y,z]^T`, let

\[
s=r^Tr,\quad R=\sqrt s,\quad A=\frac32J_2a^2,\quad k=A/s,\quad\zeta=z^2/s,
\]
\[
p=\begin{bmatrix}1+k(1-5\zeta)\\1+k(1-5\zeta)\\1+k(3-5\zeta)\end{bmatrix},
\quad g_{\rm grav}(r)=-\frac{\mu}{sR}(r\odot p).
\]

**E2 — apparent/effective gravity**

\[
g_{\rm eff}(r)=g_{\rm grav}(r)-[\Omega]_\times^2r.
\]

This is central+J2, not a full geopotential, terrain gravity or local gravity
survey. The calibration profile's 9.8 m/s² reference is offset provenance and
does not replace this model.

**E3 — gravity gradient**. Define

\[
\nabla k=-2Ar/s^2,\qquad
\nabla\zeta=2z e_z/s-2z^2r/s^2,
\]
\[
D=\operatorname{diag}(p),\qquad
D_{i,:}\leftarrow D_{i,:}+r_i\big[(c_i-5\zeta)\nabla k-5k\nabla\zeta\big]^T,
\quad(c_1,c_2,c_3)=(1,1,3).
\]

Then

\[
\Gamma=\frac{\partial g_{\rm eff}}{\partial r}
=-\mu\left[\frac D{sR}-\frac{3(r\odot p)r^T}{s^2R}\right]-[\Omega]_\times^2.
\]

## 9. Exact nominal substep implemented by the code

Let a numerical substep start at `(r,v,q,b_a,b_g,epsilon,d,b_h)` and last `h`.
Use the **held** IMU input. Default maximum substep is 0.01 s, independent of
the actual sensor rate and the 0.25 s maximum hold age.

**N4 — deterministic bias prediction**

\[
\mathcal B_i(t)=\begin{cases}b_i,&\text{RW},\\
\mu_i+(b_i-\mu_i)e^{-\lambda_i t},&\text{GM}.
\end{cases}
\]

Set `ba0=B_a(0)`, `baM=B_a(h/2)`, `baE=B_a(h)`, `bgM=B_g(h/2)`,
and `omegaM=omega_m-bgM`.

**N5 — stage attitudes**

\[
q_M=\mathcal Q(-\Omega h/2)\otimes q\otimes\mathcal Q(\omega_Mh/2),
\qquad
q_E=\mathcal Q(-\Omega h)\otimes q\otimes\mathcal Q(\omega_Mh).
\]

For constant measured angular rate and RW gyro bias this attitude update is exact
over the held interval. GM gyro bias uses the full substep's midpoint value and
is an approximation. The active gyro model is RW. No coning/sculling compensation
or high-dynamics certification is supplied.

**N6 — RK4 translation**, with
`a(r,v,q,ba)=C(q)(f_m-ba)+g_eff(r)-2 Omega x v`:

\[
k_{1r}=v,\quad k_{1v}=a(r,v,q,b_{a0}),
\]
\[
k_{2r}=v+\tfrac h2 k_{1v},\quad
k_{2v}=a(r+\tfrac h2 k_{1r},v+\tfrac h2 k_{1v},q_M,b_{aM}),
\]
\[
k_{3r}=v+\tfrac h2 k_{2v},\quad
k_{3v}=a(r+\tfrac h2 k_{2r},v+\tfrac h2 k_{2v},q_M,b_{aM}),
\]
\[
k_{4r}=v+h k_{3v},\quad
k_{4v}=a(r+h k_{3r},v+h k_{3v},q_E,b_{aE}),
\]
\[
r' =r+\tfrac h6(k_{1r}+2k_{2r}+2k_{3r}+k_{4r}),
\quad v'=v+\tfrac h6(k_{1v}+2k_{2v}+2k_{3v}+k_{4v}).
\]

**N7 — remaining nominal states**

\[
q'=\operatorname{normalize}(q_E),\quad b_a'=\mathcal B_a(h),\quad
b_g'=\mathcal B_g(h),\quad\epsilon'=\epsilon+dh,\quad d'=d,\quad b_h'=b_h.
\]

## 10. Complete continuous error model F, G and Qc

Let `O=[Omega]_x`, `f_e=C(f_m-b_a)`, and `Lambda_a/g=diag(lambda_a/g)`
with zero decay for RW. Use row/column block order `(r,v,theta,ba,bg,epsilon,d,bh)`.

**F1 — all nonzero and zero blocks of the 18×18 dynamics Jacobian**

\[
F=\begin{bmatrix}
0&I&0&0&0&0&0&0\\
\Gamma&-2O&-[f_e]_\times&-C&0&0&0&0\\
0&0&-O&0&-C&0&0&0\\
0&0&0&-\Lambda_a&0&0&0&0\\
0&0&0&0&-\Lambda_g&0&0&0\\
0&0&0&0&0&0&1&0\\
0&0&0&0&0&0&0&0\\
0&0&0&0&0&0&0&0
\end{bmatrix}.
\]

The first five block widths/heights are 3; the final three are 1. In particular,
the global attitude-error block is `-O`, not a body-local `-[omega_m-bg]_x`.

**G1 — noise ordering and complete 18×15 input matrix**

\[
w=[n_a^T,n_g^T,w_{ba}^T,w_{bg}^T,w_\epsilon,w_d,w_h]^T,
\]
\[
G=\begin{bmatrix}
0&0&0&0&0&0&0\\
C&0&0&0&0&0&0\\
0&C&0&0&0&0&0\\
0&0&-I&0&0&0&0\\
0&0&0&-I&0&0&0\\
0&0&0&0&-1&0&0\\
0&0&0&0&0&-1&0\\
0&0&0&0&0&0&-1
\end{bmatrix}.
\]

The first four noise block widths are 3, the last three are 1. Positive IMU
measurement-noise entries and negative true-bias driving entries follow the
estimate-minus-truth convention; do not swap signs by copying another ESKF.

**F2 — component interpretation**

\[
\begin{aligned}
\delta\dot r&=\delta v,\\
\delta\dot v&=\Gamma\delta r-2O\delta v-[f_e]_\times\delta\theta-C\delta b_a+Cn_a,\\
\delta\dot\theta&=-O\delta\theta-C\delta b_g+Cn_g,\\
\delta\dot b_a&=-\Lambda_a\delta b_a-w_{ba},\quad
\delta\dot b_g=-\Lambda_g\delta b_g-w_{bg},\\
\delta\dot\epsilon&=\delta d-w_\epsilon,\quad
\delta\dot d=-w_d,\quad\delta\dot b_h=-w_h.
\end{aligned}
\]

**P2 — continuous stochastic convention**

\[
E[w(t)]=0,\quad E[w(t)w(t')^T]=Q_c\,\delta(t-t'),
\]
\[
Q_c=\operatorname{diag}(q_{a,x},q_{a,y},q_{a,z},
q_{g,x},q_{g,y},q_{g,z},q_{ba,x},q_{ba,y},q_{ba,z},
q_{bg,x},q_{bg,y},q_{bg,z},q_\epsilon,q_d,q_h),\quad L=GQ_cG^T.
\]

| PSD | Units |
|---|---|
| q_a | m²/s³ |
| q_g | rad²/s |
| q_ba | m²/s⁵ |
| q_bg | rad²/s³ |
| q_epsilon | 1/s |
| q_d | 1/s³ |
| q_h | m²/s |

These are continuous covariance intensities, not noise-density amplitudes or
per-sample variances. Cross-axis/input correlations are currently modeled zero;
that is a modeling assumption, not proof that the sensor outputs are independent.
Do not multiply them by sample rate again before the discretization below.

## 11. Discretization and covariance prediction

For each substep, first compute a **separate half-step nominal prediction**:

**P3 — frozen midpoint model**

\[
x_M=\operatorname{PropagateNominal}(x,u_{\rm held},h/2),\quad
(F_M,G_M,Q_c)=\operatorname{LinearizeDynamics}(x_M,u_{\rm held}).
\]

This is literally a half-step call; with GM gyro bias it is not necessarily
identical to reusing N5's full-step stage quaternion. Define `L_M=G_M Qc G_M^T`.

**P4 — Van Loan discretization (36×36 exponential)**

\[
\exp\!\left(h\begin{bmatrix}F_M&L_M\\0&-F_M^T\end{bmatrix}\right)
=\begin{bmatrix}\Phi&B\\0&\Phi^{-T}\end{bmatrix},\qquad Q_d=B\Phi^T,
\]
\[
P'=\Phi P\Phi^T+Q_d,\qquad x'=\operatorname{PropagateNominal}(x,u_{\rm held},h).
\]

`Qd` and predicted `P` are symmetrized at floating-point roundoff level and checked.
Use a matrix exponential, not entrywise `exp`. Van Loan is exact for the frozen
linear system, while the midpoint linearization is an approximation to nonlinear
motion. Repeat substeps until the actual event timestamp is reached.

**P5 — useful consistency cases, not replacements for full coupled Van Loan**

\[
\Phi_{\rm GM}=e^{-h/\tau},\qquad
Q_{d,\rm GM}=\frac{q\tau}{2}(1-e^{-2h/\tau})=\sigma_\infty^2(1-\Phi_{\rm GM}^2),
\quad Q_{d,\rm RW}=qh,
\]
\[
\Phi_{\epsilon,d}=\begin{bmatrix}1&h\\0&1\end{bmatrix},\quad
Q_{d,\epsilon,d}=\begin{bmatrix}
q_\epsilon h+q_d h^3/3&q_d h^2/2\\q_d h^2/2&q_d h
\end{bmatrix}.
\]

Full propagation also creates cross-covariances between attitude, biases, velocity
and position. It is not just these independent small blocks appended diagonally.

## 12. Channel 3 Doppler observation, Jacobian and uncertainty

**D1 — observed carrier offset**

\[
z_{D,s}=f_{{\rm RF},3,s}-f_{0,3},\qquad f_{0,3}=1626104166.6666667\ {\rm Hz}.
\]

It is not pure geometric Doppler: oscillator, transmitter, timing, orbit and
estimator effects remain. Do not pass absolute 1.626 GHz RF as `measured_doppler_hz`,
subtract the SDR center again, or subtract the IRA offset from this measurement.

**D2 — prediction**. For receiver `(r,v)` and same-UTC satellite `(r_s,v_s)`:

\[
\rho_v=r_s-r,\quad\rho=\|\rho_v\|,\quad u=\rho_v/\rho,\quad w=v_s-v,
\quad\dot\rho=u^Tw,
\]
\[
h_{D,s}(\hat x)=-\frac{f_{0,3}}c\dot\rho+f_{0,3}\hat\epsilon+\delta f_{T,s}.
\]

A receding satellite gives negative geometric Doppler. `epsilon>0` raises reported
RF. The model is simultaneous-state, first-order one-way Doppler. It does not
iterate transmit time/light time, add relativistic corrections, estimate separate
satellite frequency biases, or add a separate receiver time-offset state.
The antenna is assumed colocated with the IMU state position/velocity.

**D3 — complete observation and satellite Jacobians**

\[
H_r=\frac{f_0}{c\rho}w^T(I-uu^T),\qquad H_v=\frac{f_0}c u^T,
\]
\[
H_D=[H_r\ H_v\ 0_{1\times3}\ 0_{1\times3}\ 0_{1\times3}\ f_0\ 0\ 0],
\qquad J_s=[-H_r\ -H_v].
\]

`H_D` is 1×18 and `J_s` is 1×6 for SI satellite position/velocity covariance.
There is no direct attitude, IMU-bias, frequency-drift or barometer-bias entry;
they can still be corrected through cross-covariance in P.

**D4 — component uncertainty model**

\[
R_D=\sigma_{\rm SDR}^2+J_sP_sJ_s^T+\sigma_T^2+\sigma_{\rm other}^2>0.
\]

The SDR standard deviation must be positive. TX and other independent variances
must be explicitly supplied and nonnegative, including justified zeros. `P_s`
is a PSD 6×6 SI covariance including position/velocity cross terms. If it is
absent, substitute an explicitly validated scalar orbit-variance model for the
`J_s P_s J_s^T` term. Adding both representations is rejected in component mode.

Alternatively, `validated_total_variance_hz2>0` plus its validation flag replaces
the whole sum. It is not added to the sum. If satellite covariance metadata is
present it is still validated before the total-variance branch. A calibrated TX
bias correction is still needed even when total variance is used.

There is no automatic term for UTC uncertainty in this R. The code checks a UTC
uncertainty limit; any remaining timing/model contribution needs a justified
`variance_other`/total uncertainty model. Persistent orbit/TX errors, shared SDR
errors and repeated-burst correlations are not represented by blindly treating
all scalar observations as independent. Such dependencies need validation or a
future model extension, not arbitrary covariance inflation called calibration.

**D5 — required Doppler validity checks**

1. Observation valid, association status `Verified`, nonempty identical NORAD IDs
   in observation/satellite state, typed ECEF, finite satellite position/velocity.
2. Positive configured Doppler NIS gate and maximum UTC uncertainty restriction.
3. External `utc_synchronized=true`, finite UTC and supplied nonnegative uncertainty
   no larger than that restriction. A claimed zero must be justified externally.
4. Observation UTC, event UTC and satellite-state UTC agree within 1e−6 s numerical
   tolerance. That tolerance is not a synchronization-accuracy specification.
5. Finite TLE epoch/age and `age=abs(t_observation-t_epoch)` within 1e−6 s; optional
   maximum TLE age is an operating rule, not an orbit-error covariance law.
6. Finite measured Doppler; range greater than 1 m; valid nominal carrier.
7. Explicit finite TX correction, or explicit `transmitter_already_corrected=true`.
   The latter rejects a simultaneously supplied nonzero correction as double counting.
8. A valid uncertainty branch D4, then common innovation gating/update below.

## 13. Magnetometer observation, calibration and covariance

Magnetic observations are optional. Inputs must be in the declared body frame
and units matching the reference (the measured profile uses tesla/tesla²).
The present V5 CSV adapter does not generate these observations automatically.

**M1 — calibration and prediction**

\[
m_{\rm cal}=S_{\rm soft}(m_{\rm raw}^b-b_{\rm hard}),\qquad
h_M(\hat x)=\hat C^TB^e(\hat r,t),\qquad y_M=h_M-m_{\rm cal}.
\]

For already-calibrated input the calibration is not repeated, but its verification
flag is required. Otherwise hard/soft-iron values must exist, be finite and the
soft-iron determinant magnitude must be at least 1e−15. Input axis alignment is
an upstream responsibility; rotating a covariance alone does not rotate raw data.

**M2 — Jacobian**

\[
H_M=[\hat C^T\nabla_r B^e\quad0\quad\hat C^T[B^e]_\times\quad
0\quad0\quad0\quad0\quad0].
\]

`H_M` is 3×18. If no reference spatial gradient is supplied, its position block
is zero: the field is treated locally constant for that update. No magnetic
reference model/gradient is fabricated. One vector alone cannot observe rotation
about itself.

**M3 — covariance construction and priority**

Choose raw/body covariance from per-observation covariance, else configured body
covariance, else the alternative measured SENSOR covariance. The latter requires
verified applicability and an explicit proper sensor-to-body rotation:

\[
R_b=C_s^bR_s(C_s^b)^T.
\]

If raw fields need soft-iron correction, transform the selected covariance:

\[
R_{\rm cal}=S_{\rm soft}R_bS_{\rm soft}^T.
\]

When the selected covariance does not already include magnetic-reference error:

\[
R_M=R_{\rm cal}+\hat C^TP_B^e\hat C.
\]

Reference covariance must then be supplied. If `covariance_includes_reference`
is true, an additional reference covariance is rejected as double counting.
The resulting 3×3 R must be positive definite for the update.

**M4 — acceptance**

Require valid observation/reference, nonzero finite reference field, configured
nonnegative norm-consistency limit and positive 3-DOF NIS gate:

\[
\left|\|m_{\rm cal}\|-\|B^e\|\right|\le\eta_{\rm norm}.
\]

Then apply the common update. Magnetic calibration/reference/application
uncertainty must not be confused with empirical sample covariance alone.

## 14. Barometer observation, datum and pressure helper

**B1 — measurement and Jacobian**

\[
h_B(\hat x)=h_{\rm WGS84}(\hat r)+\hat b_h,\qquad y_B=h_B-z_h,
\]
\[
n_e=[\cos\phi\cos\lambda,\cos\phi\sin\lambda,\sin\phi]^T,
\quad H_B=[n_e^T\quad0\quad0\quad0\quad0\quad0\quad0\quad1].
\]

H is 1×18. `b_h` is meters and includes the effective altitude offset modeled
for this sensor/atmosphere/reference. It is not the PSD Q_h or noise variance R_h.
The code assumes the pressure measurement location equals the state position.

Only finite, valid WGS-84 ellipsoidal altitude is accepted. Choose variance from
the observation, else the configured barometer variance, requiring a positive
value and a configured positive 1-DOF NIS threshold.

**B2 — V5 relative-height mapping**

\[
z_h=h_{\rm relative}+h_{\rm zero,ellipsoidal}.
\]

Emit an update only when `baro_new==1` and an explicit ellipsoidal zero reference
exists. Otherwise count/skip missing-datum rows rather than interpreting
pressure-derived `abs_alt_m` as truth. Repeated cached values are not new updates
merely because another IMU row exists.

**B3 — optional pressure conversion**

Given explicit reference pressure p0, reference temperature T0, nonnegative lapse
L, specific gas constant R_air, positive gravity g0 and ellipsoidal reference h0:

\[
z_h=\begin{cases}
h_0-\frac{R_{\rm air}T_0}{g_0}\ln(p/p_0),&L=0,\\
h_0+\frac{T_0}{L}\left[1-(p/p_0)^{R_{\rm air}L/g_0}\right],&L>0.
\end{cases}
\]

Positive pressure/p0/T0/R_air/g0 and finite h0/L are checked. The helper is an
ideal atmosphere conversion, not an automatic calibration or uncertainty model.
Orthometric altitude needs an externally justified conversion, e.g. `h=H+N_geoid`,
before entering the ellipsoidal-only measurement interface; no geoid model is supplied.

**B4 — possible stationary initial-bias calibration**, not already configured:

\[
\hat b_{h,0}=\overline{z_{h,\rm start}}-h_{\rm known,ellipsoidal}.
\]

Zeroing relative height at a known location can justify a nominal residual zero
with nonzero initial uncertainty. A fixed-height recording without independent
height/atmospheric reference identifies variability, not a unique absolute bias.

## 15. Common measurement correction and reset

At an event, all measurement updates are **sequential**. Every accepted update
immediately changes the state/P used to re-evaluate the next measurement. It is
not one batch linearized once at a stale prior.

**U1 — prediction-minus-observation innovation**

\[
y_j=h_j(\hat x^{(j-1)})-z_j,\quad
H_j=\left.\frac{\partial h_j}{\partial\delta x}\right|_{\hat x^{(j-1)}},\quad
S_j=H_jP^{(j-1)}H_j^T+R_j.
\]

**U2 — statistical measurement gate**

\[
\operatorname{NIS}_j=y_j^TS_j^{-1}y_j\le\gamma_j.
\]

Use a positive configured threshold, with dimensions 1 for scalar Doppler/barometer
or 3 for magnetic updates. This normalized innovation gate is different from the
upstream **5000 Hz frequency-association gate**. Neither threshold is inferred
automatically from the other's value. No `R=5000²` substitution is justified.

**U3 — gain and estimated error**

\[
K_j=P^{(j-1)}H_j^TS_j^{-1},\qquad\widehat{\delta x}_j=K_jy_j.
\]

The implementation solves via LDLT, `K=solve(S,H P)^T`, without explicit inversion.
R and S must be positive definite. A large NIS rejects that measurement without
changing the current nominal/P; processing continues to other valid observations.

**U4 — Joseph covariance before reset**

\[
P_J=(I-KH)P^{(j-1)}(I-KH)^T+KRK^T.
\]

**U5 — complete nominal error injection**

\[
\begin{aligned}
\hat r^{(j)}&=\hat r^{(j-1)}-\widehat{\delta r},&
\hat v^{(j)}&=\hat v^{(j-1)}-\widehat{\delta v},\\
\hat q^{(j)}&=\mathcal Q(-\widehat{\delta\theta})\otimes\hat q^{(j-1)},&
\hat C^{(j)}&=\operatorname{Exp}(-[\widehat{\delta\theta}]_\times)\hat C^{(j-1)},\\
\hat b_a^{(j)}&=\hat b_a^{(j-1)}-\widehat{\delta b_a},&
\hat b_g^{(j)}&=\hat b_g^{(j-1)}-\widehat{\delta b_g},\\
\hat\epsilon^{(j)}&=\hat\epsilon^{(j-1)}-\widehat{\delta\epsilon},&
\hat d^{(j)}&=\hat d^{(j-1)}-\widehat{\delta d},\\
\hat b_h^{(j)}&=\hat b_h^{(j-1)}-\widehat{\delta b_h}.&&
\end{aligned}
\]

Quaternion and matrix lines are equivalent representations of one attitude
correction, not two successive corrections. Normalize the resulting quaternion.

**U6 — reset Jacobian and posterior covariance**

For `theta=estimated_delta_theta`, `a=||theta||`, `X=[theta]_x`:

\[
J_r(\theta)=I-\frac{1-\cos a}{a^2}X+\frac{a-\sin a}{a^3}X^2,
\]
\[
J_{\rm reset}=\operatorname{diag}(I_3,I_3,J_r(\widehat{\delta\theta}),I_3,I_3,1,1,1),
\quad P^{(j)}=J_{\rm reset}P_JJ_{\rm reset}^T.
\]

For `a<1e−5`, the coefficients use
`(1-cos a)/a² = 1/2-a²/24+a⁴/720` and
`(a-sin a)/a³ = 1/6-a²/120+a⁴/5040`.
The right Jacobian is the implemented derivative of
`Log(Exp(-theta_hat) Exp(theta_hat+perturbation))` for this convention.

The local estimated error mean is reset to zero/discarded. **P is not zeroed**,
and the nominal state is not reset to its initial state. If there are no accepted
updates, the event's final nominal/P remain the propagated prior.

## 16. Complete event cycle from k to k+1

At the left boundary retain `(x_k^+,P_k^+,held_IMU,t_held,configuration)`.

1. The external adapter constructs the next frame with actual measurement time
   `t_(k+1)` and any simultaneous observations; availability/CPU completion is
   distinct. A live scheduler/combined reader remains unfinished.
2. `step()` refuses use before successful initialization. It makes a complete
   working copy of the filter; changes are committed only if the frame succeeds.
3. Validate frame and measurement timestamps. Late frames are rejected, never
   relabeled to now. Equal-time frames need no propagation.
4. If propagation is needed, require a preceding valid IMU and total hold age≤0.25 s.
5. Divide the interval into substeps `h=min(time_remaining,0.01 s)` by default.
6. On each substep compute midpoint nominal state, F/G/Qc and L; Van Loan gives
   Phi/Qd; predict covariance; propagate the nominal through N4–N7; repeat.
7. Arrive at `(x_(k+1)^-,P_(k+1)^-)` at the exact event time, allowing numerical
   final assignment of the stored timestamp to the target.
8. Apply a valid magnetometer update if present: M1–M4 then U1–U6.
9. Apply a valid barometer update if present: B1/B2 then U1–U6.
10. Process each Doppler observation in the frame's vector order: D1–D5 then U1–U6.
    Each has its own same-UTC satellite state and uncertainty. Re-linearize using
    the latest corrected nominal and P after every preceding accepted update.
11. If the frame has a valid finite IMU sample, install it **now** as the held
    input for future intervals. If invalid, record rejection and retain the old hold.
12. Commit working state, covariance, held sample and diagnostics. Return/read
    `(x_(k+1)^+,P_(k+1)^+)`, display outputs and continue to the next event.

The state/P sequence at a multi-measurement event is:

\[
(x_k^+,P_k^+)\xrightarrow{\rm propagate}(x_{k+1}^-,P_{k+1}^-)
\xrightarrow{M}(x^{(1)},P^{(1)})\xrightarrow{B}(x^{(2)},P^{(2)})
\xrightarrow{D_1}\cdots\xrightarrow{D_n}(x_{k+1}^+,P_{k+1}^+).
\]

An absent/rejected individual observation is an identity arrow at its update
slot. A fatal timing/numerical/propagation exception aborts the whole working copy,
including earlier updates in that frame, leaving the original filter unchanged.
Ordinary per-observation validity/NIS rejection does not roll back prediction or
already successful other updates.

## 17. Numerical checks and diagnostics

`covarianceValid()` checks a finite square matrix, nonnegative diagonal and no
nonzero cross-covariance associated with an exactly zero diagonal. It scales by
standard deviations so mixed position/oscillator units do not conceal failures:

\[
D_{ii}=\begin{cases}1/\sqrt{P_{ii}},&P_{ii}>0,\\1,&P_{ii}=0,\end{cases}
\quad\widetilde P=DPD.
\]

Scaled symmetry tolerance is 1e−10. After averaging roundoff antisymmetry, require

\[
\lambda_{\min}(\widetilde P)\ge
-10^{-10}\max(1,\lambda_{\max}(\widetilde P)).
\]

No eigenvalue clipping, diagonal jitter or positive-definite repair is silently
applied. P may be semidefinite; R and innovation S must be positive definite under
LDLT. Overflow/nonfinite solve/covariance/state operations throw fatal errors.

Output contains nominal ECEF state, normalized scalar-first quaternion, biases,
geodetic position, NED display velocity and `sqrt(diag(P))`. Diagnostics include
cumulative propagated substeps, accepted/rejected measurements, and per-frame
measurement type/ID/time/reason/NIS. Per-frame diagnostics are cleared at the start
of each successful working frame. A completion marker in the SDR pipeline refers
to its requested processing/export/plot stages, not successful EKF navigation.

## 18. WGS-84 position and display transformations

**E4 — geodetic to ECEF**, with `e²=f(2-f)`:

\[
N(\phi)=a/\sqrt{1-e^2\sin^2\phi},\quad
r=\begin{bmatrix}(N+h)\cos\phi\cos\lambda\\(N+h)\cos\phi\sin\lambda\\(N(1-e^2)+h)\sin\phi\end{bmatrix}.
\]

**E5 — implemented ECEF inverse**. Let `p=hypot(x,y)`:

\[
\phi_0=\operatorname{atan2}(z,p(1-e^2)),\quad
\phi_{n+1}=\operatorname{atan2}(z+e^2N(\phi_n)\sin\phi_n,p),\quad
\lambda=\operatorname{atan2}(y,x),
\]
\[
h=p\cos\phi+z\sin\phi-a\sqrt{1-e^2\sin^2\phi}.
\]

Convergence threshold is 1e−14 rad, at most 60 iterations. At `p<1e−8 m`, use
`phi=sign(z)pi/2`, `lambda=0`, `h=abs(z)-a(1-f)`.

**E6 — ECEF-vector to NED rotation**

\[
R_e^n=\begin{bmatrix}
-\sin\phi\cos\lambda&-\sin\phi\sin\lambda&\cos\phi\\
-\sin\lambda&\cos\lambda&0\\
-\cos\phi\cos\lambda&-\cos\phi\sin\lambda&-\sin\phi
\end{bmatrix},\quad v^n=R_e^n v^e.
\]

The inverse vector rotation is its transpose. This rotates vectors; a local
position needs an explicitly subtracted origin first. No NED position state is
introduced. Sensor-to-body matrices are checked as proper rotations with
orthogonality/determinant tolerances of 1e−10.

## 19. Raw IQ to a received-frequency observation

This is an upstream producer, not a Kalman update. Full DSP/protocol internals
remain in the linked source modules. The following equations specify how their
frequency/time outputs enter this framework.

**I1 — recording interpretation and sample time**

For the confirmed RTL-SDR recordings, bytes are unsigned interleaved I,Q:

\[
x[n]=\frac{I_u[n]-127.5}{128}+j\frac{Q_u[n]-127.5}{128},\quad
t[n]=n/F_s,\quad N_{\rm samples}=N_{\rm bytes}/2.
\]

The frequency branch uses this normalization. The decoder additionally subtracts
`(0.5+j0.5)/128` for u8, centering its branch at 128. Other explicitly supported
encodings are s8 (divide signed values by 128), s16le (divide by 32768) and finite
f32le (already floating); their bytes/complex sample are 2,4,8 respectively.
The main application derives duration from actual selected sample count/Fs.
Configured Fs and center are user metadata, not verification of actual LO/clock.

For the previous recordings, Fs=2,400,000 complex samples/s and configured center
is 1,625,800,000 Hz. Gain=40 dB is recording provenance, not RF calibration.
IQ is read in bounded blocks, not loaded in its entirety. The current main runs
frequency and decoder branches as sequential offline passes, not simultaneous
live hardware acquisition.

**I2 — FFT and signed baseband mapping**

\[
w_L[n]=\tfrac12(1-\cos(2\pi n/(L-1))),\quad
X[k]=\sum_{n=0}^{L-1}x[n]w_L[n]e^{-j2\pi kn/N},\quad P[k]=|X[k]|^2,
\]
\[
\kappa(k)=\begin{cases}k,&k\le N/2,\\k-N,&k>N/2,\end{cases}
\quad f_{\rm BB}[k]=\kappa(k)F_s/N,\quad f_{\rm RF}[k]=f_{c,\rm configured}+f_{\rm BB}[k].
\]

The present coarse acquisition is N=4096 with 1024-sample hops, not the original
nonoverlapping Stage-1 demonstration. Bin spacing is 585.9375 Hz; hop is
0.0004266667 s at this Fs. Acquisition selects local maxima in the captured
1626.0–1626.5 MHz overlap, with cooldown/capacity checks and finite lookahead.

The current local-power noise estimate uses the median of bins 8–40 on both sides
of a candidate, excluding seven guard bins, divided by ln(2). Candidate power/noise
is tested at the configured acquisition level (main default 15 dB). The old
median-dB+8 dB centroid remains a benchmark diagnostic, not this main acquisition rule.

**I3 — fine FFT interpolation**

The tone is Hann-windowed and zero padded to a fine N (default 65536 at these
settings). For a valid concave local log-power peak:

\[
a=\ln P[k-1],\ b=\ln P[k],\ d=\ln P[k+1],\quad
\delta=\frac12\frac{a-d}{a-2b+d},\quad |\delta|\le\tfrac12,
\]
\[
\hat f_{\rm FFT,RF}=f_c+(\kappa(k)+\delta)F_s/N_{\rm fine}.
\]

The fine FFT grid is 36.62109375 Hz at 2.4 MS/s, but zero padding does not create
independent spectral resolution or guarantee that frequency accuracy.

**I4 — channelization and phase-regression estimate**

\[
x_{\rm mix}[n]=x[n]e^{-j2\pi f_{\rm mix}n/F_s},\qquad
y[m]=\sum_{j=0}^{M-1}h[j]x_{\rm mix}[mD+j].
\]

Filters are symmetric Hamming low-pass FIRs. Narrow/wide defaults at 2.4 MS/s
are 769/257 taps with 5/22 kHz cutoffs; decimation D=24 targets 100 kS/s.
Tap durations and D are adjusted for configured Fs. Output time is the original
kernel-center sample index, including `(M-1)/2`; trimming keeps every phase-fit
kernel inside the declared tone. Mixing's arbitrary constant phase does not affect
the fitted frequency slope.

Unwrap each transmission independently:

\[
\phi_0=\arg y_0,\quad\phi_i=\phi_{i-1}+\arg(y_i y_{i-1}^*),\quad
t_i=(n_i-n_0)/F_s,
\]
\[
\hat\omega=\frac{\sum_i(t_i-\bar t)(\phi_i-\bar\phi)}{\sum_i(t_i-\bar t)^2},
\quad\hat\alpha=\bar\phi-\hat\omega\bar t,
\]
\[
\hat f_{\rm phase,RF}=f_{c,\rm configured}+f_{\rm mix}+\hat\omega/(2\pi).
\]

FFT interpolation and phase regression use the same observation and are not
statistically independent. Phase is the main precise RF output. Configured center
is already included exactly once. Actual-minus-configured LO error and sample-rate
error are not measured or corrected automatically by these equations.

For interpretation only, an ideal sampled single tone with actual RF `f_true`,
actual LO `f_LO`, actual complex sample rate `Fs_actual`, and configured rate
`Fs_cfg` would be reported as

\[
f_{\rm reported}=f_{c,\rm configured}
+\frac{F_{s,\rm configured}}{F_{s,\rm actual}}(f_{\rm true}-f_{\rm LO}).
\]

If the sample-rate ratio is one, its additive LO error is therefore
`f_center,configured-f_LO`, not another LO term that the user should subtract
from an already reconstructed RF value. This equation explains uncertainty; the
code does not know the actual LO/sample rate and does not apply this calibration.
The EKF's `f0*epsilon` is an effective reported-frequency error model. It is not
an independent measurement of the physical LO, nor a receiver time-offset state.

**I5 — frequency-quality diagnostics**

\[
\sigma_\phi=\sqrt{N^{-1}\sum_i(\phi_i-\hat\alpha-\hat\omega t_i)^2},\quad
\Delta f_{\rm halves}=|\hat\omega_L-\hat\omega_R|/(2\pi),
\]
\[
CV_P=\frac{\sqrt{N^{-1}\sum_i(P_i-\bar P)^2}}{\bar P},\quad
\Delta f_{\rm estimators}=|\hat f_{\rm FFT}-\hat f_{\rm phase}|,
\]
\[
SNR_{\rm channel}=10\log_{10}\frac{P_{\rm tone,narrow}-P_{\rm preburst,narrow}}
{P_{\rm preburst,narrow}}.
\]

The analysis also checks onset persistence, preburst contrast, post-tone modulation,
filter support, burst duration and duplicate candidate context. Main defaults
include minimum channel SNR 6 dB, phase RMS 0.20 rad, half-slope difference 50 Hz,
power CV 0.55 and FFT/phase difference **30 Hz**. The reusable estimator struct
has a 20 Hz fallback, but the main launcher explicitly passes 30 Hz. This quality
gate is distinct from 5000 Hz radio association and EKF NIS gates.

Failed/REVIEW measurements remain diagnostic; a nearby Doppler curve does not
promote them to PASS. Channel 3 association uses PASS rows, including old ambiguous
nominal-carrier labels. A baseline power-weighted FFT centroid is diagnostic only:
`f_centroid=sum(P_i f_i)/sum(P_i)` over its detected cluster, not a replacement
for the current phase measurement.

The independent packet branch detects, downmixes, filters, synchronizes and DQPSK
demodulates bursts, deinterleaves and BCH/parity-checks packet headers. Its
resampling targets 300 kS/s, 12 samples/symbol. IRA timestamp refers to the
correlated unique word; the precise tone timestamp is the trimmed-tone midpoint.
Only unique two-sided time/frequency matches (main defaults ±10 ms and ±2000 Hz)
attach usable decoded IDs to precise rows. These decoder operations produce
satellite information, not receiver position. The RF decoder's integer-Hz estimate
and precise phase estimate have different precision/timestamps.

## 20. Satellite ephemeris and decoded ID to NORAD association

**O1 — element selection and SGP4 boundary**

Select the newest valid filename date `tleMM_DD_YY[.txt/.csv/.tle]` once per run;
single-digit month/day and four-digit years are accepted. Two-digit years mean
2000–2099. Invalid dates, duplicate newest dates, malformed newest files and
incompatible metadata fail explicitly. No automatic download/fallback occurs.
Old files remain available; `--tle-file` explicitly selects historical data.
The filename date selects the file; each satellite's own element epoch gives age.

Both traditional TLE text and CelesTrak GP/OMM-keyword CSV are accepted. The
propagator is the vendored Vallado SGP4 kernel with WGS72 gravity constants,
improved mode `i`, not an invented straight-line or Kepler-only approximation.
It uses epoch-relative minutes:

\[
\Delta t_{\rm SGP4}=(t_{\rm UTC}-t_{\rm epoch})/60,
\quad (r_T,v_T)=\operatorname{SGP4}(elements,\Delta t_{\rm SGP4}).
\]

Kernel km/km/s output is multiplied by 1000 to obtain SI. Mean-motion input is
converted from rev/day to rad/min by `n*pi/720`; angular elements use degrees→rad.
GP ndot and nddot conversion factors are `pi/1036800` and `2*pi/2985984000`.
Initialization epoch is days since 1949-12-31. Each query copies the initialized
record so call order cannot change its result. Satellite covariance is not invented.

**O2 — TEME to rotating ECEF state**

Use UT1 for GMST82. With Unix UTC seconds and explicit DUT1:

\[
T=\frac{(t_{\rm UTC}+DUT1)/86400+(2440587.5-2451545.0)}{36525},
\]
\[
s_{\rm GMST}=67310.54841+(876600\cdot3600+8640184.812866)T
+0.093104T^2-0.0000062T^3,
\quad\theta=\operatorname{remainder}(s_{\rm GMST}\pi/43200,2\pi),
\]
\[
R=\begin{bmatrix}\cos\theta&\sin\theta&0\\-\sin\theta&\cos\theta&0\\0&0&1\end{bmatrix},
\quad W=R_y(x_p)R_x(y_p),\quad
\Omega_F=\left[0,0,7.29211514670698\times10^{-5}(1-LOD/86400)\right]^T,
\]
\[
r_e=WRr_T,\qquad v_e=W(Rv_T-\Omega_F\times Rr_T).
\]

The frame-reduction rotation constant and INS constant differ slightly as shown;
the documentation does not silently replace either value. This is TEME→PEF→ECEF
with `eqeterms=0`, not a generic J2000 rotation. The velocity subtraction must not
be omitted. The full covariance transform, when covariance exists, is:

\[
J_{TE}=\begin{bmatrix}WR&0\\-W[\Omega_F]_\times R&WR\end{bmatrix},
\quad P_e=J_{TE}P_TJ_{TE}^T.
\]

Strict standalone conversion requires DUT1, polar motion and LOD, or explicit
approximate mode. Approximate mode declares UT1=UTC, polar motion=0 and LOD excess=0,
and cannot be mixed with explicit EOP. The strict `SatelliteEphemeris` wrapper also
requires an explicit TAI−UTC field; the GMST82 converter itself does not use it.
UTC parsing supports explicit Z/+00:00, rejects leap-second `:60` labels and is
not a complete leap-second/GPS/TAI conversion service. These external time/EOP
limitations must remain visible rather than being presented as precision orbit truth.

**O3 — decoded spacecraft position and nearest candidate**

Decoded coordinate integers have 4 km steps:

\[
r_{\rm decoded}=4000[x_{4km},y_{4km},z_{4km}]^T\ {\rm m},\quad
d_s=\|r_{\rm decoded}-r_{e,s}(t_{\rm IRA})\|.
\]

Use only usable IRA headers with `spacecraft_position` and independently checked
radius 6.5–10.0 million meters. The type itself is a WGS-84 height heuristic:
ground if |h|≤50 km, spacecraft if 100≤h≤2000 km, otherwise undetermined.
Spot-beam ground coordinates do not directly identify an orbit or receiver position.

Require nearest distance≤50 km, runner-up minus nearest≥20 km, and element age≤30
days by default. These are engineering identity gates, not measured covariance.
Age over seven days also receives a review note. A decoded ID is not a NORAD number.

**O4 — session identity evidence**

Two eligible same-ID/same-NORAD positions separated by at least 1 s confirm a
mapping. Copies/older evidence do not increase the count. A conflicting eligible
NORAD candidate quarantines the ID rather than silently reassigning it. Maps are
session-scoped. Offline orbit plots may use a final retrospective map; the
Channel 3 causal producer deliberately rebuilds the map in packet-availability
order and never borrows that final map to backfill earlier measurements.

Optional position-fitted UTC searches remain explicitly exploratory. Their score
is the mean of per-ID median nearest-orbit distances over a supplied offset range,
not independently verified clock correction. A TLE along-track error can be absorbed
into a time fit. Live navigation requires independently characterized timing/model
accuracy; numerical SGP4 reference agreement does not establish real orbit accuracy.

## 21. IRA-initialized Channel 3 identity tracking

This is an upstream frequency-association state machine, **not another EKF**.

**A1 — nominal carriers and IRA seed transfer**

\[
f_{0,c}=1626000000+(2c-1)(500000/24),
\quad f_{0,7}=1626270833.3333333,\quad r_f=f_{0,3}/f_{0,7},
\]
\[
d_{3,\rm seed}=r_f(\hat f_{{\rm RF},7}-f_{0,7}).
\]

Use uniquely packet-matched PASS phase RF when available, otherwise labeled decoder
RF. For pure common geometric Doppler, `D3=r_f D7`; equal Hz is approximate
(about 3.07 Hz difference at a 30 kHz IRA shift). For common fractional term a,
common additive LO term b, and carrier-specific errors eta:

\[
\Delta f_j=f_{0,j}a+b+\eta_j,\quad
\Delta f_3-r_f\Delta f_7=(1-r_f)b+\eta_3-r_f\eta_7.
\]

Thus this transfer is an association prediction with tolerance, not RF calibration.

**A2 — bounded local frequency fit**

For accepted Channel 3 offsets and consistent transferred IRA anchors:

\[
\hat\beta=\frac{\sum_i(t_i-\bar t)(d_i-\bar d)}{\sum_i(t_i-\bar t)^2},\quad
\hat d_3(t)=\bar d+\hat\beta(t-\bar t),\quad
\hat f_{3,\rm track}(t)=f_{0,3}+\hat d_3(t).
\]

The rate stays zero until nondegenerate history spans at least 0.1 s. Keep at most
12 points / 20 s of fitting history, trimming on insertion. The radio predictor
does not use supplied receiver coordinates or a TLE Doppler fit to force a match.

**A3 — association gates and expiry, current defaults**

\[
e_f=f_{\rm measured}-\hat f_{3,\rm track},\quad
G_f=\min(G_{\max},G_0+a_G\max(0,t-t_{\rm last\,evidence})),\quad |e_f|\le G_f,
\]
\[
G_0=G_{\max}=5000\ {\rm Hz},\quad
a_G=\begin{cases}600\ {\rm Hz/s},&\text{history span}<0.5\ {\rm s},\\30\ {\rm Hz/s},&\text{otherwise}.
\end{cases}
\]

Equal base/cap make the effective default constant ±5000 Hz. These growth settings
remain for alternative configurations. They are not noise sigma, R or NIS thresholds.

Expire when reception time minus last accepted IRA/Channel-3 evidence exceeds
**120 s**. Exactly 120 s remains eligible. It is not an IMU hold allowance.
The candidate must also pass a maximum fitted rate magnitude of 600 Hz/s and
two-sided uniqueness: best and runner-up residual magnitudes must differ by more
than 150 Hz, with mutual-best pairing between candidates and tracks in an epoch.
Unresolved crossings/competition remain unassigned, not greedily forced by row order.

**A4 — confirmation, causality and indices**

Initialize only after an available usable IRA with plausible spacecraft position.
Ground packets can refresh an identity previously initialized from spacecraft data.
Radio tracking may start while NORAD remains tentative. Require at least three
Channel 3 detections spanning 0.5 s for radio continuity. Require a separately
confirmed causal NORAD map before creating a navigation candidate.

No candidate with reception time before the initializing IRA's availability may
inherit the ID. Reject old reception times, duplicates, REVIEW quality, known IRA
measurements when their type is actually available, conflicts and excessive slopes.
Accepted-point index starts at 0 per episode and increments only for accepted
Channel 3 detections. IRA anchors/predictions/rejections do not increment it.

The tracker processes nondecreasing availability times. The recording replay uses
frequency context-end sample/Fs and IRA burst-end sample/Fs plus an explicitly
assumed **0.150 s** allowance, not measured CPU latency. Missing frequency context
falls back to reception plus 0.150 s. Its 0.005 s batch window does not cross an
intervening IRA event. A final packet classification/map is not leaked backward.
The live API needs actual availability times. Session-ID/duplicate metadata needs
session rotation in an indefinitely running service; only fitting history is bounded.

**A5 — observation handoff**

`channel3Observation()` populates reception time, UTC, NORAD ID, Channel 3 nominal
carrier, D1 offset and the same-epoch ECEF satellite state. Operational radio/NORAD
confirmation sets its association status; it is not an independently decoded
Channel 3 payload identity. SDR/TX/orbit uncertainty is deliberately left absent
unless characterized elsewhere. Current exports have `navigation_ready=0` and
are not automatically consumed by the navigation application.

## 22. Active provisional calibration and unknown configuration

These are exact **user-selected first-draft** values, not newly certified physical
sensor parameters. The source profile assumes recorded axes as body and a level,
positive-Z-up calibration condition. The nonzero accelerometer GM mean is active.

| Parameter | Active value, X/Y/Z where applicable |
|---|---|
| b_a0 and GM mean mu_a, m/s² | (-0.2134458564625659, 0.10562728357143532, 0.025344754712728346) |
| b_g0, rad/s | (-0.00015757995154609496, -3.8749138851560354e-05, -4.540623218510387e-05) |
| q_a, m²/s³ | (6.2128699544331315e-06, 4.682497229564144e-06, 8.656239113850053e-06) |
| q_g, rad²/s | (8.585017184911433e-08, 1.8459421561297898e-07, 1.8072518736373158e-07) |
| q_ba, m²/s⁵ | (9.278447305612582e-10, 1.3465088988031553e-09, 1.3190611983515626e-09) |
| q_bg, rad²/s³ | (1.0145819295939582e-11, 3.3095684585050996e-11, 4.1039185420696204e-11) |
| tau_a, s | (892.4332014244479, 423.46451157028105, 804.9798548684231) |
| sigma_ba,infinity², (m/s²)² | (4.14019721659794e-07, 2.8509936657835755e-07, 5.309088460058046e-07) |
| q_h, m²/s | 0.0006543339135745086 |
| R_h, m² | 0.00028042025769192935 |
| epsilon_0 / d_0 | 0 / 0 (dimensionless / 1/s), provisional |
| Assumed uniform epsilon range | +/-3 ppm, not +/-3 sigma |
| P_epsilon,0 / P_d,0 | 3e-12 / 1e-16 (dimensionless squared / 1/s²), provisional |
| q_epsilon / q_d | (1e-7)^2/30 1/s / (1e-8)^2/30 1/s³, provisional |
| Bias models | Accelerometer GM, gyro RW, barometer RW |
| Maximum IMU hold / integration substep | 0.25 s / 0.01 s |
| Radio frequency gate / radio identity gap | 5000 Hz / 120 s |

Gyro tau/stationary latent variance are not applicable to the active RW model.
Minute-scale gyro variance is diagnostic, not a latent RW variance. The inactive
barometer GM alternative has tau=525.8741160957807 s,
sigma²=0.28251857229258315 m², q=0.0010744722497090019 m²/s; it is not injected
alongside the active RW model.

Fixed orientation with positive Z upward does not establish perfectly horizontal
X/Y axes or independent attitude truth. Consequently, a mean acceleration offset
computed against a level/9.8 m/s² reference can also contain fixed tilt and gravity
model mismatch. A stationary gyro mean can contain projected Earth rotation if
not independently removed. Internal BNO055 filtering/adaptation can correlate
outputs. These are effective, provisional output-error parameters, not a proven
separation of physical sensor bias from those effects. Active use in source code
does not remove these identifiability limitations.

Still required for a real fused solution:

- Explicit initial position/velocity/attitude/time and altitude bias, plus
  remaining initial deviations or full P0. The three accel-bias and two oscillator
  deviations have profile defaults; the other thirteen remain external.
- Experimental oscillator characterization to replace the now-configured
  provisional epsilon/d priors and PSDs; none is receiver clock time bias/drift.
- Verified UTC/device-clock alignment and uncertainty; Doppler NIS/UTC limits.
- SDR frequency sigma, TX correction/residual variance, orbit covariance or a
  validated alternative/total uncertainty model, and other error budget terms.
- Magnetometer calibration, frame/reference/uncertainty/gates if used; barometer
  datum and gate if used. Pressure-conversion inputs are optional only when a
  valid ellipsoidal altitude is supplied by another justified conversion.
- An actual live or paired-recording adapter that merges simultaneous sensor
  streams with delayed Doppler observations into chronological navigation events.

Long stationary sensor calibration data supplies parameters; it is not the IMU
motion history for an unrelated SDR recording. More samples along one Doppler
curve do not automatically provide independent geometry or solve observability.

## 23. Required diagram boundaries and unsupported extensions

Draw these boundaries explicitly:

1. Upstream acquisition/calibration/synchronization/association is outside the EKF.
2. The filter consumes typed, timestamped frames and never reads a device/file.
3. The current main raw-IQ application exports observations/plots but does not
   launch a populated fused-navigation loop.
4. Static first-draft parameters are separate from P0, nominal biases and runtime R.
5. IRA decoded XYZ belongs to the spacecraft or beam reference, never the receiver.
6. Channel 3 is the navigation-carrier candidate; IRA is the identity/frequency seed.
7. Association tolerance, track timeout, IMU hold and NIS gates are four different things.
8. Supplied receiver position in orbit plots is an input to forward prediction,
   not a position recovered by the EKF.

No current equations estimate time offset, per-satellite clock states, lever arms,
magnetic calibration, TLE error states, propagation-delay states or sensor scale
factors. Do not add them to the state diagram as if they exist.

One scalar Doppler observation has a 1×18 Jacobian and cannot independently
determine receiver position, velocity and oscillator bias in one instant. Usable
observability depends on changing line-of-sight geometry, multiple observations,
inertial propagation, constraints and justified initial uncertainty. A single
magnetic vector leaves rotation about that vector unobserved by itself; one
barometer observation cannot separate absolute height and its bias by itself.
An evolving P is uncertainty conditional on the assumed model, not a guarantee
that biased or unobservable parameters have become correct. Repeated correlated
measurements must not be mistaken for equivalent independent geometry.

For a future lever-arm extension only, one would need `r_A=r+C l_A` and
`v_A=v+C(omega_eb^b x l_A)`, where `omega_eb^b=omega_m-b_g-C^T Omega`, and a
pressure-port model `h_WGS84(r+C l_B)+b_h`. These are **not currently implemented**;
the present mathematical specification has all lever arms zero and H as written.

## 24. Source anchors and reference basis

Source paths are relative to `LEO_INS_EKF/`; the audit manifest accompanying this
document records the exact files read. Important functions/line anchors:

| Function / block | Source |
|---|---|
| Missing configuration / initial P | `src/NavigationEKF.cpp:110`, `:159` |
| Nominal equations / RK4 / bias prediction | `src/NavigationEKF.cpp:199` |
| F/G/Qc | `src/NavigationEKF.cpp:243` |
| Van Loan / substep propagation | `src/NavigationEKF.cpp:283`, `:301` |
| Doppler/magnetic/barometric H | `src/NavigationEKF.cpp:327`, `:338`, `:349` |
| NIS/gain/Joseph | `src/NavigationEKF.cpp:362` |
| Measurement-specific guards | `src/NavigationEKF.cpp:399`, `:437`, `:449` |
| Transactional step / event order | `src/NavigationEKF.cpp:497`, `:505` |
| Error injection / reset | `src/NavigationEKF.cpp:523`, `:537` |
| Gravity / gradient | `src/EarthModel.cpp:15`, `:30` |
| Quaternion exponential / right Jacobian | `src/QuaternionUtils.cpp:22`, `:41` |
| RF Doppler and sensitivities | `src/DopplerModel.cpp:11` |
| Geodetic conversions | `src/CoordinateTransforms.cpp:10`, `:19` |
| Barometer / pressure conversion | `src/BarometerModel.cpp:9`, `:17` |
| Magnetic calibration | `src/MagnetometerModel.cpp:8` |
| Real CSV adapter | `src/HoneywellV5CsvInput.cpp:28` |
| Unconnected live queue / guarded application | `src/main.cpp:66`, `:74` |

The source is the authority for this implementation. Mathematical background is
supported by [Solà's quaternion/ESKF reference](https://arxiv.org/abs/1711.02508),
[Van Loan's matrix-exponential integration work](https://ecommons.cornell.edu/entities/publication/cba38b2e-6ad4-45e6-8109-0a019fe5114c),
[Eigen matrix-function documentation](https://libeigen.gitlab.io/eigen/docs-nightly/unsupported/group__MatrixFunctions__Module.html)
and [Vallado/CelesTrak's SGP4 reference](https://celestrak.org/publications/AIAA/2006-6753/).
Those references do not override the explicit left/global, estimate-minus-truth
convention here. Equations above were transcribed/reconstructed from the local
code; this document is not a verbatim reproduction of those external publications.

## 25. Later opt-in stationary/no-IMU experiment

See `../STATIONARY_NO_IMU_TEST.md` for the later experimental replay path. Sections
7-11 describe the default inertial mode; the stationary mode does not pretend
that missing IMU readings are zero measurements. It retains the stored state
dimensions but conditions on exactly zero ECEF velocity and disables unused
attitude/IMU/barometer covariance rows and columns. Its active errors are
`(delta r[3],delta epsilon,delta d)`.

Its propagation is `r_dot=0`, `epsilon_dot=d`, `d_dot=0` with the same two oscillator
driving PSDs and Van Loan Q block; no IMU-specific force, Earth-rate attitude or
gravity integration is used. The Doppler model, Joseph/injection/reset update and
ECEF-to-WGS84 conversion are unchanged. Unexpected IMU/barometer/magnetic frames
are refused in this mode. Core guards require a zero velocity and zero inactive
covariance rows/columns at initialization.

The separate INI/CSV runner explicitly assumes exact input orbit and UTC, zero TX
error, and a configurable provisional frequency-noise level for the requested
initial experiment. These simplifications are logged, not described as validated
orbit/time accuracy or a production navigation-ready result. It does not change
the source CSVs or retroactively relabel earlier real-data outputs. Source line
numbers in the earlier audit table are historical after this later extension;
locate functions by name in current source.
