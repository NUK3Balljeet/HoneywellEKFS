#pragma once
// Timestamp handoff, not a new EKF state or a second Doppler model.
#include "NavigationTypes.h"
namespace leo {
using namespace std;
inline EventTime timedEvent(const sdrutc::Stamp& stamp){
    EventTime event;event.monotonic_s=static_cast<double>(stamp.relative_s);event.monotonic_valid=true;
    event.utc_unix_ns=stamp.utc_ns;event.utc_unix_s=sdrutc::orbitSeconds(stamp.utc_ns);
    // A heuristic shared anchor range is NOT an independently measured sigma.
    // Keep the ordinary EKF validation gate closed until the caller supplies a
    // justified synchronization/uncertainty policy; exploratory mode is explicit.
    event.utc_synchronized=false;return event;
}
template<class PropagateAtNanoseconds>
DopplerObservation timedDoppler(const sdrutc::Stamp& stamp,double received_rf_hz,double nominal_hz,
                               const string& norad_id,bool association_verified,PropagateAtNanoseconds propagate){
    const auto time=timedEvent(stamp);DopplerObservation o;
    o.time_s=time.monotonic_s;o.utc_unix_ns=stamp.utc_ns;o.utc_unix_s=*time.utc_unix_s;o.sample_timing=stamp;
    o.nominal_frequency_hz=nominal_hz;o.measured_doppler_hz=received_rf_hz-nominal_hz;o.satellite_id=norad_id;
    // Query at the RF sample time, never the callback/processing completion time.
    o.satellite=propagate(stamp.utc_ns);
    if(!o.satellite.utc_unix_ns||*o.satellite.utc_unix_ns!=stamp.utc_ns)
        throw invalid_argument("Satellite backend did not preserve requested sample UTC nanoseconds");
    o.association=association_verified?AssociationStatus::Verified:AssociationStatus::Unverified;o.valid=true;return o;
}
inline sdrutc::Oscillator physicalSampleClockFromEkfAtAnchor(const NavigationState& state,bool common_reference_scale_verified){
    if(!common_reference_scale_verified)throw invalid_argument("RF bias to sample-clock mapping requires verified common-reference scale");
    if(state.time_s!=0)throw invalid_argument("Timing initial oscillator snapshot must be at the segment anchor epoch");
    const long double e=state.fractional_frequency_bias,d=state.fractional_frequency_drift_s_inv;
    if(!isfinite(e)||!isfinite(d)||1+e<=0)throw invalid_argument("Invalid RF oscillator snapshot");
    // Existing epsilon>0 raises reported RF. For a verified single common
    // multiplicative reference, f_reported=f_true/(1+delta_clock), so
    // delta_clock=-epsilon/(1+epsilon), NOT +epsilon. No RF is corrected here.
    return {-e/(1+e),-d/((1+e)*(1+e))};
}
}
