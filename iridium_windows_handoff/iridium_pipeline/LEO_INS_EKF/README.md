# LEO / inertial ECEF error-state navigation framework

This is an independent C++17/Eigen3 subproject inside the Iridium package. It adds
the navigation framework requested in the implementation specification without
changing the existing IQ processing, decoder, plotting code or saved RF results.
It is **not a navigation solution produced from the existing SDR recordings**.
The user-selected **Honeywell V5 first-draft IMU/barometer calibration is active**
through `config/HoneywellV5FirstDraft.h` and `exampleParameters()`. It uses the exact
supplied constants, gyro/barometer random walks and per-axis accelerometer
Gauss-Markov dynamics about the nonzero measured mean. See
[`CALIBRATION_INTEGRATION.md`](CALIBRATION_INTEGRATION.md) for the full parameter
map, equations, logs and executed checks. The 2026-11-23 user-selected
[RTL-SDR V3 oscillator profile](OSCILLATOR_PARAMETERS.md) supplies provisional
zero frequency-error/rate estimates, nonzero initial uncertainties and both
continuous PSDs. These are assumptions pending characterization. Remaining
navigation inputs stay unconfigured; synthetic navigation exists only in tests.
Earlier sample-statistics decisions in `MEASURED_PARAMETERS_REVIEW.md` and offline
analysis reports remain historical; they do not replace this selected profile.

For the first stationary test **without an IMU**, use the separate opt-in
[stationary Doppler replay](STATIONARY_NO_IMU_TEST.md) and
`config/stationary_no_imu.ini`. It holds physical receiver velocity at zero,
uses no fabricated IMU data, and labels orbit/TX/UTC simplifications explicitly.
The default inertial mode and its acquisition requirements remain unchanged.

## Layout and responsibilities

```text
LEO_INS_EKF/
  CMakeLists.txt
  README.md
  VALIDATION.md
  include/
    NavigationEKF.h          NavigationTypes.h       NavigationConfig.h
    NavigationInput.h        QuaternionUtils.h       CoordinateTransforms.h
    ArduinoClock.h           HoneywellV5CsvInput.h
    EarthModel.h             DopplerModel.h          MagnetometerModel.h
    BarometerModel.h         SatelliteEphemeris.h
  src/
    main.cpp                 NavigationEKF.cpp       NavigationInput.cpp
    QuaternionUtils.cpp      CoordinateTransforms.cpp EarthModel.cpp
    DopplerModel.cpp         MagnetometerModel.cpp   BarometerModel.cpp
    SatelliteEphemeris.cpp
    HoneywellV5CsvInput.cpp
  config/EKFParameters.example.h
  config/HoneywellV5FirstDraft.h
  config/RtlSdrV3Oscillator.h
  config/MeasuredSensorParameters.h
  config/Honeywell_Static_EKF_Statistics.csv
  tests/
    TestSupport.h            TestStatePropagation.cpp TestJacobians.cpp
    TestCovariance.cpp       TestMeasurementUpdates.cpp TestInputTiming.cpp
    TestMeasuredParameters.cpp TestFirstDraftCalibration.cpp
  deps/                     locally downloaded Eigen and portable CMake
  satellite_orbits/          dated GP/TLE files, C++ SGP4/ECEF/ID association,
                            forward Doppler CLI, tests and real-data reviews
  build/                    generated library, executable and CTest programs
```

All estimation logic is in `src/NavigationEKF.cpp`: initialization, propagation,
F/G/Q, discretization, scheduling, H/R construction, gating, gain, Joseph update,
error injection and reset. Other modules provide mathematical models/utilities
and an acquisition boundary, not separate filters. There is no runtime MATLAB
or Python dependency in this subproject.

Data flow:

```text
real sensor / recorded-data adapters
   -> calibration, frame conversion, UTC synchronization, satellite association
   -> chronologically ordered NavigationInputFrame
   -> NavigationEKF::step
   -> corrected NavigationState + covariance + diagnostics
```

`NavigationInput` is a simple queue/handoff, not a sensor driver or file parser.
It works with either a playback producer or a real-time producer. It does not
download TLEs or read SDR hardware. The EKF never accesses a file or device.

## State, frames and conventions

Nominal state: `[r_e(3), v_e(3), q_b_e(4), b_a(3), b_g(3), epsilon, d, b_h]`.
There are **19 stored components** and **18 independent errors**.

| Error indices | Nominal quantity | Error / covariance units |
|---|---|---|
| 0-2 | ECEF position | m |
| 3-5 | Rotating-frame ECEF velocity | m/s |
| 6-8 | Body-to-ECEF attitude quaternion | ECEF small rotation, rad |
| 9-11 | Body accelerometer bias | m/s^2 |
| 12-14 | Body gyroscope bias | rad/s |
| 15 | Fractional reported-frequency bias, epsilon | dimensionless |
| 16 | Rate of fractional bias, d | 1/s |
| 17 | Barometric altitude bias | m |

ECEF velocity is the time derivative of ECEF position in the rotating Earth frame,
not an inertial velocity expressed in ECEF axes. NED is only a display/utility
frame. Heights are WGS-84 **ellipsoidal**, not pressure altitude or orthometric
height. Geodetic interface angles are radians. UTC is represented as Unix seconds
from an external adapter; its leap-second/time-scale handling must be validated.

Hamilton multiplication and scalar-first mathematical notation `[w,x,y,z]` are
used. Eigen's constructor takes `(w,x,y,z)`, but `coeffs()` stores `[x,y,z,w]`.
Use `scalarFirst()` for display/serialization. Quaternion sign does not change
the rotation. Quaternions are normalized after propagation and injection.

Errors are **estimate minus truth**:

```text
delta r = r_hat - r_true              (similarly for additive states)
C_hat = Exp([delta theta_e]x) C_true   (left/global attitude error)
y = h(x_hat) - z
estimated_error = K y
x_corrected = x_predicted - estimated_error  (additive components)
C_corrected = Exp(-[estimated_theta]x) C_predicted
```

This convention controls every Jacobian and update sign. A 19x19 covariance is
never used.

## Nominal ECEF propagation

With `C = C_b_e`, corrected force `f = f_measured - b_a`, Earth angular velocity
`Omega`, and corrected body inertial rate `w = w_measured - b_g`:

```text
r_dot = v
v_dot = C f + g_grav(r) - 2 Omega x v - Omega x (Omega x r)
C_dot = C [w]x - [Omega]x C
```

`EarthModel` implements central plus J2 gravitational acceleration with WGS-84
reference constants. Gravitational acceleration EXCLUDES centrifugal acceleration;
`effectiveGravity()` adds it once. This is an explicit gravity approximation, not
a full gravity-harmonic/terrain or Earth-orientation model.

Translation uses RK4 with stage attitudes and stage bias values. Attitude uses
left Earth rotation and right body rotation exponential updates. For constant
body rate and random-walk bias the attitude update is exact over the held sample;
Gauss-Markov gyro bias uses its midpoint value, a second-order approximation.
Smaller configurable substeps limit integration error. No coning/sculling
compensation or high-dynamics accuracy certification is claimed.

Bias models are explicitly chosen:

```text
Random walk:   b_dot = w_b             (no artificial decay)
Gauss-Markov:  b_dot_i = -(b_i - mean_i)/tau_i + w_b_i
epsilon_dot = d + w_epsilon
d_dot = w_d
b_h_dot = w_h
```

Nominal GM biases use exact exponential reversion to the configured mean.
The active accelerometer mean is B_A0; each axis has its supplied tau. Scalar-tau,
zero-mean configuration remains available for existing generic callers.
Process noise enters covariance,
not fabricated random perturbations of the nominal solution.

## F, G, process noise and covariance

Nonzero continuous dynamics blocks are:

```text
F_rv       = I
F_vr       = d effectiveGravity / d r       (analytic J2 + centrifugal gradient)
F_vv       = -2 [Omega]x
F_vtheta   = -[C f]x
F_vba      = -C
F_thetatheta = -[Omega]x
F_thetabg  = -C
F_baba     = -diag(1/tau_a_i) for GM, zero for RW
F_bgbg     = -diag(1/tau_g_i) for GM, zero for RW
F_epsilon,d = 1
```

The 15 noise components are `[n_a(3), n_g(3), w_ba(3), w_bg(3), w_epsilon, w_d, w_h]`.
For measured IMU = truth + true bias + measurement noise, estimate-minus-truth
gives `G_v,na = C`, `G_theta,ng = C`, and negative identity entries for true bias,
oscillator and barometer driving noise. Noise components are currently modeled
as independent, with per-axis IMU PSDs. Correlated input noise is not silently
assumed characterized.

| Matrix | Dimensions |
|---|---|
| F, Phi | 18x18 |
| G | 18x15 |
| Qc | 15x15 |
| G Qc G^T, Qd, P | 18x18 |
| Doppler H | 1x18 per satellite observation |
| Magnetic H | 3x18 |
| Barometric H | 1x18 |
| Satellite-state Doppler sensitivity J_s | 1x6 |
| Satellite covariance P_s | 6x6 |
| Kalman gain | 18xm for an m-component update |

PSDs use `E[w(t) w(t')^T] = Qc delta(t-t')`. They are continuous covariance
intensities, not discrete sample variances or unexamined noise-density numbers.
Units and missing-value handling are in `NavigationConfig.h` and the example.

At each substep F/G are frozen at the propagated nominal midpoint. Van Loan uses
Eigen's matrix exponential (not coefficient-wise exponentiation):

```text
exp([F L; 0 -F^T] dt) = [Phi B; 0 Phi^-T], where L = G Qc G^T
Qd = B Phi^T
P_minus = Phi P_plus Phi^T + Qd
```

This integral is exact for the frozen linear system; freezing a nonlinear system
is an approximation. Known zero-dynamics, integrated-random-walk and GM examples
test discretization independently of the navigation trajectory.

Initial P is either an explicitly supplied full covariance or the squares of
all 18 configured error standard deviations. The V5 profile fills absent
accelerometer-bias deviations from SIGMA_BA2. The oscillator profile supplies
sigma_epsilon=3e-6/sqrt(3) and sigma_d=1e-8; the other 13 remain external.
An explicit full P0 stays authoritative; leave all std optionals empty for that
alternative. No default identity is inserted. See OSCILLATOR_PARAMETERS.md.
PSD checks scale by standard deviations to prevent large position units from
hiding small invalid oscillator blocks. Symmetry/PSD have a dimensionless
`1e-10` floating-point tolerance after scaling. No eigenvalue clipping or jitter
repairs conceal an invalid P. Tiny antisymmetry is averaged only after validation.
Non-finite values, negative diagonal variance and zero-variance/nonzero-cross
inconsistencies are rejected. Fatal initialization/step failures are transactional.

## Measurement models and updates

### Doppler

Inputs are **received RF minus a known nominal transmit carrier**, in Hz. Do not
pass absolute RF frequency as a Doppler observation or subtract the center again.
For the existing pipeline, the adapter must select the correct nominal carrier
and a verified satellite association; a channel hypothesis is not sufficient.

```text
rho_vector = r_sat - r_receiver
rho = norm(rho_vector), u = rho_vector/rho
w = v_sat - v_receiver
range_rate = u^T w
predicted_Doppler = -f0/c * range_rate + f0 * epsilon + calibrated_TX_offset
```

Positive epsilon means reported RF is biased upward. It is an effective
fractional-frequency measurement-bias state, not a literal tuner setting. A
receding satellite gives negative geometric Doppler. TX-corrected input may
explicitly declare that correction was already applied; otherwise a known offset
is required. An unknown TX offset is never silently set to zero.

```text
H_r = f0/(c*rho) w^T (I-u u^T)
H_v = f0/c u^T
H_epsilon = f0
J_sat = [-H_r, -H_v]
R = sigma_SDR^2 + J_sat P_sat J_sat^T + variance_TX + variance_other
```

Components must be independently justified, including explicitly supplied zeros
where physically justified. With no P_sat, a validated alternative orbit-variance
model is required. An explicitly validated TOTAL variance may replace the entire
sum. It is not added to that sum. Satellite covariance and alternative orbit
variance cannot both be added. There is no fabricated TLE-age/error formula.

**Important limitation:** orbit and transmitter errors can persist across bursts,
and measurements may share oscillator/model errors. Sequential scalar R inflation
does not represent those temporal/cross-satellite correlations. The caller must
validate observation independence or extend the estimator before relying on its
reported uncertainty. This version does not estimate independent satellite errors.

### Magnetometer

```text
calibrated_field = soft_iron * (raw_field - hard_iron)
predicted_body_field = C^T B_ecef
H_theta = C^T [B_ecef]x
H_r = C^T magnetic_reference_spatial_gradient  (when supplied)
```

Already calibrated samples require an explicit verification flag. Otherwise both
calibration terms are required. Raw measurement covariance is transformed by the
soft-iron matrix. Reference covariance is rotated into body axes and added unless
an explicitly declared total covariance already includes it. Field-strength and
3-DOF NIS gates are required. No magnetic-field model is fabricated.

The measured Honeywell profile supplies an alternative SENSOR-frame covariance
in tesla^2. It requires verified applicability and an explicit proper mounting
rotation before `R_body = C_s_b R_sensor C_s_b^T`. This precedes the existing
soft-iron covariance transformation. Per-observation R and configured body R keep
their existing priority; the candidate is never added to another sensor R.
Profile availability does not assert magnetic calibration or independence.

The supplied field is evaluated at the current nominal position/time. If no
gradient is provided, it is treated as locally constant for that update, an
explicit analytical simplification. A single magnetic vector does not observe
rotation about that vector by itself.

### Barometer

```text
predicted_altitude = WGS84_ellipsoidal_height(r) + b_h
H_r = outward ellipsoid-normal unit vector at r
H_bh = 1
```

Only WGS-84 ellipsoidal input is accepted. Convert orthometric/pressure altitude
upstream with characterized datum/calibration uncertainty. The optional pressure
helper requires explicit reference pressure, temperature, lapse rate, gas constant,
gravity and reference ellipsoidal height. It assumes an ideal lapse/isothermal
atmosphere and does not supply its own uncertainty model.

### Common update and reset

```text
y = prediction - observation
S = H P H^T + R
NIS = y^T solve(S,y)                     (configured rejection threshold)
K = solve(S,H P)^T                     (no explicit inverse)
estimated_error = K y
P_Joseph = (I-KH) P (I-KH)^T + K R K^T
inject estimated_error into nominal state by subtraction / left rotation
P_reset = J_reset P_Joseph J_reset^T
```

The attitude block of J_reset is the SO(3) right Jacobian of the injected error,
`Jr(theta) = I - [theta]/2 + ...`. The exact local differential of
`Log(Exp(-theta_hat) Exp(theta_hat + perturbation))` is implemented and tested.
The local error mean is discarded; **P is not reset to zero**.

Missing calibration, R, gate, association, UTC or orbit information rejects only
that measurement with a diagnostic. Invalid essential propagation configuration
prevents initialization. Numerical failures throw, rather than being logged as
successful updates. Measurements require positive definite R and innovation S;
P itself may be positive semidefinite.

## Asynchronous input and public interface

`NavigationInputFrame` groups:

- `EventTime`: monotonic timestamp/validity, optional UTC, UTC uncertainty and
  synchronization status.
- Optional `ImuMeasurement`: body specific force, angular velocity, timestamp/validity.
- Optional `MagnetometerMeasurement`: vector, reference, calibration assertion,
  covariance/reference uncertainty, optional spatial gradient and validity.
- Optional `BarometerMeasurement`: altitude, datum, covariance and validity.
- A vector of `DopplerObservation`: satellite ID, nominal carrier, measured offset,
  frequency/TX uncertainties, association status, observation UTC and SatelliteState.
  SatelliteState carries typed frame, ECEF position/velocity, UTC, TLE epoch/age
  and optional 6x6 covariance.

Every measurement in a frame must have that frame's actual event timestamp.
Different timestamps require separate frames. Measurement/event comparison uses
1 ns monotonic and 1 us Unix-double roundoff tolerances; these are not claims of
sensor synchronization accuracy. Doppler separately requires a configured UTC
uncertainty bound and an external synchronization assertion.

IMU values at t are held **forward** over `[t,next_IMU_time)`. Before applying
external measurements at t, the filter propagates with the preceding IMU sample.
The new IMU at t is used only for future intervals. The first sample must exist
at the initialization epoch before any later propagation. A configured maximum
IMU hold age prevents silent propagation across acquisition gaps.

Frames are chronological; equal timestamps are permitted. The provider and EKF
reject delayed observations. No history replay/fixed-lag smoother is implemented.
An upstream adapter must buffer/reorder events before submission, or explicitly
drop/report late ones. Do not relabel arrival time as observation time. The queue
is not thread-safe; a live acquisition adapter owns concurrency, bounded buffering,
backpressure, wakeup and duplicate-detection policies. Stream playback one event
at a time rather than enqueueing an entire recording.

Primary public methods:

```cpp
void initialize(const NavigationState&, const EKFConfiguration&);
void step(const NavigationInputFrame&);
const NavigationState& getState() const;
const ErrorMatrix& getCovariance() const;
const EKFDiagnostics& getDiagnostics() const;
```

Public, stateless mathematical inspection/test functions (all implemented in
`NavigationEKF.cpp`) are `missingConfiguration`, `propagateNominal`,
`linearizeDynamics`, `discretize`, `linearizeDoppler`, `linearizeMagnetometer`,
`linearizeBarometer`, `injectError`, `resetJacobian`, and `covarianceValid`.
Their complete typed signatures are in `include/NavigationEKF.h`.

Example host sequence, using **real supplied** state/configuration and frames:

```cpp
leo::NavigationEKF ekf;
ekf.initialize(initialState, calibratedConfiguration);
leo::NavigationInputFrame frame;
while (recordedOrLiveAdapter.getNextInputFrame(frame)) {
    ekf.step(frame);
    consume(ekf.getState(), ekf.getCovariance(), ekf.getDiagnostics());
}
```

For the provided nonblocking queue, `getNextInputFrame` returning false means
temporarily empty until `finished()` is true; a real-time host must wait for its
producer's next event rather than treating temporary emptiness as EOF. `main.cpp`
is a guarded integration entry point with optional streaming V5 CSV playback
(`--imu-csv FILE`) and an input-only timing/freshness audit (`--audit-v5-csv FILE`).
The CSV adapter converts gyro units once, reads raw accelerations, preserves actual
Arduino times/gaps and emits only fresh, explicitly datum-converted barometer data.
It prints SI states, scalar-first quaternion, geodetic/NED display, error standard
deviations, and acceptance/rejection diagnostics after each supplied frame.

## Parameters still requiring real data

All production unknowns remain `std::optional`/explicit unconfigured statuses in
`config/EKFParameters.example.h`, configuration structs or observation structs.
Unknown values are not replaced by zero. Explicitly configured zero is distinct
from missing, but requires physical justification. Numerical constants such as
the integration substep and roundoff tolerances are not sensor calibrations.

| Required information | Units / source and intended determination | Needed for |
|---|---|---|
| Initial position, velocity, quaternion | m, m/s, rotation; independent survey/alignment | Initialization |
| Initial accelerometer/gyro biases | Active supplied B_A0 / B_G0 | Configured by V5 profile |
| Initial oscillator frequency error/rate | Both zero; provisional, with nonzero uncertainty | Configured by RTL-SDR V3 profile |
| Initial barometer bias | m; independent height/reference data | Initialization |
| Other 13 initial error standard deviations or full P | State-error units above; accel-bias and oscillator defaults supplied | Initialization |
| Accel/gyro white-noise PSDs, per axis | Supplied Q_A / Q_G | Configured by V5 profile |
| Accel/gyro bias driving PSDs | Supplied Q_BA / Q_BG | Configured by V5 profile |
| RW/GM selection and GM tau if used | Gyro RW; accel nonzero-mean per-axis GM / TAU_A | Configured by V5 profile |
| Fractional frequency and drift PSDs | (1e-7)^2/30 1/s; (1e-8)^2/30 1/s^3; provisional assumptions pending characterization | Configured by RTL-SDR V3 profile |
| Barometer bias driving PSD | Supplied Q_H, m^2/s | Configured by V5 profile |
| IMU hold age | User-selected maximum 0.25 s; rejects older held samples | Configured gap policy |
| Magnetic hard/soft iron or verified external calibration | Field units / dimensionless; calibrated sweeps | Magnetic update |
| Magnetic covariance applicability/mounting, field reference/uncertainty, norm and NIS gates | Measured sensor covariance now supplied; operating-mode/frame/reference validation remains required | Magnetic update |
| Datum-consistent barometer measurement and NIS gate | R_H supplied; datum and acceptance gate remain external | Barometer update |
| Pressure/atmosphere reference if raw pressure used | Pa, K, K/m, J/(kg K), m/s^2, m | Pressure helper |
| Known nominal carrier and verified satellite association | Hz / identity; waveform/decoded evidence | Doppler update |
| SDR frequency standard deviation | Hz; known-signal residual characterization | Doppler update |
| TX frequency correction and residual variance | Hz, Hz^2; transmitter characterization | Doppler update |
| Satellite covariance or validated alternative | [m,m/s] covariance or projected Hz^2; orbit truth comparisons | Doppler update |
| Other independent frequency variance OR validated total R | Hz^2; error-budget validation without double counting | Doppler update |
| Doppler NIS gate and synchronized UTC bound | Dimensionless, s; innovation/timing validation | Doppler update |
| Valid TLE epoch/age, UTC and Earth orientation | s, rad; validated time/EOP sources | External ephemeris |

An initial value of zero is allowed only when it is an explicit justified estimate,
with a defensible associated uncertainty. Filling missing entries merely to make
the executable run defeats the purpose of these guards.

## SGP4 and existing SDR integration boundaries

The concrete C++ implementation is now in
[`satellite_orbits/`](satellite_orbits/README.md). It selects the newest dated
GP/TLE snapshot, propagates through SGP4 into TEME, converts position/velocity to
ECEF, associates decoded spacecraft positions with NORAD objects and retains
session ID mappings. It also exports geometric Doppler and joins existing precise
frequency measurements. Python only plots its CSVs. Real 5/10-minute reviews,
including nominal-time and separately labeled exploratory alignment variants,
are in `satellite_orbits/results/review_20261117/README_RESULTS.md`.

`SatelliteEphemeris` is explicitly `BackendUnavailable` by default. It requires
both an independently validated SGP4 TEME propagation callback and a validated
TEME-to-ECEF conversion callback. Earth orientation includes UT1-UTC, TAI-UTC,
polar motion and excess length of day. Conversion must include rotating-frame
velocity terms and transform the complete satellite covariance. A frame label
alone is not validation. No raw TEME result is treated as ECEF.
`orbits::sgp4Backend()` supplies concrete, reference-tested callbacks for this
interface. Calling `setBackend()` installs them; numerical conformance does not
supply an actual TLE orbit covariance. The standalone CLI permits explicitly
tagged approximate EOP for coarse review; strict navigation input requirements
remain unchanged.

The existing SDR pipeline remains separate. Its phase-frequency outputs already
include the configured RF center. An adapter must subtract the verified nominal
carrier exactly once, preserve actual observation timestamps, characterize frequency
uncertainty and TX correction, attach verified satellite identity, and obtain a
same-time ECEF orbit state with characterized uncertainty. Decoder satellite IDs
or decoded coarse spacecraft coordinates alone do not supply that orbit covariance
or a validated precision ephemeris. No automatic adapter currently promotes those
CSV rows to accepted navigation measurements.

This 18-state model has receiver frequency bias/drift but **no independent absolute
time-bias state**. Accurate synchronization is required. An additional time state
may be necessary for an actual receiver. Light-time iteration, precision Sagnac/
relativistic propagation, antenna/IMU lever arms and high-dynamics mechanization
are outside the specified first-order point-receiver model.

## Build and run on this workstation

Portable CMake 3.31.6 and Eigen 3.4.0 are in `deps/`. The existing UCRT64 GNU
13.1.0 compiler is used; no system-wide package or PATH installation was made.
Run these PowerShell commands from `C:\Users\tpfar\Desktop\Honeywell`:

```powershell
$project = Join-Path (Get-Location) 'iridium_pipeline\LEO_INS_EKF'
$tools = Join-Path $project 'deps\cmake-3.31.6-windows-x86_64\bin'
$env:Path = 'C:\msys64\ucrt64\bin;' + $env:Path
& "$tools\cmake.exe" -S $project -B "$project\build" -G 'MinGW Makefiles' `
    '-DCMAKE_CXX_COMPILER=C:/msys64/ucrt64/bin/g++.exe' `
    '-DCMAKE_MAKE_PROGRAM=C:/msys64/ucrt64/bin/mingw32-make.exe' -DCMAKE_BUILD_TYPE=Release
& "$tools\cmake.exe" --build "$project\build" --parallel 2
& "$tools\ctest.exe" --test-dir "$project\build" --output-on-failure -V
& "$project\build\leo_ins_ekf.exe"
```

The last command is expected to exit **2** and list missing deployment parameters
with the active sensor profile but still-missing unrelated navigation settings. Exit 3 means no input adapter supplied frames after
configuration; exit 1 is a runtime failure. It never fabricates a trajectory.

On another machine, install CMake >=3.20, a C++17 compiler and Eigen3 >=3.4, then:

```text
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

Eigen can also be supplied with `-DEIGEN3_INCLUDE_DIR=/path/to/eigen-3.4.0`.
Acquisition integrations link to CMake target `leo_navigation`. Windows GNU
executables require the UCRT64 runtime DLL directory on PATH. Build scripts do not
download anything; downloaded dependencies remain local and keep their licenses.

## Validation, limitations and next work

The confirmed-stationary **84.53-minute V5 recording** is characterized in
[`analysis/long_stationary_20261117/README_RESULTS.md`](analysis/long_stationary_20261117/README_RESULTS.md).
The C++ target `calibrate_stationary_v5` uses actual unwrapped device times,
gap-aware local spectra, exact OU/RW covariance for observed window averages,
temperature covariates, likelihood uncertainty, sub-record/rebin checks and
excursion sensitivity. `tools/plot_long_calibration.py` only plots its outputs.
The directory contains all result CSVs, 12 diagnostic figures, `calibration.json`
and a compiled/checked C++ calibration export, `HoneywellV5Calibration.h`.
The earlier offline `CalibrationBundle.h` keeps candidates separate from an unconfigured approved
`EKFConfiguration`; this offline analysis does not configure navigation.
Useful effective white-band levels were obtained, but no slow-bias process passed
all identification/stability requirements. The report explains why finite fits
do not establish physical bias correlation times or atmospheric/sensor separation.
The later explicit user-selected first-draft profile activates the supplied new
constants as described in `CALIBRATION_INTEGRATION.md`; the offline estimates
are neither overwritten nor substituted for those constants.

Offline analysis of the supplied timestamped stationary recording is now available
in `analysis/static_noise_fit/RESULTS_REVIEW.md`. The C++ target
`estimate_sensor_noise` computes gap-aware short-window PSD candidates and exact
irregular-time white/GM/RW likelihood fits; `tools/plot_noise_analysis.py` only
plots its CSV outputs. It never extends the record or updates deployment parameters.
Identifiability, residual correlation and barometer spike sensitivity are reported
alongside numerical fits. These results do not constitute long-term calibration.

See `VALIDATION.md` and `build/Testing/Temporary/LastTest.log` for actual executed
results. Tests check equations, signs, invariants and failure behavior using
**synthetic test-only navigation inputs**, plus exact measured-profile checks and
guarded covariance use. They do not demonstrate a navigable satellite
geometry, observability of all 18 states, real measurement accuracy, filter
consistency, or flight readiness.

Before UAV testing: obtain/calibrate the actual sensors, validate timestamps and
clock behavior, integrate real streaming/playback adapters, integrate and validate
SGP4/frame conversion with real orbit uncertainty, verify antenna/sensor frames,
analyze observability and correlated errors, then perform recorded-data replay,
Monte Carlo NEES/NIS validation and independent navigation-truth comparisons.
A single Doppler observation cannot determine all 18 errors; adding states does
not itself make them observable. Benchmark the matrix exponential and diagnostics
on the target hardware before calling the implementation real-time capable.

## Mathematical and dependency references

- [Solà, Quaternion kinematics for the error-state Kalman filter](https://arxiv.org/abs/1711.02508).
  Conventions here are explicitly estimate-minus-truth, not blindly copied signs.
- [Van Loan, Computing integrals involving the matrix exponential](https://ecommons.cornell.edu/entities/publication/cba38b2e-6ad4-45e6-8109-0a019fe5114c).
- [NGA WGS-84 reference](https://earth-info.nga.mil/?action=wgs84&dir=wgs84).
- [Eigen matrix functions](https://eigen.tuxfamily.org/dox/unsupported/group__MatrixFunctions__Module.html).
- [Eigen CMake integration](https://eigen.tuxfamily.org/dox/TopicCMakeGuide.html).
