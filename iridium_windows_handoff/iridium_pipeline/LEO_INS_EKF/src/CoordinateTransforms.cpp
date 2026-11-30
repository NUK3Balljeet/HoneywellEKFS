// Purpose: Geodetic/ECEF/NED utilities. WGS-84 latitude/longitude in rad,
// ellipsoidal height in m; vector rotations do not translate an origin.
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include <Eigen/Eigenvalues>
#include <cmath>
#include <stdexcept>
using namespace std;
namespace leo {
Vector3 geodeticToEcef(const GeodeticPosition& g) {
    if(!isfinite(g.latitude_rad)||!isfinite(g.longitude_rad)||!isfinite(g.height_m)
       ||abs(g.latitude_rad)>earth::Pi/2) throw invalid_argument("Invalid geodetic position");
    const double e2=earth::Flattening*(2-earth::Flattening);
    const double s=sin(g.latitude_rad), c=cos(g.latitude_rad);
    const double N=earth::SemiMajorAxisM/sqrt(1-e2*s*s);
    return {(N+g.height_m)*c*cos(g.longitude_rad),(N+g.height_m)*c*sin(g.longitude_rad),
            (N*(1-e2)+g.height_m)*s};
}
GeodeticPosition ecefToGeodetic(const Vector3& r) {
    if(!r.allFinite() || r.norm()<1.0) throw invalid_argument("Invalid ECEF geodetic input");
    const double p=hypot(r.x(),r.y());
    const double e2=earth::Flattening*(2-earth::Flattening);
    if(p<1e-8) return {copysign(earth::Pi/2,r.z()),0,
                       abs(r.z())-earth::SemiMajorAxisM*(1-earth::Flattening)};
    double latitude=atan2(r.z(),p*(1-e2));
    bool converged=false;
    for(int iteration=0;iteration<60;++iteration) {
        const double s=sin(latitude);
        const double N=earth::SemiMajorAxisM/sqrt(1-e2*s*s);
        const double next=atan2(r.z()+e2*N*s,p);
        if(abs(next-latitude)<1e-14) {latitude=next;converged=true;break;}
        latitude=next;
    }
    if(!converged) throw runtime_error("ECEF-to-geodetic did not converge");
    const double s=sin(latitude), c=cos(latitude);
    const double height=p*c+r.z()*s-earth::SemiMajorAxisM*sqrt(1-e2*s*s);
    return {latitude,atan2(r.y(),r.x()),height};
}
Matrix3 ecefToNedRotation(double latitude, double longitude) {
    if(!isfinite(latitude)||!isfinite(longitude)||abs(latitude)>earth::Pi/2)
        throw invalid_argument("Invalid NED origin angles");
    const double s=sin(latitude), c=cos(latitude), sl=sin(longitude), cl=cos(longitude);
    Matrix3 rotation;
    rotation << -s*cl,-s*sl,c, -sl,cl,0, -c*cl,-c*sl,-s;
    return rotation;
}
Vector3 ecefToNed(const Vector3& v,const GeodeticPosition& g) {
    return ecefToNedRotation(g.latitude_rad,g.longitude_rad)*v;
}
Vector3 nedToEcef(const Vector3& v,const GeodeticPosition& g) {
    return ecefToNedRotation(g.latitude_rad,g.longitude_rad).transpose()*v;
}
void requireEcef(const SatelliteState& s) {
    if(!s.valid || s.frame!=CoordinateFrame::Ecef || !s.position_m.allFinite() || !s.velocity_m_s.allFinite())
        throw invalid_argument("Satellite state must be valid ECEF position AND rotating-frame ECEF velocity");
}
void requireProperRotation(const Matrix3& rotation) {
    constexpr double RotationRoundoffTolerance=1e-10;
    if(!rotation.allFinite() || (rotation*rotation.transpose()-Matrix3::Identity()).norm()>RotationRoundoffTolerance
       ||abs(rotation.determinant()-1)>RotationRoundoffTolerance)
        throw invalid_argument("Sensor-to-body mapping must be an explicit proper rotation");
}
Matrix3 sensorCovarianceToBody(const Matrix3& covariance,const Matrix3& sensor_to_body) {
    requireProperRotation(sensor_to_body);
    if(!covariance.allFinite()) throw invalid_argument("Non-finite sensor covariance");
    const double scale=covariance.cwiseAbs().maxCoeff();
    if(scale==0) return Matrix3::Zero(); // Explicit exact-zero covariance, not missing.
    const Matrix3 scaled=covariance/scale;
    constexpr double CovarianceRoundoffTolerance=1e-10;
    if((scaled-scaled.transpose()).norm()>CovarianceRoundoffTolerance||(covariance.diagonal().array()<0).any())
        throw invalid_argument("Invalid sensor covariance symmetry/diagonal");
    Eigen::SelfAdjointEigenSolver<Matrix3> eigenvalues(scaled);
    if(eigenvalues.info()!=Eigen::Success||eigenvalues.eigenvalues().minCoeff() < -CovarianceRoundoffTolerance)
        throw invalid_argument("Sensor covariance is not positive semidefinite");
    return sensor_to_body*covariance*sensor_to_body.transpose();
}
}
