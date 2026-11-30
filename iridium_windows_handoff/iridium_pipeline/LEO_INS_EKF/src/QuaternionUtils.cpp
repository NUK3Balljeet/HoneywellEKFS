// Purpose: Hamilton quaternion/SO(3) arithmetic; inputs are rotations in rad,
// outputs unit body-to-ECEF rotations. These are utilities, not filter updates.
#include "QuaternionUtils.h"
#include <cmath>
#include <stdexcept>
using namespace std;
namespace leo {
Matrix3 skew(const Vector3& v) {
    Matrix3 result;
    result << 0,-v.z(),v.y(), v.z(),0,-v.x(), -v.y(),v.x(),0;
    return result;
}
Eigen::Quaterniond normalized(const Eigen::Quaterniond& q) {
    const double length=q.norm();
    if (!q.coeffs().allFinite() || !isfinite(length) || length < 1e-15)
        throw invalid_argument("Invalid quaternion");
    return q.normalized();
}
Eigen::Quaterniond multiply(const Eigen::Quaterniond& a, const Eigen::Quaterniond& b) {
    return normalized(normalized(a)*normalized(b));
}
Eigen::Quaterniond rotationExp(const Vector3& v) {
    if (!v.allFinite()) throw invalid_argument("Non-finite rotation vector");
    const double angle = v.norm();
    // Series removes the removable singularity at zero angle.
    const double scale = angle < 1e-8 ? 0.5-angle*angle/48.0 : sin(angle/2.0)/angle;
    return normalized(Eigen::Quaterniond(cos(angle/2.0),scale*v.x(),scale*v.y(),scale*v.z()));
}
Vector3 rotationLog(const Eigen::Quaterniond& input) {
    auto q=normalized(input);
    if(q.w()<0) q.coeffs()=-q.coeffs(); // Principal rotation, independent of quaternion sign.
    const double s=q.vec().norm();
    if(s<1e-12) return 2.0*q.vec();
    return (2.0*atan2(s,q.w())/s)*q.vec();
}
Matrix3 rotationMatrix(const Eigen::Quaterniond& q) { return normalized(q).toRotationMatrix(); }
Eigen::Vector4d scalarFirst(const Eigen::Quaterniond& q) {
    const auto unit=normalized(q);
    return {unit.w(),unit.x(),unit.y(),unit.z()};
}
Matrix3 rightJacobian(const Vector3& v) {
    const double a=v.norm();
    const Matrix3 cross=skew(v);
    const double a2=a*a;
    const double b=a<1e-5 ? 0.5-a2/24.0+a2*a2/720.0 : (1-cos(a))/a2;
    const double c=a<1e-5 ? 1.0/6.0-a2/120.0+a2*a2/5040.0 : (a-sin(a))/(a2*a);
    return Matrix3::Identity()-b*cross+c*cross*cross;
}
Eigen::Quaterniond correctLeft(const Eigen::Quaterniond& q, const Vector3& error) {
    return multiply(rotationExp(-error),q);
}
}
