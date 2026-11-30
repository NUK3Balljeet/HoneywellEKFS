// Replay the existing measurements through the same causal API a live producer
// can call. IRA decoding initializes identity; only Channel 3 supplies exported
// Doppler measurements. The navigation filter is never initialized by guessing.
#include "Channel3Tracker.h"
#include "OrbitAssociation.h"
#include "OrbitTime.h"
#include "EKFParameters.example.h"
#include "NavigationEKF.h"
#include "csv.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
using namespace std;
using namespace leo;
using namespace leo::orbits;
namespace fs=std::filesystem;
namespace {
// Existing CSVs have reception times, not wall-clock decode completion times.
// This explicit replay allowance is NOT a measured live decoder latency.
constexpr double DecoderReplayAllowanceSeconds=.150;
constexpr double FrequencyFallbackAllowanceSeconds=.150;
constexpr double SimultaneousBatchSeconds=.005;
string n(double value){return isfinite(value)?csv::number(value):"";}
double number(const string& value){size_t used=0;double result=stod(value,&used);if(used!=value.size()||!isfinite(result))throw invalid_argument("Invalid number: "+value);return result;}
double optionalNumber(const csv::Row& row,const string& key,double fallback) {const auto value=csv::get(row,key);return value.empty()?fallback:number(value);}
map<string,string> manifest(const fs::path& file) {map<string,string> result;for(const auto& row:csv::read(file.string()))result.emplace(row.at("key"),row.at("value"));return result;}
struct Packet {csv::Row row;double time=0,available=0,reference_time=0,reference_rf=0;string frequency_source;};
struct Event {double available;bool packet;size_t index;};
}
int main(int argc,char** argv) {
    try {
        map<string,string> args;
        const set<string> allowed={"recording-folder","orbit-folder","sample-rate","output","base-gate-hz","max-gap-s","max-rate-hz-s","ambiguity-margin-hz"};
        for(int i=1;i<argc;++i) {
            const string key=argv[i];
            if(key=="--help") {cout<<"channel3_pipeline --recording-folder ROOT --sample-rate HZ --output NEW_FOLDER [--orbit-folder ROOT/orbits]\n"
                <<"[--base-gate-hz 5000 --max-gap-s 120 --max-rate-hz-s 600 --ambiguity-margin-hz 150]\n";return 0;}
            if(key.rfind("--",0)!=0||!allowed.count(key.substr(2))||++i>=argc)throw invalid_argument("Invalid Channel 3 argument: "+key);
            if(!args.emplace(key.substr(2),argv[i]).second)throw invalid_argument("Duplicate Channel 3 argument");
        }
        for(const string key:{"recording-folder","sample-rate","output"})if(!args.count(key))throw invalid_argument("Missing --"+key);
        const fs::path root=fs::absolute(args.at("recording-folder")),output=fs::absolute(args.at("output"));
        const fs::path orbit=args.count("orbit-folder")?fs::absolute(args.at("orbit-folder")):root/"orbits";
        if(fs::exists(output)&&(!fs::is_directory(output)||!fs::is_empty(output)))throw invalid_argument("Channel 3 output must be new or empty");
        const double sample_rate=number(args.at("sample-rate"));if(sample_rate<=0)throw invalid_argument("Sample rate must be positive");
        const auto metadata=manifest(orbit/"run_manifest.csv");
        const double start=parseUtc(metadata.at("effective_start_utc"));
        const auto catalog=OrbitCatalog::load(metadata.at("selected_element_file")); // Freeze the SAME snapshot as the orbit run.
        FrameOptions frames;frames.approximate=metadata.count("approx-eop");
        constexpr double Arcsec=3.14159265358979323846/(180*3600);
        if(metadata.count("dut1-s"))frames.earth_orientation.ut1_minus_utc_s=number(metadata.at("dut1-s"));
        if(metadata.count("xp-arcsec"))frames.earth_orientation.polar_x_rad=number(metadata.at("xp-arcsec"))*Arcsec;
        if(metadata.count("yp-arcsec"))frames.earth_orientation.polar_y_rad=number(metadata.at("yp-arcsec"))*Arcsec;
        if(metadata.count("lod-s"))frames.earth_orientation.length_of_day_excess_s=number(metadata.at("lod-s"));
        (void)temeToEcefJacobian(start,frames);
        MatchOptions gates;
        if(metadata.count("max-distance-km"))gates.maximum_distance_m=number(metadata.at("max-distance-km"))*1000;
        if(metadata.count("min-margin-km"))gates.minimum_runner_up_margin_m=number(metadata.at("min-margin-km"))*1000;
        if(metadata.count("max-age-days"))gates.maximum_element_age_days=number(metadata.at("max-age-days"));
        if(metadata.count("confirmations")) {const double count=number(metadata.at("confirmations"));if(count<1||floor(count)!=count)throw invalid_argument("Invalid position confirmation count");gates.confirmations_required=static_cast<unsigned>(count);}
        AssociationTable identities(gates); // Deliberately NOT the final retrospective saved ID table.
        Channel3Options options;
        if(args.count("base-gate-hz"))options.base_gate_hz=number(args.at("base-gate-hz"));
        if(args.count("max-gap-s"))options.maximum_gap_s=number(args.at("max-gap-s"));
        if(args.count("max-rate-hz-s"))options.maximum_rate_hz_s=number(args.at("max-rate-hz-s"));
        if(args.count("ambiguity-margin-hz"))options.ambiguity_margin_hz=number(args.at("ambiguity-margin-hz"));
        Channel3Tracker tracker(options);
        const auto frequency_rows=csv::read((root/"frequency_measurements.csv").string());
        map<string,csv::Row> timing_by_id;
        for(const auto& row:frequency_rows)timing_by_id[row.at("candidate_id")]=row;
        map<string,csv::Row> segments;
        for(auto row:csv::read((root/"frequency/candidate_segments.csv").string()))
            if(!segments.emplace(row.at("candidate_id"),move(row)).second)throw invalid_argument("Duplicate segment ID");
        vector<Channel3Measurement> measurements;set<string> measurement_ids;
        for(const auto& row:frequency_rows) {
            Channel3Measurement m;m.candidate_id=row.at("candidate_id");m.time_s=number(row.at("time_s"));m.frequency_hz=number(row.at("phase_frequency_hz"));
            m.quality_pass=csv::get(row,"quality_category")=="PASS";m.quality_flag=csv::get(row,"quality_flag");m.snr_db=optionalNumber(row,"snr_db",Unset);
            m.original_channels=csv::get(row,"candidate_channels");m.original_assignment=csv::get(row,"channel_assignment_status");
            m.available_s=m.time_s+FrequencyFallbackAllowanceSeconds;
            const auto segment=segments.find(m.candidate_id);
            if(segment!=segments.end())m.available_s=max(m.time_s,optionalNumber(segment->second,"context_stop_sample",m.available_s*sample_rate)/sample_rate);
            if(!measurement_ids.insert(m.candidate_id).second)throw invalid_argument("Duplicate precise candidate ID");
            measurements.push_back(m);
        }
        vector<Packet> packets;set<string> packet_ids;map<string,double> ira_type_available;
        for(auto row:csv::read((root/"decoded_ira_review.csv").string())) {
            Packet p;p.row=move(row);p.time=number(p.row.at("time_ms"))/1000;
            if(csv::get(p.row,"demod_id").empty()||!packet_ids.insert(p.row.at("demod_id")).second)throw invalid_argument("Missing/duplicate IRA packet ID");
            p.available=max(p.time,optionalNumber(p.row,"burst_stop_sample",p.time*sample_rate)/sample_rate)+DecoderReplayAllowanceSeconds;
            p.reference_time=p.time;p.reference_rf=number(p.row.at("frequency_hz"));p.frequency_source="decoder_RF_integer_Hz";
            vector<size_t> choices;
            for(size_t i=0;i<frequency_rows.size();++i) {
                const auto& m=frequency_rows[i];
                if(measurements[i].quality_pass&&csv::get(m,"decode_match_status")=="UNIQUE_TIME_FREQUENCY_MATCH"&&
                   csv::get(m,"decode_demod_id")==p.row.at("demod_id")&&csv::get(m,"decoded_satellite_id")==csv::get(p.row,"satellite_id"))choices.push_back(i);
            }
            if(choices.size()==1) {
                const auto& m=measurements[choices[0]];p.reference_time=m.time_s;p.reference_rf=m.frequency_hz;
                p.available=max(p.available,m.available_s);p.frequency_source="uniquely_packet_matched_PASS_phase_RF";
            }
            if(csv::get(p.row,"kind")=="IRA")ira_type_available[p.row.at("demod_id")]=p.available;
            packets.push_back(move(p));
        }
        vector<Event> events;
        for(size_t i=0;i<packets.size();++i)events.push_back({packets[i].available,true,i});
        for(size_t i=0;i<measurements.size();++i)events.push_back({measurements[i].available_s,false,i});
        stable_sort(events.begin(),events.end(),[](const auto& a,const auto& b){if(a.available!=b.available)return a.available<b.available;return a.packet&&!b.packet;});
        fs::create_directories(output);
        ofstream all(output/"channel3_measurements.csv"),navigation(output/"channel3_doppler_observations.csv"),seeds(output/"ira_seed_events.csv");
        const auto timing_columns=sdrutc::auditColumns();
        vector<string> all_columns={"candidate_id","time_s","available_s","utc","measured_rf_frequency_hz","nominal_frequency_hz","measured_doppler_hz",
            "original_channel_candidates","original_channel_assignment","quality_category","quality_flag","accepted","association_status","track_id","track_point_index",
            "decoded_satellite_id","norad_id","norad_association_status","radio_confirmed","predicted_channel3_rf_hz","association_residual_hz","association_gate_hz",
            "seed_available_s","last_ira_time_s","snr_db","source_channel","navigation_ready","navigation_blockers"};
        all_columns.insert(all_columns.end(),timing_columns.begin(),timing_columns.end());csv::write(all,all_columns);
        vector<string> nav_columns={"candidate_id","time_s","available_s","utc","utc_unix_s","track_id","track_point_index","decoded_satellite_id","norad_id",
            "source_channel","nominal_frequency_hz","measured_rf_frequency_hz","measured_doppler_hz","snr_db","ecef_x_m","ecef_y_m","ecef_z_m",
            "ecef_vx_m_s","ecef_vy_m_s","ecef_vz_m_s","element_epoch_utc","element_age_days","sdr_sigma_hz","transmitter_offset_hz",
            "transmitter_variance_hz2","orbit_covariance_available","navigation_ready","navigation_blockers"};
        nav_columns.insert(nav_columns.end(),timing_columns.begin(),timing_columns.end());csv::write(navigation,nav_columns);
        csv::write(seeds,{"packet_id","packet_time_s","available_s","decoded_satellite_id","position_type","header_id_usable","reference_time_s","reference_rf_hz",
            "frequency_source","channel3_transferred_offset_hz","position_match_status","nearest_norad_id","distance_m","causal_norad_status","seed_accepted","seed_status","track_id"});
        map<string,size_t> reasons,seed_reasons;size_t accepted=0,radio_confirmed=0,navigation_candidates=0,ambiguous_recovered=0;
        const string blockers="UTC_NOT_VALIDATED|SDR_TX_ORBIT_UNCERTAINTY_NOT_VALIDATED|EKF_INITIALIZATION_REQUIRED";
        for(size_t e=0;e<events.size();) {
            if(events[e].packet) {
                const auto& p=packets[events[e].index];DecodedPosition position;
                position.decoded_id=csv::get(p.row,"satellite_id");position.utc_s=start+p.time;
                position.position_type=csv::get(p.row,"position_type");position.header_usable=csv::get(p.row,"kind")=="IRA"&&csv::get(p.row,"header_id_usable")=="1";
                position.review_status=csv::get(p.row,"review_status");
                position.ecef_m=Vector3(optionalNumber(p.row,"ecef_x_km",Unset),optionalNumber(p.row,"ecef_y_km",Unset),optionalNumber(p.row,"ecef_z_km",Unset))*1000;
                const auto match=matchPosition(position,catalog,frames,gates);identities.observe(match);
                const auto identity=identities.entries().find(position.decoded_id);
                IraFrequencySeed seed;seed.packet_id=p.row.at("demod_id");seed.decoded_id=position.decoded_id;
                seed.time_s=p.reference_time;seed.available_s=p.available;seed.frequency_hz=p.reference_rf;seed.header_usable=position.header_usable;
                seed.spacecraft_position=position.position_type=="spacecraft_position"&&position.ecef_m.allFinite()&&position.ecef_m.norm()>=6500000&&position.ecef_m.norm()<=10000000;
                seed.norad_status="unverified";
                if(identity!=identities.entries().end()){seed.norad_id=identity->second.norad_id;seed.norad_status=identity->second.status;}
                const auto decision=tracker.seed(seed);++seed_reasons[decision.status];
                csv::write(seeds,{seed.packet_id,n(p.time),n(p.available),seed.decoded_id,position.position_type,seed.header_usable?"1":"0",n(seed.time_s),n(seed.frequency_hz),
                    p.frequency_source,n(Channel3To7Ratio*(seed.frequency_hz-Channel7NominalHz)),match.status,match.nearest_norad,n(match.distance_m),seed.norad_status,
                    decision.accepted?"1":"0",decision.status,decision.accepted?to_string(decision.track_id):""});
                ++e;continue;
            }
            const double batch_start=events[e].available;vector<Channel3Measurement> batch;
            double available=batch_start;
            do {
                available=events[e].available;auto m=measurements[events[e].index];const auto& source=frequency_rows[events[e].index];
                const auto known_type=ira_type_available.find(csv::get(source,"decode_demod_id"));
                // A final CSV packet match is NOT knowledge available before
                // that packet was decoded. Never leak its future classification.
                m.known_ira=known_type!=ira_type_available.end()&&known_type->second<=available&&
                    csv::get(source,"decode_match_status").find("UNIQUE_TIME_FREQUENCY_MATCH")==0;
                batch.push_back(m);++e;
            }
            while(e<events.size()&&!events[e].packet&&events[e].available<=batch_start+SimultaneousBatchSeconds);
            for(const auto& d:tracker.process(batch,available)) {
                const auto& m=d.measurement;++reasons[d.status];accepted+=d.accepted;radio_confirmed+=d.accepted&&d.radio_confirmed;
                ambiguous_recovered+=d.accepted&&m.original_assignment=="AMBIGUOUS";
                string row_blockers=blockers;
                if(d.accepted&&d.radio_confirmed&&d.norad_status=="confirmed") {
                    try {
                        const auto& source_row=timing_by_id.at(m.candidate_id);
                        const auto stamp=sdrutc::fromRecord(source_row);
                        const double utc=stamp?sdrutc::orbitSeconds(stamp->utc_ns):start+m.time_s;
                        auto satellite=temeToEcef(catalog.teme(d.norad_id,utc),frames);
                        if(stamp)satellite.utc_unix_ns=stamp->utc_ns;
                        auto observation=channel3Observation(d,satellite,utc);++navigation_candidates;
                        if(stamp){observation.utc_unix_ns=stamp->utc_ns;observation.sample_timing=*stamp;}
                        const auto& element=catalog.find(d.norad_id);
                        vector<string> fields={m.candidate_id,n(m.time_s),n(m.available_s),formatUtc(observation.utc_unix_s),n(observation.utc_unix_s),to_string(d.track_id),to_string(d.track_point_index),
                            d.decoded_id,d.norad_id,"3",n(observation.nominal_frequency_hz),n(m.frequency_hz),n(observation.measured_doppler_hz),n(m.snr_db)};
                        for(double v:{satellite.position_m.x(),satellite.position_m.y(),satellite.position_m.z(),satellite.velocity_m_s.x(),satellite.velocity_m_s.y(),satellite.velocity_m_s.z()})fields.push_back(n(v));
                        fields.insert(fields.end(),{formatUtc(element.epoch_utc_s),n(abs(observation.utc_unix_s-element.epoch_utc_s)/86400),"","","","0","0",blockers});
                        for(const auto& key:timing_columns)fields.push_back(csv::get(source_row,key));
                        csv::write(navigation,fields);
                    }catch(const exception& error){row_blockers+="|SATELLITE_STATE_OR_OBSERVATION_UNAVAILABLE";
                        cerr<<"Channel 3 candidate "<<m.candidate_id<<" has no usable navigation state: "<<error.what()<<'\n';}
                }else row_blockers+="|CAUSAL_RADIO_OR_NORAD_ASSOCIATION_NOT_CONFIRMED";
                vector<string> all_fields={m.candidate_id,n(m.time_s),n(m.available_s),formatUtc(start+m.time_s),n(m.frequency_hz),n(Channel3NominalHz),n(m.frequency_hz-Channel3NominalHz),
                    m.original_channels,m.original_assignment,m.quality_pass?"PASS":"REVIEW",m.quality_flag,d.accepted?"1":"0",d.status,
                    d.accepted?to_string(d.track_id):"",d.accepted?to_string(d.track_point_index):"",d.decoded_id,d.norad_id,d.norad_status,d.radio_confirmed?"1":"0",
                    n(d.predicted_rf_hz),n(d.residual_hz),n(d.gate_hz),n(d.seed_available_s),n(d.last_ira_time_s),n(m.snr_db),d.accepted?"3":"","0",row_blockers};
                for(const auto& key:timing_columns)all_fields.push_back(csv::get(timing_by_id.at(m.candidate_id),key));
                csv::write(all,all_fields);
            }
        }
        ofstream tracks(output/"channel3_track_summary.csv");
        csv::write(tracks,{"track_id","decoded_satellite_id","final_norad_id","final_norad_status","first_ira_time_s","seed_available_s","first_channel3_time_s",
            "last_channel3_time_s","channel3_points","ira_updates","active_at_end","end_reason"});
        for(const auto& t:tracker.tracks())csv::write(tracks,{to_string(t.track_id),t.decoded_id,t.norad_id,t.norad_status,n(t.first_ira_time_s),n(t.seed_available_s),
            n(t.first_channel3_s),n(t.last_channel3_s),to_string(t.channel3_points),to_string(t.ira_updates),t.active?"1":"0",t.end_reason});
        identities.save(output/"causal_id_associations.csv",metadata.at("session"));
        ofstream run_info(output/"run_manifest.csv");csv::write(run_info,{"key","value"});
        for(const auto& [key,value]:args)csv::write(run_info,{key,value});
        for(const auto& pair:vector<pair<string,string>>{{"selected_element_file",metadata.at("selected_element_file")},{"effective_start_utc",metadata.at("effective_start_utc")},
            {"base_gate_hz",n(options.base_gate_hz)},{"maximum_gate_hz",n(options.maximum_gate_hz)},{"maximum_gap_s",n(options.maximum_gap_s)},
            {"maximum_rate_hz_s",n(options.maximum_rate_hz_s)},{"extrapolation_growth_hz_s",n(options.extrapolation_growth_hz_s)},
            {"ambiguity_margin_hz",n(options.ambiguity_margin_hz)},{"history_points",to_string(options.history_points)},{"history_span_s",n(options.history_span_s)},
            {"confirmation_points",to_string(options.confirmation_points)},{"confirmation_span_s",n(options.confirmation_span_s)},
            {"decoder_replay_allowance_s",n(DecoderReplayAllowanceSeconds)},{"availability_status","CONTEXT_AND_BURST_END_REPLAY_ASSUMPTION_NOT_MEASURED_CPU_LATENCY"},
            {"association_type","IRA_SEEDED_FREQUENCY_CONTINUITY_NOT_CHANNEL3_PAYLOAD_ID"},{"navigation_ready","false"}})csv::write(run_info,{pair.first,pair.second});
        ofstream readiness(output/"navigation_readiness.txt");
        readiness<<"No receiver position was estimated and no production EKF was run.\n"
            <<"Channel 3 observation = its own measured RF minus its own nominal carrier.\n"
            <<"Association gates are not calibrated frequency uncertainty.\n"
            <<"Required per-observation: synchronized UTC, SDR sigma, Channel-3 TX bias/variance, orbit covariance or validated total error model.\n";
        readiness<<"The Doppler NIS gate and maximum UTC uncertainty must also be configured before an update.\n";
        const auto deployment=exampleParameters();auto missing=NavigationEKF::missingConfiguration(deployment.filter);
        if(!deployment.initial_state)missing.insert(missing.begin(),"initial navigation state");
        readiness<<"Current deployment configuration also requires:\n";for(const auto& item:missing)readiness<<" - "<<item<<'\n';
        ofstream summary(output/"summary.txt");
        summary<<"Input precise measurements: "<<measurements.size()<<"\nIRA packets: "<<packets.size()<<"\nAccepted Channel 3 frequency associations: "<<accepted
            <<"\nRadio-continuity-confirmed rows: "<<radio_confirmed<<"\nAccepted originally ambiguous rows: "<<ambiguous_recovered
            <<"\nCausally NORAD-associated Channel 3 Doppler candidates: "<<navigation_candidates<<"\nTrack episodes: "<<tracker.tracks().size()<<'\n';
        for(const auto& [status,count]:reasons)summary<<"measurement "<<status<<": "<<count<<'\n';
        for(const auto& [status,count]:seed_reasons)summary<<"IRA "<<status<<": "<<count<<'\n';
        summary<<"No earlier measurements inherit a later decoded ID or final NORAD mapping.\n"
            <<"No Channel 7 or Channel 11 row is exported as a Channel 3 Doppler observation.\n"
            <<"All navigation_ready fields remain 0; read navigation_readiness.txt.\n";
        for(auto* stream:{&all,&navigation,&seeds,&tracks,&run_info,&readiness,&summary}){stream->flush();if(!*stream)throw runtime_error("Channel 3 output write failed");}
        ofstream done(output/"COMPLETE.txt");done<<"Causal IRA-seeded Channel 3 association export complete; navigation is not initialized.\n";done.close();if(!done)throw runtime_error("Cannot complete Channel 3 export");
        cout<<"Channel 3: "<<accepted<<" associated, "<<ambiguous_recovered<<" originally ambiguous, "<<navigation_candidates<<" causal NORAD-associated Doppler candidates.\n"
            <<"Navigation remains blocked by missing initialization/uncertainty. Outputs: "<<output<<'\n';return 0;
    }catch(const exception& error){cerr<<"Channel 3 pipeline failed: "<<error.what()<<'\n';return 1;}
}
