// Purpose: Calibrate a magnetic vector and predict its body-frame value from an
// externally validated ECEF reference. Field and covariances must share units.
#pragma once
#include "NavigationConfig.h"
namespace leo {
Vector3 calibratedMagneticField(const MagnetometerMeasurement& measurement,
                               const MagnetometerConfiguration& configuration);
Vector3 predictMagneticField(const NavigationState& state, const Vector3& reference_ecef);
}
