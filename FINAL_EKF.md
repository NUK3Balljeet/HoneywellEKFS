# Stage 9.4 executable

`Honeywell_Final_EKF.py` is the root entry point. Run from the project root with
Python 3.11+, NumPy, SciPy, Matplotlib, Astropy and sgp4. The existing local
`.audit_dependencies` directory is included when present. All inputs are offline;
no network, firmware operation or serial port is opened.

Use a **fresh output directory** for every invocation:

```powershell
python -B Honeywell_Final_EKF.py synthetic --output results/synthetic
python -B Honeywell_Final_EKF.py synthetic --trajectory stationary --output results/synthetic_static
python -B Honeywell_Final_EKF.py stationary --output results/v5_diagnostics
python -B Honeywell_Final_EKF.py historical-doppler --tle C:/Users/vardh/Downloads/norad_43931_oct29_31_2026.txt --output results/october
python -B Honeywell_Final_EKF.py real-fusion --output results/fusion_readiness
```

Exit status is zero for a completed simulation, diagnostic analysis or conditional
comparison. Refused real fusion and failed runs exit with status 2. Each run writes
`summary.json`; failure does not silently substitute another dataset. Output
directories are exclusive. A failed run may retain partial diagnostics.

## Existing implementations

Synthetic mode calls the tested `evaluate_stage72_handoff.trial`: Stage 7.1 batch
coarse Doppler acquisition, disjoint Stage 7.2 static attitude acquisition, and
`simulation.experiment.run`. It generates fresh archived-TLE SGP4 geometry for
both Iridium and ORBCOMM. Default duration is 65 seconds, with the navigation
handoff at 35 seconds. `--duration` must exceed 35 seconds. The moving case is
stationary during acquisition and then accelerates. All measurements, noise and
initialization assumptions in this mode are synthetic. No hardware calibration
is inferred from it.

The 17-state prediction, right Hamilton body-to-ECEF quaternion, biases,
fractional receiver frequency offset/drift, magnetic and pressure models, gates,
Joseph/reset operations, and shared Schmidt nuisance covariance are reused.
The only existing-module change adds innovation/measurement-ID/post-fit-residual
logging to the simulation; its numerical filter operations are unchanged.

Navigation outputs include `navigation.csv`, `measurement_updates.csv`,
`satellite_measurements.csv`, navigation/uncertainty/oscillator/Doppler plots,
synthetic truth validation plots and full state/covariance JSON. CSV satellite
acceptance is the existing **vector batch** decision, repeated for each link;
it is not a new individual-link gate. Residuals are measured minus prediction
evaluated at the posterior. Rejected batches retain their prior residual.
ECEF position/velocity are SI, bias axes are body axes, geodetic height is WGS84
ellipsoid height, and roll/pitch/true heading are derived in local NED for display.
Clock offset is dimensionless fractional frequency; drift is fractional/second.
Position/velocity sigmas are marginal ECEF standard deviations, conditional on
the declared model. They are not independent accuracy certifications.

Stationary mode checks the exact November 17 V5 SHA-256 and reruns the existing
Stage 8.5 analysis on all 106,467 rows. Its additional V3 comparison uses the
original `HoneywellDashboard_20261116_005830.csv`. Outputs are in `diagnostics`:
statistics CSV, timing CSV, JSON and sensor/timing/stability plots. No EKF replay
is justified without mounting, physical conversion epochs, calibration, noise
and independent initialization. Navigation states, bias estimates, clock states,
uncertainties and accuracy are unavailable in this mode. Producer Euler angles,
fused quaternions and pressure-derived heights remain labeled unvalidated.

Historical mode directly reruns `compare_real_iridium_orbit.run` with the frozen
Stage 9.2 independent frequencies and the user-supplied Space-Track historical
43931 file. It does not use November TLEs or V5 data. `comparison` contains exact
SGP4 prediction states, observations/residual CSV, both held-out splits, sensitivity
tables, plots and input hashes. Fitted timing/offset and receiver location are
conditional hypotheses. Navigation state and calibrated frequency uncertainty
remain unavailable. The existing report describes the supplied file's provenance;
this executable does not newly authenticate a Space-Track account or download.

## Future simultaneous real fusion

There is no admitted simultaneous real dataset today. Without a provider,
`real-fusion` produces an explicit refusal. October RF is never combined with
November V5. There is no implicit synthetic path.

The explicit integration API is `run_real_fusion(spec)`; the CLI loads a trusted
local factory with `--fusion-provider module:function`. A provider is executable
local Python configuration, not an untrusted data file. It must return:

| Field | Required value |
|---|---|
| `sensor_csv`, `contract_path` | File and its existing hash-bound SensorContract; `adapt` must pass |
| `seed` | `FusionSeed`: OscillatorState, full joint posterior, epoch, independent provenance, consumed conversion IDs |
| `rf_tracker` | Existing DopplerTracker sharing a BarometerTracker, with exactly the seed joint covariance and epoch |
| `noise`, `noise_evidence`, `max_step_s` | Calibrated FrequencyNoise and interval policy |
| `magnetic_model`, `magnetic_covariance_t2` | Existing calibrated magnetic model and independent measurement covariance |
| `pressure_variance_pa2` | Independent calibrated pressure variance; tracker owns pressure reference/bias/RW |
| `admission` | `scenario_kind='real'`, matching `sensor_sha256`, plus all RF_REQUIREMENTS |
| `rf_events` | Post-initialization Doppler batches, models, orbit inputs and external evidence |

`FusionSeed` includes 17 navigation errors, two barometric nuisances, and all
transmitter nuisances. It deliberately does not extend the sensor-only ReplaySeed
or discard acquired cross-covariances. Initialization can use the existing coarse
and attitude acquisition APIs, or an independent external posterior. There is no
default real initial state or covariance. Provider-supplied nuisance means and
pressure model must describe that same posterior.

Each admission and each RF event must contain hash-bound external artifacts for
every key in `RF_REQUIREMENTS`: simultaneous capture, absolute UTC mapping,
dated NORAD association, nominal carrier, frequency covariance, shared clock
correlations, transmitter priors, orbit uncertainty, lever arm and calibrated
noise. Each value is `{path, sha256, verification}`. Software checks the binding;
independent physical validity remains the accountable provider's responsibility.
Conditional fitted October timing/identity is not this evidence. Shared errors
must fit the existing covariance/nuisance model; unsupported correlations must
be refused upstream rather than treated as independent measurement noise.

Each RF event contains `batch` (existing DopplerBatch), `model` (existing
DopplerModel), `evidence`, `orbit_propagator` (existing OrbitPropagator),
`tle_records`, `carrier_assignments`, `epoch_utc`, `time_mapping` (existing UTC to
navigation-seconds mapping) and `orbit_uncertainty_policy`. Before any correction,
the executable independently repropagates each supplied TLE, converts through
the existing carrier/time interface, and checks the batch states, carrier,
transmitter and timestamp match exactly. Synthetic carrier assignments are
prohibited in real mode. Existing prepare_batch and DopplerTracker enforce
measurement units, covariance, duplicates, simultaneity, gating and nuisance
handling. Provider arrays preserve full covariance and selection provenance.

Chronological processing splits only verified held IMU intervals for asynchronous
magnetic, pressure and RF corrections. It never bridges gaps or interpolates
sensor data. Invalid/overlapping/reused IMU, RF outside IMU coverage and incomplete
evidence stop the run. The explicit `synthetic_test_fixture=True` Python argument
is reserved for labeled software tests; CLI real fusion never enables it.
The provider interface has been exercised with synthetic simultaneous events;
hardware navigation accuracy and real end-to-end fusion remain unvalidated.

## HWA2

`--hwa2-reexport EXISTING_CAPTURE` on real-fusion calls the unchanged HWA2
reexport interface into `hwa2_diagnostics`. This verifies archived logger identity
and hashes without admitting navigation. Raw bytes, receipt epochs and physical
conversion epochs remain distinct. HWA2, HWA1 and V5 are never auto-converted.
For separately authorized future collection, use the existing
`tools/log_hwa2_acquisition.py`; this executable does not open hardware. HWA2 is
software-tested and AVR-compiled, **not flashed or independently approved**.

## Validation results

Artifacts: `docs/stage94_v1/`. Moving synthetic navigation completed at 65 s:
62.388 m 3D position error and 0.109122 m/s velocity error against synthetic truth.
Stationary synthetic completed: 62.000 m and 0.109934 m/s. Both accepted Stage 7.1
and Stage 7.2; neither result is a real sensor accuracy claim.

The November V5 diagnostic rerun completed on all rows. The historical rerun
reproduced +42.353807665 s, -6.995145855 Hz, 6.649445486 Hz alternating held-out
RMS and 10.913301582 Hz chronological held-out RMS. Real fusion refused absent
evidence as intended. HWA2 current-version healthy capture reexport passed and
remained unadmitted. All 365 tests passed, including five Stage 9.4 tests.
No firmware, vendor library or source recording was modified.
