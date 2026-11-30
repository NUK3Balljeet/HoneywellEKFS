// Purpose: WGS-84 geodetic/ECEF positions and orthonormal ECEF/NED rotations.
// Geodetic angles in rad, ellipsoidal height in m. No TEME conversion is implied.
#pragma once
#include "NavigationTypes.h"
namespace leo {
struct GeodeticPosition { double latitude_rad; double longitude_rad; double height_m; };
Vector3 geodeticToEcef(const GeodeticPosition& geodetic);
GeodeticPosition ecefToGeodetic(const Vector3& position_m);
Matrix3 ecefToNedRotation(double latitude_rad, double longitude_rad);
Vector3 ecefToNed(const Vector3& vector, const GeodeticPosition& origin);
Vector3 nedToEcef(const Vector3& vector, const GeodeticPosition& origin);
void requireEcef(const SatelliteState& satellite);
// Explicit mounting rotation: v_body = C_sensor_to_body v_sensor. Never assume
// identity. A reflection/scale transform is not a valid right-handed rotation.
void requireProperRotation(const Matrix3& rotation);
Matrix3 sensorCovarianceToBody(const Matrix3& sensor_covariance, const Matrix3& sensor_to_body);
}
