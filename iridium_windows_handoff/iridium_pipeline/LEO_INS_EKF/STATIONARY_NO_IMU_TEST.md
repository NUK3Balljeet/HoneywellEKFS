# Stationary Doppler position experiment without an IMU

This mode is for the requested first stationary positioning experiment. It
uses the existing EKF and identified Channel 3 measurements, with an explicit
known-stationary receiver model. It does not produce fake accelerometer/gyro
readings and does not need an IMU, magnetometer or barometer recording.

## Files and command

Edit these three REQUIRED seed values in `config/stationary_no_imu.ini`:

```ini
initial_latitude_deg=YOUR_INITIAL_GUESS
initial_longitude_deg=YOUR_INITIAL_GUESS
initial_ellipsoidal_height_m=YOUR_INITIAL_GUESS
```

These are an initial position guess, not repeated receiver-position observations.
For a meaningful trial, keep the reference position for comparison and try
different, deliberately displaced seeds. Do not interpret a result at the
supplied seed as evidence of a successful position recovery. The EKF is local;
a very distant seed may fail to converge. The default 1000 m initial position
standard deviation is an editable engineering assumption, not measured truth.

Optional known-height experiment: add `fixed_ellipsoidal_height_m=279` to the
same INI to constrain the actual state to 279 m WGS-84 ellipsoidal height. This
assumes that height is exact for the test. It projects the ECEF state and full
covariance onto the constant-height surface; latitude and longitude remain free
to correct. It does not fabricate a barometer measurement or count the same
height as a new independent observation at each sample. Remove/comment the key
to restore the original unconstrained behavior. Older configurations without
the optional key behave as before. For the Pi, `bash enable_fixed_height.sh 279`
enables it in the existing INI while preserving other entries and making a backup.

After running the normal SDR/decoder/orbit/Channel 3 stages, the input is that
recording's `channel3/channel3_doppler_observations.csv`. It already includes the
identified satellite's same-UTC ECEF position and velocity.

PowerShell from `C:\Users\tpfar\Desktop\Honeywell`:

```powershell
.\iridium_pipeline\bin\stationary_doppler_ekf.exe --input '.\iridium_pipeline\results\YOUR_RECORDING\channel3\channel3_doppler_observations.csv' --config '.\iridium_pipeline\LEO_INS_EKF\config\stationary_no_imu.ini' --output '.\iridium_pipeline\results\YOUR_RECORDING\stationary_test_01'
```

Replace `YOUR_RECORDING` with the actual folder name. The output directory must
be new. `build.ps1` now builds/copies this launcher alongside the other stages.
The CMake build also makes `LEO_INS_EKF/build/stationary_doppler_ekf.exe`.
The original SDR pipeline does not silently assume all recordings are stationary;
run this separate experimental stage explicitly.

## What the EKF assumes and estimates

The default propagation remains the existing inertial model. The new opt-in
`PropagationModel::StationaryNoImu` instead assumes, throughout the recording:

```text
r_dot = 0
v_ECEF = 0 exactly
epsilon_dot = d + w_epsilon
d_dot = w_d
```

Receiver position is constant between observations, but each accepted Doppler
update can correct its estimated value. A correction of the estimated fixed
position is not interpreted as physical receiver movement.

The same 19 nominal components / 18 error components remain stored. Only receiver
position (3), fractional frequency error (1), and frequency-error rate (1) are
active for this experiment. Velocity is a known-zero constraint; attitude, IMU
biases and barometer bias are unused placeholders, not calibrated physical
quantities. Their covariance rows/columns must be exactly zero; nonzero nuisance
uncertainty or a moving initial state is rejected. No inertial noise/gravity
propagation is performed. Unexpected sensor observations are rejected rather
than combined with this mode. There is no IMU-hold timer to exceed.

The existing Doppler model, Kalman weighting, NIS gating, Joseph covariance,
error injection and WGS-84 output conversion remain in use:

```text
z_D = received_RF_Channel3 - nominal_Channel3
u = (r_sat-r_receiver)/|r_sat-r_receiver|
h_D = -(f0/c) u^T v_sat + f0*epsilon
```

The existing full-size Van Loan calculation advances the oscillator covariance
with its exact two-noise block. The earlier provisional oscillator assumptions
remain configurable in `config/RtlSdrV3Oscillator.h`. No oscillator parameter
is claimed to have been independently characterized by this test.

## Explicit simplifications for initial results

The settings file requires these acknowledgments:

```ini
assume_exact_orbits_for_test=true
assume_zero_transmitter_error_for_test=true
assume_input_utc_exact_for_test=true
```

These defer orbit accuracy/error modeling and use the upstream UTC values as
given. They are experimental assumptions, not assertions of measured accuracy.
The executable uses zero satellite/TX error terms for this declared scenario;
it does not falsely mark an alternative orbit model as experimentally validated.
Any real orbit, TX, timestamp or frequency-estimator bias can be absorbed into
the estimated receiver position/oscillator states. This experiment cannot
separate those effects or certify the resulting accuracy.

The default per-observation frequency standard deviation is 100 Hz and NIS gate
25. Both are editable engineering starting values, not calibrated noise or an
optimum threshold. The original +/-5000 Hz radio association gate is not used
as a measurement standard deviation. Input `navigation_ready=0` is not rewritten
or promoted to a production readiness claim.

Actual reception intervals in the CSV are used; no 25 Hz sampling or artificial
IMU rate is imposed. UTC columns must have one consistent time origin and the
offline replay stable-sorts rows by reception time without changing timestamps.
Duplicated candidate IDs are rejected. The recorder
is still responsible for coherent metadata; this mode cannot recover missing
true UTC or missing measurements from the IQ file.

## Outputs and interpretation

The new output folder contains:

- `stationary_position_estimates.csv`: one position/oscillator estimate after
  every candidate, latitude/longitude in degrees, ellipsoidal height, ECEF state,
  conditional ECEF standard deviations and accepted/rejected counts.
- `doppler_innovations.csv`: measured and predicted Doppler, their residual,
  NIS, acceptance and reason for each observation.
- `test_assumptions.txt`: actual seed/settings/oscillator values and explicit
  stationary/orbit/TX/UTC assumptions.

If no Doppler measurements are accepted, the executable returns failure and
explicitly warns that the output is only the initial position. Acceptance alone
does not establish a unique solution. One scalar Doppler does not instantaneously
solve position plus oscillator error; sufficiently changing and differing
satellite geometry is still needed. Use repeated seed trials and independent
reference-position comparison. Error bars are conditional on the simplified model.

Only synthetic observations are used in the included automated convergence
checks. They show the software can correct a displaced seed under the assumed
model; they are not experimental field-accuracy results. Existing real RF files,
decoded CSVs and plots are not changed by adding this mode.
