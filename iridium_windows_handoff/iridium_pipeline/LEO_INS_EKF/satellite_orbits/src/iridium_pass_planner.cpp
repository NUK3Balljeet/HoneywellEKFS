// C++ CLI executable for Iridium operational-satellite pass planning.
// Reuses honeywell_orbits (SGP4 + TEME/ECEF + OrbitTime) and leo::passplanner.
#include "PassPlanner.h"
#include "OrbitCatalog.h"
#include "OrbitTime.h"
#include <chrono>
#include <cmath>
#include <filesystem>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>

namespace fs = std::filesystem;

namespace {

void printUsage() {
    std::cout
        << "iridium_pass_planner --tle-file PATH --output DIR [options]\n"
        << "  --tle-dir DIR             Select newest dated tleMM_DD_YY file from DIR\n"
        << "  --lat DEG                 Receiver WGS84 latitude deg (default 44.9)\n"
        << "  --lon DEG                 Receiver WGS84 longitude deg (default -93.21)\n"
        << "  --alt M                   Receiver WGS84 altitude/ellipsoidal height m (default 300)\n"
        << "  --start-utc ISO_UTC       Start time UTC ISO-8601 (default now)\n"
        << "  --span-hours H            Forecast duration in hours (default 48)\n"
        << "  --step S                  Propagation step in seconds (default 1)\n"
        << "  --min-el DEG              Minimum elevation in degrees (default 15)\n"
        << "  --exclude-az START:END    Exclude azimuth sector in deg (repeatable, e.g. 45:135)\n"
        << "  --period-center-min M     Operational orbital period center min (default 100.40)\n"
        << "  --period-tol-min M        Operational orbital period +/- tolerance min (default 0.10)\n"
        << "  --include-spares          Do not filter out parking-orbit spares\n"
        << "  --colocated-km KM         Merge co-located slots staying < KM apart (default 200; 0 disables)\n"
        << "  --prefer-norad ID         Preferred representative NORAD ID for co-located slots (repeatable; default 43570)\n"
        << "  --exclude-norad ID        Manually exclude NORAD ID before planning (repeatable)\n"
        << "  --stale-warn-days D       Warn if element age exceeds D days (default 3)\n";
}

double parseDoubleArg(const std::string& val, const std::string& flag) {
    std::size_t used = 0;
    const double v = std::stod(val, &used);
    if (used != val.size() || !std::isfinite(v)) {
        throw std::invalid_argument("Invalid numeric value for " + flag + ": " + val);
    }
    return v;
}

int parseIntArg(const std::string& val, const std::string& flag) {
    const double v = parseDoubleArg(val, flag);
    if (std::floor(v) != v) {
        throw std::invalid_argument("Expected integer for " + flag + ": " + val);
    }
    return static_cast<int>(v);
}

} // namespace

int main(int argc, char** argv) {
    try {
        leo::passplanner::Config cfg;
        std::string tle_file, tle_dir, output_dir, start_utc_str;
        bool custom_prefer = false;

        for (int i = 1; i < argc; ++i) {
            const std::string arg = argv[i];
            if (arg == "--help" || arg == "-h") {
                printUsage();
                return 0;
            }
            if (arg == "--include-spares") {
                cfg.include_spares = true;
                continue;
            }
            if (i + 1 >= argc) {
                throw std::invalid_argument("Missing value for option: " + arg);
            }
            const std::string val = argv[++i];
            if (arg == "--tle-file") tle_file = val;
            else if (arg == "--tle-dir") tle_dir = val;
            else if (arg == "--output") output_dir = val;
            else if (arg == "--lat") cfg.latitude_deg = parseDoubleArg(val, arg);
            else if (arg == "--lon") cfg.longitude_deg = parseDoubleArg(val, arg);
            else if (arg == "--alt") cfg.altitude_m = parseDoubleArg(val, arg);
            else if (arg == "--start-utc") start_utc_str = val;
            else if (arg == "--span-hours") cfg.span_hours = parseDoubleArg(val, arg);
            else if (arg == "--step") cfg.step_s = parseIntArg(val, arg);
            else if (arg == "--min-el") cfg.min_elevation_deg = parseDoubleArg(val, arg);
            else if (arg == "--exclude-az") cfg.excluded_azimuths.push_back(leo::passplanner::parseAzimuthMask(val));
            else if (arg == "--period-center-min") cfg.period_center_min = parseDoubleArg(val, arg);
            else if (arg == "--period-tol-min") cfg.period_tolerance_min = parseDoubleArg(val, arg);
            else if (arg == "--colocated-km") cfg.colocated_threshold_km = parseDoubleArg(val, arg);
            else if (arg == "--prefer-norad") {
                if (!custom_prefer) {
                    cfg.preferred_norads.clear();
                    custom_prefer = true;
                }
                if (!val.empty()) cfg.preferred_norads.push_back(val);
            }
            else if (arg == "--exclude-norad") {
                if (!val.empty()) cfg.excluded_norads.push_back(val);
            }
            else if (arg == "--stale-warn-days") cfg.stale_warning_days = parseDoubleArg(val, arg);
            else throw std::invalid_argument("Unknown option: " + arg);
        }

        if (tle_file.empty() == tle_dir.empty()) {
            throw std::invalid_argument("Specify exactly one of --tle-file or --tle-dir");
        }
        if (output_dir.empty()) {
            throw std::invalid_argument("--output is required");
        }

        fs::path selected_tle;
        if (!tle_file.empty()) {
            selected_tle = fs::absolute(tle_file);
        } else {
            selected_tle = leo::orbits::newestElementFile(tle_dir).path;
        }

        if (start_utc_str.empty() || start_utc_str == "now") {
            const auto now = std::chrono::system_clock::now().time_since_epoch();
            cfg.start_utc_s = std::floor(std::chrono::duration<double>(now).count());
        } else {
            cfg.start_utc_s = leo::orbits::parseUtc(start_utc_str);
        }

        const auto catalog = leo::orbits::OrbitCatalog::load(selected_tle);
        const auto result = leo::passplanner::planPasses(catalog, cfg);
        leo::passplanner::writeOutputs(output_dir, result, cfg, selected_tle.string());

        if (result.elements_stale) {
            std::cerr << std::fixed << std::setprecision(2)
                      << "WARNING: Orbital elements are stale (max age "
                      << result.max_element_age_days << " days > "
                      << cfg.stale_warning_days << " days threshold).\n";
        }
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "iridium_pass_planner failed: " << e.what() << '\n';
        return 1;
    }
}
