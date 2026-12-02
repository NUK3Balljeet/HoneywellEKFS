// Purpose: First-order one-way Doppler model from simultaneous receiver/satellite
// ECEF states. Positive range rate means receding and negative geometric Doppler.
#pragma once
#include "NavigationTypes.h"
namespace leo {
struct DopplerPrediction {
    Vector3 relative_position_m;
    Vector3 line_of_sight;
    Vector3 relative_velocity_m_s;
    double range_m;
    double range_rate_m_s;
    double frequency_hz;
    Eigen::Matrix<double,1,3> receiver_position_sensitivity;
    Eigen::Matrix<double,1,3> receiver_velocity_sensitivity;
    Eigen::Matrix<double,1,6> satellite_sensitivity;
};
DopplerPrediction predictDoppler(const NavigationState& receiver, const SatelliteState& satellite,
                                 double nominal_hz, double transmitter_offset_hz);
}
