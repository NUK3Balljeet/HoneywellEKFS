// Purpose: Chronological event handoff for recorded playback or a real-time
// producer. Not thread-safe: an acquisition adapter owns synchronization/buffering.
// IMU sample at t is held FORWARD over [t,next_sample); late events are rejected.
#pragma once
#include "NavigationTypes.h"
#include <deque>
namespace leo {
void validateInputFrameTiming(const NavigationInputFrame& frame);
// Provisional gyro bias from a stationary capture, with known mounting and
// body-to-ECEF attitude AT THAT CAPTURE. Removes Earth rate, not sample noise.
// Does not choose initial covariance, pre-correct measurements, or modify the EKF.
Vector3 provisionalStationaryGyroBiasBody(const Vector3& mean_sensor_rad_s,
                                         const Matrix3& sensor_to_body,
                                         const Eigen::Quaterniond& capture_body_to_ecef);
class NavigationInput {
public:
    void pushFrame(const NavigationInputFrame& frame);
    bool getNextInputFrame(NavigationInputFrame& frame);
    void close();
    bool finished() const;
private:
    std::deque<NavigationInputFrame> frames_;
    std::optional<double> latest_submitted_s_;
    bool closed_ = false;
};
}
