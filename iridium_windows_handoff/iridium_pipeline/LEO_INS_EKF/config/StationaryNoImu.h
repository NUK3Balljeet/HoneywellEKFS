// Explicit fixed-receiver test model, not synthetic IMU data.
#pragma once
#include "RtlSdrV3Oscillator.h"
#include <stdexcept>
namespace leo {
inline EKFConfiguration stationaryNoImuConfiguration(double position_std_m,double nis_gate,
                                                    std::optional<double> fixed_height_m=std::nullopt) {
    if(!std::isfinite(position_std_m)||position_std_m<=0||!std::isfinite(nis_gate)||nis_gate<=0)
        throw std::invalid_argument("Positive stationary position uncertainty and NIS gate required");
    EKFConfiguration c;c.propagation_model=PropagationModel::StationaryNoImu;
    c.fixed_ellipsoidal_height_m=fixed_height_m;
    for(auto& sigma:c.initial_error_std)sigma=0.0;
    for(int i=0;i<3;++i)c.initial_error_std[Position+i]=position_std_m;
    applyRtlSdrV3Oscillator(c);
    c.doppler.nis_gate=nis_gate;
    // The replay labels UTC as assumed exact, not experimentally synchronized.
    // This numeric consistency bound is not a measured timing specification.
    c.doppler.maximum_utc_uncertainty_s=1e-6;
    return c;
}
}
