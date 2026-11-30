// Compare the existing run-162 Doppler updates with/without the known-height
// constraint. Native C++ diagnostic only; original files are never rewritten.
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
#include <filesystem>
#include <fstream>
#include <iostream>
using namespace std;
using namespace leo;
using namespace leo::orbits;
namespace fs=std::filesystem;
double number(const csv::Row& r,const string& key){return csv::numeric(r,key);}
Vector3 ecef(double lat,double lon,double height){return geodeticToEcef({lat*earth::Pi/180,lon*earth::Pi/180,height});}
int main(int argc,char** argv){try{
    if(argc!=4)throw runtime_error("replay_height INPUT NEW_OUTPUT TLE_FILE");
    const fs::path input=argv[1],out=argv[2];if(fs::exists(out))throw runtime_error("Use a new output folder");fs::create_directories(out);
    const auto rows=csv::read((input/"doppler_innovations.csv").string()),saved=csv::read((input/"stationary_position_estimates.csv").string());
    map<string,csv::Row> phase;for(const auto& r:csv::read((input/"frequency_measurements_utc.csv").string()))if(csv::get(r,"estimator_kind")=="phase_regression")phase.emplace(csv::get(r,"candidate_id"),r);
    const auto catalog=OrbitCatalog::load(argv[3]);FrameOptions frames;frames.approximate=true;vector<DopplerObservation> observations;
    for(const auto& row:rows){const auto& r=phase.at(csv::get(row,"candidate_id"));const auto stamp=sdrutc::fromRecord(r);if(!stamp)throw runtime_error("Missing timing");
        auto o=timedDoppler(*stamp,number(r,"measured_frequency_hz"),Channel3NominalHz,csv::get(row,"norad_id"),true,[&](int64_t ns){auto sat=temeToEcef(catalog.teme(csv::get(row,"norad_id"),sdrutc::orbitSeconds(ns)),frames);sat.utc_unix_ns=ns;sat.covariance=SatelliteCovariance::Zero();return sat;});
        o.sdr_standard_deviation_hz=100;o.transmitter_offset_hz=0;o.transmitter_variance_hz2=0;o.other_independent_variance_hz2=0;observations.push_back(o);}
    const Vector3 truth=ecef(44.987771,-93.234431,279),seed=ecef(44.97995,-93.23441,279);
    // Portable replay input for another machine: preserve original RF/sample
    // audit fields and export the same-UTC satellite states used above.
    vector<string> columns={"candidate_id","source_channel","norad_id","time_s","utc_unix_s","nominal_frequency_hz","measured_rf_frequency_hz","measured_doppler_hz","ecef_x_m","ecef_y_m","ecef_z_m","ecef_vx_m_s","ecef_vy_m_s","ecef_vz_m_s","element_epoch_utc","navigation_ready"};
    const auto audit=sdrutc::auditColumns();columns.insert(columns.end(),audit.begin(),audit.end());
    ofstream portable(out/"recorded_doppler_observations.csv");csv::write(portable,columns);
    for(size_t i=0;i<observations.size();++i){const auto& o=observations[i];const auto& sat=o.satellite;auto r=phase.at(csv::get(rows[i],"candidate_id"));
        r["candidate_id"]=csv::get(rows[i],"candidate_id");r["source_channel"]="3";r["norad_id"]=o.satellite_id;
        r["time_s"]=csv::number(o.time_s);r["utc_unix_s"]=csv::number(o.utc_unix_s);r["nominal_frequency_hz"]=csv::number(o.nominal_frequency_hz);
        r["measured_rf_frequency_hz"]=csv::get(phase.at(r["candidate_id"]),"measured_frequency_hz");r["measured_doppler_hz"]=csv::number(o.measured_doppler_hz);
        r["ecef_x_m"]=csv::number(sat.position_m.x());r["ecef_y_m"]=csv::number(sat.position_m.y());r["ecef_z_m"]=csv::number(sat.position_m.z());
        r["ecef_vx_m_s"]=csv::number(sat.velocity_m_s.x());r["ecef_vy_m_s"]=csv::number(sat.velocity_m_s.y());r["ecef_vz_m_s"]=csv::number(sat.velocity_m_s.z());
        r["element_epoch_utc"]=formatUtc(*sat.tle_epoch_utc_s);r["navigation_ready"]="0";csv::write(portable,columns,r);
    }
    const Matrix3 ned=ecefToNedRotation(44.987771*earth::Pi/180,-93.234431*earth::Pi/180);
    ofstream summary(out/"height_replay_summary.csv"),detail(out/"height_replay.csv");
    csv::write(summary,{"mode","accepted","rejected","initial_position_error_m","final_position_error_m","final_horizontal_error_m","displacement_from_seed_m","final_height_m","maximum_height_deviation_m","maximum_conditional_height_std_m","final_epsilon_ppm","baseline_max_reproduction_difference_m"});
    csv::write(detail,{"mode","time_s","latitude_deg","longitude_deg","height_m","position_error_m","horizontal_error_m","displacement_from_seed_m","conditional_height_std_m","epsilon_ppm","accepted"});
    for(const bool fixed:{false,true}){
        auto config=stationaryNoImuConfiguration(1000,25,fixed?optional<double>(279):nullopt);
        NavigationState initial;initial.time_s=observations.front().time_s;initial.position_ecef_m=seed;initial.velocity_ecef_m_s=Vector3::Zero();initial.body_to_ecef=Eigen::Quaterniond::Identity();initial.accel_bias_m_s2=Vector3::Zero();initial.gyro_bias_rad_s=Vector3::Zero();initial.barometer_bias_m=0;
        NavigationEKF ekf;ekf.initialize(initial,config);double max_height_error=0,max_height_std=0,max_reproduction=0;
        for(size_t i=0;i<observations.size();++i){const auto& o=observations[i];NavigationInputFrame f;f.time=timedEvent(*o.sample_timing);f.time.utc_synchronized=true;f.time.utc_uncertainty_s=0;f.doppler.push_back(o);ekf.step(f);
            const auto& state=ekf.getState();const auto g=ecefToGeodetic(state.position_ecef_m);const auto& p=ekf.getCovariance();const Vector3 local=ned*(state.position_ecef_m-truth);const Vector3 up=-ecefToNedRotation(g.latitude_rad,g.longitude_rad).row(2).transpose();const double height_std=sqrt(max(0.0,(up.transpose()*p.block<3,3>(Position,Position)*up)(0,0)));
            max_height_error=max(max_height_error,abs(g.height_m-279));max_height_std=max(max_height_std,height_std);
            if(!fixed)max_reproduction=max(max_reproduction,(state.position_ecef_m-ecef(number(saved[i],"latitude_deg"),number(saved[i],"longitude_deg"),number(saved[i],"ellipsoidal_height_m"))).norm());
            if(fixed&&abs(g.height_m-279)>1e-6)throw runtime_error("Height constraint failed");
            if(!NavigationEKF::covarianceValid(p))throw runtime_error("Invalid covariance");
            csv::write(detail,{fixed?"fixed_279m":"original_unconstrained",csv::number(o.time_s),csv::number(g.latitude_rad*180/earth::Pi),csv::number(g.longitude_rad*180/earth::Pi),csv::number(g.height_m),csv::number((state.position_ecef_m-truth).norm()),csv::number(local.head<2>().norm()),csv::number((state.position_ecef_m-seed).norm()),csv::number(height_std),csv::number(state.fractional_frequency_bias*1e6),ekf.getDiagnostics().last_frame.at(0).accepted?"1":"0"});}
        const auto& state=ekf.getState();const auto g=ecefToGeodetic(state.position_ecef_m);const auto& d=ekf.getDiagnostics();const Vector3 local=ned*(state.position_ecef_m-truth);
        if(!fixed&&max_reproduction>.01)throw runtime_error("Unconstrained replay changed");
        csv::write(summary,{fixed?"fixed_279m":"original_unconstrained",to_string(d.accepted_measurements),to_string(d.rejected_measurements),csv::number((seed-truth).norm()),csv::number((state.position_ecef_m-truth).norm()),csv::number(local.head<2>().norm()),csv::number((state.position_ecef_m-seed).norm()),csv::number(g.height_m),csv::number(max_height_error),csv::number(max_height_std),csv::number(state.fractional_frequency_bias*1e6),csv::number(max_reproduction)});
        cout<<(fixed?"Fixed 279m":"Unconstrained")<<" accepted="<<d.accepted_measurements<<" error="<<(state.position_ecef_m-truth).norm()<<"m height="<<setprecision(17)<<g.height_m<<"m max height error="<<max_height_error<<"m\n";
    }
    return 0;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
