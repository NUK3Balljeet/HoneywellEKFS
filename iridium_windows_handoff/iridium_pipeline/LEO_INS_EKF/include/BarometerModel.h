// Purpose: Predict WGS-84 ellipsoidal altitude plus barometer bias (m), and expose
// pressure conversion only with explicit calibration/atmosphere inputs.
#pragma once
#include "NavigationTypes.h"
namespace leo {
double predictBarometer(const NavigationState& state);
Vector3 ellipsoidalHeightGradient(const Vector3& position_ecef_m);
struct PressureCalibration {
    std::optional<double> reference_pressure_pa;
    std::optional<double> reference_temperature_k;
    std::optional<double> temperature_lapse_k_per_m;
    std::optional<double> specific_gas_constant_j_kg_k;
    std::optional<double> gravity_m_s2;
    std::optional<double> reference_ellipsoidal_height_m;
};
double pressureToEllipsoidalAltitude(double pressure_pa, const PressureCalibration& calibration);
}
