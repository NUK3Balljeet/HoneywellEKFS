// TEME -> PEF via GMST82 -> Earth-fixed via polar motion. Velocity includes
// Earth rotation; this is not a J2000/GCRS conversion. Convention follows the
// Vallado/CelesTrak TEME reduction with eqeterms=0 (also used by Astropy).
#include "OrbitFrames.h"
#include "QuaternionUtils.h"
#include <cmath>
#include <stdexcept>
using namespace std;
namespace leo::orbits {
Eigen::Matrix<double,6,6> temeToEcefJacobian(double utc,const FrameOptions& options) {
    if(!isfinite(utc))throw invalid_argument("Non-finite UTC for frame conversion");
    const auto& e=options.earth_orientation;
    if(!options.approximate&&(!e.ut1_minus_utc_s||!e.polar_x_rad||!e.polar_y_rad||!e.length_of_day_excess_s))
        throw invalid_argument("Supply DUT1/polar motion/LOD, or explicitly select approximate EOP");
    auto required=[&](const optional<double>& v){if(!v)return 0.0;if(!isfinite(*v))throw invalid_argument("Non-finite Earth orientation");return *v;};
    const double dut1=required(e.ut1_minus_utc_s),xp=required(e.polar_x_rad),yp=required(e.polar_y_rad),lod=required(e.length_of_day_excess_s);
    if(options.approximate&&(e.ut1_minus_utc_s||e.polar_x_rad||e.polar_y_rad||e.length_of_day_excess_s))
        throw invalid_argument("Approximate EOP and explicit EOP are mutually exclusive");
    // Split-date arithmetic avoids adding a tiny fraction to a ~2.4e6-day JD.
    const long double t=((static_cast<long double>(utc)+dut1)/86400+(2440587.5L-2451545.0L))/36525;
    const long double seconds=67310.54841L+(876600.0L*3600+8640184.812866L)*t+.093104L*t*t-.0000062L*t*t*t;
    constexpr long double Pi=3.141592653589793238462643383279502884L;
    const double theta=static_cast<double>(remainder(seconds*(Pi/43200),2*Pi));
    const double cs=cos(theta),sn=sin(theta);
    Matrix3 rotation;rotation<<cs,sn,0,-sn,cs,0,0,0,1;
    const Matrix3 polar=(Eigen::AngleAxisd(xp,Vector3::UnitY())*Eigen::AngleAxisd(yp,Vector3::UnitX())).toRotationMatrix();
    const Vector3 omega(0,0,7.29211514670698e-5*(1-lod/86400));
    Eigen::Matrix<double,6,6> J=Eigen::Matrix<double,6,6>::Zero();
    J.topLeftCorner<3,3>()=polar*rotation;J.bottomRightCorner<3,3>()=polar*rotation;
    J.bottomLeftCorner<3,3>()=-polar*skew(omega)*rotation;return J;
}
SatelliteState temeToEcef(const SatelliteState& input,const FrameOptions& options) {
    if(!input.valid||input.frame!=CoordinateFrame::Teme||!input.position_m.allFinite()||!input.velocity_m_s.allFinite())
        throw invalid_argument("Expected a finite TEME state");
    const auto J=temeToEcefJacobian(input.utc_unix_s,options);Eigen::Matrix<double,6,1> x;
    x<<input.position_m,input.velocity_m_s;x=J*x;
    auto output=input;output.position_m=x.head<3>();output.velocity_m_s=x.tail<3>();output.frame=CoordinateFrame::Ecef;
    if(input.covariance)output.covariance=J*(*input.covariance)*J.transpose();
    return output;
}
ValidatedEphemerisBackend sgp4Backend(shared_ptr<const OrbitCatalog> catalog) {
    if(!catalog||catalog->elements().empty())throw invalid_argument("Empty SGP4 catalog");
    ValidatedEphemerisBackend backend;
    backend.propagate_teme=[catalog](const string& id,double utc){return catalog->teme(id,utc);};
    backend.teme_to_ecef=[](const SatelliteState& input,const EarthOrientation& eop){return temeToEcef(input,FrameOptions{eop,false});};
    // Regression coverage: published Vallado near/deep-space SGP4 vectors and
    // Appendix-C TEME/ITRF reference state, plus rotating-frame derivatives.
    // Numerical implementation conformance is not an orbit-accuracy guarantee.
    backend.independently_validated=true;return backend;
}
}
