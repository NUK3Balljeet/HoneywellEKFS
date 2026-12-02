// Purpose: Predict one-way first-order Doppler in Hz and geometric sensitivities.
// Inputs: SI simultaneous ECEF states, nominal carrier Hz and calibrated TX offset.
// Positive epsilon represents a positive bias in reported received RF/carrier.
#include "DopplerModel.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include <cmath>
#include <stdexcept>
using namespace std;
namespace leo {
DopplerPrediction predictDoppler(const NavigationState& receiver,const SatelliteState& sat,
                                 double nominal,double tx_offset) {
    requireEcef(sat);
    if(!receiver.position_ecef_m.allFinite() || !receiver.velocity_ecef_m_s.allFinite()
       ||!isfinite(receiver.fractional_frequency_bias)||!isfinite(nominal)||nominal<=0||!isfinite(tx_offset))
        throw invalid_argument("Invalid Doppler model input");
    DopplerPrediction p;
    p.relative_position_m=sat.position_m-receiver.position_ecef_m;
    p.range_m=p.relative_position_m.norm();
    if(p.range_m<=1.0) throw invalid_argument("Degenerate satellite range");
    p.line_of_sight=p.relative_position_m/p.range_m;
    p.relative_velocity_m_s=sat.velocity_m_s-receiver.velocity_ecef_m_s;
    p.range_rate_m_s=p.line_of_sight.dot(p.relative_velocity_m_s);
    const double scale=nominal/earth::SpeedOfLightMps;
    p.frequency_hz=-scale*p.range_rate_m_s+nominal*receiver.fractional_frequency_bias+tx_offset;
    p.receiver_position_sensitivity=scale/p.range_m*p.relative_velocity_m_s.transpose()
                                    *(Matrix3::Identity()-p.line_of_sight*p.line_of_sight.transpose());
    p.receiver_velocity_sensitivity=scale*p.line_of_sight.transpose();
    p.satellite_sensitivity << -p.receiver_position_sensitivity,-p.receiver_velocity_sensitivity;
    return p;
}
}
