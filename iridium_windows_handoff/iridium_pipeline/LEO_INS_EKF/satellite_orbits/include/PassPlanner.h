// SGP4 Iridium operational-satellite pass & simultaneous multi-satellite window planner.
// Reuses honeywell_orbits (OrbitCatalog, OrbitFrames, OrbitTime) and leo_navigation WGS84 transforms.
#pragma once
#include "OrbitCatalog.h"
#include <filesystem>
#include <string>
#include <vector>

namespace leo::passplanner {

struct AzimuthMask {
    double start_deg = 0.0; // Inclusive start of excluded clockwise azimuth sector [0, 360)
    double end_deg = 0.0;   // Inclusive end of excluded clockwise azimuth sector [0, 360)
    bool full_circle = false;
};

struct Config {
    double latitude_deg = 44.9;
    double longitude_deg = -93.21;
    double altitude_m = 300.0; // WGS84 ellipsoidal height (m)
    double start_utc_s = 0.0;
    double span_hours = 48.0;
    int step_s = 1;
    double min_elevation_deg = 15.0;
    double period_center_min = 100.40;
    double period_tolerance_min = 0.10;
    bool include_spares = false;
    double stale_warning_days = 3.0;
    double colocated_threshold_km = 200.0; // <= 0 disables co-located slot merge
    std::vector<std::string> preferred_norads = {"43570"};
    std::vector<std::string> excluded_norads;
    std::vector<AzimuthMask> excluded_azimuths;
};

struct ExcludedSatellite {
    std::string norad_id;
    std::string name;
    double period_min = 0.0;
    double inclination_deg = 0.0;
    double epoch_utc_s = 0.0;
    std::string reason;
};

struct ColocatedExclusion {
    std::string norad_id;
    std::string name;
    std::string kept_norad_id;
    double min_sep_km = 0.0;
    double max_sep_km = 0.0;
    std::string reason;
};

struct WindowSatelliteStats {
    std::string norad_id;
    std::string name;
    double max_elevation_deg = -90.0;
    double az_start_deg = 0.0; // Clockwise start of azimuth span [0, 360)
    double az_end_deg = 0.0;   // Clockwise end of azimuth span [0, 360)
    double az_span_deg = 0.0;
    int visible_seconds = 0;
    std::vector<std::string> colocated_norad_ids;
};

struct OverlapWindow {
    double start_utc_s = 0.0;
    double end_utc_s = 0.0; // Exclusive end timestamp
    int duration_s = 0;
    int peak_satellites = 0;
    int seconds_3plus = 0;
    std::vector<WindowSatelliteStats> satellites;
};

struct SatellitePass {
    std::string norad_id;
    std::string name;
    double start_utc_s = 0.0;
    double end_utc_s = 0.0;
    int duration_s = 0;
    double max_elevation_deg = -90.0;
    double az_start_deg = 0.0;
    double az_end_deg = 0.0;
    double az_span_deg = 0.0;
    std::vector<std::string> colocated_norad_ids;
};

struct PlanResult {
    std::size_t total_catalog_objects = 0;
    std::size_t working_satellites = 0;
    double max_element_age_days = 0.0;
    double min_element_age_days = 0.0;
    bool elements_stale = false;
    std::vector<ExcludedSatellite> excluded_satellites;
    std::vector<ExcludedSatellite> excluded_manual;
    std::vector<ColocatedExclusion> excluded_colocated;
    std::vector<OverlapWindow> windows_3plus; // Contiguous spans with >= 3 working satellite slots
    std::vector<OverlapWindow> windows_2sat;  // Contiguous spans with >= 2 working satellite slots
    std::vector<SatellitePass> passes;        // Individual passes above min_elevation_deg & outside az mask
};

// Mean orbital period in minutes derived directly from initialized SGP4 no_kozai (rad/min).
double orbitalPeriodMinutes(const orbits::OrbitElement& element);
double inclinationDegrees(const orbits::OrbitElement& element);

// Parse "START:END" azimuth exclusion mask in degrees (supports wrap-around e.g. 350:10).
AzimuthMask parseAzimuthMask(const std::string& spec);
bool isAzimuthExcluded(double azimuth_deg, const std::vector<AzimuthMask>& masks);

void validateConfig(const Config& config);
PlanResult planPasses(const orbits::OrbitCatalog& catalog, const Config& config);

// Export raw UTC CSVs and summary JSON into output_dir (creates directory if needed).
void writeOutputs(const std::filesystem::path& output_dir,
                  const PlanResult& result,
                  const Config& config,
                  const std::string& tle_source);

} // namespace leo::passplanner
