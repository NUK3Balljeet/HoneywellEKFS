// Purpose: Validate timestamp ownership and provide ordered playback/live handoff.
// All measurements in a frame are simultaneous; split differing timestamps into
// separate frames. A late frame is rejected, never relabeled to the present time.
#include "NavigationInput.h"
#include "CoordinateTransforms.h"
#include "QuaternionUtils.h"
#include "EarthModel.h"
#include <cmath>
#include <stdexcept>
using namespace std;
namespace leo {
namespace {
constexpr double MonotonicRoundoffS=1e-9; // Numeric comparison, not an allowed sensor time error.
void checkTime(double actual,double expected) {
    if(!isfinite(actual)||abs(actual-expected)>MonotonicRoundoffS)
        throw invalid_argument("Measurement timestamp differs from event timestamp; split/buffer the event");
}
}
void validateInputFrameTiming(const NavigationInputFrame& frame) {
    if(!frame.time.monotonic_valid||!isfinite(frame.time.monotonic_s))
        throw invalid_argument("Missing valid monotonic event timestamp");
    if(frame.imu) checkTime(frame.imu->time_s,frame.time.monotonic_s);
    if(frame.magnetometer) checkTime(frame.magnetometer->time_s,frame.time.monotonic_s);
    if(frame.barometer) checkTime(frame.barometer->time_s,frame.time.monotonic_s);
    for(const auto& observation:frame.doppler) checkTime(observation.time_s,frame.time.monotonic_s);
}
Vector3 provisionalStationaryGyroBiasBody(const Vector3& mean,const Matrix3& sensor_to_body,
                                         const Eigen::Quaterniond& capture_body_to_ecef) {
    requireProperRotation(sensor_to_body);
    if(!mean.allFinite()) throw invalid_argument("Non-finite stationary gyro mean");
    // A stationary Earth-fixed IMU still senses the Earth's inertial rotation.
    // b_g = C_s_b * mean_sensor - C_e_b * Omega_ie_e.
    return sensor_to_body*mean-rotationMatrix(capture_body_to_ecef).transpose()*earth::rotationVector();
}
void NavigationInput::pushFrame(const NavigationInputFrame& frame) {
    if(closed_) throw logic_error("Input provider is closed");
    validateInputFrameTiming(frame);
    if(latest_submitted_s_ && frame.time.monotonic_s<*latest_submitted_s_)
        throw invalid_argument("Delayed/out-of-order input: upstream buffering/replay required");
    latest_submitted_s_=frame.time.monotonic_s;
    frames_.push_back(frame);
}
bool NavigationInput::getNextInputFrame(NavigationInputFrame& frame) {
    if(frames_.empty()) return false; // For live sources this means wait, not EOF.
    frame=move(frames_.front());frames_.pop_front();return true;
}
void NavigationInput::close() { closed_=true; }
bool NavigationInput::finished() const { return closed_&&frames_.empty(); }
}
