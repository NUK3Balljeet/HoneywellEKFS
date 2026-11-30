// Offline reception/qualification audit. Uses original causal IDs, timings and
// C++ calibration policy; never changes the input capture or live settings.
#include "KnownPositionTransmitterCalibration.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include "OrbitTime.h"
#include "small_json.hpp"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <vector>
#include <algorithm>
#include <optional>
#include <iomanip>
#include <array>
using namespace std;using namespace leo;namespace fs=std::filesystem;
double n(const csv::Row& r,const string& key){double x=csv::numeric(r,key);if(!isfinite(x))throw runtime_error("Invalid "+key);return x;}
string joined(const set<string>& ids){string s;for(const auto& id:ids){if(!s.empty())s+=';';s+=id;}return s;}
struct Event {double available=0,time=0;bool ira=false;size_t ordinal=0;string decoded,norad,candidate;uint64_t first=0,end=0;const csv::Row* row=nullptr;};
struct Span {double first=0,end=0;set<string> ids;size_t maximum=0;};
struct Stat {size_t ira=0,c3=0;double first_ira=0,last_ira=0,first_c3=0,last_c3=0,confirmed=0;};
int main(int argc,char** argv){try{
    if(argc!=3)throw runtime_error("audit_received_overlap RECORDING NEW_OUTPUT");
    fs::path input=argv[1],out=argv[2];if(fs::exists(out))throw runtime_error("Choose new output");fs::create_directories(out);
    auto meta=smalljson::read((input/"capture.metadata.json").string());auto number=[&](const char* k){auto p=meta.find(k);if(!p)throw runtime_error(string("Missing ")+k);return stold(p->text);};
    double rate=static_cast<double>(number("nominal_sample_rate_sps")),duration=static_cast<double>(number("recorded_samples"))/rate;
    const uint64_t saved=static_cast<uint64_t>(number("recorded_samples"));const int64_t anchor=static_cast<int64_t>(number("utc_anchor_ns"));
    if(fs::file_size(input/"capture.cu8")!=saved*2)throw runtime_error("Raw byte count mismatch");
    auto clock=[&](double t){auto s=orbits::formatUtc(static_cast<double>(anchor/1e9L+t-21600));s[10]=' ';return s.substr(0,19)+" CST";};
    map<string,string> settings;ifstream assumptions(input/"test_assumptions.txt");string line;
    while(getline(assumptions,line)){auto at=line.find('=');if(at!=string::npos&&!settings.count(line.substr(0,at)))settings[line.substr(0,at)]=line.substr(at+1);}
    auto setting=[&](const string& k){return stod(settings.at(k));};
    KnownPositionTxPolicy policy;policy.reference_ecef_m=geodeticToEcef({setting("calibration_latitude_deg")*earth::Pi/180,setting("calibration_longitude_deg")*earth::Pi/180,setting("calibration_ellipsoidal_height_m")});
    policy.epsilon0=setting("epsilon_0");policy.drift0=setting("epsilon_dot_0");policy.minimum_points=static_cast<size_t>(setting("tx_calibration_min_points"));
    policy.minimum_satellites=static_cast<size_t>(setting("tx_calibration_min_satellites"));policy.minimum_span_s=setting("tx_calibration_min_span_s");policy.maximum_holdout_rms_hz=setting("tx_calibration_max_residual_hz");policy.validity_s=setting("tx_calibration_validity_s");
    KnownPositionTransmitterCalibration calibration(policy);
    const auto packets=csv::read((input/"decoded_ira_review.csv").string()),seeds=csv::read((input/"ira_seed_events.csv").string());
    const auto observations=csv::read((input/"channel3_doppler_observations.csv").string()),decisions=csv::read((input/"channel3_measurements.csv").string());
    const auto evidence=csv::read((input/"transmitter_calibration_observations.csv").string());
    map<string,const csv::Row*> by_packet,by_candidate,by_evidence;for(const auto& r:packets)by_packet[csv::get(r,"demod_id")]=&r;
    for(const auto& r:decisions)by_candidate[csv::get(r,"candidate_id")]=&r;
    for(const auto& r:evidence)by_evidence[csv::get(r,"candidate_id")]=&r;
    vector<Event> events;
    for(size_t i=0;i<seeds.size();++i){const auto& s=seeds[i];auto f=by_packet.find(csv::get(s,"demod_id"));if(f==by_packet.end()||csv::get(*f->second,"header_id_usable")!="1")continue;
        const auto& r=*f->second;Event e;e.ira=true;e.available=n(s,"available_s");e.time=n(s,"time_s");e.ordinal=i;e.decoded=csv::get(s,"decoded_satellite_id");e.row=&s;
        e.first=stoull(csv::get(r,"burst_start_sample"));e.end=min(saved,static_cast<uint64_t>(stoull(csv::get(r,"burst_stop_sample"))));events.push_back(e);
    }
    for(size_t i=0;i<observations.size();++i){const auto& r=observations[i];Event e;e.ordinal=i;e.row=&r;e.candidate=csv::get(r,"candidate_id");
        e.available=n(*by_candidate.at(e.candidate),"available_s");e.decoded=csv::get(*by_candidate.at(e.candidate),"decoded_satellite_id");e.time=n(r,"time_s");e.norad=csv::get(r,"norad_id");
        e.first=stoull(csv::get(r,"first_sample_index"));e.end=stoull(csv::get(r,"last_sample_index"))+1;events.push_back(e);
    }
    stable_sort(events.begin(),events.end(),[](const auto& a,const auto& b){if(a.available!=b.available)return a.available<b.available;if(a.ira!=b.ira)return a.ira;return a.ordinal<b.ordinal;});
    map<string,string> mappings,reverse;map<string,Stat> stats;map<string,double> last_any,last_rf,last_c3;map<string,deque<double>> histories;
    struct Edge {uint64_t sample;string id;int delta;};vector<Edge> edges;
    struct FreshEdge {double time;string id;int delta;};vector<FreshEdge> fresh_edges[3];
    vector<Span> reception[3];optional<Span> open[3];map<string,optional<double>> qopen;map<string,vector<pair<double,double>>> qspans;
    vector<Span> pairs[3];optional<Span> pair_open[3];
    ofstream timeline(out/"reception_timeline.csv"),detail(out/"qualification_timeline.csv"),sources(out/"reception_events.csv");
    csv::write(timeline,{"time_s","local_CST","decoded_IDs_with_RF_last30s","confirmed_NORADs_with_RF_last30s","confirmed_NORADs_with_C3_last30s","qualified_count","decoded_IDs","RF_NORADs","C3_NORADs","qualified_NORADs"});
    csv::write(detail,{"time_s","local_CST","norad_id","RF_age_s","C3_age_s","stored_window_points","points_last120s","window_span_s","train_points","holdout_points","train_RMS_hz","holdout_RMS_hz","production_status","fresh_C3","qualified"});
    csv::write(sources,{"available_s","reception_time_s","local_CST","source","decoded_id","causal_norad_id","first_sample_index","end_sample_exclusive"});
    size_t cursor=0,validated=0;size_t maxima[4]={0,0,0,0};set<string> seen_ids;
    for(double t=0;t<=duration;t+=1){
        while(cursor<events.size()&&events[cursor].available<=t){auto e=events[cursor++];
            if(e.ira){const auto& r=*e.row;
                const bool self_identified=csv::get(r,"position_match_status")=="eligible_position_match"&&csv::get(r,"norad_status")=="confirmed";
                if(self_identified){
                    const string id=csv::get(r,"nearest_norad_id");if(!mappings.count(e.decoded))stats[id].confirmed=e.available;mappings[e.decoded]=id;reverse[id]=e.decoded;
                }
                if(csv::get(r,"norad_status")=="conflict")mappings.erase(e.decoded);
                if(mappings.count(e.decoded)){const auto& id=mappings[e.decoded];if(self_identified||e.time>=stats[id].confirmed)e.norad=id;}
                if(!e.norad.empty()){auto& s=stats[e.norad];if(!s.ira)s.first_ira=e.time;else s.first_ira=min(s.first_ira,e.time);s.last_ira=max(s.last_ira,e.time);++s.ira;}
            }else{
                const auto& r=*e.row;if(e.decoded.empty()||mappings.at(e.decoded)!=e.norad)throw runtime_error("Causal C3 identity mismatch");
                auto& s=stats[e.norad];if(!s.c3)s.first_c3=e.time;s.last_c3=e.time;++s.c3;
                auto& h=histories[e.norad];h.push_back(e.time);while(h.size()>4096||e.time-h.front()>120)h.pop_front();
                DopplerObservation o;o.time_s=e.time;o.utc_unix_s=n(r,"utc_unix_s");o.satellite_id=e.norad;o.nominal_frequency_hz=n(r,"nominal_frequency_hz");o.measured_doppler_hz=n(r,"measured_doppler_hz");
                o.satellite.position_m={n(r,"ecef_x_m"),n(r,"ecef_y_m"),n(r,"ecef_z_m")};o.satellite.velocity_m_s={n(r,"ecef_vx_m_s"),n(r,"ecef_vy_m_s"),n(r,"ecef_vz_m_s")};o.satellite.valid=true;o.satellite.frame=CoordinateFrame::Ecef;
                o.sample_timing=sdrutc::fromRecord(r);if(!calibration.observe(o,e.candidate))throw runtime_error("Original observation rejected");
                const auto original=by_evidence.at(e.candidate);bool matched=false;
                for(const auto& c:calibration.checks(o.time_s))if(c.norad_id==e.norad){
                    if(c.status!=csv::get(*original,"status")||c.training_points!=static_cast<size_t>(n(*original,"training_points"))||c.holdout_points!=static_cast<size_t>(n(*original,"holdout_points"))||
                       abs(c.training_rms_hz-n(*original,"training_rms_hz"))>1e-5||abs(c.holdout_rms_hz-n(*original,"holdout_rms_hz"))>1e-5)throw runtime_error("Original qualification evidence mismatch");
                    matched=true;
                }
                if(!matched||calibration.tryFreeze(o.time_s))throw runtime_error("Unexpected startup transition");
                ++validated;last_c3[e.norad]=e.time;
            }
            last_any[e.decoded]=last_any.count(e.decoded)?max(last_any[e.decoded],e.time):e.time;seen_ids.insert(e.decoded);
            if(!e.norad.empty())last_rf[e.norad]=last_rf.count(e.norad)?max(last_rf[e.norad],e.time):e.time;
            const double expiry=min(duration,e.time+30);
            if(expiry>e.available){fresh_edges[0].push_back({e.available,e.decoded,1});fresh_edges[0].push_back({expiry,e.decoded,-1});
                if(!e.norad.empty()){fresh_edges[1].push_back({e.available,e.norad,1});fresh_edges[1].push_back({expiry,e.norad,-1});
                    if(!e.ira){fresh_edges[2].push_back({e.available,e.norad,1});fresh_edges[2].push_back({expiry,e.norad,-1});}}}
            if(e.end>e.first){edges.push_back({e.first,e.decoded,1});edges.push_back({e.end,e.decoded,-1});}
            csv::write(sources,{csv::number(e.available),csv::number(e.time),clock(e.time),e.ira?"IRA_USABLE_HEADER":"CONFIRMED_C3",e.decoded,e.norad,to_string(e.first),to_string(e.end)});
        }
        auto recent=[&](const auto& last){set<string> ids;for(const auto& [id,time]:last)if(t-time<=30)ids.insert(id);return ids;};
        const array<set<string>,3> visible={recent(last_any),recent(last_rf),recent(last_c3)};set<string> qualified;
        for(const auto& c:calibration.checks(t)){
            const auto& h=histories.at(c.norad_id);size_t current=count_if(h.begin(),h.end(),[&](double x){return t-x<=120;});bool fresh=t-c.last_time_s<=30;
            const bool q=c.status=="QUALIFIED_EFFECTIVE_OFFSET_FOR_TEST";if(q)qualified.insert(c.norad_id);
            if(q&&!qopen[c.norad_id])qopen[c.norad_id]=t;
            if(!q&&qopen[c.norad_id]){qspans[c.norad_id].push_back({*qopen[c.norad_id],t});qopen[c.norad_id].reset();}
            csv::write(detail,{csv::number(t),clock(t),c.norad_id,last_rf.count(c.norad_id)?csv::number(t-last_rf[c.norad_id]):"",csv::number(t-c.last_time_s),to_string(h.size()),to_string(current),csv::number(h.back()-h.front()),to_string(c.training_points),to_string(c.holdout_points),csv::number(c.training_rms_hz),csv::number(c.holdout_rms_hz),c.status,fresh?"1":"0",q?"1":"0"});
        }
        for(size_t m=0;m<3;++m){maxima[m]=max(maxima[m],visible[m].size());
            if(visible[m].size()>=3){if(!open[m])open[m]=Span{t,0,visible[m],visible[m].size()};else{open[m]->maximum=max(open[m]->maximum,visible[m].size());open[m]->ids.insert(visible[m].begin(),visible[m].end());}}
            else if(open[m]){open[m]->end=t;reception[m].push_back(*open[m]);open[m].reset();}
            if(visible[m].size()>=2){if(!pair_open[m])pair_open[m]=Span{t,0,visible[m],visible[m].size()};else{pair_open[m]->maximum=max(pair_open[m]->maximum,visible[m].size());pair_open[m]->ids.insert(visible[m].begin(),visible[m].end());}}
            else if(pair_open[m]){pair_open[m]->end=t;pairs[m].push_back(*pair_open[m]);pair_open[m].reset();}
        }
        maxima[3]=max(maxima[3],qualified.size());
        csv::write(timeline,{csv::number(t),clock(t),to_string(visible[0].size()),to_string(visible[1].size()),to_string(visible[2].size()),to_string(qualified.size()),joined(visible[0]),joined(visible[1]),joined(visible[2]),joined(qualified)});
    }
    if(cursor!=events.size())throw runtime_error("Unprocessed capture events");
    for(size_t m=0;m<3;++m)if(open[m]){open[m]->end=duration;reception[m].push_back(*open[m]);}
    for(size_t m=0;m<3;++m)if(pair_open[m]){pair_open[m]->end=duration;pairs[m].push_back(*pair_open[m]);}
    for(auto& [id,q]:qopen)if(q)qspans[id].push_back({*q,duration});
    ofstream spans(out/"three_plus_recent_reception_intervals.csv");csv::write(spans,{"definition","start_s","end_s_exclusive","start_CST","end_CST_exclusive","duration_s","maximum_recent_count","identity_union_not_simultaneous_set"});
    const string labels[]={"USABLE_HEADER_DECODED_ID_OR_CONFIRMED_C3_WITHIN_30S","CONFIRMED_NORAD_IRA_OR_C3_WITHIN_30S","CONFIRMED_C3_WITHIN_30S"};
    for(size_t m=0;m<3;++m)for(const auto& s:reception[m]){csv::write(spans,{labels[m],csv::number(s.first),csv::number(s.end),clock(s.first),clock(s.end),csv::number(s.end-s.first),to_string(s.maximum),joined(s.ids)});
        cout<<labels[m]<<' '<<clock(s.first)<<" -> "<<clock(s.end)<<" ids="<<joined(s.ids)<<'\n';}
    ofstream pair_file(out/"two_plus_recent_reception_intervals.csv");csv::write(pair_file,{"definition","start_s","end_s_exclusive","start_CST","end_CST_exclusive","duration_s","maximum_recent_count","identity_union_not_simultaneous_set"});
    for(size_t m=0;m<3;++m)for(const auto& s:pairs[m])csv::write(pair_file,{labels[m],csv::number(s.first),csv::number(s.end),clock(s.first),clock(s.end),csv::number(s.end-s.first),to_string(s.maximum),joined(s.ids)});
    // Exact event/expiry sweep also checks overlaps shorter than the one-second
    // display grid. Availability starts an interval; reception+30s ends it.
    size_t exact_max[3]={0,0,0};
    ofstream exact(out/"exact_recent_reception_intervals.csv");csv::write(exact,{"definition","start_s","end_s_exclusive","start_CST","end_CST_exclusive","duration_s","maximum_recent_count","identity_union_not_simultaneous_set"});
    for(size_t m=0;m<3;++m){auto& list=fresh_edges[m];sort(list.begin(),list.end(),[](const auto& a,const auto& b){return a.time<b.time;});
        map<string,int> current;vector<Span> intervals;double previous_time=0;size_t k=0;
        while(k<list.size()){double at=list[k].time;
            if(at>previous_time){exact_max[m]=max(exact_max[m],current.size());if(current.size()>=2){set<string> ids;for(const auto& item:current)ids.insert(item.first);
                if(!intervals.empty()&&intervals.back().end==previous_time){intervals.back().end=at;intervals.back().maximum=max(intervals.back().maximum,current.size());intervals.back().ids.insert(ids.begin(),ids.end());}
                else intervals.push_back({previous_time,at,ids,current.size()});}}
            while(k<list.size()&&list[k].time==at){const auto& e=list[k++];current[e.id]+=e.delta;if(!current[e.id])current.erase(e.id);}previous_time=at;
        }
        for(const auto& s:intervals)csv::write(exact,{labels[m],csv::number(s.first),csv::number(s.end),clock(s.first),clock(s.end),csv::number(s.end-s.first),to_string(s.maximum),joined(s.ids)});
    }
    ofstream qout(out/"qualified_intervals.csv");csv::write(qout,{"norad_id","start_s","end_s_exclusive","start_CST","end_CST_exclusive","duration_s"});
    for(const auto& [id,intervals]:qspans)for(const auto& [a,b]:intervals)csv::write(qout,{id,csv::number(a),csv::number(b),clock(a),clock(b),csv::number(b-a)});
    ofstream summary(out/"satellite_summary.csv");csv::write(summary,{"norad_id","decoded_id","confirmed_available_s","first_confirmed_IRA_s","last_confirmed_IRA_s","usable_IRA_packets","first_C3_s","last_C3_s","total_C3","ever_qualified"});
    for(const auto& [id,s]:stats)csv::write(summary,{id,reverse[id],csv::number(s.confirmed),csv::number(s.first_ira),csv::number(s.last_ira),to_string(s.ira),csv::number(s.first_c3),csv::number(s.last_c3),to_string(s.c3),qspans[id].empty()?"0":"1"});
    // Literal overlap of ORIGINAL recorded burst/tone windows, distinct decoded
    // identities. This is separate from a 30-second track freshness convention.
    sort(edges.begin(),edges.end(),[](const auto& a,const auto& b){return a.sample<b.sample;});map<string,int> active;vector<Span> literal;uint64_t previous=0;size_t i=0;
    while(i<edges.size()){uint64_t at=edges[i].sample;
        if(at>previous&&active.size()>=3){set<string> ids;for(const auto& [id,count]:active)ids.insert(id);
            if(!literal.empty()&&abs(literal.back().end-previous/rate)<1e-9){literal.back().end=at/rate;literal.back().maximum=max(literal.back().maximum,active.size());literal.back().ids.insert(ids.begin(),ids.end());}
            else literal.push_back({previous/rate,at/rate,ids,active.size()});}
        while(i<edges.size()&&edges[i].sample==at){const auto& e=edges[i++];active[e.id]+=e.delta;if(!active[e.id])active.erase(e.id);}
        previous=at;
    }
    ofstream raw(out/"literal_IQ_interval_overlaps.csv");csv::write(raw,{"start_s","end_s_exclusive","start_CST","end_CST_exclusive","duration_s","maximum_distinct_decoded_ids","decoded_id_union"});
    for(const auto& s:literal)csv::write(raw,{csv::number(s.first),csv::number(s.end),clock(s.first),clock(s.end),csv::number(s.end-s.first),to_string(s.maximum),joined(s.ids)});
    ofstream validation(out/"validation.txt");validation<<"PASS original qualifier decisions/counts/RMS reproduced for "<<validated<<" observations; no startup freeze, matching original run.\n"
        <<"Identity counts are observed in this recording, not TLE visibility. Mapping is causal; earlier unidentified packets are not backfilled.\n"
        <<"RF rolling count uses original reception times with events becoming available causally; 30s is an explicit reporting convention, not continuous RF.\n"
        <<"Literal intervals use original IRA burst sample spans and confirmed C3 tone spans; identities are distinct usable-header decoded IDs. They are not calibrated ADC-time proof.\n"
        <<"Software source/configuration/raw IQ and existing reports unchanged. New output only.\n"
        <<"max_recent_decoded_ids="<<maxima[0]<<" max_recent_confirmed_RF="<<maxima[1]<<" max_recent_confirmed_C3="<<maxima[2]<<" max_simultaneously_qualified="<<maxima[3]<<" literal_three_plus_intervals="<<literal.size()<<'\n';
    validation<<"exact_event_sweep_max_decoded="<<exact_max[0]<<" exact_event_sweep_max_confirmed_RF="<<exact_max[1]<<" exact_event_sweep_max_confirmed_C3="<<exact_max[2]<<'\n';
    map<string,size_t> reasons;for(const auto& r:evidence)++reasons[csv::get(r,"status")];
    ofstream reason_file(out/"original_calibration_status_counts.csv");csv::write(reason_file,{"status","observations"});for(const auto& [reason,count]:reasons)csv::write(reason_file,{reason,to_string(count)});
    cout<<"PASS decisions="<<validated<<" observed_IDs="<<seen_ids.size()<<" max_recent_RF="<<maxima[1]<<" max_recent_C3="<<maxima[2]<<" max_qualified="<<maxima[3]<<" literal_three_plus="<<literal.size()<<" exact_RF_max="<<exact_max[1]<<'\n';return 0;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
