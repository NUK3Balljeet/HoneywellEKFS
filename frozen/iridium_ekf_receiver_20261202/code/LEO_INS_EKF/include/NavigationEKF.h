// Purpose: 19-component nominal / 18-error ECEF ESKF. All estimation and scheduling
// logic is implemented in NavigationEKF.cpp. No files, SDR access, or ephemeris IO.
// Convention: additive error = estimate - truth; C_hat=Exp(delta_theta) C_true.
#pragma once
#include "NavigationConfig.h"
namespace leo {
struct DiscreteModel { ErrorMatrix transition; ErrorMatrix process_covariance; };
struct ContinuousModel { ErrorMatrix F; NoiseInputMatrix G; NoiseMatrix Qc; };
class NavigationEKF {
public:
    void initialize(const NavigationState& initialState, const EKFConfiguration& config);
    void step(const NavigationInputFrame& input);
    const NavigationState& getState() const;
    const ErrorMatrix& getCovariance() const;
    const EKFDiagnostics& getDiagnostics() const;

    // Auditable mathematical interfaces used by unit tests and offline analysis.
    static std::vector<std::string> missingConfiguration(const EKFConfiguration& config);
    static NavigationState propagateNominal(const NavigationState& state, const ImuMeasurement& imu,
                                            double dt, const EKFConfiguration& config);
    static ContinuousModel linearizeDynamics(const NavigationState& state, const ImuMeasurement& imu,
                                             const EKFConfiguration& config);
    static DiscreteModel discretize(const ErrorMatrix& F, const ErrorMatrix& noise_spectral_density,
                                    double dt);
    static LinearizedMeasurement linearizeDoppler(const NavigationState& state,
                                                 const DopplerObservation& observation, double variance_hz2);
    static LinearizedMeasurement linearizeMagnetometer(const NavigationState& state,
                                                       const MagnetometerMeasurement& measurement,
                                                       const Vector3& calibrated_field,
                                                       const Matrix3& covariance);
    static LinearizedMeasurement linearizeBarometer(const NavigationState& state,
                                                    const BarometerMeasurement& measurement, double variance_m2);
    static NavigationState injectError(const NavigationState& state, const ErrorVector& error);
    static ErrorMatrix resetJacobian(const ErrorVector& injected_error);
    static bool covarianceValid(const Eigen::MatrixXd& covariance, std::string* reason = nullptr);
private:
    void processFrame(const NavigationInputFrame& input);
    void propagateTo(double time_s);
    void updateMagnetometer(const MagnetometerMeasurement& measurement);
    void updateBarometer(const BarometerMeasurement& measurement);
    void updateDoppler(const DopplerObservation& observation, const EventTime& time);
    void measurementUpdate(const LinearizedMeasurement& measurement, double gate,
                           const std::string& type, double time_s, const std::string& identifier = "");
    void reject(const std::string& type, double time_s, const std::string& reason,
                const std::string& identifier = "");
    NavigationState state_;
    ErrorMatrix covariance_; // Not used before successful explicit initialization.
    EKFConfiguration configuration_;
    EKFDiagnostics diagnostics_;
    std::optional<ImuMeasurement> held_imu_;
    bool initialized_ = false;
};
}
