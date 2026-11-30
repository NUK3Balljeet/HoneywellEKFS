#pragma once
// Causal frequency association, not a satellite-ID decoder or navigation filter.
// Feed IRA seeds and measurement batches in availability-time order. Identity is
// never assigned to measurements received before the initializing IRA is usable.
#include "NavigationTypes.h"
#include <deque>
#include <map>
#include <set>
namespace leo::orbits {
constexpr double Channel3NominalHz=1626000000.0+5*(500000.0/24.0);
constexpr double Channel7NominalHz=1626000000.0+13*(500000.0/24.0);
constexpr double Channel3To7Ratio=Channel3NominalHz/Channel7NominalHz;

// Engineering association gates only. None is a measured frequency sigma or R.
struct Channel3Options {
    double base_gate_hz=5000;
    // The cap must be at least the requested base allowance. At the current
    // equal defaults, the effective frequency gate stays at +/-5000 Hz.
    double maximum_gate_hz=5000;
    double maximum_rate_hz_s=600;
    double extrapolation_growth_hz_s=30;
    double ambiguity_margin_hz=150;
    double maximum_gap_s=120;
    double history_span_s=20;
    std::size_t history_points=12;
    unsigned confirmation_points=3;
    double confirmation_span_s=.5;
};
struct IraFrequencySeed {
    std::string packet_id,decoded_id,norad_id,norad_status;
    double time_s=Unset,available_s=Unset,frequency_hz=Unset;
    bool header_usable=false,spacecraft_position=false;
};
struct Channel3Measurement {
    std::string candidate_id,quality_flag,original_channels,original_assignment;
    double time_s=Unset,available_s=Unset,frequency_hz=Unset,snr_db=Unset;
    bool quality_pass=false,known_ira=false;
};
struct Channel3Decision {
    Channel3Measurement measurement;
    std::string status,decoded_id,norad_id,norad_status;
    std::size_t track_id=0,track_point_index=0;
    double predicted_rf_hz=Unset,residual_hz=Unset,gate_hz=Unset;
    double seed_available_s=Unset,last_ira_time_s=Unset;
    bool accepted=false,radio_confirmed=false;
};
struct Channel3SeedDecision {
    bool accepted=false;
    std::string status;
    std::size_t track_id=0;
};
struct Channel3HistoryPoint {double time_s,offset_hz;};
struct Channel3Track {
    std::size_t track_id=0,next_point_index=0;
    std::string decoded_id,norad_id,norad_status;
    double seed_available_s=Unset,first_ira_time_s=Unset,last_ira_time_s=Unset;
    double last_evidence_s=Unset,first_channel3_s=Unset,last_channel3_s=Unset;
    unsigned channel3_points=0,ira_updates=0;
    bool active=true;
    std::string end_reason;
    std::deque<Channel3HistoryPoint> history;
};
class Channel3Tracker {
public:
    explicit Channel3Tracker(Channel3Options options={});
    Channel3SeedDecision seed(const IraFrequencySeed& seed);
    // One batch contains simultaneous/near-simultaneous available candidates.
    // Mutual uniqueness prevents one detection feeding two satellites or two
    // competing detections feeding the same track in the same batch.
    std::vector<Channel3Decision> process(const std::vector<Channel3Measurement>& batch,double available_s);
    const std::vector<Channel3Track>& tracks()const{return tracks_;}
    const Channel3Options& options()const{return options_;}
private:
    Channel3Options options_;
    std::vector<Channel3Track> tracks_;
    std::set<std::string> spacecraft_ids_,conflicted_ids_,seen_packets_,seen_measurements_;
    double last_available_s_=-1;
    void advance(double available_s);
    void addHistory(Channel3Track& track,double time,double offset);
    bool confirmed(const Channel3Track& track)const;
};
// Build the EKF's existing record using Channel 3's OWN measured offset, never
// an IRA-subtracted residual. Uncertainty fields remain absent, not fabricated.
DopplerObservation channel3Observation(const Channel3Decision& decision,const SatelliteState& satellite,double utc_unix_s);
}
