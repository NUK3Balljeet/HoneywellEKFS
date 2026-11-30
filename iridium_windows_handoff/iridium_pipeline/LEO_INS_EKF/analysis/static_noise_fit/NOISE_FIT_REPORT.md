# Conditional noise estimates from the actual stationary recording

Actual input rows: 2444; duration: 116.40224000000001 s. No data repetition, gap filling or artificial recording extension was performed.

All fitted quantities are in original SENSOR axes, after SI conversion. Gyro uses cal_gyro=3 rows only; accel/magnetic data retain their reported uncalibrated status. Barometer uses fresh finite updates only.

## Candidate white measurement intensities

Welch: 16-point periodic Hann, 8-point hop, within runs whose dt is within 5% of median dt. Candidate band bins 2..6 (about 3.125..9.375 Hz), q=mean(one-sided PSD)/2. These are logger-equivalent white candidates, conditional on filtering/aliasing/flatness; not intrinsic hardware certification. 95% run-block bootstrap ranges omit model/systematic uncertainty and assume distinct runs are effectively independent.

| Channel | q candidate (signal^2*s) | Bootstrap low | Bootstrap high | Band log slope |
|---|---:|---:|---:|---:|
| accel_x | 4.4992047073124826e-06 | 4.1343696078469509e-06 | 4.9016782245011163e-06 | 0.20237711324039565 |
| accel_y | 5.8875918662200821e-06 | 5.3439432794185458e-06 | 6.4597656996189106e-06 | 0.068485391729843748 |
| accel_z | 8.3113643848524194e-06 | 7.6326909572717289e-06 | 8.9816810256331385e-06 | -0.34418728094092094 |
| gyro_x | 6.5840224764547573e-08 | 6.0269806124147443e-08 | 7.1047423773269573e-08 | -0.0073641828626167588 |
| gyro_y | 1.2925724033394404e-07 | 1.1743638453273744e-07 | 1.3920047207343659e-07 | -0.08338272277870043 |
| gyro_z | 9.5011497819072607e-08 | 8.675244573947065e-08 | 1.0354452201118145e-07 | -0.12936785019774974 |
| mag_x | 1.0403792823767297e-14 | 9.4733797296496497e-15 | 1.1313753122724682e-14 | -0.41395449741855833 |
| mag_y | 6.9179208441115202e-15 | 6.2196461323762375e-15 | 7.6019896166858095e-15 | -0.54913977783637946 |
| mag_z | 1.4875522942347385e-14 | 1.3737929986734976e-14 | 1.6192369074945312e-14 | -0.32424163381168625 |

## Conditional colored/bias fits

Models: y=mean+optional linear trend+b(t)+independent sample error. GM uses exact irregular OU transitions and stationary initial variance A; q_b=2A/tau. Random walk uses b(t0)=0 absorbed into mean, increment variance q_b*actual_dt. Mean/trend and common variance scale are profiled by GLS Gaussian likelihood. Fit mean-only and mean+trend separately; neither deterministic trend nor correlated component is proved to be hardware bias.

| Channel | GM tau (s) | GM driving q | RW driving q | GM delta BIC vs white | Assessment |
|---|---:|---:|---:|---:|---|
| accel_x | 0.0040000000000000053 | 0 | 0 | -15.602782640582518 | GM_not_preferred_to_white |
| accel_y | 0.0040000000000000053 | 0 | 0 | -15.602782640582518 | GM_not_preferred_to_white |
| accel_z | 0.013364417748609242 | 0.028331561708688745 | 0 | -9.6971688217090559 | GM_not_preferred_to_white |
| gyro_x | 0.14463725103200542 | 2.3810530792798712e-06 | 0 | 9.9419876074571221 | fast_correlation_not_demonstrated_bias |
| gyro_y | 0.012696621121128283 | 0.00050841835760964324 | 0 | -11.300820100044803 | GM_not_preferred_to_white |
| gyro_z | 0.14819827896758558 | 4.1719114835187595e-06 | 0 | 22.239338294715708 | fast_correlation_not_demonstrated_bias |
| mag_x | 0.025472457442773051 | 2.0997633100961412e-11 | 1.0202143145915989e-15 | 88.669115005955973 | fast_correlation_not_demonstrated_bias |
| mag_y | 11.055804654540225 | 8.1919385985518934e-15 | 6.0706584419359114e-15 | 436.45626666210592 | GM_leaves_residual_correlation |
| mag_z | 0.6163181547537846 | 1.703268339829403e-13 | 1.5362846280666754e-14 | 104.17330794318696 | GM_leaves_residual_correlation |
| pressure | 0.94005059590259543 | 3.6910986027439012 | 1.4516782549699003 | 2127.5190506061713 | GM_leaves_residual_correlation |
| altitude | 0.87577893109463345 | 0.029228537796434643 | 0.011853898597909361 | 2093.5503959390953 | GM_leaves_residual_correlation |

## Interpretation and limits

- q_white units: accel (m/s^2)^2*s; gyro (rad/s)^2*s; magnetic T^2*s. Density=sqrt(q), in the EKF continuous-intensity convention.
- q_bias units: accel (m/s^2)^2/s; gyro (rad/s)^2/s; barometric altitude m^2/s. GM and RW q are ALTERNATIVE model results; never add both.
- GM tau search: median_dt/10 to 100*record duration. A bound is a numerical search limit, not a measured time constant. Profile ranges use delta NLL<=1.920729, an asymptotic reference with no guaranteed boundary/short-record coverage.
- Short fitted correlation can be output filtering, quantization or sample reuse, not the long-term bias state. Pressure/altitude components also include atmospheric changes. Detrending sensitivity is retained in bias_model_fits.csv.
- White sample variance R is not q_white. R*median_dt is exported ONLY as an explicitly conditional logging-equivalent conversion, not a noise PSD proof.
- Innovations are checked for remaining autocorrelation. BIC is only a relative Gaussian-model diagnostic, not physical validation.
- A zero fitted driving q is a likelihood boundary, NOT proof of zero long-term drift. GM_not_preferred_to_white means its tau is not an established bias time constant.
- barometer_sensitivity.csv refits after a diagnostic-only 10 robust-sigma local interpolation-residual screen. Possible spikes and affected neighbors are flagged; primary outputs retain every fresh finite observation.
- No EKF deployment parameter was changed. Per-axis GM fits also cannot automatically fill the current one-tau-per-3-axis configuration.
- Source hash, executed tests, numerical summary and reviewed plots are documented with the final delivery.

## Reproduce

`estimate_sensor_noise INPUT.csv OUTPUT_FOLDER [--overwrite]`

Methods: https://github.com/ethz-asl/kalibr/wiki/IMU-Noise-Model ; https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.welch.html ; https://arxiv.org/abs/1805.05977 .
