// Read-only analysis/replay of the uploaded first field test. Original files
// are never rewritten. All navigation math calls the existing C++ library.
#include "NavigationEKF.h"
#include "StationaryNoImu.h"
#include "TimedDoppler.h"
#include "DopplerModel.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include "OrbitAssociation.h"
#include "OrbitTime.h"
#include "Channel3Tracker.h"
#include "csv.hpp"
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
using namespace std;
using namespace leo;
using namespace leo::orbits;
namespace fs=std::filesystem;
double number(const csv::Row& r,const string& key){const double n=csv::numeric(r,key);if(!isfinite(n))throw runtime_error("Missing/invalid "+key);return n;}
NavigationState initial(const Vector3& position,double t){NavigationState s;
    s.time_s=t;s.position_ecef_m=position;s.velocity_ecef_m_s=Vector3::Zero();s.body_to_ecef=Eigen::Quaterniond::Identity();
    s.accel_bias_m_s2=Vector3::Zero();s.gyro_bias_rad_s=Vector3::Zero();s.barometer_bias_m=0;
    s.fractional_frequency_bias=0;s.fractional_frequency_drift_s_inv=0;return s;}
Vector3 ecef(double lat,double lon,double h){return geodeticToEcef({lat*earth::Pi/180,lon*earth::Pi/180,h});}
double surfaceDistance(const Vector3& a,const Vector3& b){const auto x=ecefToGeodetic(a),y=ecefToGeodetic(b);
    const double k=pow(sin((x.latitude_rad-y.latitude_rad)/2),2)+cos(x.latitude_rad)*cos(y.latitude_rad)*pow(sin((x.longitude_rad-y.longitude_rad)/2),2);
    return 2*6371008.8*asin(sqrt(clamp(k,0.0,1.0)));}
double median(vector<double> a){if(a.empty())return NAN;sort(a.begin(),a.end());return a.size()%2?a[a.size()/2]:(a[a.size()/2-1]+a[a.size()/2])/2;}
int main(int argc,char** argv){try{
    if(argc!=4)throw runtime_error("review_stationary_test INPUT_FOLDER OUTPUT_FOLDER TLE_FILE");
    const fs::path input=argv[1],out=argv[2];if(fs::exists(out)&&!fs::is_empty(out))throw runtime_error("Output must be new/empty");fs::create_directories(out);
    const auto positions=csv::read((input/"stationary_position_estimates.csv").string());
    const auto innovations=csv::read((input/"doppler_innovations.csv").string());
    const auto frequencies=csv::read((input/"frequency_measurements_utc.csv").string());
    const auto measurements=csv::read((input/"channel3_measurements.csv").string());
    const auto ira=csv::read((input/"decoded_ira_review.csv").string());
    const auto seeds=csv::read((input/"ira_seed_events.csv").string());
    const auto health=csv::read((input/"live_status.csv").string());
    if(positions.empty()||positions.size()!=innovations.size())throw runtime_error("Position/innovation row count mismatch");
    const auto model=sdrutc::load((input/"capture.utc_model.json").string(),2048000,"capture",(input/"capture.metadata.json").string());
    if(model.capture_id!="live_stationary_02")throw runtime_error("Wrong capture ID");
    const auto catalog=OrbitCatalog::load(argv[3]);FrameOptions frame_options;frame_options.approximate=true;
    const auto reference=ecef(44.98737,-93.23177,279);
    const auto recorded_seed=ecef(44.97995,93.23441,279),corrected_seed=ecef(44.97995,-93.23441,279);
    const GeodeticPosition reference_geo{44.98737*earth::Pi/180,-93.23177*earth::Pi/180,279};
    const Matrix3 ned=ecefToNedRotation(reference_geo.latitude_rad,reference_geo.longitude_rad);
    map<string,csv::Row> phase,packets;for(const auto& r:frequencies)if(csv::get(r,"estimator_kind")=="phase_regression"){
        if(!phase.emplace(csv::get(r,"candidate_id"),r).second)throw runtime_error("Duplicate phase candidate");}
    for(const auto& r:ira)packets.emplace(csv::get(r,"demod_id"),r);
    vector<DopplerObservation> observations;vector<csv::Row> replay_rows;set<string> candidate_ids;
    for(const auto& r:innovations){const string id=csv::get(r,"candidate_id");if(!candidate_ids.insert(id).second)throw runtime_error("Duplicate EKF observation");
        const auto stamp=sdrutc::fromRecord(phase.at(id));if(!stamp||stamp->utc_ns!=sdrutc::integer(csv::get(r,"utc_ns")))throw runtime_error("Timing join mismatch");
        if(abs(number(r,"time_s")-static_cast<double>(stamp->relative_s))>1e-9)throw runtime_error("Relative time mismatch");
        const string norad=csv::get(r,"norad_id");const double rf=number(phase.at(id),"measured_frequency_hz");
        auto o=timedDoppler(*stamp,rf,Channel3NominalHz,norad,true,[&](int64_t ns){
            auto s=temeToEcef(catalog.teme(norad,sdrutc::orbitSeconds(ns)),frame_options);s.utc_unix_ns=ns;s.covariance=SatelliteCovariance::Zero();return s;});
        if(abs(o.measured_doppler_hz-number(r,"measured_doppler_hz"))>1e-6)throw runtime_error("RF-Doppler join mismatch");
        o.sdr_standard_deviation_hz=100;o.transmitter_offset_hz=0;o.transmitter_variance_hz2=0;o.other_independent_variance_hz2=0;
        observations.push_back(o);csv::Row row=phase.at(id);const auto& s=o.satellite;
        row["candidate_id"]=id;row["source_channel"]="3";row["norad_id"]=norad;row["time_s"]=csv::number(o.time_s);row["utc_unix_s"]=csv::number(o.utc_unix_s);
        row["nominal_frequency_hz"]=csv::number(Channel3NominalHz);row["measured_rf_frequency_hz"]=csv::number(rf);row["measured_doppler_hz"]=csv::number(o.measured_doppler_hz);
        row["ecef_x_m"]=csv::number(s.position_m.x());row["ecef_y_m"]=csv::number(s.position_m.y());row["ecef_z_m"]=csv::number(s.position_m.z());
        row["ecef_vx_m_s"]=csv::number(s.velocity_m_s.x());row["ecef_vy_m_s"]=csv::number(s.velocity_m_s.y());row["ecef_vz_m_s"]=csv::number(s.velocity_m_s.z());
        row["element_epoch_utc"]=formatUtc(*s.tle_epoch_utc_s);row["navigation_ready"]="0";replay_rows.push_back(move(row));
    }
    ofstream metrics(out/"review_metrics.csv"),validation(out/"validation.txt");csv::write(metrics,{"metric","value","units"});
    auto metric=[&](const string& key,double value,const string& units){csv::write(metrics,{key,csv::number(value),units});cout<<key<<'='<<setprecision(17)<<value<<' '<<units<<'\n';};
    const auto saved_bytes=fs::file_size(input/"capture.cu8");
    metric("raw_bytes",static_cast<double>(saved_bytes),"bytes");metric("recorded_duration",static_cast<double>(saved_bytes)/2/2048000,"s");
    if(saved_bytes!=489422848||saved_bytes%2)throw runtime_error("Unexpected saved raw size");
    metric("EKF_updates",observations.size(),"count");metric("first_EKF_measurement",observations.front().time_s,"s since sample zero");
    metric("last_EKF_measurement",observations.back().time_s,"s since sample zero");metric("EKF_observation_span",observations.back().time_s-observations.front().time_s,"s");
    metric("IRA_packets",ira.size(),"count");metric("Channel3_rows",measurements.size(),"count");
    map<string,size_t> reasons;set<string> sats;for(const auto& r:measurements)++reasons[csv::get(r,"association_status")];
    for(const auto& [reason,count]:reasons)metric("association_"+reason,count,"count");
    for(const auto& o:observations)sats.insert(o.satellite_id);
    metric("EKF_satellites",sats.size(),"count");
    double max_tle_match_difference=0;vector<double> match_distances;
    for(const auto& s:seeds)if(csv::get(s,"position_match_status")=="eligible_position_match"){
        const auto& packet=packets.at(csv::get(s,"demod_id"));const auto ns=model.anchor_ns+llround(number(s,"time_s")*1e9);
        const auto sat=temeToEcef(catalog.teme(csv::get(s,"nearest_norad_id"),sdrutc::orbitSeconds(ns)),frame_options);
        const Vector3 decoded=1000*Vector3(number(packet,"ecef_x_km"),number(packet,"ecef_y_km"),number(packet,"ecef_z_km"));
        const double distance=(sat.position_m-decoded).norm();match_distances.push_back(distance);
        max_tle_match_difference=max(max_tle_match_difference,abs(distance-number(s,"distance_m")));
    }
    metric("max_TLE_match_reproduction_difference",max_tle_match_difference,"m");
    if(max_tle_match_difference>.02)throw runtime_error("Local TLE does not reproduce recorded position matches");
    metric("median_IRA_TLE_position_distance",median(match_distances),"m");
    vector<string> replay_columns={"candidate_id","source_channel","norad_id","time_s","utc_unix_s","nominal_frequency_hz","measured_rf_frequency_hz",
        "measured_doppler_hz","ecef_x_m","ecef_y_m","ecef_z_m","ecef_vx_m_s","ecef_vy_m_s","ecef_vz_m_s","element_epoch_utc","navigation_ready"};
    const auto audit=sdrutc::auditColumns();replay_columns.insert(replay_columns.end(),audit.begin(),audit.end());
    ofstream replay(out/"recorded_doppler_observations.csv");csv::write(replay,replay_columns);for(const auto& r:replay_rows)csv::write(replay,replay_columns,r);
    ofstream compare(out/"doppler_comparison.csv");csv::write(compare,{"time_s","utc_iso","measured_doppler_hz","geometry_at_recorded_seed_hz",
        "geometry_at_corrected_seed_hz","geometry_at_reference_hz","apparent_residual_at_reference_hz","recorded_epsilon_ppm","recorded_oscillator_contribution_hz",
        "recorded_prior_residual_hz","recorded_nis","reference_elevation_deg","recorded_seed_elevation_deg"});
    for(size_t i=0;i<observations.size();++i){const auto& o=observations[i];
        const auto a=predictDoppler(initial(recorded_seed,o.time_s),o.satellite,Channel3NominalHz,0);
        const auto b=predictDoppler(initial(corrected_seed,o.time_s),o.satellite,Channel3NominalHz,0);
        const auto c=predictDoppler(initial(reference,o.time_s),o.satellite,Channel3NominalHz,0);
        const auto g=ecefToGeodetic(recorded_seed);const auto local_wrong=ecefToNedRotation(g.latitude_rad,g.longitude_rad)*a.line_of_sight;
        const Vector3 local_true=ned*c.line_of_sight;
        csv::write(compare,{csv::number(o.time_s),sdrutc::iso(*o.utc_unix_ns),csv::number(o.measured_doppler_hz),csv::number(a.frequency_hz),csv::number(b.frequency_hz),
            csv::number(c.frequency_hz),csv::number(o.measured_doppler_hz-c.frequency_hz),csv::number(number(positions[i],"epsilon")*1e6),
            csv::number(number(positions[i],"epsilon")*Channel3NominalHz),csv::get(innovations[i],"predicted_minus_measured_hz"),csv::get(innovations[i],"nis"),
            csv::number(asin(clamp(-local_true.z(),-1.0,1.0))*180/earth::Pi),csv::number(asin(clamp(-local_wrong.z(),-1.0,1.0))*180/earth::Pi)});
    }
    ofstream trajectories(out/"replay_trajectories.csv"),results(out/"replay_results.csv");
    csv::write(trajectories,{"trial","candidate_id","time_s","utc_iso","latitude_deg","longitude_deg","height_m","east_from_reference_m","north_from_reference_m",
        "up_from_reference_m","ecef_error_m","surface_error_approx_m","displacement_from_seed_m","epsilon_ppm","drift_ppm_per_s","sigma_x_m","sigma_y_m","sigma_z_m",
        "prior_residual_hz","nis","accepted"});
    csv::write(results,{"trial","seed_latitude_deg","seed_longitude_deg","initial_ecef_error_m","final_ecef_error_m","initial_surface_error_approx_m","final_surface_error_approx_m",
        "displacement_from_seed_m","final_latitude_deg","final_longitude_deg","final_height_m","final_epsilon_ppm","final_drift_ppm_per_s","accepted","rejected"});
    double max_replay_position_difference=0,max_replay_residual_difference=0;
    vector<pair<string,Vector3>> trials={{"recorded_positive_longitude",recorded_seed},{"corrected_longitude_only",corrected_seed},
        {"reference_seed_diagnostic",reference},{"reference_plus_1km_north",reference+ned.transpose()*Vector3(1000,0,0)},
        {"reference_minus_1km_north",reference+ned.transpose()*Vector3(-1000,0,0)},
        {"reference_plus_1km_east",reference+ned.transpose()*Vector3(0,1000,0)},
        {"reference_minus_1km_east",reference+ned.transpose()*Vector3(0,-1000,0)}};
    for(const auto& [label,seed]:trials){auto config=stationaryNoImuConfiguration(1000,25);NavigationEKF filter;filter.initialize(initial(seed,observations.front().time_s),config);
        for(size_t i=0;i<observations.size();++i){const auto& o=observations[i];NavigationInputFrame f;f.time=timedEvent(*o.sample_timing);
            f.time.utc_synchronized=true;f.time.utc_uncertainty_s=0;filter.step(f);
            const double residual=predictDoppler(filter.getState(),o.satellite,Channel3NominalHz,0).frequency_hz-o.measured_doppler_hz;
            f.doppler.push_back(o);filter.step(f);const auto& state=filter.getState();const auto g=ecefToGeodetic(state.position_ecef_m);
            const auto& p=filter.getCovariance();const auto& last=filter.getDiagnostics().last_frame.at(0);const Vector3 error=ned*(state.position_ecef_m-reference);
            csv::write(trajectories,{label,csv::get(innovations[i],"candidate_id"),csv::number(o.time_s),sdrutc::iso(*o.utc_unix_ns),csv::number(g.latitude_rad*180/earth::Pi),
                csv::number(g.longitude_rad*180/earth::Pi),csv::number(g.height_m),csv::number(error.y()),csv::number(error.x()),csv::number(-error.z()),
                csv::number((state.position_ecef_m-reference).norm()),csv::number(surfaceDistance(state.position_ecef_m,reference)),csv::number((state.position_ecef_m-seed).norm()),
                csv::number(state.fractional_frequency_bias*1e6),csv::number(state.fractional_frequency_drift_s_inv*1e6),csv::number(sqrt(p(0,0))),csv::number(sqrt(p(1,1))),
                csv::number(sqrt(p(2,2))),csv::number(residual),last.nis?csv::number(*last.nis):"",last.accepted?"1":"0"});
            if(label=="recorded_positive_longitude"){
                const auto saved=ecef(number(positions[i],"latitude_deg"),number(positions[i],"longitude_deg"),number(positions[i],"ellipsoidal_height_m"));
                max_replay_position_difference=max(max_replay_position_difference,(state.position_ecef_m-saved).norm());
                max_replay_residual_difference=max(max_replay_residual_difference,abs(residual-number(innovations[i],"predicted_minus_measured_hz")));
            }
        }
        const auto& state=filter.getState();const auto g=ecefToGeodetic(state.position_ecef_m),start=ecefToGeodetic(seed);const auto& d=filter.getDiagnostics();
        csv::write(results,{label,csv::number(start.latitude_rad*180/earth::Pi),csv::number(start.longitude_rad*180/earth::Pi),csv::number((seed-reference).norm()),
            csv::number((state.position_ecef_m-reference).norm()),csv::number(surfaceDistance(seed,reference)),csv::number(surfaceDistance(state.position_ecef_m,reference)),
            csv::number((state.position_ecef_m-seed).norm()),csv::number(g.latitude_rad*180/earth::Pi),csv::number(g.longitude_rad*180/earth::Pi),csv::number(g.height_m),
            csv::number(state.fractional_frequency_bias*1e6),csv::number(state.fractional_frequency_drift_s_inv*1e6),to_string(d.accepted_measurements),to_string(d.rejected_measurements)});
        metric(label+"_initial_ECEF_error",(seed-reference).norm(),"m");metric(label+"_final_ECEF_error",(state.position_ecef_m-reference).norm(),"m");
        metric(label+"_displacement_from_seed",(state.position_ecef_m-seed).norm(),"m");
    }
    metric("maximum_original_replay_position_difference",max_replay_position_difference,"m");metric("maximum_original_replay_prior_residual_difference",max_replay_residual_difference,"Hz");
    if(max_replay_position_difference>.01||max_replay_residual_difference>.001)throw runtime_error("Replay does not reproduce original output");
    const auto blocks=csv::read((input/"capture.blocks.csv").string());uint64_t next=0;
    for(size_t i=0;i<blocks.size();++i){const auto& b=blocks[i];
        if(sdrutc::index(csv::get(b,"block"))!=i||sdrutc::index(csv::get(b,"first_sample_index"))!=next)
            throw runtime_error("Block sample counter discontinuity");
        next+=sdrutc::index(csv::get(b,"num_samples"));}
    if(next*2!=saved_bytes)throw runtime_error("Raw/block sample totals mismatch");
    metric("saved_blocks",blocks.size(),"count");
    const int64_t utc_span=sdrutc::integer(csv::get(blocks.back(),"callback_enter_utc_ns"))-sdrutc::integer(csv::get(blocks.front(),"callback_enter_utc_ns"));
    const int64_t mono_span=sdrutc::integer(csv::get(blocks.back(),"callback_enter_monotonic_raw_ns"))-sdrutc::integer(csv::get(blocks.front(),"callback_enter_monotonic_raw_ns"));
    metric("callback_UTC_minus_monotonic_elapsed",(utc_span-mono_span)/1e6,"ms");
    vector<double> nis,prior_residual,phase_differences,reference_residual;
    size_t rejected=0,full=0;double maximum_lag=0,first_full=NAN;
    for(const auto& r:innovations){nis.push_back(number(r,"nis"));prior_residual.push_back(number(r,"predicted_minus_measured_hz"));if(csv::get(r,"accepted")!="1")++rejected;}
    for(const auto& r:health){maximum_lag=max(maximum_lag,number(r,"processing_lag_s"));if(number(r,"queue_blocks")>=16){++full;if(!isfinite(first_full))first_full=number(r,"received_time_s");}}
    metric("EKF_rejected",rejected,"count");metric("NIS_median",median(nis),"dimensionless");metric("NIS_maximum",*max_element(nis.begin(),nis.end()),"dimensionless");
    metric("first_prior_residual",prior_residual.front(),"Hz");
    metric("last_prior_residual",prior_residual.back(),"Hz");metric("first_health_report_queue_full",first_full,"s since sample zero");metric("health_reports_queue_full",full,"count");
    metric("maximum_reported_health_lag",maximum_lag,"s");
    for(int section=0;section<4;++section){double sum=0;size_t count=0;for(const auto& r:health){const double t=number(r,"received_time_s");if(t>=section*30&&t<(section+1)*30){sum+=number(r,"processing_lag_s");++count;}}
        if(count)metric("mean_processing_lag_"+to_string(section*30)+"_"+to_string((section+1)*30)+"s",sum/count,"s");}
    map<string,size_t> phase_quality,estimator_counts;
    for(const auto& r:frequencies){++estimator_counts[csv::get(r,"estimator_kind")];if(csv::get(r,"estimator_kind")=="phase_regression")++phase_quality[csv::get(r,"quality_flag")];}
    for(const auto& [name,count]:phase_quality)metric("phase_quality_"+name,count,"count");
    for(const auto& [name,count]:estimator_counts)metric("estimator_rows_"+name,count,"count");
    for(const auto& o:observations){const double prediction=predictDoppler(initial(reference,o.time_s),o.satellite,Channel3NominalHz,0).frequency_hz;
        reference_residual.push_back(o.measured_doppler_hz-prediction);}
    metric("median_apparent_residual_at_reference",median(reference_residual),"Hz");
    validation<<"PASS input raw size/even IQ bytes; one joined phase estimate per EKF observation; no duplicate candidate IDs.\n"
        <<"PASS saved block indices sequential and total agrees exactly with raw byte count; hardware continuity still unproven.\n"
        <<"PASS original UTC nanoseconds and relative sample timing preserved.\n"
        <<"PASS local TLE reproduces archived spacecraft-position match distances within 0.02 m.\n"
        <<"PASS existing navigation library reproduces recorded positions within 0.01 m and prior residuals within 0.001 Hz.\n"
        <<"Reference: operator-confirmed latitude +44.98737 deg, longitude -93.23177 deg (west), 279 m ellipsoidal height. Reference is used only for review error and explicitly labeled sensitivity trial seeds.\n"
        <<"All replays retain original observations, 100 Hz sigma, NIS=25 and provisional oscillator model; no production code or recording changed.\n"
        <<"Surface errors use a mean-radius great-circle approximation; ECEF error and local NED quantities use existing WGS84 functions.\n"
        <<"Reference coordinates/height have no supplied survey uncertainty. Partial capture has software UTC and unproven hardware continuity.\n";
    validation<<"Sample-zero UTC="<<sdrutc::iso(model.anchor_ns)<<"\nFirst EKF measurement UTC="<<sdrutc::iso(*observations.front().utc_unix_ns)
        <<"\nLast EKF measurement UTC="<<sdrutc::iso(*observations.back().utc_unix_ns)<<'\n';
    for(auto* stream:{&metrics,&validation,&replay,&compare,&trajectories,&results}){stream->flush();if(!*stream)throw runtime_error("Review output failed");}
    return 0;
}catch(const exception& e){cerr<<"Review failed: "<<e.what()<<'\n';return 1;}}
