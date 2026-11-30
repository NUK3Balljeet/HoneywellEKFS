// Offline C++ analysis of calibration-first recordings. Never edits input files
// or deployment settings. Uses frozen observations/profiles and the shared EKF.
#include "NavigationEKF.h"
#include "TimedDoppler.h"
#include "StationaryNoImu.h"
#include "StationarySettings.h"
#include "KnownPositionTransmitterCalibration.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include "OrbitTime.h"
#include "small_json.hpp"
#include <Eigen/QR>
#include <Eigen/SVD>
#include <Eigen/Eigenvalues>
#include <Eigen/Cholesky>
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <numeric>
#include <set>
using namespace std;using namespace leo;namespace fs=std::filesystem;
void require(bool b,const string& why){if(!b)throw runtime_error(why);}
double num(const csv::Row& r,const string& k){double x=csv::numeric(r,k);require(isfinite(x),"Invalid "+k);return x;}
struct Reader {
    ifstream in;vector<string> names;
    explicit Reader(const fs::path& p):in(p){require(bool(in),"Cannot read "+p.string());string s;require(bool(getline(in,s)),"Missing CSV header");names=csv::split(s);}
    bool next(csv::Row& r){string s;while(getline(in,s)){if(s.empty())continue;auto fields=csv::split(s);require(fields.size()==names.size(),"CSV width mismatch");r.clear();for(size_t i=0;i<names.size();++i)r[names[i]]=fields[i];return true;}require(!in.bad(),"CSV read error");return false;}
};
double percentile(vector<double> x,double p){if(x.empty())return NAN;sort(x.begin(),x.end());double index=p*(x.size()-1);size_t i=static_cast<size_t>(index);return x[i]+(index-i)*(x[min(i+1,x.size()-1)]-x[i]);}
Vector3 xyz(double lat,double lon,double h){return geodeticToEcef({lat*earth::Pi/180,lon*earth::Pi/180,h});}
NavigationState receiver(const Vector3& p,double t){NavigationState r;r.time_s=t;r.position_ecef_m=p;r.velocity_ecef_m_s=Vector3::Zero();r.body_to_ecef=Eigen::Quaterniond::Identity();r.accel_bias_m_s2=Vector3::Zero();r.gyro_bias_rad_s=Vector3::Zero();r.barometer_bias_m=0;r.fractional_frequency_bias=0;r.fractional_frequency_drift_s_inv=0;return r;}
DopplerObservation observation(const csv::Row& r,double sigma){
    DopplerObservation o;o.time_s=num(r,"time_s");o.utc_unix_s=num(r,"utc_unix_s");o.satellite_id=csv::get(r,"norad_id");o.nominal_frequency_hz=num(r,"nominal_frequency_hz");o.measured_doppler_hz=num(r,"measured_doppler_hz");
    require(csv::get(r,"source_channel")=="3"&&!o.satellite_id.empty(),"Expected identified Channel3");
    require(abs(num(r,"measured_rf_frequency_hz")-o.nominal_frequency_hz-o.measured_doppler_hz)<1e-5,"RF/nominal/Doppler inconsistency");
    o.satellite.satellite_id=o.satellite_id;o.satellite.position_m={num(r,"ecef_x_m"),num(r,"ecef_y_m"),num(r,"ecef_z_m")};o.satellite.velocity_m_s={num(r,"ecef_vx_m_s"),num(r,"ecef_vy_m_s"),num(r,"ecef_vz_m_s")};
    o.satellite.utc_unix_s=o.utc_unix_s;o.satellite.frame=CoordinateFrame::Ecef;o.satellite.valid=true;o.satellite.covariance=SatelliteCovariance::Zero();
    o.satellite.tle_epoch_utc_s=orbits::parseUtc(csv::get(r,"element_epoch_utc"));o.satellite.tle_age_s=abs(o.utc_unix_s-*o.satellite.tle_epoch_utc_s);
    o.sample_timing=sdrutc::fromRecord(r);require(o.sample_timing.has_value(),"Precise sample timing is required");o.utc_unix_ns=o.sample_timing->utc_ns;o.satellite.utc_unix_ns=o.utc_unix_ns;
    require(abs(o.utc_unix_s-sdrutc::orbitSeconds(*o.utc_unix_ns))<1e-6,"Integer UTC/seconds mismatch");
    o.sdr_standard_deviation_hz=sigma;o.transmitter_offset_hz=0;o.transmitter_variance_hz2=0;o.other_independent_variance_hz2=0;o.association=AssociationStatus::Verified;o.valid=true;return o;
}
struct Affine {double a=0,b=0,rms=0;};
Affine affine(const vector<double>& t,const vector<double>& y){require(t.size()==y.size()&&t.size()>=2,"Insufficient affine evidence");Eigen::MatrixXd a(t.size(),2);Eigen::VectorXd z(t.size());for(size_t i=0;i<t.size();++i){a(i,0)=1;a(i,1)=t[i]-t.front();z[i]=y[i];}Eigen::Vector2d p=a.colPivHouseholderQr().solve(z);return {p[0],p[1],sqrt((z-a*p).squaredNorm()/z.size())};}
int main(int argc,char** argv){try{
    if(argc!=6)throw runtime_error("analyze_calibrated_recording INPUT NEW_OUTPUT REF_LAT REF_LON REF_HEIGHT");
    fs::path input=argv[1],out=argv[2];require(!fs::exists(out),"Choose a new analysis directory");fs::create_directories(out);
    ofstream metrics(out/"metrics.csv");csv::write(metrics,{"metric","value","units"});
    auto metric=[&](const string& k,double v,const string& u){csv::write(metrics,{k,csv::number(v),u});cout<<k<<'='<<setprecision(17)<<v<<' '<<u<<'\n';};
    auto meta=smalljson::read((input/"capture.metadata.json").string());auto m=[&](const string& k){auto p=meta.find(k);require(p!=nullptr,"Missing metadata "+k);return stod(p->text);};
    double fsamp=m("nominal_sample_rate_sps"),duration=m("recorded_samples")/fsamp;
    require(fs::file_size(input/"capture.cu8")==static_cast<uint64_t>(m("recorded_samples"))*2,"Raw byte count mismatch");
    auto settings=stationary::settings((input/"navigation_settings.ini").string());auto s=[&](const string& k){return stationary::numeric(settings.at(k),k);};
    auto c=stationaryNoImuConfiguration(s("initial_position_std_m"),s("doppler_nis_gate"),stationary::fixedHeight(settings));ostringstream provenance;
    stationary::applyOscillatorProfile(c,settings,input/"navigation_settings.ini",provenance);auto table=stationary::transmitterProfile(settings,input/"navigation_settings.ini",provenance);require(table.has_value(),"Frozen TX table required");
    ofstream config_log(out/"analysis_configuration.txt");config_log<<provenance.str();printRtlSdrV3Oscillator(config_log,c);
    double lat=stod(argv[3]),lon=stod(argv[4]),height=stod(argv[5]);Vector3 ref=xyz(lat,lon,height),seed=xyz(s("initial_latitude_deg"),s("initial_longitude_deg"),s("initial_ellipsoidal_height_m"));Matrix3 ned=ecefToNedRotation(lat*earth::Pi/180,lon*earth::Pi/180);
    metric("reference_latitude_deg",lat,"deg");metric("reference_longitude_deg",lon,"deg");metric("reference_height_m",height,"m");metric("initial_latitude_deg",s("initial_latitude_deg"),"deg");metric("initial_longitude_deg",s("initial_longitude_deg"),"deg");
    metric("sample_rate",fsamp,"complex_samples/s");metric("center_frequency_hz",m("center_frequency_hz"),"Hz");metric("saved_duration",duration,"s");metric("requested_duration",m("requested_samples")/fsamp,"s");metric("raw_bytes",m("recorded_bytes"),"bytes");
    auto pos=csv::read((input/"stationary_position_estimates.csv").string()),innov=csv::read((input/"doppler_innovations.csv").string()),navrows=csv::read((input/"navigation_doppler_observations.csv").string()),allrows=csv::read((input/"channel3_doppler_observations.csv").string());
    require(!pos.empty()&&pos.size()==innov.size()&&pos.size()==navrows.size(),"Position/innovation/navigation row count mismatch");
    vector<DopplerObservation> obs;map<string,size_t> indices;set<string> satellites;
    for(size_t i=0;i<navrows.size();++i){auto o=observation(navrows[i],s("doppler_standard_deviation_hz"));string status,source;require(table->apply(o,status,source),"Frozen correction missing/expired: "+status);
        require(csv::get(navrows[i],"candidate_id")==csv::get(innov[i],"candidate_id"),"Candidate ordering mismatch");require(abs(o.time_s-num(pos[i],"time_s"))<1e-9,"Position reception time mismatch");require(*o.utc_unix_ns==sdrutc::integer(csv::get(pos[i],"utc_ns")),"Position UTC mismatch");
        require(indices.emplace(csv::get(navrows[i],"candidate_id"),i).second,"Duplicate navigation candidate");if(i)require(o.time_s>=obs.back().time_s,"Nonchronological navigation");satellites.insert(o.satellite_id);obs.push_back(o);}
    auto cal=csv::read((input/"transmitter_calibration_observations.csv").string());set<string> cal_ids;double freeze=-1;for(auto& r:cal){cal_ids.insert(csv::get(r,"candidate_id"));freeze=max(freeze,num(r,"time_s"));}
    uint64_t last_cal_sample=0;for(auto& r:allrows)if(cal_ids.count(csv::get(r,"candidate_id")))last_cal_sample=max(last_cal_sample,sdrutc::index(csv::get(r,"last_sample_index")));
    for(auto& r:navrows){require(!cal_ids.count(csv::get(r,"candidate_id")),"Reused calibration candidate");require(sdrutc::index(csv::get(r,"first_sample_index"))>last_cal_sample+static_cast<uint64_t>(ceil(.01*fsamp)),"Reused calibration IQ interval/transition guard");}
    size_t additional_points=0;
    if(fs::exists(input/"additional_transmitter_calibration_observations.csv")){
        map<string,const csv::Row*> original;for(const auto& r:allrows)original.emplace(csv::get(r,"candidate_id"),&r);
        for(const auto& r:csv::read((input/"additional_transmitter_calibration_observations.csv").string())){
            const string id=csv::get(r,"candidate_id");require(!indices.count(id)&&cal_ids.insert(id).second,"Additional calibration candidate reused");
            auto found=original.find(id);require(found!=original.end(),"Additional calibration original observation missing");
            const auto first=sdrutc::index(csv::get(*found->second,"first_sample_index")),last=sdrutc::index(csv::get(*found->second,"last_sample_index"));
            const auto guard=static_cast<uint64_t>(ceil(.01*fsamp));
            for(const auto& n:navrows)require(sdrutc::index(csv::get(n,"first_sample_index"))>last+guard||first>sdrutc::index(csv::get(n,"last_sample_index"))+guard,"Additional calibration/navigation IQ overlaps");
            ++additional_points;
        }
    }
    metric("additional_calibration_observations",additional_points,"rows_not_reused_for_navigation");
    metric("calibration_end_s",freeze,"s");metric("navigation_first_s",obs.front().time_s,"s");metric("navigation_last_s",obs.back().time_s,"s");metric("navigation_span_s",obs.back().time_s-obs.front().time_s,"s");metric("navigation_attempts",obs.size(),"rows");metric("navigation_satellites",satellites.size(),"NORADs");metric("calibration_observations",cal.size(),"rows");
    metric("initial_position_error",(seed-ref).norm(),"m");metric("initial_horizontal_error",(ned*(seed-ref)).head<2>().norm(),"m");
    ofstream trace(out/"position_trace.csv");csv::write(trace,{"time_s","latitude_deg","longitude_deg","ellipsoidal_height_m","east_error_m","north_error_m","up_error_m","horizontal_error_m","position_error_m","movement_from_initial_m","epsilon_ppm","drift_ppm_s","sigma_epsilon_ppm","sigma_drift_ppm_s"});
    double min_error=1e100,max_error=0,min_time=0,max_time=0;Vector3 final=seed;size_t accepted=0,rejected=0;
    for(size_t i=0;i<pos.size();++i){auto& r=pos[i];auto p=xyz(num(r,"latitude_deg"),num(r,"longitude_deg"),num(r,"ellipsoidal_height_m"));auto local=(ned*(p-ref)).eval();double error=local.head<2>().norm();
        if(error<min_error){min_error=error;min_time=num(r,"time_s");}if(error>max_error){max_error=error;max_time=num(r,"time_s");}
        csv::write(trace,{csv::get(r,"time_s"),csv::get(r,"latitude_deg"),csv::get(r,"longitude_deg"),csv::get(r,"ellipsoidal_height_m"),csv::number(local.y()),csv::number(local.x()),csv::number(-local.z()),csv::number(error),csv::number((p-ref).norm()),csv::number((p-seed).norm()),csv::number(num(r,"epsilon")*1e6),csv::number(num(r,"epsilon_dot_s_inv")*1e6),csv::number(num(r,"sigma_epsilon")*1e6),csv::number(num(r,"sigma_epsilon_dot_s_inv")*1e6)});final=p;accepted+=csv::get(innov[i],"accepted")=="1";rejected+=csv::get(innov[i],"accepted")!="1";}
    auto lastlocal=(ned*(final-ref)).eval();metric("recorded_accepted",accepted,"updates");metric("recorded_rejected",rejected,"updates");metric("minimum_horizontal_error",min_error,"m");metric("minimum_error_time_s",min_time,"s");metric("maximum_horizontal_error",max_error,"m");metric("maximum_error_time_s",max_time,"s");metric("final_horizontal_error",lastlocal.head<2>().norm(),"m");metric("final_position_error",(final-ref).norm(),"m");metric("final_north_error",lastlocal.x(),"m");metric("final_east_error",lastlocal.y(),"m");metric("movement_from_initial",(final-seed).norm(),"m");
    metric("final_latitude_deg",num(pos.back(),"latitude_deg"),"deg");metric("final_longitude_deg",num(pos.back(),"longitude_deg"),"deg");metric("final_epsilon_ppm",num(pos.back(),"epsilon")*1e6,"ppm");metric("final_drift_s_inv",num(pos.back(),"epsilon_dot_s_inv"),"1/s");
    ofstream geometry(out/"measurement_diagnostics.csv");csv::write(geometry,{"candidate_id","time_s","norad_id","measured_doppler_hz","reference_geometry_hz","initial_geometry_hz","tx_offset_hz","reference_apparent_receiver_hz_after_tx","reference_apparent_receiver_ppm_after_tx","reference_residual_from_startup_model_hz","initial_minus_reference_geometry_hz","sensitivity_north_hz_km","sensitivity_east_hz_km","prior_residual_hz","nis","recorded_accepted"});
    map<string,vector<size_t>> by_sat;vector<double> all_t,reference_offsets;Eigen::MatrixXd design(obs.size(),4);auto rref=receiver(ref,0),rseed=receiver(seed,0);
    for(size_t i=0;i<obs.size();++i){auto& o=obs[i];auto g=predictDoppler(rref,o.satellite,o.nominal_frequency_hz,0),gseed=predictDoppler(rseed,o.satellite,o.nominal_frequency_hz,0);double y=o.measured_doppler_hz-g.frequency_hz-*o.transmitter_offset_hz;
        double initial_eps=*c.initial_fractional_frequency_bias+*c.initial_fractional_frequency_drift_s_inv*(o.time_s-obs.front().time_s);auto grad=(g.receiver_position_sensitivity*ned.transpose()).eval();
        csv::write(geometry,{csv::get(navrows[i],"candidate_id"),csv::number(o.time_s),o.satellite_id,csv::number(o.measured_doppler_hz),csv::number(g.frequency_hz),csv::number(gseed.frequency_hz),csv::number(*o.transmitter_offset_hz),csv::number(y),csv::number(y/o.nominal_frequency_hz*1e6),csv::number(y-o.nominal_frequency_hz*initial_eps),csv::number(gseed.frequency_hz-g.frequency_hz),csv::number(grad(0)*1000),csv::number(grad(1)*1000),csv::get(innov[i],"predicted_minus_measured_hz"),csv::get(innov[i],"nis"),csv::get(innov[i],"accepted")});
        by_sat[o.satellite_id].push_back(i);all_t.push_back(o.time_s);reference_offsets.push_back(y);design.row(i)<<grad(0)*1000,grad(1)*1000,1,o.time_s-obs.front().time_s;
    }
    auto joint=affine(all_t,reference_offsets);metric("reference_common_affine_rms",joint.rms,"Hz_after_fixed_TX");metric("reference_common_bias_first_hz",joint.a,"Hz");metric("reference_common_drift_hz_s",joint.b,"Hz/s");
    vector<double> accepted_t,accepted_y;vector<size_t> accepted_indices;
    for(size_t i=0;i<obs.size();++i)if(csv::get(innov[i],"accepted")=="1"){accepted_t.push_back(all_t[i]);accepted_y.push_back(reference_offsets[i]);accepted_indices.push_back(i);}
    auto accepted_joint=affine(accepted_t,accepted_y);metric("accepted_reference_common_affine_rms",accepted_joint.rms,"Hz_after_fixed_TX");metric("accepted_reference_common_drift_hz_s",accepted_joint.b,"Hz/s");
    vector<string> sat_order;for(auto& [id,unused]:by_sat)sat_order.push_back(id);
    Eigen::MatrixXd relative(accepted_indices.size(),sat_order.size()+1);Eigen::VectorXd target(accepted_indices.size());relative.setZero();
    for(size_t k=0;k<accepted_indices.size();++k){size_t i=accepted_indices[k];relative(k,0)=1;relative(k,1)=obs[i].time_s-obs.front().time_s;target[k]=reference_offsets[i];for(size_t j=1;j<sat_order.size();++j)relative(k,j+1)=obs[i].satellite_id==sat_order[j]?1:0;}
    Eigen::VectorXd relative_fit=relative.colPivHouseholderQr().solve(target);metric("accepted_reference_relative_satellite_fit_rms",sqrt((target-relative*relative_fit).squaredNorm()/target.size()),"Hz_diagnostic_only");
    for(size_t j=1;j<sat_order.size();++j)metric("diagnostic_additional_relative_offset_"+sat_order[j]+"_minus_"+sat_order.front(),relative_fit[j+1],"Hz_not_deployed");
    ofstream satfile(out/"satellite_summary.csv");csv::write(satfile,{"norad_id","attempts","accepted","rejected","first_time_s","last_time_s","tx_offset_hz","reference_after_tx_affine_first_hz","reference_after_tx_affine_slope_hz_s","reference_after_tx_affine_rms_hz","mean_residual_after_joint_affine_hz"});
    for(auto& [id,ids]:by_sat){vector<double> t,y;size_t good=0;double mean=0;for(auto i:ids){t.push_back(obs[i].time_s);y.push_back(reference_offsets[i]);good+=csv::get(innov[i],"accepted")=="1";mean+=reference_offsets[i]-joint.a-joint.b*(obs[i].time_s-obs.front().time_s);}auto f=affine(t,y);
        csv::write(satfile,{id,to_string(ids.size()),to_string(good),to_string(ids.size()-good),csv::number(t.front()),csv::number(t.back()),csv::number(*obs[ids.front()].transmitter_offset_hz),csv::number(f.a),csv::number(f.b),csv::number(f.rms),csv::number(mean/ids.size())});}
    // Small reference-conditioned linearized observability diagnostic, not a fix.
    Eigen::JacobiSVD<Eigen::MatrixXd> svd(design,Eigen::ComputeThinU|Eigen::ComputeThinV);metric("conditional_design_smallest_singular_value",svd.singularValues().tail(1)(0),"mixed_scaled_units");
    if(svd.rank()==4){Eigen::MatrixXd inverse=svd.solve(Eigen::MatrixXd::Identity(obs.size(),obs.size()));Eigen::MatrixXd covariance=pow(s("doppler_standard_deviation_hz"),2)*inverse*inverse.transpose();Eigen::Matrix2d xy=covariance.topLeftCorner(2,2)*1e6;Eigen::SelfAdjointEigenSolver<Eigen::Matrix2d> eig(xy);metric("conditional_batch_weak_position_sigma",sqrt(max(0.,eig.eigenvalues()(1))),"m_assuming_affine_receiver_independent_R_exact_TX");}
    ofstream trials(out/"diagnostic_trials.csv"),paths(out/"diagnostic_trajectories.csv");csv::write(trials,{"trial","accepted","rejected","final_horizontal_error_m","final_position_error_m","movement_from_initial_m","final_epsilon_ppm","final_drift_s_inv","residual_rms_hz"});
    csv::write(paths,{"trial","time_s","latitude_deg","longitude_deg","east_error_m","north_error_m","horizontal_error_m","position_error_m","epsilon_ppm","drift_ppm_s","accepted"});
    double replay_position_error=0,replay_residual_error=0;size_t replay_mismatches=0;ErrorMatrix final_p=ErrorMatrix::Zero();
    vector<string> cases={"current","q_0.1","q_0.01","q_0","q_10","p0_0.1","p0_0.01","p0_10","without_tx","without_tx_gauge_matched"};for(auto& [id,indices_unused]:by_sat)cases.push_back("satellite_"+id);
    double mean_tx=0;for(auto& [id,ids]:by_sat)mean_tx+=*obs[ids.front()].transmitter_offset_hz;mean_tx/=by_sat.size();
    for(const auto& mode:cases){auto cfg=c;
        if(mode.rfind("q_",0)==0){double scale=stod(mode.substr(2));cfg.noise.frequency_psd=*cfg.noise.frequency_psd*scale;cfg.noise.frequency_drift_psd=*cfg.noise.frequency_drift_psd*scale;}
        if(mode.rfind("p0_",0)==0){double scale=stod(mode.substr(3));for(int i:{FrequencyBias,FrequencyDrift})for(int j:{FrequencyBias,FrequencyDrift})(*cfg.initial_covariance)(i,j)*=scale;}
        if(mode=="without_tx_gauge_matched")cfg.initial_fractional_frequency_bias=*cfg.initial_fractional_frequency_bias+mean_tx/obs.front().nominal_frequency_hz;
        NavigationEKF filter;filter.initialize(receiver(seed,obs.front().time_s),cfg);double sum=0;size_t count=0;
        for(size_t i=0;i<obs.size();++i){auto o=obs[i];if(mode.rfind("satellite_",0)==0&&mode.substr(10)!=o.satellite_id)continue;
            if(mode.rfind("without_tx",0)==0){o.transmitter_offset_hz=0;o.transmitter_variance_hz2=0;}
            NavigationInputFrame frame;frame.time=timedEvent(*o.sample_timing);frame.time.utc_synchronized=true;frame.time.utc_uncertainty_s=0;filter.step(frame);
            double residual=predictDoppler(filter.getState(),o.satellite,o.nominal_frequency_hz,*o.transmitter_offset_hz).frequency_hz-o.measured_doppler_hz;frame.doppler.push_back(o);filter.step(frame);
            const auto& st=filter.getState();const auto& p=filter.getCovariance();const auto& d=filter.getDiagnostics().last_frame.at(0);auto g=ecefToGeodetic(st.position_ecef_m);auto local=(ned*(st.position_ecef_m-ref)).eval();sum+=residual*residual;++count;
            csv::write(paths,{mode,csv::number(o.time_s),csv::number(g.latitude_rad*180/earth::Pi),csv::number(g.longitude_rad*180/earth::Pi),csv::number(local.y()),csv::number(local.x()),csv::number(local.head<2>().norm()),csv::number((st.position_ecef_m-ref).norm()),csv::number(st.fractional_frequency_bias*1e6),csv::number(st.fractional_frequency_drift_s_inv*1e6),d.accepted?"1":"0"});
            if(mode=="current"){
                auto recorded=xyz(num(pos[i],"latitude_deg"),num(pos[i],"longitude_deg"),num(pos[i],"ellipsoidal_height_m"));replay_position_error=max(replay_position_error,(recorded-st.position_ecef_m).norm());replay_residual_error=max(replay_residual_error,abs(residual-num(innov[i],"predicted_minus_measured_hz")));replay_mismatches+=d.accepted!=(csv::get(innov[i],"accepted")=="1");final_p=p;
                require(abs(num(pos[i],"epsilon")-st.fractional_frequency_bias)<1e-14&&abs(num(pos[i],"epsilon_dot_s_inv")-st.fractional_frequency_drift_s_inv)<1e-15,"Replay oscillator mismatch");
            }
        }
        const auto& st=filter.getState();auto local=(ned*(st.position_ecef_m-ref)).eval();csv::write(trials,{mode,to_string(filter.getDiagnostics().accepted_measurements),to_string(filter.getDiagnostics().rejected_measurements),csv::number(local.head<2>().norm()),csv::number((st.position_ecef_m-ref).norm()),csv::number((st.position_ecef_m-seed).norm()),csv::number(st.fractional_frequency_bias*1e6),csv::number(st.fractional_frequency_drift_s_inv),csv::number(sqrt(sum/count))});
    }
    metric("replay_max_position_difference",replay_position_error,"m");metric("replay_max_residual_difference",replay_residual_error,"Hz");metric("replay_acceptance_mismatches",replay_mismatches,"count");require(replay_position_error<1e-5&&replay_residual_error<1e-5&&replay_mismatches==0,"Current replay failed numerical match");
    Matrix3 pcov=ned*final_p.topLeftCorner<3,3>()*ned.transpose();Eigen::Matrix2d en;en<<pcov(1,1),pcov(1,0),pcov(0,1),pcov(0,0);Eigen::SelfAdjointEigenSolver<Eigen::Matrix2d> ellipse(en);
    metric("final_conditional_major_sigma_m",sqrt(max(0.,ellipse.eigenvalues()(1))),"m");metric("final_conditional_minor_sigma_m",sqrt(max(0.,ellipse.eigenvalues()(0))),"m");metric("final_conditional_ellipse_angle_deg",atan2(ellipse.eigenvectors()(1,1),ellipse.eigenvectors()(0,1))*180/earth::Pi,"degrees_from_east");
    metric("final_conditional_north_sigma_m",sqrt(max(0.,pcov(0,0))),"m");metric("final_conditional_east_sigma_m",sqrt(max(0.,pcov(1,1))),"m");
    Eigen::Vector2d final_error_en(lastlocal.y(),lastlocal.x());metric("final_conditional_horizontal_normalized_error_squared",final_error_en.dot(en.ldlt().solve(final_error_en)),"dimensionless_not_validated_coverage");
    // Re-run only the pre-navigation calibration adapter under labeled RMS
    // limits; never change deployment settings or use its output as a new fit.
    map<string,string> startup;ifstream assumptions(input/"test_assumptions.txt");string line;while(getline(assumptions,line)){auto at=line.find('=');if(at!=string::npos)startup[line.substr(0,at)]=line.substr(at+1);}
    // First epsilon declaration is capture-start; the last is nav-start. Read
    // the capture means explicitly rather than overwriting duplicate log keys.
    double capture_e=0,capture_d=0;bool got_e=false,got_d=false;assumptions.clear();assumptions.seekg(0);while(getline(assumptions,line)){
        if(!got_e&&line.rfind("epsilon_0=",0)==0){capture_e=stod(line.substr(10));got_e=true;}
        if(!got_d&&line.rfind("epsilon_dot_0=",0)==0){capture_d=stod(line.substr(14));got_d=true;}}
    require(got_e&&got_d,"Missing capture-start oscillator assumptions");
    ofstream freeze_cases(out/"calibration_threshold_comparison.csv");csv::write(freeze_cases,{"rms_limit_hz","froze","freeze_time_s","norad_id","offset_hz","training_rms_hz","holdout_rms_hz"});
    for(double threshold:{100.,2000.,10000.}){KnownPositionTxPolicy p;p.reference_ecef_m=ref;p.epsilon0=capture_e;p.drift0=capture_d;p.maximum_holdout_rms_hz=threshold;
        p.minimum_points=static_cast<size_t>(stod(startup.at("tx_calibration_min_points")));p.minimum_satellites=static_cast<size_t>(stod(startup.at("tx_calibration_min_satellites")));p.minimum_span_s=stod(startup.at("tx_calibration_min_span_s"));p.validity_s=stod(startup.at("tx_calibration_validity_s"));KnownPositionTransmitterCalibration replay(p);bool done=false;
        for(const auto& row:allrows){auto o=observation(row,s("doppler_standard_deviation_hz"));if(!replay.observe(o,csv::get(row,"candidate_id")))continue;if(replay.tryFreeze(o.time_s)){
            for(const auto& check:replay.checks(o.time_s))if(check.status=="QUALIFIED_EFFECTIVE_OFFSET_FOR_TEST")csv::write(freeze_cases,{csv::number(threshold),"1",csv::number(o.time_s),check.norad_id,csv::number(check.offset_hz),csv::number(check.training_rms_hz),csv::number(check.holdout_rms_hz)});
            if(threshold==10000)require(abs(o.time_s-freeze)<1e-9,"Calibration transition replay mismatch");
            done=true;break;}}
        if(!done)csv::write(freeze_cases,{csv::number(threshold),"0","","","","",""});
    }
    // Stream potentially large diagnostics; retain only compact numeric series.
    Reader blocks(input/"capture.blocks.csv"),profiles(input/"processing_profile.csv");csv::Row b,p;uint64_t expected=0;size_t block_count=0,slow=0;int64_t mono0=0,utc0=0;double maxlag=0,maxqueue=0,lastdelivery=0,lastwall=0;map<string,vector<double>> stages;
    const vector<string> stage_keys={"raw_and_block_write_s","packet_decode_and_seed_s","frequency_estimation_and_log_s","channel3_orbit_ekf_s","status_and_flush_s","worker_elapsed_s"};
    struct Window {size_t n=0;double worker=0,packet=0,freq=0,nav=0,span=0,lag=0;};map<int,Window> windows;
    ofstream timeline(out/"callback_timeline.csv");csv::write(timeline,{"time_s","delivery_excess_ms","utc_minus_monotonic_elapsed_us"});
    while(blocks.next(b)){require(profiles.next(p),"Missing processing row");uint64_t first=sdrutc::index(csv::get(b,"first_sample_index")),count=sdrutc::index(csv::get(b,"num_samples"));require(first==expected&&first==sdrutc::index(csv::get(p,"first_sample_index")),"Block/sample index discontinuity");require(count==sdrutc::index(csv::get(p,"num_samples")),"Profile count mismatch");
        auto mono=sdrutc::integer(csv::get(b,"callback_enter_monotonic_raw_ns")),utc=sdrutc::integer(csv::get(b,"callback_enter_utc_ns"));if(!block_count){mono0=mono;utc0=utc;}lastdelivery=(mono-mono0)/1e9-first/fsamp;lastwall=((utc-utc0)-(mono-mono0))/1000.;csv::write(timeline,{csv::number(first/fsamp),csv::number(lastdelivery*1000),csv::number(lastwall)});
        expected+=count;require(abs(num(p,"sample_time_end_s")-expected/fsamp)<1e-9,"Processing sample time mismatch");++block_count;double worker=num(p,"worker_elapsed_s");slow+=worker>count/fsamp;maxlag=max(maxlag,num(p,"completion_lag_s"));maxqueue=max(maxqueue,num(p,"queue_blocks_at_start"));for(auto& key:stage_keys)stages[key].push_back(num(p,key));
        auto& w=windows[int(first/fsamp/30)];++w.n;w.worker+=worker;w.packet+=num(p,"packet_decode_and_seed_s");w.freq+=num(p,"frequency_estimation_and_log_s");w.nav+=num(p,"channel3_orbit_ekf_s");w.span+=count/fsamp;w.lag=max(w.lag,num(p,"completion_lag_s"));}
    require(!profiles.next(p)&&expected==static_cast<uint64_t>(m("recorded_samples")),"Block/profile/sample totals mismatch");metric("saved_blocks",block_count,"blocks");metric("maximum_processing_lag",maxlag,"s");metric("maximum_queue_blocks",maxqueue,"blocks");metric("blocks_slower_than_reception",slow,"blocks");metric("endpoint_delivery_excess_ms",lastdelivery*1000,"ms");metric("endpoint_UTC_minus_monotonic_us",lastwall,"us");
    ofstream processing(out/"processing_windows.csv");csv::write(processing,{"time_s","worker_mean_ms","packet_mean_ms","frequency_mean_ms","navigation_mean_ms","worker_fraction","maximum_lag_ms"});for(auto& [bin,w]:windows)csv::write(processing,{to_string(bin*30),csv::number(w.worker/w.n*1000),csv::number(w.packet/w.n*1000),csv::number(w.freq/w.n*1000),csv::number(w.nav/w.n*1000),csv::number(w.worker/w.span),csv::number(w.lag*1000)});
    ofstream stats(out/"stage_statistics.csv");csv::write(stats,{"stage","median_ms","p95_ms","maximum_ms","total_s"});for(auto& [key,v]:stages)csv::write(stats,{key,csv::number(percentile(v,.5)*1000),csv::number(percentile(v,.95)*1000),csv::number(*max_element(v.begin(),v.end())*1000),csv::number(accumulate(v.begin(),v.end(),0.))});
    Reader clocks(input/"capture.sample_clock.csv");ofstream clockout(out/"clock_monitor.csv");csv::write(clockout,{"time_s","persistent_disagreement_ms","status"});double largest=0;size_t faults=0;while(clocks.next(p)){double x=num(p,"persistent_disagreement_s")*1000;largest=max(largest,abs(x));string status=csv::get(p,"status");faults+=status!="WARMUP"&&status!="DELIVERY_CONSISTENT_NOT_ADC_VERIFIED";csv::write(clockout,{csv::get(p,"nominal_elapsed_s"),csv::number(x),status});}
    metric("clock_monitor_max_disagreement_ms",largest,"ms");metric("clock_monitor_fault_rows",faults,"count");
    map<string,size_t> flags,association_flags;size_t passing=0,ira_count=0;Reader frequencies(input/"frequency_measurements_utc.csv");while(frequencies.next(p))if(csv::get(p,"estimator_kind")=="phase_regression"){
        string q=csv::get(p,"quality_flag"),id=csv::get(p,"candidate_id");++flags[q];passing+=q=="PASS_TONE_COHERENCE";auto found=indices.find(id);if(found!=indices.end()){auto& o=obs[found->second];require(abs(num(p,"measured_frequency_hz")-o.nominal_frequency_hz-o.measured_doppler_hz)<1e-5,"Original phase RF mismatch");require(sdrutc::integer(csv::get(p,"measurement_utc_ns"))==*o.utc_unix_ns,"Original phase UTC mismatch");}}
    Reader ira(input/"decoded_ira_review.csv");while(ira.next(p))++ira_count;Reader decisions(input/"channel3_measurements.csv");while(decisions.next(p))++association_flags[csv::get(p,"ekf_status")];
    metric("decoded_IRA_packets",ira_count,"packets");metric("passing_tones",passing,"candidates");for(auto& [key,count]:flags)metric("phase_flag_"+key,count,"rows");for(auto& [key,count]:association_flags)metric("EKF_status_"+key,count,"rows");
    size_t startup_qualified=0;for(const auto& r:csv::read((input/"transmitter_calibration_validation.csv").string()))startup_qualified+=csv::get(r,"status")=="QUALIFIED_EFFECTIVE_OFFSET_FOR_TEST";
    Reader status(input/"live_status.csv");ofstream stages_out(out/"stage_timeline.csv");csv::write(stages_out,{"time_s","qualified","norad_confirmed","passing_tones","accepted_doppler","stage"});while(status.next(p)){auto text=csv::get(p,"status");auto field=[&](const string& k)->string{auto at=text.find(k);if(at==string::npos)return "";at+=k.size();size_t end=at;while(end<text.size()&&isdigit(static_cast<unsigned char>(text[end])))++end;return text.substr(at,end-at);};bool navigation=num(p,"received_time_s")>freeze;string frozen=field("calibrated_satellites=");if(frozen.empty())frozen=to_string(startup_qualified);csv::write(stages_out,{csv::get(p,"received_time_s"),navigation?frozen:field("qualified="),field("NORAD_confirmed="),field("PASS="),field("Doppler_accepted="),navigation?"NAVIGATION":"CALIBRATION"});}
    // Preserve original relevant derived evidence alongside new analysis CSVs.
    for(const string name:{"transmitter_calibration_observations.csv","transmitter_calibration_validation.csv","transmitter_calibration.csv","navigation_settings.ini","navigation_oscillator_profile.ini"})fs::copy_file(input/name,out/name);
    for(const string name:{"additional_transmitter_calibration_observations.csv","additional_transmitter_calibration_validation.csv"})if(fs::exists(input/name))fs::copy_file(input/name,out/name);
    ofstream validation(out/"validation.txt");validation<<"PASS raw-byte/block/profile totals and contiguous software sample indices. Hardware continuity/absolute UTC are not proven.\nPASS original RF, sample UTC, candidate ordering, disjoint calibration/navigation IQ with 10ms guard.\nPASS frozen-profile/fixed-TX replay reproduces all position estimates, oscillator states, innovations and acceptance decisions.\nPASS recorded calibration transition reproduced from original chronological observations.\nReference site was USED in original correction calibration; this is not independent unknown-site accuracy validation.\nSensitivity, satellite-only, no-TX and calibration-threshold runs are labeled offline diagnostics, never deployed.\nSource recordings, old reports, production code/configuration and raw IQ were not edited.\n";
    cout<<"PASS calibrated recording analysis\n";return 0;
}catch(const exception& e){cerr<<"Analysis failed: "<<e.what()<<'\n';return 1;}}
