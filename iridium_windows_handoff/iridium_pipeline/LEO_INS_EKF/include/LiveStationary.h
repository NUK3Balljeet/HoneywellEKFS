#pragma once
// Live adapter around existing identity, Channel 3 association and stationary EKF.
// It does not change the navigation state vector or any measurement equation.
#include "NavigationEKF.h"
#include "OrbitAssociation.h"
#include "Channel3Tracker.h"
#include "frequency_timing.hpp"
#include <filesystem>
#include <memory>
namespace leo {
struct LiveFrequencyPoint {
    orbits::Channel3Measurement measurement;
    sdrutc::Stamp timing;
};
// Elapsed wall time, including IO and scheduling delays inside each stage.
// These diagnostics never change sample timestamps or filter calculations.
struct LiveBlockTiming {
    double packet_decode_and_seed_s=0;
    double frequency_estimation_and_log_s=0;
    double channel3_orbit_ekf_s=0;
};
class LiveStationaryEstimator {
    struct Implementation;
    std::unique_ptr<Implementation> p;
public:
    LiveStationaryEstimator(const std::filesystem::path& settings,const std::filesystem::path& tle_folder,
                            const std::filesystem::path& output);
    ~LiveStationaryEstimator();
    void setModel(const sdrutc::Model& model);
    void ira(const csv::Row& packet,double available_s);
    void frequencies(std::vector<LiveFrequencyPoint> points,double available_s);
    void flush();
    std::string status()const;
    std::size_t accepted()const;
    std::optional<double> estimateTime()const;
    const NavigationState& state()const;
};
// Packet and frequency DSP share the original acquisition indices. All methods
// run on one processing worker; acquisition never waits for FFT or decoding.
class LiveRadioPipeline {
    struct Implementation;
    std::unique_ptr<Implementation> p;
public:
    LiveRadioPipeline(double fs,double center,const std::filesystem::path& settings,
                      const std::filesystem::path& tle_folder,const std::filesystem::path& output,
                      std::function<double()> availability,double max_difference_hz=20);
    ~LiveRadioPipeline();
    void setModel(const sdrutc::Model& model);
    void push(uint64_t first,const unsigned char* iq,std::size_t count);
    LiveBlockTiming lastBlockTiming()const;
    void flush();
    void finish();
    std::string status()const;
    std::size_t accepted()const;
    std::optional<double> estimateTime()const;
};
}
