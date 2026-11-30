# Copy-ready AI brief: the complete Honeywell navigation framework

Use this brief together with `EKF_COMPLETE_EQUATIONS_20261120.md`, which is the
source-grounded mathematical specification. The specification's equation labels
are the authoritative content references. Produce a diagram of the **existing
implementation**, with missing runtime connections explicitly marked. Do not
silently invent hardware feeds, calibration values, satellite truth or states.

Later optional experiment: `../STATIONARY_NO_IMU_TEST.md` describes an opt-in
stationary Doppler-only replay. If diagramming that path, show fixed physical
receiver velocity zero, no IMU observations and only position/oscillator active.
Do not draw invented zero-valued IMU samples. Keep this test branch separate from
the default inertial diagram and label its orbit/UTC/TX simplifications.

## Deliverable and visual format

Create an explanatory engineering diagram set, not an artistic illustration.
One picture containing every equation would be unreadable. Deliver:

1. One landscape overview showing measurement production and the complete
   transition from posterior at event k to posterior at event k+1.
2. A propagation detail page with the nonlinear navigation, error dynamics,
   substeps, continuous noise and covariance discretization.
3. A measurement-update detail page with three observation branches and the
   common sequential correction/injection/reset loop.
4. A timing, initialization and integration-status page showing asynchronous
   inputs, assumptions, missing interfaces and rejection behavior.
5. A compact notation/state/uncertainty legend.

Prefer editable SVG/PDF or an equivalent vector document with rendered LaTeX.
Use a consistent left-to-right reading order and numbered arrows. Make text
legible at normal viewing size; split a panel rather than reducing equations to
tiny text. Do not use invented numbers for unknown inputs. Reference equation
labels from the specification beside the appropriate blocks. The entire matrix
F, G and Qc belongs on the detail page, not compressed into the overview.

Use three redundant status encodings, so color is not the only distinction:

- Solid border + IMPLEMENTED: existing mathematical/data-processing module.
- Amber border + REQUIRED INPUT / PROVISIONAL: external input or unvalidated
  calibration assumption.
- Dashed border + NOT CONNECTED: missing acquisition/synchronization/runtime link.

An implemented API is not evidence that a live data feed exists. The current
main SDR application exports results and plots; it does not run fused navigation.
Do not show a current receiver-position solution coming from those plots.

## Page 1: complete overview at k and k+1

### Top area: where the observations come from

Draw these branches above the estimator, with their data contracts labeled:

**Radio branch.** Raw interleaved IQ + explicit encoding + sample rate + configured
center frequency -> conversion -> Hann-window coarse FFT -> candidate bursts ->
fine FFT interpolation and downmix/FIR/decimation/phase regression -> received RF
frequency with quality diagnostics. In parallel, IQ -> Iridium demodulation and
packet decoding -> usable IRA header ID and spacecraft XYZ. Preserve the
distinction between a measured RF frequency and decoded message content.

Show `f_RF = f_center,configured + f_mix + phase_slope/(2*pi)` for the refined
frequency, and the FFT alternative from I3. The center is added once. Neither a
nominal channel nor IRA frequency is subtracted to reconstruct RF. Actual SDR LO
and sample-clock calibration are external uncertainties. Frequency precision is
not determined solely by the zero-padded FFT grid.

**Orbit branch.** Date-named orbital reference selection -> parse GP/TLE -> SGP4
at reception UTC -> TEME position/velocity -> Earth-rotation/EOP conversion ->
ECEF satellite position/velocity. Decoded spacecraft XYZ -> ID-to-NORAD evidence
matching at the same UTC -> causal association confirmation. Include orbit
covariance/validated alternative uncertainty as a required input; nearest match
does not magically provide covariance. Ground/spot-beam XYZ cannot initialize a
spacecraft orbital match. Do not equate the decoded header ID numerically with
the NORAD catalog number.

**Channel 3 branch.** Usable IRA spacecraft-position/ID seed + measured IRA offset
-> local causal frequency-continuity prediction -> one-to-one Channel 3 assignment
and confirmation -> own Channel 3 carrier offset
`z_D = f_RF,3 - f_0,3`, with `f_0,3=1626104166.6666667 Hz`. The IRA offset guides
association; it is NOT subtracted from exported Doppler. Show identity tracking
separately from the navigation EKF and separately from the orbital propagator.
Local frequency prediction uses the measured history; it is not TLE Doppler forced
to match known receiver coordinates. A frequency-association gate is not R_D.

**Inertial/barometer branch.** Recorded/live acquisition boundary -> actual Arduino
`t_us` rollover handling + missing-sequence diagnostics -> monotonic navigation
time. Raw accelerometer `(ax,ay,az)` in m/s^2 and raw gyro `(gx,gy,gz)` converted
once from deg/s to rad/s -> body-frame IMU input. Do not use gravity-compensated
linear acceleration in place of specific force. Fresh `baro_new` + relative
altitude + independently established ellipsoidal reference -> barometer observation.
Show the existing V5 CSV reader as implemented; live serial acquisition is not
connected. Do not draw BNO055 quaternion or gravity-vector outputs as independent
attitude observations; this CSV adapter does not emit them as EKF observations.

**Magnetic branch.** Optional body magnetic measurement + hard/soft iron calibration,
mounting, magnetic reference and covariance -> magnetic observation API. Mark
the absence of magnetic observations from the current V5 reader explicitly.
Do not invent a geomagnetic model that is not configured.

Merge the observation branches through a dashed **synchronized chronological
NavigationInputFrame producer: not yet connected end-to-end**. This must provide
source-time-aligned IMU, fresh barometer, optional magnetic measurements and
same-UTC verified Doppler/satellite states, with justified uncertainty metadata.

### Main area: two parallel estimator lanes

At the far left, show the posterior pair at event k:

`x_hat_k^+ = (r, v, q_b^e, b_a, b_g, epsilon, d, b_h)` — 19 stored components.

`P_k^+` — 18 x 18 covariance of `(delta r, delta v, delta theta,
delta b_a, delta b_g, delta epsilon, delta d, delta b_h)`.

The quaternion has four stored components but three independent attitude errors.
There is no 19 x 19 covariance and no independent fourth quaternion error.

Also show the held IMU sample `u_k`, acquired at or before the current epoch,
as a separate input feeding forward propagation. Do not confuse it with the new
sample arriving at event k+1.

Draw a substep loop, each duration h <= 0.01 s by default:

- Nominal lane: bias prediction, quaternion Earth/body rotations and RK4
  translation (N4-N7), producing the next nominal state.
- Covariance lane: separate nominal half-step -> midpoint F and G (F1/G1) ->
  `L=G Qc G^T` -> 36 x 36 Van Loan matrix exponential (P4) -> `Phi,Qd` ->
  `P_next=Phi P Phi^T+Qd` -> symmetry/PSD checks.
- A connector from the current nominal state and held IMU to midpoint F/G.
  Qc enters the uncertainty lane, not as simulated random kicks to the nominal.

Repeat until the exact event time t_(k+1). Label the predicted outputs
`x_hat_(k+1)^-`, `P_(k+1)^-`.

Next draw the actual update order, each optional and each relinearized:

1. Magnetometer, if present and usable.
2. Barometer, if fresh and usable.
3. Doppler observation 1, then 2, and so on in the supplied vector order.

Every accepted observation uses the common measurement-correction loop on page 3.
Every rejection/missing observation bypasses that correction and retains the
latest state/covariance. Use a measurement index j to show that the output of
update j is the input to update j+1 at the SAME navigation event time.

At the far right, show `x_hat_(k+1)^+`, `P_(k+1)^+`, diagnostics, geodetic position,
ECEF/NED velocity, attitude and uncertainty outputs. The next interval starts
from this pair. After all corrections, install the valid new IMU sample at
t_(k+1) for propagation toward the next event. If no new IMU is present, the old
sample remains held, subject to its ORIGINAL timestamp and maximum age.

If no observation is accepted, prior equals posterior. P is not reset to zero.
An invalid IMU is rejected; it does not make an old sample fresh.

## Page 2: propagation equations and numerical method

Reproduce S1-S4 and N1-N7 exactly from the specification. Frame directions must
be explicit: `C_b^e` maps body to rotating ECEF, and v is `dr_ECEF/dt`.

Show the main continuous equations:

`r_dot = v`

`v_dot = C_b^e (f_m - b_a) + g_eff(r) - 2 Omega x v`

`C_dot = C [omega_m-b_g]_x - [Omega]_x C`

`epsilon_dot = d`, `d_dot=0`, `b_h_dot=0` for nominal prediction.

`g_eff = g_grav,J2 - Omega x (Omega x r)`; centrifugal acceleration appears once.
Show gravity constants/gradient E1-E3 on this page or an adjoining appendix panel.

Bias nominal prediction is constant for random walk and
`b(h)=mu+(b(0)-mu)*exp(-h/tau)` per axis for Gauss-Markov. These are selectable
models; do not apply both simultaneously to the same configured state. The
current profile uses accelerometer GM about nonzero mean and gyro/barometer RW.
For GM show `q_b=2*sigma_b^2/tau`; tau cannot replace white measurement-noise PSD.

Include the exact RK4 stages and quaternion left Earth/right body rotations from
N4-N7. The covariance midpoint comes from its own half-duration call. For gyro
GM it need not equal the translation integrator's intermediate quaternion. Do
not label this finite-step integrator as exact for arbitrary changing inputs;
the body rate is held and GM gyro bias uses a midpoint approximation. There is
no explicit coning/sculling compensation.

Reproduce complete F1, G1 and P2. Check dimensions: eight STATE block groups
`(3,3,3,3,3,1,1,1)` and seven NOISE groups `(3,3,3,3,1,1,1)`.
Use the source's estimate-minus-truth, left/global attitude convention. In
particular `F_theta,theta=-[Omega]_x`, `F_theta,bg=-C` and measured IMU noise
enters through +C. True bias driving noises enter with minus signs.

Show continuous PSD units and the white-noise delta-covariance convention.
`Qd` is an integral of propagated continuous noise, not `Qc` with a renamed label.
Include the oscillator two-state consistency block P5:

`Phi_clock = [[1,h],[0,1]]`

`Q_clock = [[q_epsilon*h+q_d*h^3/3, q_d*h^2/2],
             [q_d*h^2/2, q_d*h]]`.

Make clear that full covariance propagation creates all allowed cross-covariances;
the filter is not eight unrelated scalar/block filters.

## Page 3: observations and the accepted-update loop

### Observation model panels

**Doppler:** reproduce D1-D5, including rho/u/w, recession sign,
`h_D=-(f0/c) u^T(v_s-v)+f0*epsilon+delta_f_TX`, all Jacobian entries,
satellite sensitivity `J_s=[-H_r,-H_v]`, and the component variance sum.
Keep calibrated deterministic TX correction separate from TX variance.
Show validated total variance as an ALTERNATIVE to the sum; do not add it twice.
Show verified ID, consistent UTC/frame, satellite state and uncertainty requirements.
No observation is automatically navigation-ready just because it passed the radio
association gate. There is no automatic UTC-variance Jacobian term in R.

**Magnetic:** reproduce M1-M4, with corrected body vector,
`h_M=C^T B_e`, `H_theta=C^T[B_e]_x`, optional reference spatial gradient,
measurement/reference covariance and calibration transformation order. Do not
rotate only a covariance and leave its measurement in another frame. Reference
covariance is included once, unless already included in a validated observation
covariance. Add validity, field-norm and NIS gates. One field vector alone does
not determine every attitude degree of freedom.

**Barometer:** reproduce B1-B4. `h_B=h_WGS84(r)+b_h`, position derivative is
ellipsoidal up, not geocentric radial. Explicitly label ellipsoidal datum.
Pressure-conversion helper is optional upstream, and requires its atmospheric
reference inputs; the existing CSV adapter normally uses recorded relative height.
Reference altitude uncertainty and atmospheric variation are not magically absent.

### Common loop for every accepted measurement

Use the source's convention, not a generic opposite-sign EKF template:

1. Current nominal/P -> model h,H,R -> `y=h(x_hat)-z`.
2. `S=H P H^T+R`, positive-definiteness/finite checks.
3. `NIS=y^T S^-1 y`; compare with the observation's separately configured NIS gate.
4. Rejected measurement -> diagnostics -> retain current nominal/P -> next observation.
5. Accepted -> `K=P H^T S^-1` (implemented by solves, no explicit matrix inverse).
6. `delta_x_hat=K y`.
7. Joseph `P_J=(I-KH)P(I-KH)^T+K R K^T`.
8. Subtract additive error components from nominal states; apply attitude
   `q_new=Q(-delta_theta_hat) * q_old` on the LEFT and normalize.
9. `J_reset=diag(I,I,J_r(delta_theta_hat),I,I,1,1,1)`;
   `P_new=J_reset P_J J_reset^T`, then symmetry/PSD check.
10. Discard the local estimated error: reset its mean to zero, NOT its covariance.
11. Next observation at this same time relinearizes around the updated nominal/P.

Reproduce U1-U6, including the exact right Jacobian and stable small-angle form.
Do not replace the reset by a quaternion renormalization alone. Do not silently
use a left Jacobian or reverse the injection sign. Keep Joseph and reset as two
different covariance operations.

## Page 4: asynchronous time and operating boundaries

Draw a timing strip with deliberately unequal event spacings. Example events:
IMU-only; new IMU plus fresh barometer; Doppler-only; new IMU plus multiple Dopplers;
optional magnetic event. Do not assume every event contains every sensor.

- Use real `t_us` differences; timer rollover and missing sequence IDs are handled
  without synthesizing samples. 25 Hz and 12.5 Hz are nominal rates only.
- Time/UTC alignment comes from an external clock relationship. The fractional
  frequency state epsilon is NOT receiver time offset or timestamp uncertainty.
- A new measurement is observed at reception time but available after processing.
  A real merged producer must buffer/order events; it cannot retimestamp a delayed
  radio measurement to the current IMU time. The EKF has no delayed-state replay.
- Current causal radio replay uses assumed availability delays; do not claim
  those are measured live processing latencies.
- First install an IMU at the initialization epoch. It drives the following
  interval. An IMU at the right endpoint does not drive the preceding interval.
- IMU maximum hold is 0.25 s since the held sample's actual timestamp.
- Nominal integration substep default is 0.01 s; it is not the sensor sample period.
- Channel 3 radio identity timeout is 120 s and association allowance is +/-5000 Hz
  with the current cap. These are unrelated to IMU hold and EKF NIS gates.
- Missing sensor observations are not zeros. Do not repeat a stale barometer
  reading as a fresh independent observation at every IMU tick.
- Each frame is transactional: fatal timing/numerical exception rolls back the
  whole frame, including earlier corrections in that frame. Individual rejected
  observations do not roll back other accepted observations.

Show the initialization gate: known initial navigation state, normalized attitude,
full PSD P0 or all 18 initial standard deviations, required continuous PSDs,
valid model selections, measurement uncertainties, time/frame reference inputs.
The active provisional profile supplies some sensor parameters, not all required
configuration. Oscillator zero means, nonzero initial covariance and PSDs now
come from the provisional 2026-11-23 RTL-SDR V3 profile; label them accordingly.
Missing initial navigation state, measurement uncertainty
budgets and synchronized live feed prevent a defensible live solution.

Show covariance validation and output diagnostics: finite values, symmetry/PSD,
positive definite measurement/innovation covariance, accepted/rejected counts,
NIS/rejection reasons and propagated-substep counts. A software unit test is not
experimental validation of the physical error model or positioning accuracy.

## Page 5: assumptions and diagram audit

Include concise units/state/noise tables from the mathematical specification.
Include active profile values by reference to section 22; distinguish provisional
parameter choices from validated physical sensor parameters. Show the oscillator
values from `../OSCILLATOR_PARAMETERS.md` as assumptions pending characterization,
not missing inputs or measured specifications. Do not set missing observation variance to zero.

Explicit limitations footer:

- All sensors are currently colocated in the model; no lever arms.
- No receiver time-offset state, per-satellite TX-bias state, satellite orbit-error
  state, sensor scale-factor state, light-time iteration or relativistic correction.
- Orbit/TX errors and correlated observations are not guaranteed independent.
- Initial known receiver coordinates used in validation plots are not a recovered
  navigation solution.
- A decoded spacecraft position is a SATELLITE position, not receiver position.
- Spot-beam ground center is not a direct receiver-location observation.
- Channel 3 identity is an IRA-seeded association hypothesis, not a decoded Channel
  3 payload ID. No historical identity is backfilled before the first usable seed.
- The main pipeline's exported `navigation_ready=0` is not overridden by this diagram.
- One scalar Doppler cannot instantaneously solve position, velocity and clock
  bias; geometry and time history determine observability. Evolving covariance
  is conditional on the model, not proof of position accuracy.
- A stationary positive-Z-up calibration is not independent perfect-level truth.
  Apparent bias can include tilt, gravity mismatch and Earth-rate projection.

Before delivery, audit every arrow and equation against the specification:

1. Nominal 19, error 18, process noise 15, covariance 18 x 18.
2. Every body/ECEF/TEME transformation has the correct direction and units.
3. Center frequency added exactly once; own nominal channel subtracted once.
4. SGP4 before TEME-to-ECEF; velocity includes rotating-frame correction.
5. Posterior k -> held-IMU/substep prediction -> prior k+1 -> sequential updates
   -> posterior k+1 -> install new IMU -> next interval.
6. Residual h-z, subtractive correction, left/global attitude, right reset Jacobian.
7. Every accepted measurement has its own Joseph/injection/reset and relinearization.
8. R differs from Qc, Qd, P and radio association allowance.
9. Missing/rejected measurements preserve state/P; fatal frame rolls back entirely.
10. Error mean resets to zero; covariance retains uncertainty and cross-correlation.
11. Unknown configuration and missing runtime connections remain visibly marked.
12. No false position-accuracy claim or claim that current RF plots are EKF solutions.

Return the complete editable diagram set and a short reading guide. Do not change
the software while producing this explanatory material.
