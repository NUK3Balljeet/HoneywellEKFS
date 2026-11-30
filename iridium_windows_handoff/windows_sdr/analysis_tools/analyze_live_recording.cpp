// Offline diagnostic only. Calls the existing navigation library; it does not
// alter production code, configuration, raw IQ or the uploaded result files.
#include "NavigationEKF.h"
#include "StationaryNoImu.h"
#include "TimedDoppler.h"
#include "DopplerModel.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include "OrbitAssociation.h"
#include "OrbitTime.h"
#include "Channel3Tracker.h"
#include "small_json.hpp"
#include "csv.hpp"
#include <Eigen/QR>
#include <Eigen/SVD>
#include <Eigen/Eigenvalues>
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <numeric>
#include <set>
using namespace std;
using namespace leo;
using namespace leo::orbits;
namespace fs=std::filesystem;
double n(const csv::Row& row,const string& key){const double x=csv::numeric(row,key);if(!isfinite(x))throw runtime_error("Invalid "+key);return x;}
void check(bool good,const string& message){if(!good)throw runtime_error(message);}
double quantile(vector<double> x,double p){if(x.empty())return NAN;sort(x.begin(),x.end());const double k=p*(x.size()-1);const size_t j=static_cast<size_t>(k);return x[j]+(k-j)*(x[min(j+1,x.size()-1)]-x[j]);}
double average(const vector<double>& x){return accumulate(x.begin(),x.end(),0.0)/x.size();}
double rms(const Eigen::VectorXd& x){return sqrt(x.squaredNorm()/x.size());}
Vector3 ecef(double lat,double lon,double h){return geodeticToEcef({lat*earth::Pi/180,lon*earth::Pi/180,h});}
NavigationState initial(const Vector3& position,double t){NavigationState s;s.time_s=t;s.position_ecef_m=position;s.velocity_ecef_m_s=Vector3::Zero();s.body_to_ecef=Eigen::Quaterniond::Identity();s.accel_bias_m_s2=Vector3::Zero();s.gyro_bias_rad_s=Vector3::Zero();s.barometer_bias_m=0;s.fractional_frequency_bias=0;s.fractional_frequency_drift_s_inv=0;return s;}
#include "LiveRecordingDiagnostics.h"
int main(int argc,char** argv){try{
    if(argc!=7)throw runtime_error("analyze_live_recording INPUT NEW_OUTPUT TLE_FILE REFERENCE_LAT REFERENCE_LON REFERENCE_HEIGHT");
    const fs::path input=argv[1],out=argv[2];check(!fs::exists(out),"Use a new output directory");fs::create_directories(out);
    ofstream metrics(out/"metrics.csv");csv::write(metrics,{"metric","value","units"});
    auto metric=[&](const string& key,double x,const string& units){csv::write(metrics,{key,csv::number(x),units});cout<<key<<'='<<setprecision(17)<<x<<' '<<units<<'\n';};
    const auto metadata=smalljson::read((input/"capture.metadata.json").string());
    auto meta=[&](const string& key){const auto* x=metadata.find(key);check(x!=nullptr,"Missing "+key);return static_cast<double>(sdrutc::real(x->text));};
    const double fsamp=meta("nominal_sample_rate_sps"),capacity=meta("queue_blocks");
    const auto model=sdrutc::load((input/"capture.utc_model.json").string(),fsamp,"capture",(input/"capture.metadata.json").string());
    const auto positions=csv::read((input/"stationary_position_estimates.csv").string()),innovations=csv::read((input/"doppler_innovations.csv").string());
    const auto profile=csv::read((input/"processing_profile.csv").string()),blocks=csv::read((input/"capture.blocks.csv").string());
    const auto frequencies=csv::read((input/"frequency_measurements_utc.csv").string()),measurements=csv::read((input/"channel3_measurements.csv").string());
    const auto ira=csv::read((input/"decoded_ira_review.csv").string()),seeds=csv::read((input/"ira_seed_events.csv").string());
    const auto frames=csv::read((input/"all_demodulated_frames.csv").string());
    check(!positions.empty()&&positions.size()==innovations.size(),"Position/innovation count mismatch");check(blocks.size()==profile.size(),"Block/profile row count mismatch");
    map<string,string> settings;ifstream assumptions(input/"test_assumptions.txt");string line;
    while(getline(assumptions,line)){const auto at=line.find('=');if(at!=string::npos)settings[line.substr(0,at)]=line.substr(at+1);}
    auto setting=[&](const string& key){return stod(settings.at(key));};
    const Vector3 seed=ecef(setting("initial_latitude_deg"),setting("initial_longitude_deg"),setting("initial_ellipsoidal_height_m"));
    // Evaluation reference only. Never inserted as an EKF observation.
    const double ref_lat=stod(argv[4]),ref_lon=stod(argv[5]),ref_height=stod(argv[6]);
    const Vector3 truth=ecef(ref_lat,ref_lon,ref_height);
    const Matrix3 ned=ecefToNedRotation(ref_lat*earth::Pi/180,ref_lon*earth::Pi/180);
    metric("reference_latitude_deg",ref_lat,"deg");metric("reference_longitude_deg",ref_lon,"deg");metric("reference_height_m",ref_height,"m");
    metric("initial_latitude_deg",setting("initial_latitude_deg"),"deg");metric("initial_longitude_deg",setting("initial_longitude_deg"),"deg");
    const optional<double> fixed_height=settings.count("fixed_ellipsoidal_height_m")?optional<double>(setting("fixed_ellipsoidal_height_m")):nullopt;
    const auto catalog=OrbitCatalog::load(argv[3]);FrameOptions frame_options;frame_options.approximate=true;
    uint64_t next=0;double queue_max=0,worker_sum=0,max_lag=0;size_t slow=0;map<string,vector<double>> stages;
    const vector<string> stage_names={"raw_and_block_write_s","packet_decode_and_seed_s","frequency_estimation_and_log_s","channel3_orbit_ekf_s","status_and_flush_s","worker_elapsed_s","queue_wait_s","completion_lag_s"};
    map<int,vector<size_t>> time_bins;double final_clock_difference_ms=0;
    for(size_t i=0;i<blocks.size();++i){const auto& b=blocks[i];const auto& p=profile[i];
        check(sdrutc::index(csv::get(b,"block"))==i&&sdrutc::index(csv::get(b,"first_sample_index"))==next,"Sample index discontinuity");
        check(sdrutc::index(csv::get(p,"first_sample_index"))==next,"Profile sample mismatch");
        const auto count=sdrutc::index(csv::get(b,"num_samples"));check(count==sdrutc::index(csv::get(p,"num_samples")),"Profile sample count mismatch");next+=count;
        check(abs(n(p,"sample_time_end_s")-next/fsamp)<1e-9,"Profile reception time mismatch");
        for(const auto& key:stage_names)stages[key].push_back(n(p,key));
        slow+=n(p,"worker_elapsed_s")>count/fsamp;worker_sum+=n(p,"worker_elapsed_s");queue_max=max(queue_max,n(p,"queue_blocks_at_start"));max_lag=max(max_lag,n(p,"completion_lag_s"));
        time_bins[static_cast<int>(n(p,"sample_time_end_s")/30)].push_back(i);
    }
    check(next==static_cast<uint64_t>(meta("recorded_samples"))&&next*2==fs::file_size(input/"capture.cu8"),"Raw/block/meta totals mismatch");
    metric("sample_rate",fsamp,"complex samples/s");metric("saved_samples",next,"complex samples");metric("saved_blocks",blocks.size(),"blocks");metric("saved_duration",next/fsamp,"s");metric("requested_duration",meta("requested_samples")/fsamp,"s");
    metric("USB_block_duration",n(blocks.front(),"num_samples")/fsamp,"s");metric("worker_sum",worker_sum,"s");metric("worker_time_divided_by_recorded_duration",worker_sum/(next/fsamp),"fraction");metric("blocks_slower_than_reception_interval",slow,"blocks");metric("slow_block_fraction",double(slow)/profile.size(),"fraction");metric("maximum_queue_blocks",queue_max,"blocks");metric("queue_capacity",capacity,"blocks");metric("maximum_completion_lag",max_lag,"s");
    ofstream stats(out/"stage_statistics.csv");csv::write(stats,{"stage","total_s","mean_ms","median_ms","p95_ms","p99_ms","max_ms","share_of_worker_time"});
    for(const auto& key:stage_names){const auto& v=stages[key];const double sum=accumulate(v.begin(),v.end(),0.0);csv::write(stats,{key,csv::number(sum),csv::number(average(v)*1000),csv::number(quantile(v,.5)*1000),csv::number(quantile(v,.95)*1000),csv::number(quantile(v,.99)*1000),csv::number(*max_element(v.begin(),v.end())*1000),csv::number(sum/worker_sum)});}
    ofstream windows(out/"processing_windows.csv");csv::write(windows,{"window_start_s","window_end_s","blocks","worker_mean_ms","frequency_mean_ms","packet_mean_ms","navigation_mean_ms","status_flush_mean_ms","worker_fraction_of_reception_time","mean_queue_wait_s","max_completion_lag_s"});
    for(const auto& [bin,ids]:time_bins){double w=0,f=0,p=0,nav=0,flush=0,q=0,lag=0,span=0;for(auto i:ids){w+=stages["worker_elapsed_s"][i];f+=stages["frequency_estimation_and_log_s"][i];p+=stages["packet_decode_and_seed_s"][i];nav+=stages["channel3_orbit_ekf_s"][i];flush+=stages["status_and_flush_s"][i];q+=stages["queue_wait_s"][i];lag=max(lag,stages["completion_lag_s"][i]);span+=n(profile[i],"num_samples")/fsamp;}
        csv::write(windows,{to_string(bin*30),csv::number(min((bin+1)*30.0,next/fsamp)),to_string(ids.size()),csv::number(w/ids.size()*1000),csv::number(f/ids.size()*1000),csv::number(p/ids.size()*1000),csv::number(nav/ids.size()*1000),csv::number(flush/ids.size()*1000),csv::number(w/span),csv::number(q/ids.size()),csv::number(lag)});}
    const auto& firstb=blocks.front();const auto& lastb=blocks.back();
    final_clock_difference_ms=((sdrutc::integer(csv::get(lastb,"callback_enter_utc_ns"))-sdrutc::integer(csv::get(firstb,"callback_enter_utc_ns")))-(sdrutc::integer(csv::get(lastb,"callback_enter_monotonic_raw_ns"))-sdrutc::integer(csv::get(firstb,"callback_enter_monotonic_raw_ns"))))/1e6;
    metric("UTC_minus_monotonic_elapsed",final_clock_difference_ms,"ms");
    map<string,csv::Row> phase,packets;map<string,size_t> kinds,quality,coarse_quality,associations,ekf_status;
    for(const auto& row:frequencies){++kinds[csv::get(row,"estimator_kind")];if(csv::get(row,"estimator_kind")=="coarse_fft")++coarse_quality[csv::get(row,"quality_flag")];if(csv::get(row,"estimator_kind")=="phase_regression"){check(phase.emplace(csv::get(row,"candidate_id"),row).second,"Duplicate phase candidate");++quality[csv::get(row,"quality_flag")];}}
    for(const auto& row:ira)packets.emplace(csv::get(row,"demod_id"),row);
    for(const auto& row:measurements){++associations[csv::get(row,"association_status")];++ekf_status[csv::get(row,"ekf_status")];}
    metric("IRA_packets",ira.size(),"packets");metric("demodulated_frames",frames.size(),"frames");metric("channel3_candidate_rows",measurements.size(),"rows");
    for(const auto& [key,count]:kinds)metric("estimator_"+key,count,"rows");
    for(const auto& [key,count]:quality)metric("phase_flag_"+key,count,"rows");
    for(const auto& [key,count]:coarse_quality)metric("coarse_flag_"+key,count,"rows");
    for(const auto& [key,count]:associations)metric("association_"+key,count,"rows");
    for(const auto& [key,count]:ekf_status)metric("EKF_status_"+key,count,"rows");
    vector<double> match_distances;double match_error=0;for(const auto& row:seeds)if(csv::get(row,"position_match_status")=="eligible_position_match"){
        const auto ns=model.anchor_ns+llround(n(row,"time_s")*1e9);const auto sat=temeToEcef(catalog.teme(csv::get(row,"nearest_norad_id"),sdrutc::orbitSeconds(ns)),frame_options);const auto& packet=packets.at(csv::get(row,"demod_id"));
        const Vector3 xyz=1000*Vector3(n(packet,"ecef_x_km"),n(packet,"ecef_y_km"),n(packet,"ecef_z_km"));const double distance=(sat.position_m-xyz).norm();match_distances.push_back(distance);match_error=max(match_error,abs(distance-n(row,"distance_m")));}
    metric("TLE_match_max_reproduction_error",match_error,"m");metric("IRA_to_TLE_position_separation_median",quantile(match_distances,.5),"m");check(match_error<.02,"TLE snapshot does not reproduce original matches");
    vector<DopplerObservation> observations;set<string> sats;vector<double> clock,sigma,prior,nis;Eigen::MatrixXd C(innovations.size(),2);Eigen::VectorXd delta(innovations.size()),reference_offset(innovations.size());
    ofstream geometry(out/"doppler_geometry.csv");csv::write(geometry,{"time_s","utc_iso","candidate_id","measured_doppler_hz","geometric_doppler_at_seed_hz","geometric_doppler_at_reference_hz","measured_minus_reference_geometry_hz","geometry_seed_minus_reference_hz","reference_elevation_deg","recorded_epsilon_hz","recorded_epsilon_ppm","recorded_drift_ppm_per_s","prior_residual_hz","nis"});
    for(size_t i=0;i<innovations.size();++i){const auto& row=innovations[i];const string id=csv::get(row,"candidate_id"),satid=csv::get(row,"norad_id");const auto stamp=sdrutc::fromRecord(phase.at(id));check(stamp&&stamp->utc_ns==sdrutc::integer(csv::get(row,"utc_ns")),"Timing join mismatch");
        auto o=timedDoppler(*stamp,n(phase.at(id),"measured_frequency_hz"),Channel3NominalHz,satid,true,[&](int64_t ns){auto sat=temeToEcef(catalog.teme(satid,sdrutc::orbitSeconds(ns)),frame_options);sat.utc_unix_ns=ns;sat.covariance=SatelliteCovariance::Zero();return sat;});
        o.sdr_standard_deviation_hz=setting("doppler_standard_deviation_hz");o.transmitter_offset_hz=0;o.transmitter_variance_hz2=0;o.other_independent_variance_hz2=0;check(abs(o.measured_doppler_hz-n(row,"measured_doppler_hz"))<1e-6,"RF-to-Doppler join mismatch");observations.push_back(o);sats.insert(satid);
        const auto a=predictDoppler(initial(seed,o.time_s),o.satellite,Channel3NominalHz,0),b=predictDoppler(initial(truth,o.time_s),o.satellite,Channel3NominalHz,0);const Vector3 local=ned*b.line_of_sight;
        delta[i]=a.frequency_hz-b.frequency_hz;reference_offset[i]=o.measured_doppler_hz-b.frequency_hz;C(i,0)=1;C(i,1)=o.time_s-n(innovations.front(),"time_s");
        clock.push_back(n(positions[i],"epsilon")*1e6);prior.push_back(n(row,"predicted_minus_measured_hz"));nis.push_back(n(row,"nis"));
        csv::write(geometry,{csv::number(o.time_s),sdrutc::iso(stamp->utc_ns),id,csv::number(o.measured_doppler_hz),csv::number(a.frequency_hz),csv::number(b.frequency_hz),csv::number(reference_offset[i]),csv::number(delta[i]),csv::number(asin(clamp(-local.z(),-1.0,1.0))*180/earth::Pi),csv::number(n(positions[i],"epsilon")*Channel3NominalHz),csv::number(clock.back()),csv::number(n(positions[i],"epsilon_dot_s_inv")*1e6),csv::number(prior.back()),csv::number(nis.back())});}
    metric("EKF_observations",observations.size(),"measurements");metric("EKF_satellites",sats.size(),"satellites");metric("first_EKF_time",observations.front().time_s,"s");metric("last_EKF_time",observations.back().time_s,"s");metric("EKF_arc_duration",observations.back().time_s-observations.front().time_s,"s");
    metric("recorded_accepted",count_if(innovations.begin(),innovations.end(),[](const auto& r){return csv::get(r,"accepted")=="1";}),"updates");
    metric("recorded_rejected",count_if(innovations.begin(),innovations.end(),[](const auto& r){return csv::get(r,"accepted")!="1";}),"updates");
    const auto final_position=ecef(n(positions.back(),"latitude_deg"),n(positions.back(),"longitude_deg"),n(positions.back(),"ellipsoidal_height_m"));
    metric("initial_position_error",(seed-truth).norm(),"m ECEF");metric("final_position_error",(final_position-truth).norm(),"m ECEF");metric("position_displacement",(final_position-seed).norm(),"m ECEF");
    metric("first_epsilon",clock.front(),"ppm");metric("final_epsilon",clock.back(),"ppm");metric("final_drift",n(positions.back(),"epsilon_dot_s_inv")*1e6,"ppm/s");metric("final_oscillator_RF_contribution",n(positions.back(),"epsilon")*Channel3NominalHz,"Hz");metric("first_prior_residual",prior.front(),"Hz");metric("last_prior_residual",prior.back(),"Hz");metric("max_NIS",*max_element(nis.begin(),nis.end()),"dimensionless");
    for(const auto& key:{"sigma_x_m","sigma_y_m","sigma_z_m"})metric("final_"+string(key),n(positions.back(),key),"m");
    const Eigen::VectorXd dfit=C.colPivHouseholderQr().solve(delta),fit=C.colPivHouseholderQr().solve(reference_offset);
    metric("reference_apparent_RF_bias_at_first_measurement",fit[0],"Hz");metric("reference_apparent_RF_bias_slope",fit[1],"Hz/s");metric("reference_residual_RMS_after_constant",rms((reference_offset.array()-reference_offset.mean()).matrix()),"Hz");metric("reference_residual_RMS_after_affine",rms(reference_offset-C*fit),"Hz");metric("seed_vs_reference_geometric_delta_min",delta.minCoeff(),"Hz");metric("seed_vs_reference_geometric_delta_max",delta.maxCoeff(),"Hz");metric("seed_vs_reference_geometric_delta_RMS_after_affine",rms(delta-C*dfit),"Hz");
    // Counterfactual replays: only the assumptions named by each trial differ.
    ofstream trajectories(out/"diagnostic_trajectories.csv"),trials(out/"diagnostic_trials.csv");
    csv::write(trajectories,{"trial","time_s","latitude_deg","longitude_deg","height_m","east_error_m","north_error_m","up_error_m","position_error_m","displacement_from_seed_m","epsilon_ppm","drift_ppm_per_s","sigma_x_m","sigma_y_m","sigma_z_m","prior_residual_hz","nis","accepted"});
    csv::write(trials,{"trial","oscillator_model","doppler_sigma_hz","accepted","rejected","initial_position_error_m","final_position_error_m","position_displacement_m","final_epsilon_ppm","final_drift_ppm_per_s","prior_residual_RMS_after_first_hz","final_sigma_x_m","final_sigma_y_m","final_sigma_z_m"});
    double replay_error=0,residual_error=0;
    vector<string> modes={"current","q_0","q_0.01","q_0.1","q_10","p0_0.01","p0_0.1","p0_10","affine_bias","constant_bias","fixed_zero"};
    for(const auto& id:sats)modes.push_back("only_"+id);
    for(const string& mode:modes)for(const double noise:{100.0}){
        const string label=mode+"_sigma"+to_string(static_cast<int>(noise));auto config=stationaryNoImuConfiguration(setting("initial_position_std_m"),setting("doppler_nis_gate"),fixed_height);
        if(mode=="constant_bias"||mode=="fixed_zero"||mode=="affine_bias"){config.noise.frequency_psd=0;config.noise.frequency_drift_psd=0;} if(mode=="constant_bias"||mode=="fixed_zero")config.initial_error_std[FrequencyDrift]=0; if(mode.rfind("q_",0)==0){const double scale=stod(mode.substr(2));config.noise.frequency_psd=*config.noise.frequency_psd*scale;config.noise.frequency_drift_psd=*config.noise.frequency_drift_psd*scale;} if(mode.rfind("p0_",0)==0){const double scale=sqrt(stod(mode.substr(3)));config.initial_error_std[FrequencyBias]=*config.initial_error_std[FrequencyBias]*scale;config.initial_error_std[FrequencyDrift]=*config.initial_error_std[FrequencyDrift]*scale;}
        if(mode=="fixed_zero")config.initial_error_std[FrequencyBias]=0;
        NavigationEKF filter;filter.initialize(initial(seed,observations.front().time_s),config);vector<double> residuals;
        for(size_t i=0;i<observations.size();++i){auto o=observations[i];if(mode.rfind("only_",0)==0&&o.satellite_id!=mode.substr(5))continue;o.sdr_standard_deviation_hz=noise;NavigationInputFrame f;f.time=timedEvent(*o.sample_timing);f.time.utc_synchronized=true;f.time.utc_uncertainty_s=0;filter.step(f);
            const double residual=predictDoppler(filter.getState(),o.satellite,Channel3NominalHz,0).frequency_hz-o.measured_doppler_hz;f.doppler.push_back(o);filter.step(f);const auto& state=filter.getState();const auto& cov=filter.getCovariance();const auto& last=filter.getDiagnostics().last_frame.at(0);const auto g=ecefToGeodetic(state.position_ecef_m);const Vector3 local=ned*(state.position_ecef_m-truth);if(i)residuals.push_back(residual);
            csv::write(trajectories,{label,csv::number(o.time_s),csv::number(g.latitude_rad*180/earth::Pi),csv::number(g.longitude_rad*180/earth::Pi),csv::number(g.height_m),csv::number(local.y()),csv::number(local.x()),csv::number(-local.z()),csv::number((state.position_ecef_m-truth).norm()),csv::number((state.position_ecef_m-seed).norm()),csv::number(state.fractional_frequency_bias*1e6),csv::number(state.fractional_frequency_drift_s_inv*1e6),csv::number(sqrt(cov(0,0))),csv::number(sqrt(cov(1,1))),csv::number(sqrt(cov(2,2))),csv::number(residual),last.nis?csv::number(*last.nis):"",last.accepted?"1":"0"});
            if(label=="current_sigma100"){const auto recorded=ecef(n(positions[i],"latitude_deg"),n(positions[i],"longitude_deg"),n(positions[i],"ellipsoidal_height_m"));replay_error=max(replay_error,(recorded-state.position_ecef_m).norm());residual_error=max(residual_error,abs(residual-n(innovations[i],"predicted_minus_measured_hz")));check(last.accepted==(csv::get(innovations[i],"accepted")=="1"),"Acceptance mismatch");}}
        const auto& s=filter.getState();const auto& d=filter.getDiagnostics();const auto& p=filter.getCovariance();double sumsq=0;for(auto r:residuals)sumsq+=r*r;
        csv::write(trials,{label,mode,csv::number(noise),to_string(d.accepted_measurements),to_string(d.rejected_measurements),csv::number((seed-truth).norm()),csv::number((s.position_ecef_m-truth).norm()),csv::number((s.position_ecef_m-seed).norm()),csv::number(s.fractional_frequency_bias*1e6),csv::number(s.fractional_frequency_drift_s_inv*1e6),csv::number(sqrt(sumsq/residuals.size())),csv::number(sqrt(p(0,0))),csv::number(sqrt(p(1,1))),csv::number(sqrt(p(2,2)))});}
    metric("original_replay_max_position_difference",replay_error,"m");metric("original_replay_max_residual_difference",residual_error,"Hz");check(replay_error<.01&&residual_error<.001,"Replay does not reproduce original navigation output");
    ofstream validation(out/"validation.txt");validation<<"PASS raw/block/profile/metadata sample totals; contiguous software indices. Hardware continuity remains unproven.\nPASS original phase-to-EKF candidate, RF and integer UTC joins.\nPASS selected local TLE reproduces archived decoded spacecraft position matches.\nPASS current model reproduces recorded EKF positions, innovations and acceptance decisions.\nOffline diagnostic trials change ONLY labeled oscillator P0/Q/model or the satellite subset; sigma=100 Hz, gate=25, fixed height retained.\nOperator reference is evaluation-only, supplied as CLI arguments and recorded in metrics.csv; survey uncertainty unspecified.\nApparent RF residual fits are not independent oscillator calibration or measured PSDs.\nProduction code/configuration and input archive/result files were not modified.\n";
    extraDiagnostics(input,out,catalog,frame_options,model,seed,truth,ned,positions,innovations,observations,seeds,ira,blocks,phase); cout<<"PASS native Windows recording analysis and diagnostic replays.\n";return 0;
}catch(const exception& e){cerr<<"Recording analysis failed: "<<e.what()<<'\n';return 1;}}
