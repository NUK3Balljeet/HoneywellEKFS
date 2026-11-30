// Purpose: Enforce the SGP4/TEME/ECEF interface contract. Backend remains explicitly
// unavailable until independently validated propagation and frame conversion exist.
#include "SatelliteEphemeris.h"
#include "CoordinateTransforms.h"
#include <cmath>
#include <stdexcept>
using namespace std;
namespace leo {
void SatelliteEphemeris::setBackend(ValidatedEphemerisBackend backend) {
    if(!backend.independently_validated || !backend.propagate_teme || !backend.teme_to_ecef)
        throw invalid_argument("Both validated SGP4 and TEME-to-ECEF callbacks are required");
    backend_=move(backend);
}
EphemerisResult SatelliteEphemeris::getEcefState(const string& id,double utc,const EarthOrientation& eop) const {
    if(!backend_) return {EphemerisStatus::BackendUnavailable,"No validated SGP4/TEME-to-ECEF backend configured",nullopt};
    if(id.empty()||!isfinite(utc)||!eop.ut1_minus_utc_s||!eop.tai_minus_utc_s
       ||!eop.polar_x_rad||!eop.polar_y_rad||!eop.length_of_day_excess_s)
        return {EphemerisStatus::InvalidInput,"Missing UTC/Earth-orientation input",nullopt};
    for(double value:{*eop.ut1_minus_utc_s,*eop.tai_minus_utc_s,*eop.polar_x_rad,*eop.polar_y_rad,*eop.length_of_day_excess_s})
        if(!isfinite(value)) return {EphemerisStatus::InvalidInput,"Non-finite Earth orientation",nullopt};
    try {
        const auto teme=backend_->propagate_teme(id,utc);
        if(!teme.valid||teme.frame!=CoordinateFrame::Teme||teme.satellite_id!=id
           ||!isfinite(teme.utc_unix_s)||abs(teme.utc_unix_s-utc)>1e-6
           ||!teme.position_m.allFinite()||!teme.velocity_m_s.allFinite())
            throw invalid_argument("SGP4 backend returned incompatible TEME state/time");
        const auto ecef=backend_->teme_to_ecef(teme,eop);
        requireEcef(ecef);
        if(ecef.satellite_id!=id||!isfinite(ecef.utc_unix_s)||abs(ecef.utc_unix_s-utc)>1e-6)
            throw invalid_argument("Frame converter changed observation identity/time");
        return {EphemerisStatus::Available,"Validated external ECEF state",ecef};
    } catch(const exception& error) {
        return {EphemerisStatus::BackendFailure,error.what(),nullopt};
    }
}
}
