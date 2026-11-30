# RTL-SDR Blog V3 oscillator configuration

2026-11-25 update: the actual `config/stationary_windows_live.ini` now explicitly
selects `rtl_sdr_hf_provisional_20261125.ini`, based on the one-hour 5MHz recording
under the operator's provisional HF-to-1.6GHz assumption. Read
`../results/function_generator_5MHz_20261125_175400_14b74f_analysis_20261125_v2/README_CALIBRATION.md`
for fitted values, phase-disturbance exclusion and limitations. Subsequent
startup revision 3 replaces the compiled defaults as well as the selected
profile. Current startup sigma is **3ppm bias** and **1e-9/s drift**; variances
are **9e-12** and **1e-18**, initial cross covariance zero. Means are
-5.2484590723438594e-6 and -1.0044365484823976e-11/s; Q values are
3.1773129388971288e-19/s and 4.488073817207852e-22/s^3. Read
`../../OSCILLATOR_STARTUP_20261125.md` for rationale, logging and verification.
Generator accuracy, RF transfer and field convergence remain unverified.

The model and index discussion below remains applicable. Its old numerical
tables and verification counts are retained as historical documentation of the
2026-11-23 engineering prior; they do not describe current deployment defaults.

## Historical 2026-11-23 prior

All uncertainty and driving-noise values below are **provisional assumptions
pending characterization**. They are not experimental measurements or
manufacturer-provided noise specifications. No EKF states have been added or
removed. The state represents effective fractional reported-frequency error,
not receiver clock time bias or time drift.

## Parameters and configuration

Edit `config/RtlSdrV3Oscillator.h`, or override the corresponding configuration
fields after `exampleParameters()`. Generic callers may continue to provide their
own initial states, PSDs and covariance without selecting this profile.

| Parameter | Value | Units / interpretation |
|---|---:|---|
| Initial fractional frequency error epsilon_0 | 0 | dimensionless; not independently calibrated |
| Assumed fractional error range | +/-3 ppm | Uniform assumed range, NOT +/-3 sigma |
| Initial fractional error variance | 3e-12 | dimensionless squared |
| Initial frequency-error rate epsilon_dot_0 | 0 | 1/s |
| Provisional drift-rate standard deviation | 1e-8 = 0.01 ppm/s | 1/s |
| Initial drift-rate variance | 1e-16 | 1/s^2 |
| Fractional-frequency driving PSD q_epsilon | (1e-7)^2/30 = 3.333333333333333e-16 | 1/s |
| Frequency-drift driving PSD q_d | (1e-8)^2/30 = 3.333333333333333e-18 | 1/s^3 |

For a uniform distribution on [-a,a], variance is a^2/3; the initial epsilon
standard deviation is therefore 3e-6/sqrt(3), approximately 1.73205 ppm.
The EKF uses this mean/covariance; it does not propagate an exact bounded-uniform
distribution or enforce a hard +/-3 ppm bound after updates.

The default deployment uses initial-standard-deviation initialization: it fills
the oscillator standard deviations and initialization overrides alongside the V5
sensor profile. The other initial navigation quantities remain required.
If a caller explicitly supplies a full P0 instead, that matrix remains
authoritative, including its covariance and cross-covariances. The profile does
not overwrite it or introduce conflicting standard-deviation entries. A caller
choosing full P0 must enter the desired oscillator block there explicitly.

## Exact indices and active path

All indices here are zero based. The nominal state is a struct, not a flat array;
the nominal ordinals below refer to documented order
`[r(3),v(3),q_wxyz(4),ba(3),bg(3),epsilon,d,bh]`.

| Quantity | Nominal component ordinal / field | Error-state P index | Qc driving-noise index |
|---|---|---:|---:|
| epsilon | 16 / `fractional_frequency_bias` | 15 (`FrequencyBias`) | 12 |
| epsilon_dot, called d in source | 17 / `fractional_frequency_drift_s_inv` | 16 (`FrequencyDrift`) | 13 |

1. `exampleParameters()` applies `applyRtlSdrV3Oscillator(p.filter)`.
2. Its optional initial-state overrides are validated as finite by
   `NavigationEKF::missingConfiguration()`.
3. `initialize()` copies those overrides into the actual nominal state once.
   The existing initial-standard-deviation path squares them into P(15,15)
   and P(16,16). Missing unrelated quantities are not fabricated.
4. `linearizeDynamics()` keeps F(15,16)=1, G(15,12)=-1,
   G(16,13)=-1, and loads the two PSDs into Qc(12,12) and Qc(13,13).
5. The existing full 36x36 Van Loan discretization computes Qd and its
   oscillator cross-covariance. No separate Q block is added afterward.
6. `main.cpp` prints the active provisional parameters before checking remaining
   startup requirements. It still refuses an unconfigured navigation run.

The negative G entries follow the existing estimate-minus-truth error convention.
They do not change the covariance of independent zero-mean driving noises.
Neither state is reset to its initial value during propagation or correction.

## Dynamics, units and exact covariance

Continuous truth model, with seconds as the time unit:

```text
epsilon_dot = d + w_epsilon
d_dot       = w_d
E[w(t) w(t')^T] = diag(q_epsilon,q_d) delta(t-t')
```

Nominal propagation has epsilon_next=epsilon+d*h and d_next=d; no random
samples are injected into the nominal state.

```text
Phi_osc = [1 h; 0 1]
Q_osc   = [q_epsilon*h + q_d*h^3/3, q_d*h^2/2;
           q_d*h^2/2,                q_d*h]
P_next  = Phi P Phi^T + Qd
```

This is the oscillator block of the existing full-system calculation, not a new
filter. Full P retains navigation/oscillator cross-covariances and existing
measurement updates. The code uses actual event-time differences in seconds,
with its existing numerical substeps.

Q_osc is symmetric. For h>0 and these positive PSDs its determinant is
`q_epsilon*q_d*h^2 + q_d^2*h^4/12 > 0`, so the block is positive definite
(and therefore positive semidefinite). At h=0 it is zero.

At 30 seconds, the direct frequency-noise contribution has sigma=0.1 ppm.
The drift state acquires sigma=0.01 ppm/s; its integrated contribution to
epsilon is sqrt(q_d*30^3/3)=0.173205 ppm. Combined process-only epsilon sigma
is **0.2 ppm**, excluding initial-state uncertainty. At the Channel 3 nominal
frequency this is approximately 325.22 Hz. This is the consequence of the
requested two-noise model, not a measured oscillator stability figure.

## Verification

`TestOscillatorParameters` exercises actual configured initialization, nonzero
initial covariance, configurable replacements, preservation of explicit full P0,
the exact oscillator Q block within full-system Van Loan at variable time steps,
symmetry/PSD, recursive substepped covariance growth and unchanged non-oscillator
F/G/Qc entries. Existing navigation, Jacobian, sensor, Doppler, orbit and radio
association tests remain enabled.

The application still needs the remaining initial state/covariance, measurement
uncertainties, gates, synchronized clocks and combined input producer. These
provisional oscillator values do not establish calibration or navigation accuracy.

Executed validation: Release build succeeded; all **12 CTest suites / 126 named
checks** passed, including seven oscillator checks. Guarded startup returned the
expected exit 2, printed the active assumptions and listed only the unrelated
initial navigation state plus 13 missing standard deviations. Evidence is in
`build/oscillator_update_tests_20261123.log`,
`build/Testing/Temporary/LastTest.log` and
`build/oscillator_startup_20261123.log`. The packaged Channel 3 launcher was
refreshed from the rebuilt target so its readiness report uses the new defaults.

## Changed-file and line map

Line anchors refer to the source after this update; they identify changed sections,
not an instruction to replace an entire function. Existing unrelated working-tree
changes were preserved.

| File | Line anchor(s) | Change |
|---|---|---|
| `config/RtlSdrV3Oscillator.h` | 1, 12, 24, 38 | New configurable assumptions, configuration application and printed parameter report |
| `config/EKFParameters.example.h` | 8, 42, 125 | Select oscillator profile on the real deployment path |
| `include/NavigationConfig.h` | 55 | Optional explicit initial oscillator frequency-error/rate overrides |
| `include/NavigationTypes.h` | 34 | Clarify existing state units/meaning; no state added or removed |
| `src/NavigationEKF.cpp` | 112, 167 | Validate and apply initial oscillator estimates once |
| `src/main.cpp` | 43 | Print active provisional oscillator parameters |
| `tests/TestOscillatorParameters.cpp` | 1 | Seven new configuration, covariance and integration checks |
| `tests/TestFirstDraftCalibration.cpp` | 1, 15, 49 | Use active oscillator defaults and update initialization expectations |
| `CMakeLists.txt` | 75 | Register the oscillator test executable/suite |
| `README.md` | 12, 208, 413 | Current profile, covariance and parameter status tables |
| `CALIBRATION_INTEGRATION.md` | 12, 46, 133 | Distinguish V5 calibration from later oscillator assumptions |
| `VALIDATION.md` | 253 | Executed oscillator validation/results |
| `docs/EKF_COMPLETE_EQUATIONS_20261120.md` | 7, 222, 1309 | Updated priors/PSDs, missing-input list and source anchors |
| `docs/AI_DIAGRAM_BRIEF_20261120.md` | 278 | Show oscillator values as provisional, no longer missing |
| `OSCILLATOR_PARAMETERS.md` | 1 | Full parameter table, index/units map, covariance proof and verification |

Generated executables/build outputs were rebuilt as usual. The DSP recordings,
measurement CSVs and plots were not reprocessed. The existing dynamics,
discretization, IMU and observation-model equations were not changed.
