# Stationary position estimates while the Raspberry Pi is recording

The Linux `live_stationary_navigation` launcher reads the RTL-SDR directly and
updates the existing stationary EKF during acquisition. It does not wait for a
recording or CSV to finish. The existing Windows file-processing launcher and
`stationary_doppler_ekf` replay remain separate.

This is an experimental fixed-receiver test. Keep the SDR antenna stationary for
the entire run. No IMU, barometer, magnetometer, or synthetic sensor file is used.
The existing 19 nominal components / 18 errors and Doppler model are unchanged.

## Prepare on the Pi before leaving

Copy the package to the Pi, including `LEO_INS_EKF`, `include`, `src`, and the
dated TLE files. The build needs a C++20 compiler (GCC 12 or newer), CMake 3.20+,
Eigen 3.4 headers (bundled or installed), FFTW double/float development libraries,
and librtlsdr development files. Runtime UTC checking uses `chronyc tracking`.
The build script does not install or download anything. A 64-bit Pi OS is
recommended; the Pi 4 model alone does not establish compiler/OS compatibility.

From the package directory:

```bash
bash build_pi_live.sh
```

Edit `LEO_INS_EKF/config/stationary_no_imu.ini`. Enter your approximate initial
latitude, longitude and WGS-84 ellipsoidal height. Set `initial_position_std_m` to
the uncertainty of that guess. The existing 1000 m is an engineering default,
not a measured prior. These coordinates initialize the filter; they are never
repeated as receiver-position measurements. Keep an independently known location
for comparison. A result remaining near the seed does not prove convergence.

For a stationary test with independently supplied height, enable the optional
hard WGS-84 ellipsoidal-height constraint in that INI:

```ini
fixed_ellipsoidal_height_m=279
```

`bash enable_fixed_height.sh 279` enables this key in the existing INI, with a
backup, without replacing the latitude/longitude or other settings. It may also
take an existing INI path as its second argument. Remove/comment out this one
key to restore the original unconstrained mode. Older INIs without it retain
their previous behavior. The height is an exact experimental assumption, not a
barometer measurement or a claim of measured zero altitude error. Use ellipsoidal
height, not height above sea level or height above the ground.

The actual ECEF state is retracted onto the constant-height WGS-84 surface after
initialization and each accepted correction. The covariance, including
position/oscillator cross terms, is transformed with that surface map's Jacobian.
Horizontal coordinates can still correct; velocity remains zero. No new states
or repeated synthetic independent height observations are introduced. The height
constraint is refused in the moving/inertial mode. Startup and
`test_assumptions.txt` identify the active constraint. Fixing altitude alone does
not guarantee that a short single-satellite arc recovers latitude/longitude.

The same file explicitly enables the simplified orbit/UTC/TX assumptions for
this first experiment. The default Doppler standard deviation is 100 Hz and NIS
gate is 25. Those and the oscillator noise values remain provisional. They do
not certify position accuracy or establish observability.

Put your latest dated snapshot (`tleMM_DD_YY`) in
`LEO_INS_EKF/satellite_orbits/tle_data/`. The newest filename date is selected once
at startup; this launcher does not download TLEs. Synchronize the Pi clock before
the test and check `chronyc tracking`. A software UTC anchor is computed for the
new capture; manual recording-start UTC is not required. This remains an
uncalibrated host/USB timing estimate, and the RTL stream has no ADC sample counter
that could prove absence of USB data loss.

## Start a live 20-minute experiment

Run from the package directory, using a NEW output folder:

```bash
./LEO_INS_EKF/build-pi-live/live_stationary_navigation \
  --config LEO_INS_EKF/config/stationary_no_imu.ini \
  --tle-dir LEO_INS_EKF/satellite_orbits/tle_data \
  --output results/live_stationary_01 \
  --seconds 1200 --sample-rate 2048000 --frequency 1626250000 --gain 40.2
```

These sample-rate/center/gain defaults match the uploaded timed Pi recordings.
The input encoding is unsigned 8-bit interleaved IQ. For the older recording
settings, explicitly use `--sample-rate 2400000 --frequency 1625800000 --gain 40`.
The phase/FFT disagreement limit defaults to the existing estimator's 20 Hz;
`--max-difference-hz 30` is available if you explicitly want the earlier relaxed
setting. This integration does not tune that threshold automatically.

Raw IQ is saved by default: at 2.048 MS/s, 20 minutes needs about 4.92 GB decimal
plus CSV/log space. Use storage supporting files over 4 GB. `--save-iq 0` skips
the raw file while retaining measurements, decoded packets, timing and estimates.
Ctrl+C requests a stop at the next callback and drains the bounded queue.

## What happens live

1. The USB callback timestamps and queues each IQ block with its acquisition
   sample index. A worker writes the capture and processes both DSP branches.
2. The original decoder demodulates IRA packets. Usable spacecraft XYZ headers
   are matched to SGP4 positions at their sample-derived UTC. Two consistent,
   sufficiently separated positions confirm an ID/NORAD association. Ground-beam
   coordinates alone cannot initialize that orbit association.
3. The existing FFT/phase estimator measures candidate tones and suppresses
   duplicate triggers using the file pipeline's duplicate rule. PASS points
   feed the existing causal Channel 3 tracker. Review/rejected spectra remain in
   the frequency audit; they do not become independent accepted Dopplers.
4. IRA decoder RF anchors initialize the Channel 3 continuity hypothesis with
   the existing carrier-frequency ratio. The existing +/-5000 Hz engineering
   gate, 120-second timeout, ambiguity rules and three-point continuity
   confirmation remain in effect. Earlier measurements are not backfilled with
   identities decoded later. Channel 3 payload identities are not being decoded.
5. Confirmed Channel 3 RF minus its own nominal carrier is sent directly to the
   existing stationary EKF with the satellite's same-UTC SGP4 ECEF position and
   velocity. The IRA offset is not subtracted from exported Channel 3 Doppler.
   Delayed observations cannot rewind the EKF; their rejection is logged.
6. Each accepted EKF update prints `POSITION` with latitude, longitude,
   ellipsoidal height and sample UTC. Before that, status says
   `WAITING_FOR_USABLE_DOPPLER`. A supplied initial guess is not printed as a
   successful estimate. There is no claim of a converged navigation fix.

Changing satellite geometry and enough independent observations are needed to
separate position from oscillator error. Acceptance of measurements alone does
not prove that separation. The receiver's ECEF velocity is constrained to zero;
carrying or walking with the antenna violates this model.

## Pi 4 performance check and outputs

Watch the `LIVE` lines: processing lag, queue depth, last accepted Doppler age,
decoded IRA count, confirmed NORAD count, PASS tones and accepted updates. A gap
in RF measurements increases Doppler age even if the processing queue is empty.

Default queue capacity is 16 USB blocks (about 1.024 seconds at 2.048 MS/s), with
a maximum processing lag of 2 seconds. Queue overflow or excess lag stops the
run with an error; it does not silently discard samples or keep presenting an
offline backlog as current navigation. These are configurable operational limits,
not frequency uncertainty values. Do not enlarge them just to conceal a Pi
that cannot sustain the workload. Run a short outdoor trial before relying on a
long field run. Actual Pi 4 throughput has NOT been measured from this workspace.

One output folder contains:

- `stationary_position_estimates.csv` and `doppler_innovations.csv`.
- `ira_seed_events.csv`, `channel3_measurements.csv`, and `live_status.csv`.
- `processing_profile.csv`: per-block wall time in raw/timing writes, packet
  decoding plus IRA seeding, frequency estimation plus its CSV output, Channel 3
  association/orbit/EKF work, and periodic status/output flushing. It also records
  queue wait, total worker elapsed time, completion lag and success/error reason.
  A failing block is written before the lag guard terminates the run; a
  `BLOCK PROFILE` terminal line reports its stage durations in milliseconds.
  These wall durations include scheduling and IO waits, not just CPU execution.
  The profiler adds timing/logging overhead and has not been benchmarked on Pi.
- `decoded_ira_review.csv`, `decoded_ira_cleaner_review.csv`, IRA/IMS JSON and
  original decoder diagnostics.
- `frequency_measurements_utc.csv`, optional `capture.cu8`, capture blocks,
  metadata, UTC model and log, plus `test_assumptions.txt`.

Files flush during processing. No accepted Doppler means failure/no position,
not a successful result at the initial coordinates. Hardware errors and timing
warnings remain in the capture audit. The conditional covariance does not include
the deliberately deferred real orbit/TX/UTC/calibration errors.

Automated host coverage includes the existing mathematical EKF suites, causal
identity-to-Doppler updates with synthetic geometry, bounded queue/no-solution
guards, and the known real IRA fixture preceded by synthetic noise warmup. These
checks do not substitute for Linux device access, Pi throughput or measured field
position accuracy.

When diagnosing an overrun, preserve a sample rate that has decoded IRA packets
on your hardware. Do not assume that retaining RF bandwidth proves unchanged
burst detection at another rate. At 2,024,000 samples/s, each 131,072-sample USB
block represents about 64.76 ms. Average worker processing must keep up with that
budget; transient longer blocks can be buffered. The profile shows which stage
dominates a stall, but cannot alone distinguish CPU time from storage or OS waits.
Metadata and capture.log also record the actual queue capacity and lag limit.
Signal thresholds, sample UTC calculations, navigation models and stop limits are
unchanged by profiling. Send processing_profile.csv together with capture.log,
capture.metadata.json and live_status.csv to investigate the bottleneck.

## Scanner efficiency update

The frequency scanner now caches Hann coefficients and bin-frequency/search
tables, reuses FFT/noise buffers and copies IQ in spans ending at the original
FFT boundaries. It avoids repeated local-noise work for peaks already suppressed
by the existing cooldown rule. FFT lengths, hops, search limits, thresholds,
candidate ordering and estimator equations remain unchanged. Configuration must
remain fixed for the lifetime of a scanner, just as its FFT plan requires.

Controlled desktop replay of the saved 119.488-second run 02 took 62.38 seconds
before and 14.46 seconds after this update (about 4.3 times faster). Run 155 took
3.18 versus 0.85 seconds (medians of three trials). These replay timings include
the shared decoder/frequency/navigation pipeline and its output, but do not
include live USB acquisition or duplicating raw-IQ writes. They are NOT Pi 4
performance measurements or a guarantee of real-time operation.

Frequency audit CSVs, Channel 3 association, IRA identity seeds, Doppler innovations
and EKF position CSVs matched byte for byte on both recordings. All demodulated
payload bits matched. The separate float-based packet decoder showed tiny
diagnostic variations (also present when repeating the original program): up to
0.000028 Hz, 0.000027 dB and 1 ns. No decoder algorithm was changed.

`TestFrequencyScanner` compares against frozen pre-optimization headers in
`tests/reference_frequency` (test-only). It checks both frequency signs, arbitrary
input chunking, ring wrapping, candidate capacity/failure behavior, exact Hann
FFT powers and analysis results at four sample rates. All 21 host CTest suites
pass. Use `processing_profile.csv` from a new Pi run to establish actual margins.

The subsequent real-time update also defers the narrow FIR until a candidate
passes the wide-envelope onset/support checks, reserves known channel output
sizes and caches sample powers within the envelope smoother. The same sums,
sample support and detection/quality decisions are retained; thresholds, sample
rate, FFT hops and fail-fast limits are not changed to obtain a speedup.
