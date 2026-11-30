// Purpose: Explicit configuration for SI continuous-time noise, initialization,
// numerical integration and measurement acceptance. Empty optionals never mean zero.
#pragma once
#include "NavigationTypes.h"
#include <array>

namespace leo {
enum class BiasModel { Unconfigured, RandomWalk, GaussMarkov };
enum class PropagationModel { Inertial, StationaryNoImu };
struct BiasConfiguration {
    BiasModel model = BiasModel::Unconfigured;
    // Retained scalar form for existing callers. Supply scalar OR per-axis tau.
    std::optional<double> correlation_time_s;
    std::optional<Vector3> correlation_times_s;
    Vector3 mean_reversion_target = Vector3::Zero();
    std::optional<Vector3> initial_bias;
    // Optional consistency/initialization metadata, not a second noise injection.
    std::optional<Vector3> stationary_variance;
};
struct ProcessNoiseConfiguration {
    std::optional<Vector3> accel_psd;        // (m/s^2)^2 * s
    std::optional<Vector3> gyro_psd;         // (rad/s)^2 * s
    std::optional<Vector3> accel_bias_psd;   // (m/s^2)^2 / s
    std::optional<Vector3> gyro_bias_psd;    // (rad/s)^2 / s
    std::optional<double> frequency_psd;    // 1/s
    std::optional<double> frequency_drift_psd; // 1/s^3
    std::optional<double> barometer_bias_psd;  // m^2/s
};
struct MagnetometerConfiguration {
    std::optional<Vector3> hard_iron;
    std::optional<Matrix3> soft_iron;
    bool supplied_calibration_verified = false;
    std::optional<Matrix3> measurement_covariance;
    // Alternative empirical covariance in SENSOR axes, same field units squared
    // as the supplied measurement. The Honeywell profile uses tesla / tesla^2.
    // Existing per-observation/body covariance takes priority; never add both.
    std::optional<Matrix3> sensor_measurement_covariance;
    std::optional<Matrix3> sensor_to_body_rotation;
    bool sensor_covariance_applicability_verified = false;
    std::optional<double> maximum_field_norm_error; // Same magnetic-field units.
    std::optional<double> nis_gate;                // Squared Mahalanobis distance, 3 DOF.
};
struct BarometerConfiguration {
    std::optional<double> measurement_variance_m2;
    std::optional<double> nis_gate;                // 1 DOF
};
struct DopplerConfiguration {
    std::optional<double> nis_gate;                // 1 DOF
    std::optional<double> maximum_utc_uncertainty_s;
    std::optional<double> maximum_tle_age_s;       // Optional operational restriction, not an error law.
};
struct EKFConfiguration {
    // Opt-in experimental fixed-receiver model; default inertial path unchanged.
    PropagationModel propagation_model = PropagationModel::Inertial;
    // Optional HARD WGS-84 height constraint for stationary/no-IMU experiments.
    // This is assumed exact, not a barometer observation or measured accuracy.
    // Absent: preserve the existing unconstrained 3-D stationary model.
    std::optional<double> fixed_ellipsoidal_height_m;
    BiasConfiguration accelerometer_bias;
    BiasConfiguration gyroscope_bias;
    ProcessNoiseConfiguration noise;
    // Optional explicit startup overrides; never reapplied during propagation.
    // Frequency error/rate, NOT receiver clock time bias/drift.
    std::optional<double> initial_fractional_frequency_bias; // dimensionless
    std::optional<double> initial_fractional_frequency_drift_s_inv; // 1/s
    // [r(3),v(3),theta(3),ba(3),bg(3),epsilon,d,bh], units as NavigationTypes.
    // Either all 18 std deviations OR a full covariance, never both.
    std::array<std::optional<double>,18> initial_error_std{};
    std::optional<ErrorMatrix> initial_covariance;
    MagnetometerConfiguration magnetometer;
    BarometerConfiguration barometer;
    DopplerConfiguration doppler;
    std::optional<double> maximum_imu_hold_s;       // Must follow actual acquisition/dropout policy.
    // Numerical substep, NOT a sensor accuracy/noise assumption.
    double maximum_propagation_step_s = 0.01;
};
} // namespace leo
