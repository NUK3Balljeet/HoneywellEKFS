// Purpose: WGS-84 reference constants, gravitational (not apparent) acceleration,
// centrifugal/Coriolis inputs and analytic effective-gravity gradient. SI units.
#pragma once
#include "NavigationTypes.h"
namespace leo::earth {
inline constexpr double SemiMajorAxisM = 6378137.0;
inline constexpr double Flattening = 1.0/298.257223563;
inline constexpr double GravitationalParameter = 3.986004418e14;
inline constexpr double RotationRadS = 7.292115e-5;
inline constexpr double J2 = 1.082629821313e-3;
inline constexpr double SpeedOfLightMps = 299792458.0;
inline constexpr double Pi = 3.141592653589793238462643383279502884;
Vector3 rotationVector();
Vector3 gravitationalAcceleration(const Vector3& position_m);
Vector3 centrifugalAcceleration(const Vector3& position_m);
Vector3 effectiveGravity(const Vector3& position_m);
Matrix3 effectiveGravityGradient(const Vector3& position_m);
}
