#include "Channel3Tracker.h"
#include <algorithm>
#include <cmath>
#include <stdexcept>
using namespace std;
namespace leo::orbits {
namespace {
struct Line {double time=0,offset=0,rate=0,span=0;};
Line fit(const deque<Channel3HistoryPoint>& points) {
    Line line;
    for(const auto& p:points){line.time+=p.time_s;line.offset+=p.offset_hz;}
    line.time/=points.size();line.offset/=points.size();
    double xx=0,xy=0;
    for(const auto& p:points){const double dt=p.time_s-line.time;xx+=dt*dt;xy+=dt*(p.offset_hz-line.offset);}
    line.span=points.back().time_s-points.front().time_s;
    if(xx>1e-12&&line.span>=.1)line.rate=xy/xx;
    return line;
}
double predict(const Line& line,double t){return line.offset+line.rate*(t-line.time);}
bool validTime(double t){return isfinite(t)&&t>=0;}
}
Channel3Tracker::Channel3Tracker(Channel3Options options):options_(options) {
    for(double value:{options.base_gate_hz,options.maximum_gate_hz,options.maximum_rate_hz_s,
        options.extrapolation_growth_hz_s,options.maximum_gap_s,options.history_span_s})
        if(!isfinite(value)||value<=0)throw invalid_argument("Invalid Channel 3 association option");
    if(options.maximum_gate_hz<options.base_gate_hz||!isfinite(options.ambiguity_margin_hz)||options.ambiguity_margin_hz<0||
       options.history_points<2||options.confirmation_points<2||!isfinite(options.confirmation_span_s)||options.confirmation_span_s<=0)
        throw invalid_argument("Invalid Channel 3 history/confirmation option");
}
void Channel3Tracker::advance(double t) {
    if(!validTime(t)||t<last_available_s_)throw invalid_argument("Channel 3 events must arrive in nondecreasing availability time");
    last_available_s_=t;
}
void Channel3Tracker::addHistory(Channel3Track& track,double t,double offset) {
    auto where=upper_bound(track.history.begin(),track.history.end(),t,[](double value,const auto& p){return value<p.time_s;});
    track.history.insert(where,{t,offset});
    while(track.history.size()>options_.history_points ||
          (track.history.size()>1&&track.history.back().time_s-track.history.front().time_s>options_.history_span_s))track.history.pop_front();
    track.last_evidence_s=max(track.last_evidence_s,t);
}
bool Channel3Tracker::confirmed(const Channel3Track& track)const {
    return track.channel3_points>=options_.confirmation_points&&track.last_channel3_s-track.first_channel3_s>=options_.confirmation_span_s;
}
Channel3SeedDecision Channel3Tracker::seed(const IraFrequencySeed& s) {
    advance(s.available_s);Channel3SeedDecision result;
    if(!validTime(s.time_s)||s.time_s>s.available_s||!isfinite(s.frequency_hz)||s.frequency_hz<=0||s.decoded_id.empty()||s.packet_id.empty())
        {result.status="invalid_IRA_seed";return result;}
    if(!seen_packets_.insert(s.packet_id).second){result.status="duplicate_IRA_packet";return result;}
    if(!s.header_usable){result.status="unusable_IRA_header";return result;}
    // Contradictory geometric evidence quarantines this decoded ID for the session.
    if(s.norad_status=="conflict")conflicted_ids_.insert(s.decoded_id);
    for(auto& track:tracks_)if(track.decoded_id==s.decoded_id) {
        track.norad_id=s.norad_id;track.norad_status=s.norad_status;
        if(conflicted_ids_.count(s.decoded_id)){track.active=false;track.end_reason="NORAD_identity_conflict";}
    }
    if(conflicted_ids_.count(s.decoded_id)){result.status="NORAD_identity_conflict";return result;}
    if(s.spacecraft_position)spacecraft_ids_.insert(s.decoded_id);
    if(!spacecraft_ids_.count(s.decoded_id)){result.status="no_prior_usable_spacecraft_position";return result;}
    const double target=Channel3To7Ratio*(s.frequency_hz-Channel7NominalHz);
    for(auto& track:tracks_)if(track.active&&track.decoded_id==s.decoded_id) {
        if(s.time_s-track.last_evidence_s>options_.maximum_gap_s){track.active=false;track.end_reason="measurement_gap_expired";continue;}
        const auto line=fit(track.history);
        const double age=max(0.0,s.time_s-track.last_evidence_s);
        const double gate=min(options_.maximum_gate_hz,options_.base_gate_hz+
            (line.span>=.5?options_.extrapolation_growth_hz_s:options_.maximum_rate_hz_s)*age);
        if(abs(target-predict(line,s.time_s))>gate){result.status="IRA_frequency_conflicts_with_active_trajectory";result.track_id=track.track_id;return result;}
        addHistory(track,s.time_s,target);track.last_ira_time_s=s.time_s;++track.ira_updates;
        result={true,"IRA_refreshed_active_track",track.track_id};return result;
    }
    Channel3Track track;track.track_id=tracks_.size();track.decoded_id=s.decoded_id;
    track.norad_id=s.norad_id;track.norad_status=s.norad_status;
    track.seed_available_s=s.available_s;track.first_ira_time_s=track.last_ira_time_s=track.last_evidence_s=s.time_s;
    track.ira_updates=1;addHistory(track,s.time_s,target);tracks_.push_back(track);
    return {true,"IRA_initialized_new_track",track.track_id};
}
vector<Channel3Decision> Channel3Tracker::process(const vector<Channel3Measurement>& batch,double available_s) {
    advance(available_s);
    vector<Channel3Decision> out(batch.size());
    struct Edge {size_t measurement,track;double residual,predicted,gate;};
    vector<Edge> edges;
    for(size_t m=0;m<batch.size();++m) {
        const auto& p=batch[m];auto& d=out[m];d.measurement=p;
        if(!validTime(p.time_s)||!validTime(p.available_s)||p.time_s>p.available_s||p.available_s>available_s||
           !isfinite(p.frequency_hz)||p.frequency_hz<=0||p.candidate_id.empty()) {d.status="invalid_measurement";continue;}
        if(!seen_measurements_.insert(p.candidate_id).second){d.status="duplicate_candidate";continue;}
        if(!p.quality_pass){d.status="measurement_quality_review";continue;}
        if(p.known_ira){d.status="known_IRA_measurement_not_Channel3";continue;}
        bool active=false,before=false,out_of_order=false;
        for(size_t k=0;k<tracks_.size();++k) {
            auto& track=tracks_[k];if(!track.active)continue;
            if(p.time_s-track.last_evidence_s>options_.maximum_gap_s){track.active=false;track.end_reason="measurement_gap_expired";continue;}
            active=true;
            if(p.time_s<track.seed_available_s){before=true;continue;}
            if(p.time_s<track.last_evidence_s||(isfinite(track.last_channel3_s)&&p.time_s<=track.last_channel3_s)){out_of_order=true;continue;}
            const auto line=fit(track.history);const double predicted=Channel3NominalHz+predict(line,p.time_s);
            const double dt=max(0.0,p.time_s-track.last_evidence_s);
            const double gate=min(options_.maximum_gate_hz,options_.base_gate_hz+
                (line.span>=.5?options_.extrapolation_growth_hz_s:options_.maximum_rate_hz_s)*dt);
            const double residual=p.frequency_hz-predicted;
            if(!isfinite(d.residual_hz)||abs(residual)<abs(d.residual_hz)){d.predicted_rf_hz=predicted;d.residual_hz=residual;d.gate_hz=gate;}
            if(abs(residual)<=gate)edges.push_back({m,k,residual,predicted,gate});
        }
        d.status=!active?"no_active_IRA_seed":before&&!isfinite(d.residual_hz)?"before_initial_IRA_available":
            out_of_order&&!isfinite(d.residual_hz)?"out_of_order_measurement":"outside_prediction_gate";
    }
    // Two-sided nearest-neighbor uniqueness. Ambiguous matches remain unassigned;
    // row ordering is never used to choose between indistinguishable candidates.
    vector<vector<size_t>> by_measurement(batch.size()),by_track(tracks_.size());
    for(size_t i=0;i<edges.size();++i){by_measurement[edges[i].measurement].push_back(i);by_track[edges[i].track].push_back(i);}
    auto sortEdges=[&](auto& lists){for(auto& list:lists)sort(list.begin(),list.end(),[&](size_t a,size_t b){return abs(edges[a].residual)<abs(edges[b].residual);});};
    sortEdges(by_measurement);sortEdges(by_track);
    auto ambiguous=[&](const auto& list){return list.size()>1&&abs(edges[list[1]].residual)-abs(edges[list[0]].residual)<=options_.ambiguity_margin_hz;};
    for(size_t m=0;m<batch.size();++m) {
        auto& d=out[m];const auto& choices=by_measurement[m];if(choices.empty())continue;
        if(ambiguous(choices)){d.status="ambiguous_satellite_trajectories";continue;}
        const auto& edge=edges[choices[0]];const auto& candidates=by_track[edge.track];
        if(ambiguous(candidates)){d.status="ambiguous_competing_measurements";continue;}
        if(candidates.front()!=choices.front()){d.status="competing_measurement_better_match";continue;}
        auto& track=tracks_[edge.track];auto trial=track;addHistory(trial,batch[m].time_s,batch[m].frequency_hz-Channel3NominalHz);
        if(abs(fit(trial.history).rate)>options_.maximum_rate_hz_s){d.status="frequency_rate_exceeds_limit";continue;}
        addHistory(track,batch[m].time_s,batch[m].frequency_hz-Channel3NominalHz);
        if(!track.channel3_points)track.first_channel3_s=batch[m].time_s;
        track.last_channel3_s=batch[m].time_s;++track.channel3_points;
        d.accepted=true;d.track_id=track.track_id;d.track_point_index=track.next_point_index++;
        d.decoded_id=track.decoded_id;d.norad_id=track.norad_id;d.norad_status=track.norad_status;
        d.seed_available_s=track.seed_available_s;d.last_ira_time_s=track.last_ira_time_s;
        d.predicted_rf_hz=edge.predicted;d.residual_hz=edge.residual;d.gate_hz=edge.gate;
        d.radio_confirmed=confirmed(track);
        d.status=d.radio_confirmed?"IRA_seeded_Channel3_frequency_association":"tentative_Channel3_continuity";
    }
    return out;
}
DopplerObservation channel3Observation(const Channel3Decision& d,const SatelliteState& satellite,double utc) {
    if(!d.accepted||!d.radio_confirmed||d.norad_status!="confirmed"||d.norad_id.empty()||
       satellite.satellite_id!=d.norad_id||satellite.frame!=CoordinateFrame::Ecef||!satellite.valid||
       !isfinite(utc)||!isfinite(satellite.utc_unix_s)||abs(satellite.utc_unix_s-utc)>1e-6||
       !validTime(d.measurement.time_s)||!isfinite(d.measurement.frequency_hz)||d.measurement.frequency_hz<=0||
       !satellite.position_m.allFinite()||!satellite.velocity_m_s.allFinite())
        throw invalid_argument("Channel 3 observation needs causal radio/NORAD confirmation and same-epoch ECEF state");
    DopplerObservation o;o.time_s=d.measurement.time_s;o.utc_unix_s=utc;o.satellite_id=d.norad_id;
    o.nominal_frequency_hz=Channel3NominalHz;o.measured_doppler_hz=d.measurement.frequency_hz-Channel3NominalHz;
    o.satellite=satellite;o.association=AssociationStatus::Verified;o.valid=true;
    // SDR/TX/orbit/time uncertainty is deliberately not inferred from an
    // association gate. Existing EKF guards still reject an uncalibrated record.
    return o;
}
}
