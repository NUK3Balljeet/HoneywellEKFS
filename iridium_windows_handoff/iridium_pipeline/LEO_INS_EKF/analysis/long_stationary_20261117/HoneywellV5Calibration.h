// Generated offline result. Candidates are NOT automatically approved for production.
#pragma once
#include "CalibrationBundle.h"
namespace leo {
inline CalibrationBundle honeywellV5Calibration() {
    CalibrationBundle result;
    result.source_sha256 = "27f8b3c23054b8a6242cc70b0fc437d3db03e052cc70ac9b23ecbb776fd292c5";
    result.scope = "stationary NDOF effective recorded-output process; sensor axes";
    result.accelerometer[0].white_psd = {4.2688249936835599e-06, 4.0212318986327557e-06, 4.6202880490137277e-06, "(m/s^2)^2*s", "local_output_spectrum", "exploratory_band_and_mapping_conditions"};
    result.accelerometer[0].bias_driving_psd = {1.1271493072417152e-08, 9.032443615022497e-10, 1.4065579758532641e-07, "(m/s^2)^2/s", "white_plus_GM", "exploratory_effective_output_model"};
    result.accelerometer[0].correlation_time = {28.127239666572699, 6.8214483904716561, 126.94131200310046, "s", "white_plus_GM", "exploratory_effective_output_model"};
    result.accelerometer[0].stationary_bias_variance = {1.5851799352399554e-07, 6.1457822132664732e-08, 4.0886502968867855e-07, "(m/s^2)^2", "white_plus_GM", "exploratory_effective_output_model"};
    result.accelerometer[1].white_psd = {3.7844231608967672e-06, 3.6971690858462642e-06, 3.8865356057141329e-06, "(m/s^2)^2*s", "local_output_spectrum", "exploratory_band_and_mapping_conditions"};
    result.accelerometer[1].bias_driving_psd = {1.0590440754806477e-09, 5.4125522668950542e-10, 2.0721727911443491e-09, "(m/s^2)^2/s", "white_plus_GM", "exploratory_effective_output_model"};
    result.accelerometer[1].correlation_time = {1978.2781917079719, 616.04220669780284, 96514.040419208017, "s", "white_plus_GM", "exploratory_effective_output_model"};
    result.accelerometer[1].stationary_bias_variance = {1.0475418992904484e-06, 2.1722902660616497e-07, 5.051553413064446e-06, "(m/s^2)^2", "white_plus_GM", "exploratory_effective_output_model"};
    result.accelerometer[2].white_psd = {9.5838204486293583e-06, 9.4194460910809149e-06, 9.7819946446968855e-06, "(m/s^2)^2*s", "local_output_spectrum", "exploratory_band_and_mapping_conditions"};
    result.accelerometer[2].bias_driving_psd = {std::nullopt, std::nullopt, std::nullopt, "(m/s^2)^2/s", "white", "exploratory_effective_output_model"};
    result.accelerometer[2].correlation_time = {std::nullopt, std::nullopt, std::nullopt, "s", "white", "exploratory_effective_output_model"};
    result.accelerometer[2].stationary_bias_variance = {std::nullopt, std::nullopt, std::nullopt, "(m/s^2)^2", "white", "exploratory_effective_output_model"};
    result.gyroscope[0].white_psd = {5.004875495054907e-08, 4.9431502091284432e-08, 5.0586889188537963e-08, "(rad/s)^2*s", "local_output_spectrum", "exploratory_band_and_mapping_conditions"};
    result.gyroscope[0].bias_driving_psd = {std::nullopt, std::nullopt, std::nullopt, "(rad/s)^2/s", "white", "exploratory_effective_output_model"};
    result.gyroscope[0].correlation_time = {std::nullopt, std::nullopt, std::nullopt, "s", "white", "exploratory_effective_output_model"};
    result.gyroscope[0].stationary_bias_variance = {std::nullopt, std::nullopt, std::nullopt, "(rad/s)^2", "white", "exploratory_effective_output_model"};
    result.gyroscope[1].white_psd = {1.0576610037947251e-07, 1.0393638060387323e-07, 1.0732483120894578e-07, "(rad/s)^2*s", "local_output_spectrum", "exploratory_band_and_mapping_conditions"};
    result.gyroscope[1].bias_driving_psd = {std::nullopt, std::nullopt, std::nullopt, "(rad/s)^2/s", "white", "exploratory_effective_output_model"};
    result.gyroscope[1].correlation_time = {std::nullopt, std::nullopt, std::nullopt, "s", "white", "exploratory_effective_output_model"};
    result.gyroscope[1].stationary_bias_variance = {std::nullopt, std::nullopt, std::nullopt, "(rad/s)^2", "white", "exploratory_effective_output_model"};
    result.gyroscope[2].white_psd = {8.1025729920161216e-08, 8.017132810548175e-08, 8.1977890280439962e-08, "(rad/s)^2*s", "local_output_spectrum", "exploratory_band_and_mapping_conditions"};
    result.gyroscope[2].bias_driving_psd = {std::nullopt, std::nullopt, std::nullopt, "(rad/s)^2/s", "white", "exploratory_effective_output_model"};
    result.gyroscope[2].correlation_time = {std::nullopt, std::nullopt, std::nullopt, "s", "white", "exploratory_effective_output_model"};
    result.gyroscope[2].stationary_bias_variance = {std::nullopt, std::nullopt, std::nullopt, "(rad/s)^2", "white", "exploratory_effective_output_model"};
    result.barometer.white_psd = {std::nullopt, std::nullopt, std::nullopt, "(m)^2*s", "local_output_spectrum", "exploratory_band_and_mapping_conditions"};
    result.barometer.bias_driving_psd = {0.00027840471970504269, 0.00025781251871765786, 0.00030124957677758095, "(m)^2/s", "white_plus_random_walk", "exploratory_effective_output_model"};
    result.barometer.correlation_time = {std::nullopt, std::nullopt, std::nullopt, "s", "white_plus_random_walk", "exploratory_effective_output_model"};
    result.barometer.stationary_bias_variance = {std::nullopt, std::nullopt, std::nullopt, "(m)^2", "white_plus_random_walk", "exploratory_effective_output_model"};
    // approved_configuration intentionally retains the existing unconfigured contract.
    return result;
}
}
