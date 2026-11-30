## Numerical results from the complete matrix

Primary baseline: seed 7007; terminal success requires 3D error <500 m throughout the final 30 s. Values below are synthetic results, not measured UAV accuracy.

| Trajectory | Initial horizontal error [m] | IMU final 3D [m] | Mag/baro final 3D [m] | Full final 3D [m] | Full final speed error [m/s] | Full final heading error [deg] | Full terminal target |
|---|---:|---:|---:|---:|---:|---:|---|
| stationary | 100 | 5537.05 | 9058.18 | 36.31 | 0.093 | 0.414 | yes |
| stationary | 500 | 5913.71 | 9321.07 | 36.34 | 0.093 | 0.414 | yes |
| stationary | 1000 | 6386.79 | 9661.75 | 36.37 | 0.093 | 0.414 | yes |
| stationary | 5000 | 10220.65 | 12735.20 | 12735.20 | 103.707 | 9.187 | no |
| stationary | 20000 | 24783.99 | 26293.23 | 26293.23 | 100.835 | 9.140 | no |
| moving | 100 | 5878.97 | 8783.96 | 36.88 | 0.117 | 0.295 | yes |
| moving | 500 | 6261.38 | 9058.86 | 36.91 | 0.117 | 0.295 | yes |
| moving | 1000 | 6740.63 | 9414.05 | 36.94 | 0.117 | 0.295 | yes |
| moving | 5000 | 10602.00 | 12582.75 | 12582.75 | 103.018 | 9.623 | no |
| moving | 20000 | 25190.20 | 26316.10 | 26316.10 | 100.900 | 9.649 | no |

### Full-fusion stress and convergence results

All rows below use the fixed 500 m initialization and seed 7007. A dash means the criterion was never sustained for 30 s during this run, not an inferred infinite convergence time.

| Trajectory | Profile | Final 3D [m] | Speed error [m/s] | Heading error [deg] | <500m entry sustained 30s [s] | <100m and <1m/s entry sustained 30s [s] | Final-30s <500m | RF accepted/rejected/missing epochs |
|---|---|---:|---:|---:|---:|---:|---|---|
| stationary | baseline | 36.34 | 0.093 | 0.414 | 1 | 9 | yes | 179/1/0 |
| stationary | dropout | 31.13 | 0.084 | 0.433 | 1 | 16 | yes | 119/0/61 |
| stationary | poor_geometry | 2853.39 | 11.405 | -0.752 | — | — | no | 180/0/0 |
| stationary | clock_uncertainty | 36.35 | 0.093 | 0.414 | 1 | 9 | yes | 179/1/0 |
| stationary | transmitter_uncertainty | 370.67 | 2.501 | 0.272 | 1 | — | no | 180/0/0 |
| stationary | imu_mismatch | 60.37 | 0.361 | 1.310 | 1 | 9 | yes | 176/4/0 |
| stationary | magnetic_interference | 36.34 | 0.099 | 0.427 | 1 | 9 | yes | 179/1/0 |
| moving | baseline | 36.91 | 0.117 | 0.295 | 1 | 9 | yes | 178/2/0 |
| moving | dropout | 33.40 | 0.110 | 0.390 | 1 | 16 | yes | 119/0/61 |
| moving | poor_geometry | 3294.02 | 26.675 | 2.537 | — | — | no | 180/0/0 |
| moving | clock_uncertainty | 36.91 | 0.117 | 0.296 | 1 | 9 | yes | 178/2/0 |
| moving | transmitter_uncertainty | 406.59 | 2.431 | 0.292 | 1 | — | no | 180/0/0 |
| moving | imu_mismatch | 59.02 | 0.467 | 0.681 | 1 | 9 | yes | 175/5/0 |
| moving | magnetic_interference | 36.84 | 0.123 | 0.403 | 1 | 9 | yes | 178/2/0 |

### Fixed-offset five-seed diagnostics

Seeds 7007–7011; full fusion, 500 m initialization. Time samples are correlated and initialization is conditional, so these are descriptive diagnostics rather than a formal Monte Carlo covariance-consistency claim.

- stationary: final 3D error mean/range 25.77 / 8.13–38.03 m; final NEES17 mean/range 14.47 / 9.89–19.35.
- moving: final 3D error mean/range 25.88 / 8.28–37.82 m; final NEES17 mean/range 14.32 / 10.77–17.16.

### Local observability and covariance diagnostics

| Trajectory | Profile | Augmented dimension | Rank at relative thresholds 1e-5 / 1e-7 / 1e-9 | Final horizontal 95% ellipse major [m] | Final NEES17 |
|---|---|---:|---|---:|---:|
| stationary | baseline | 24 | 18 / 21 / 23 | 68.77 | 9.89 |
| stationary | dropout | 24 | 17 / 21 / 23 | 81.37 | 9.00 |
| stationary | poor_geometry | 24 | 13 / 18 / 20 | 2750.85 | 38.76 |
| stationary | clock_uncertainty | 24 | 18 / 21 / 23 | 68.77 | 9.89 |
| stationary | transmitter_uncertainty | 24 | 18 / 21 / 23 | 2043.55 | 9.43 |
| stationary | imu_mismatch | 24 | 18 / 21 / 23 | 69.96 | 129.37 |
| stationary | magnetic_interference | 24 | 18 / 21 / 23 | 68.77 | 9.64 |
| moving | baseline | 24 | 19 / 21 / 23 | 68.81 | 10.77 |
| moving | dropout | 24 | 18 / 21 / 23 | 81.33 | 10.45 |
| moving | poor_geometry | 24 | 14 / 17 / 20 | 3185.61 | 37.33 |
| moving | clock_uncertainty | 24 | 19 / 21 / 23 | 68.81 | 10.77 |
| moving | transmitter_uncertainty | 24 | 19 / 21 / 23 | 2040.34 | 9.30 |
| moving | imu_mismatch | 24 | 19 / 21 / 23 | 70.10 | 122.36 |
| moving | magnetic_interference | 24 | 19 / 21 / 23 | 68.81 | 11.20 |

### Innovation statistics before NIS gating

Mean NIS is divided by measurement dimension, using all computed innovations including rejected ones. Magnitude-invalid magnetic samples are counted separately in run files. Pointwise coverage is descriptive; samples are correlated.

| Trajectory | Profile | Sensor | Accepted / numerical attempts | Mean NIS per DOF | Fraction in pointwise 95% chi-square interval |
|---|---|---|---|---:|---:|
| stationary | baseline | magnetic | 358/360 | 0.949 | 0.961 |
| stationary | baseline | pressure | 358/360 | 1.069 | 0.947 |
| stationary | baseline | doppler | 179/180 | 0.906 | 0.956 |
| stationary | imu_mismatch | magnetic | 357/360 | 0.983 | 0.956 |
| stationary | imu_mismatch | pressure | 102/360 | 18.794 | 0.253 |
| stationary | imu_mismatch | doppler | 176/180 | 1.117 | 0.939 |
| moving | baseline | magnetic | 358/360 | 0.946 | 0.953 |
| moving | baseline | pressure | 358/360 | 1.070 | 0.944 |
| moving | baseline | doppler | 178/180 | 0.912 | 0.950 |
| moving | imu_mismatch | magnetic | 358/360 | 0.974 | 0.953 |
| moving | imu_mismatch | pressure | 103/360 | 18.685 | 0.253 |
| moving | imu_mismatch | doppler | 175/180 | 1.156 | 0.894 |

### Configuration comparison at 500 m initialization

| Trajectory | Configuration | Final speed error [m/s] | Final heading error [deg] | Final NEES15 |
|---|---|---:|---:|---:|
| stationary | imu | 58.502 | 11.227 | 18.59 |
| stationary | mag_baro | 104.627 | 9.203 | 462.88 |
| stationary | full | 0.093 | 0.414 | 8.78 |
| moving | imu | 67.324 | 11.261 | 32.97 |
| moving | mag_baro | 103.720 | 9.618 | 510.07 |
| moving | full | 0.117 | 0.295 | 9.41 |

### Full-fusion convergence across initialization errors

| Trajectory | Initial horizontal error [m] | First <500 m entry sustained 30s [s] | First <100 m and <1 m/s entry sustained 30s [s] |
|---|---:|---:|---:|
| stationary | 100 | 0 | 9 |
| stationary | 500 | 1 | 9 |
| stationary | 1000 | 1 | 9 |
| stationary | 5000 | — | — |
| stationary | 20000 | — | — |
| moving | 100 | 0 | 9 |
| moving | 500 | 1 | 9 |
| moving | 1000 | 1 | 9 |
| moving | 5000 | — | — |
| moving | 20000 | — | — |

### Integration substep check

- stationary, unchanged 0.1 s averaged measurements, 0.1 versus 0.05 s numerical substeps: final position estimates differ by 2.44026e-08 m.
- moving, unchanged 0.1 s averaged measurements, 0.1 versus 0.05 s numerical substeps: final position estimates differ by 2.92998e-06 m.

### Receiver oscillator estimates

Baseline seed 7007, full fusion, 500 m initialization. Values are dimensionless fractional offset scaled by 1e9, and fractional drift per second scaled by 1e12. They do not calibrate an actual RF receiver.

| Trajectory | Final offset error ×1e9 | Marginal offset sigma ×1e9 | Final drift error ×1e12 [s⁻¹] |
|---|---:|---:|---:|
| stationary | 0.0540 | 0.2723 | -8.6821 |
| moving | 0.0203 | 0.2723 | -9.0669 |

Numerical/structural termination failures: none.

