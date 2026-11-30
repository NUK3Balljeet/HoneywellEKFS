// Purpose: Datum-consistent ellipsoidal barometer prediction (m), analytic height
// gradient, and explicitly calibrated ideal lapse/isothermal pressure conversion.
#include "BarometerModel.h"
#include "CoordinateTransforms.h"
#include <cmath>
#include <stdexcept>
using namespace std;
namespace leo {
double predictBarometer(const NavigationState& s) {
    if(!isfinite(s.barometer_bias_m)) throw invalid_argument("Invalid barometer bias");
    return ecefToGeodetic(s.position_ecef_m).height_m+s.barometer_bias_m;
}
Vector3 ellipsoidalHeightGradient(const Vector3& r) {
    const auto g=ecefToGeodetic(r);
    return {cos(g.latitude_rad)*cos(g.longitude_rad),cos(g.latitude_rad)*sin(g.longitude_rad),sin(g.latitude_rad)};
}
double pressureToEllipsoidalAltitude(double pressure,const PressureCalibration& c) {
    if(!c.reference_pressure_pa||!c.reference_temperature_k||!c.temperature_lapse_k_per_m
       ||!c.specific_gas_constant_j_kg_k||!c.gravity_m_s2||!c.reference_ellipsoidal_height_m)
        throw invalid_argument("Pressure conversion requires complete atmosphere/reference calibration");
    const double p0=*c.reference_pressure_pa,T=*c.reference_temperature_k,L=*c.temperature_lapse_k_per_m;
    const double gas=*c.specific_gas_constant_j_kg_k,g=*c.gravity_m_s2,h0=*c.reference_ellipsoidal_height_m;
    if(!isfinite(pressure)||pressure<=0||!isfinite(p0)||p0<=0||!isfinite(T)||T<=0
       ||!isfinite(L)||L<0||!isfinite(gas)||gas<=0||!isfinite(g)||g<=0||!isfinite(h0))
        throw invalid_argument("Invalid pressure calibration or measurement");
    const double altitude=h0+(L==0 ? -gas*T/g*log(pressure/p0) : T/L*(1-pow(pressure/p0,gas*L/g)));
    if(!isfinite(altitude)) throw runtime_error("Pressure conversion overflow");
    return altitude;
}
}
