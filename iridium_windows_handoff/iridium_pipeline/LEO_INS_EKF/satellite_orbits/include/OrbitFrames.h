#pragma once
#include "SatelliteEphemeris.h"
#include "OrbitCatalog.h"
#include <memory>
namespace leo::orbits {
struct FrameOptions {
    EarthOrientation earth_orientation;
    // Explicit exploratory mode: UT1=UTC, zero polar motion and excess LOD.
    // Never silently used by the strict navigation backend.
    bool approximate=false;
};
Eigen::Matrix<double,6,6> temeToEcefJacobian(double utc_unix_s,const FrameOptions& options);
SatelliteState temeToEcef(const SatelliteState& teme,const FrameOptions& options);
ValidatedEphemerisBackend sgp4Backend(std::shared_ptr<const OrbitCatalog> catalog);
}
