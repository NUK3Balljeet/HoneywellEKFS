// Purpose: Navigation state, sensor records and diagnostics shared by acquisition
// and estimation. All vectors are SI, ECEF unless a field explicitly says body.
// Time is monotonic seconds; UTC fields are Unix seconds in an external time scale.
#pragma once
#include <Eigen/Core>
#include <Eigen/Geometry>
#include "sdr_utc.hpp"
#include <limits>
#include <optional>
#include <string>
#include <vector>

namespace leo {
constexpr int ErrorSize = 18;
constexpr int NoiseSize = 15;
constexpr double Unset = std::numeric_limits<double>::quiet_NaN();
using Vector3 = Eigen::Vector3d;
using Matrix3 = Eigen::Matrix3d;
using ErrorVector = Eigen::Matrix<double,18,1>;
using ErrorMatrix = Eigen::Matrix<double,18,18>;
using NoiseMatrix = Eigen::Matrix<double,15,15>;
using NoiseInputMatrix = Eigen::Matrix<double,18,15>;
using SatelliteCovariance = Eigen::Matrix<double,6,6>;
enum ErrorIndex { Position=0, Velocity=3, Attitude=6, AccelBias=9,
                  GyroBias=12, FrequencyBias=15, FrequencyDrift=16, BaroBias=17 };

// 19 stored components, but only 18 independent errors. No guessed initial state.
struct NavigationState {
    double time_s = Unset;
    Vector3 position_ecef_m = Vector3::Constant(Unset);
    Vector3 velocity_ecef_m_s = Vector3::Constant(Unset);
    Eigen::Quaterniond body_to_ecef = Eigen::Quaterniond(Unset,Unset,Unset,Unset);
    Vector3 accel_bias_m_s2 = Vector3::Constant(Unset);
    Vector3 gyro_bias_rad_s = Vector3::Constant(Unset);
    double fractional_frequency_bias = Unset;  // Positive => measured offset increases; NOT time bias.
    double fractional_frequency_drift_s_inv = Unset; // Rate of fractional frequency error, NOT time drift.
    double barometer_bias_m = Unset;
};

struct EventTime {
    double monotonic_s = Unset;
    bool monotonic_valid = false;
    std::optional<double> utc_unix_s;
    std::optional<double> utc_uncertainty_s;
    bool utc_synchronized = false;
    std::optional<int64_t> utc_unix_ns; // Exact audit time; orbit backend still accepts seconds.
};
struct ImuMeasurement {
    double time_s = Unset;
    Vector3 specific_force_body_m_s2 = Vector3::Constant(Unset);
    Vector3 angular_velocity_body_rad_s = Vector3::Constant(Unset);
    bool valid = false;
};
struct MagnetometerMeasurement {
    double time_s = Unset;
    Vector3 field_body = Vector3::Constant(Unset); // Same units as reference, normally tesla.
    Vector3 reference_field_ecef = Vector3::Constant(Unset);
    std::optional<Matrix3> measurement_covariance;
    std::optional<Matrix3> reference_covariance_ecef;
    std::optional<Matrix3> reference_gradient_per_m;
    bool covariance_includes_reference = false;
    bool already_calibrated = false;
    bool reference_valid = false;
    bool valid = false;
};
enum class AltitudeDatum { Unknown, Wgs84Ellipsoidal, Orthometric, Pressure };
struct BarometerMeasurement {
    double time_s = Unset;
    double altitude_m = Unset;
    AltitudeDatum datum = AltitudeDatum::Unknown;
    std::optional<double> variance_m2;
    bool valid = false;
};
enum class CoordinateFrame { Unknown, Ecef, Teme };
struct SatelliteState {
    std::string satellite_id;
    Vector3 position_m = Vector3::Constant(Unset);
    Vector3 velocity_m_s = Vector3::Constant(Unset);
    double utc_unix_s = Unset;
    CoordinateFrame frame = CoordinateFrame::Unknown;
    std::optional<double> tle_epoch_utc_s;
    std::optional<double> tle_age_s;
    std::optional<SatelliteCovariance> covariance;
    bool valid = false;
    std::optional<int64_t> utc_unix_ns;
};
enum class AssociationStatus { Unverified, Verified, Rejected };
struct DopplerObservation {
    double time_s = Unset;                  // Actual reception time, not delivery time.
    double utc_unix_s = Unset;
    std::string satellite_id;
    double nominal_frequency_hz = Unset;
    double measured_doppler_hz = Unset;      // Received RF minus specified nominal carrier.
    std::optional<double> sdr_standard_deviation_hz;
    std::optional<double> transmitter_offset_hz;
    std::optional<double> transmitter_variance_hz2;
    bool transmitter_already_corrected = false;
    std::optional<double> other_independent_variance_hz2;
    std::optional<double> alternative_orbit_variance_hz2;
    bool alternative_orbit_model_validated = false;
    // Alternative TOTAL variance; includes orbit, SDR, TX and other effects.
    // When validated, this replaces (does not add to) component variances.
    std::optional<double> validated_total_variance_hz2;
    bool total_variance_model_validated = false;
    SatelliteState satellite;
    AssociationStatus association = AssociationStatus::Unverified;
    bool valid = false;
    std::optional<sdrutc::Stamp> sample_timing;
    std::optional<int64_t> utc_unix_ns;
};
struct NavigationInputFrame {
    EventTime time;
    std::optional<ImuMeasurement> imu;
    std::optional<MagnetometerMeasurement> magnetometer;
    std::optional<BarometerMeasurement> barometer;
    std::vector<DopplerObservation> doppler;
};
struct MeasurementDiagnostic {
    std::string type;
    std::string identifier;
    double time_s = Unset;
    bool accepted = false;
    std::string reason;
    std::optional<double> nis;
};
struct EKFDiagnostics {
    std::size_t propagated_steps = 0;
    std::size_t accepted_measurements = 0;
    std::size_t rejected_measurements = 0;
    std::vector<MeasurementDiagnostic> last_frame;
};
struct LinearizedMeasurement {
    Eigen::VectorXd residual;               // predicted - observed
    Eigen::MatrixXd H;                      // derivative of prediction w.r.t. error
    Eigen::MatrixXd R;
};
} // namespace leo
