// Purpose: Typed boundary to an externally validated SGP4 + TEME-to-ECEF backend.
// No orbit is invented. UTC/UT1/TAI and polar motion must be supplied explicitly.
#pragma once
#include "NavigationTypes.h"
#include <functional>
namespace leo {
struct EarthOrientation {
    std::optional<double> ut1_minus_utc_s;
    std::optional<double> tai_minus_utc_s;
    std::optional<double> polar_x_rad;
    std::optional<double> polar_y_rad;
    std::optional<double> length_of_day_excess_s;
};
enum class EphemerisStatus { Available, BackendUnavailable, InvalidInput, BackendFailure };
struct EphemerisResult {
    EphemerisStatus status = EphemerisStatus::BackendUnavailable;
    std::string message;
    std::optional<SatelliteState> state;
};
struct ValidatedEphemerisBackend {
    std::function<SatelliteState(const std::string&,double)> propagate_teme;
    // Must rotate BOTH position and velocity, including rotating-frame terms;
    // covariance must be transformed with the complete 6x6 state Jacobian.
    std::function<SatelliteState(const SatelliteState&,const EarthOrientation&)> teme_to_ecef;
    bool independently_validated = false;
};
class SatelliteEphemeris {
public:
    void setBackend(ValidatedEphemerisBackend backend);
    EphemerisResult getEcefState(const std::string& id, double utc_unix_s,
                                 const EarthOrientation& orientation) const;
private:
    std::optional<ValidatedEphemerisBackend> backend_;
};
}
