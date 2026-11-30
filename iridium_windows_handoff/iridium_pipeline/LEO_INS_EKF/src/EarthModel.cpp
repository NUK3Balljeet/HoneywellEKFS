// Purpose: Central + J2 gravitational acceleration (m/s^2), with centrifugal
// acceleration separate. Gradient is analytic, in 1/s^2. Not a terrain gravity map.
#include "EarthModel.h"
#include "QuaternionUtils.h"
#include <cmath>
#include <stdexcept>
using namespace std;
namespace leo::earth {
namespace {
void checkPosition(const Vector3& r) {
    if(!r.allFinite() || r.norm()<1.0) throw invalid_argument("Earth model: invalid ECEF position");
}
}
Vector3 rotationVector() { return {0,0,RotationRadS}; }
Vector3 gravitationalAcceleration(const Vector3& r) {
    checkPosition(r);
    const double s=r.squaredNorm(), radius=sqrt(s);
    const double k=1.5*J2*SemiMajorAxisM*SemiMajorAxisM/s;
    const double q=r.z()*r.z()/s;
    Vector3 multiplier(1+k*(1-5*q),1+k*(1-5*q),1+k*(3-5*q));
    return -GravitationalParameter/(s*radius)*r.cwiseProduct(multiplier);
}
Vector3 centrifugalAcceleration(const Vector3& r) {
    checkPosition(r);
    return -rotationVector().cross(rotationVector().cross(r));
}
Vector3 effectiveGravity(const Vector3& r) {
    return gravitationalAcceleration(r)+centrifugalAcceleration(r);
}
Matrix3 effectiveGravityGradient(const Vector3& r) {
    checkPosition(r);
    const double s=r.squaredNorm(), radius=sqrt(s);
    const double A=1.5*J2*SemiMajorAxisM*SemiMajorAxisM;
    const double k=A/s, q=r.z()*r.z()/s;
    const Vector3 dk=-2.0*A*r/(s*s);
    const Vector3 dq=2*r.z()*Vector3::UnitZ()/s-2*r.z()*r.z()*r/(s*s);
    Vector3 p(1+k*(1-5*q),1+k*(1-5*q),1+k*(3-5*q));
    Matrix3 dv=p.asDiagonal();
    for(int i=0;i<3;++i) {
        const double coefficient=i==2 ? 3.0 : 1.0;
        dv.row(i)+=r[i]*(dk*(coefficient-5*q)-5*k*dq).transpose();
    }
    const Vector3 v=r.cwiseProduct(p);
    const Matrix3 omega=skew(rotationVector());
    return -GravitationalParameter*(dv/(s*radius)-3.0*v*r.transpose()/(s*s*radius))-omega*omega;
}
}
