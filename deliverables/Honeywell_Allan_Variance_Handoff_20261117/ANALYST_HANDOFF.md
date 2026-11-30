# Request to the receiving analyst

Please characterize accelerometer and gyroscope noise using this V5 recording and return a reproducible Allan-deviation/variance analysis **only for defensible intervals and timing assumptions**. The original samples and all warnings must remain intact.

Primary channels: `ax,ay,az` in m/s² and `gx,gy,gz` in degrees/second. For SI angular rate multiply byπ/180 once. Treat axes separately; do not use vector magnitude as a substitute for per-axis noise. Do not integrate angular rate and then pass it to an estimator expecting rate/frequency input. Do not use fused heading/quaternion or linear/gravity estimates as independent raw IMU noise channels. The BNO055 output is internally processed/calibrated and quantized, not unfiltered ADC samples; coefficients characterize this acquisition/output chain, not automatically intrinsic sensor noise.

Timing is the main qualification: a standard equally spaced Allan estimator cannot be applied to all rows by setting rate25Hz or20.991656Hz. Use the separate reconstructed loop-time axis to inspect pauses; conversion-time uncertainty remains. State explicitly whether the approach uses short contiguous approximately uniform stretches, a justified irregular-time estimator, or explicit time binning/resampling. Preserve a mapping to original rows; report the estimator's assumptions and the sensitivity to timing/handling choices. Interpolation or averaging modifies the noise spectrum and cannot recover missing sensor conversions. A short uniform stretch between periodic pauses does not support long integration times just because the total recording lasts six hours.

Review `recording_overview.png`, minute statistics, all three gyro axes and acceleration/orientation changes before defining stationary candidates. Handling appears at the beginning and a major later event near12,360–12,540s (~3h26m–3h29m) changes orientation. Inspect raw neighboring rows to establish event boundaries; minute bins only locate the review region. The package does not choose a preferred interval or silently discard warmup. Define exclusion rules and warmup criteria before fitting slopes; record start/end row, elapsed time, original sequence, reason, calibration state and temperature range for each interval. Calibration-state transitions may change bias; full-scale stationarity has not been independently verified.

Pressure/temperature and magnetometer are supporting diagnostics. Use `baro_new` to distinguish fresh pressure samples; repeated held values are not new measurements. Barometric altitude includes QNH/baseline assumptions and weather. DPS310 temperature is not direct IMU temperature. Do not infer a temperature compensation curve solely by fitting long-term drift in this single recording.

Requested return products:

1. Exact code/dependency versions, original CSV hash, selected intervals, exclusions and preprocessing log.
2. Per-axis Allan **deviation** curves with units, averaging timesτ, valid term/pair counts and uncertainty/finite-data limitations; if reporting variance, label it distinctly.
3. Explicit timing method, native/output quantization considerations and comparisons across defensible interval/timing choices.
4. Fitted noise coefficients only where a supported slope region exists, with convention, units, fittedτ range and confidence limitations. Mark unsupported terms unavailable rather than extrapolating.
5. A statement distinguishing observed output noise from sensor-intrinsic noise, repeatability across intervals and the need for independent repeat recordings.

Do not infer EKF covariance/Q values directly from a plot without documenting continuous/discrete units, integration model and axis/frame mapping. No production EKF admission or accuracy validation is authorized by this handoff. Existing navigation code and hardware are outside the package's analysis scope.
