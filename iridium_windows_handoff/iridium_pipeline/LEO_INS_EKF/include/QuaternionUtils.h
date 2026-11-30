// Purpose: Hamilton body-to-ECEF quaternion and SO(3) utilities. Angles in rad.
// Mathematical order is [w,x,y,z]; Eigen::coeffs() internally uses [x,y,z,w].
#pragma once
#include "NavigationTypes.h"
namespace leo {
Matrix3 skew(const Vector3& vector);
Eigen::Quaterniond normalized(const Eigen::Quaterniond& quaternion);
Eigen::Quaterniond multiply(const Eigen::Quaterniond& left, const Eigen::Quaterniond& right);
Eigen::Quaterniond rotationExp(const Vector3& rotation_vector_rad);
Vector3 rotationLog(const Eigen::Quaterniond& quaternion);
Matrix3 rotationMatrix(const Eigen::Quaterniond& quaternion);
Eigen::Vector4d scalarFirst(const Eigen::Quaterniond& quaternion);
Matrix3 rightJacobian(const Vector3& rotation_vector_rad);
Eigen::Quaterniond correctLeft(const Eigen::Quaterniond& estimate, const Vector3& estimated_error_rad);
}
