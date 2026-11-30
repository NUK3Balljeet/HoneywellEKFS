// Offline catalog visibility only. No receiver/DSP/EKF state or settings changes.
#pragma once
#include "OrbitCatalog.h"
#include <array>
#include <bitset>
#include <filesystem>
#include <vector>
namespace leo::visibility {
constexpr std::size_t MaximumSatellites=256,MaximumMasks=8;
using SatelliteSet=std::bitset<MaximumSatellites>;
struct Settings {
    double latitude_deg=0,longitude_deg=0,height_m=0;
    std::string timezone="America/Chicago",start_utc="now";
    std::filesystem::path tle_directory,output_directory;
    std::vector<double> masks{0,10,15,20,30};
    int sample_step_s=5,minimum_satellites=3,ranking_mask_deg=15;
    int window_minutes=30,candidate_step_s=60,best_windows=6,separation_minutes=0;
    int animation_step_s=60,best_animation_step_s=5,animation_fps=12;
};
Settings readSettings(const std::filesystem::path& file);
void validate(const Settings& settings);
struct Sample {
    std::array<SatelliteSet,MaximumMasks> visible{};
    double nth_elevation_deg=-90;
};
struct RankedWindow {
    std::size_t first=0,end=0;
    double qualifying_s=0,extra_satellite_s=0,geometry_score=0;
};
std::vector<RankedWindow> rankWindows(const std::vector<Sample>& samples,
    std::size_t horizon_samples,const Settings& settings);
void predict(const Settings& settings,const std::filesystem::path& settings_file,
    const std::filesystem::path& new_output,double run_utc_s);
}
