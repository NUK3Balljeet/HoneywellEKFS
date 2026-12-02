// Recorded Channel-3 Doppler -> existing ESKF in explicit stationary/no-IMU mode.
// This executable makes no real-time or validated-accuracy claim.
#include "NavigationEKF.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include "DopplerModel.h"
#include "StationaryNoImu.h"
#include "StationarySettings.h"
#include "OrbitTime.h"
#include "csv.hpp"
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <string>
#include <sstream>
using namespace std;
using namespace leo;
using namespace leo::stationary;
namespace fs=std::filesystem;
namespace {
DopplerObservation observation(const csv::Row& row,double sigma) {
    auto number=[&](const string& key){return numeric(csv::get(row,key),key);};
    if(csv::get(row,"source_channel")!="3"||csv::get(row,"norad_id").empty()||csv::get(row,"candidate_id").empty())
        throw invalid_argument("Expected identified Channel-3 navigation-candidate CSV");
    DopplerObservation o;o.time_s=number("time_s");o.utc_unix_s=number("utc_unix_s");
    o.satellite_id=csv::get(row,"norad_id");o.nominal_frequency_hz=number("nominal_frequency_hz");
    o.measured_doppler_hz=number("measured_doppler_hz");
    const double rf=number("measured_rf_frequency_hz");
    if(o.time_s<0||o.nominal_frequency_hz<=0||abs(rf-o.nominal_frequency_hz-o.measured_doppler_hz)>1e-5)
        throw invalid_argument("Inconsistent RF/nominal/offset or negative reception time");
    o.satellite.satellite_id=o.satellite_id;o.satellite.utc_unix_s=o.utc_unix_s;
    o.satellite.position_m={number("ecef_x_m"),number("ecef_y_m"),number("ecef_z_m")};
    o.satellite.velocity_m_s={number("ecef_vx_m_s"),number("ecef_vy_m_s"),number("ecef_vz_m_s")};
    o.satellite.frame=CoordinateFrame::Ecef;o.satellite.valid=true;
    if(const auto stamp=sdrutc::fromRecord(row)){
        o.sample_timing=*stamp;o.utc_unix_ns=stamp->utc_ns;o.satellite.utc_unix_ns=stamp->utc_ns;
        if(abs(o.utc_unix_s-sdrutc::orbitSeconds(stamp->utc_ns))>1e-6)throw invalid_argument("Doppler UTC/precision metadata mismatch");
    }
    const double epoch=orbits::parseUtc(csv::get(row,"element_epoch_utc"));
    o.satellite.tle_epoch_utc_s=epoch;o.satellite.tle_age_s=abs(o.utc_unix_s-epoch);
    // Exact orbit/UTC and zero TX error are explicit TEST ASSUMPTIONS, not
    // validated alternatives. Original navigation_ready=0 is not rewritten.
    o.satellite.covariance=SatelliteCovariance::Zero();
    o.transmitter_offset_hz=0;o.transmitter_variance_hz2=0;o.other_independent_variance_hz2=0;
    o.sdr_standard_deviation_hz=sigma;o.association=AssociationStatus::Verified;o.valid=true;
    return o;
}
}
int main(int argc,char** argv) {
    try {
        if(argc==2&&string(argv[1])=="--help") {
            cout<<"stationary_doppler_ekf --input channel3_doppler_observations.csv --config stationary_no_imu.ini --output NEW_FOLDER\n";return 0;
        }
        map<string,string> args;
        for(int i=1;i<argc;i+=2) {
            if(i+1>=argc)throw invalid_argument("Expected --input, --config, --output pairs");
            const string key=argv[i];
            if((key!="--input"&&key!="--config"&&key!="--output")||!args.emplace(key,argv[i+1]).second)
                throw invalid_argument("Unknown/duplicate argument: "+key);
        }
        if(args.size()!=3)throw invalid_argument("Use --help for the exact command");
        const auto config=settings(args.at("--config"));
        if(transmitterCalibrationFirst(config))throw invalid_argument("Replay navigation_doppler_observations.csv with the frozen navigation_settings.ini; calibration-first mode runs in the live adapter");
        auto setting=[&](const string& key){return numeric(config.at(key),key);};
        const double lat=setting("initial_latitude_deg"),lon=setting("initial_longitude_deg");
        if(abs(lat)>90||abs(lon)>180)throw invalid_argument("Initial coordinates out of range");
        auto c=stationaryNoImuConfiguration(setting("initial_position_std_m"),setting("doppler_nis_gate"),fixedHeight(config));
        ostringstream oscillator_profile_log;
        applyOscillatorProfile(c,config,args.at("--config"),oscillator_profile_log);
        ostringstream tx_profile_log;const auto tx_table=transmitterProfile(config,args.at("--config"),tx_profile_log);
        const double sigma=setting("doppler_standard_deviation_hz");
        if(sigma<=0)throw invalid_argument("Doppler standard deviation must be positive");
        auto rows=csv::read(args.at("--input"));if(rows.empty())throw invalid_argument("No identified Channel-3 Doppler observations");
        // Offline replay may receive CSV rows in decode-availability order.
        // Order physical reception times without relabeling any timestamp.
        stable_sort(rows.begin(),rows.end(),[](const auto& a,const auto& b){
            return numeric(csv::get(a,"time_s"),"time_s")<numeric(csv::get(b,"time_s"),"time_s");
        });
        vector<DopplerObservation> observations;set<string> ids;double previous=-1,utc_origin=0;
        for(const auto& row:rows) {
            if(!ids.insert(csv::get(row,"candidate_id")).second)throw invalid_argument("Duplicate candidate_id: repeated samples are not independent observations");
            auto o=observation(row,sigma);
            if(tx_table){string status,source;if(!tx_table->apply(o,status,source))throw invalid_argument(status+": "+o.satellite_id);}
            if(observations.empty())utc_origin=o.utc_unix_s-o.time_s;
            if(o.time_s<previous||abs(o.utc_unix_s-o.time_s-utc_origin)>1e-5)
                throw invalid_argument("Doppler CSV must be chronological with one consistent UTC origin");
            previous=o.time_s;observations.push_back(move(o));
        }
        NavigationState initial;initial.time_s=observations.front().time_s;
        initial.position_ecef_m=geodeticToEcef({lat*earth::Pi/180,lon*earth::Pi/180,setting("initial_ellipsoidal_height_m")});
        initial.velocity_ecef_m_s=Vector3::Zero();initial.body_to_ecef=Eigen::Quaterniond::Identity();
        initial.accel_bias_m_s2=Vector3::Zero();initial.gyro_bias_rad_s=Vector3::Zero();initial.barometer_bias_m=0;
        // Unused attitude/bias placeholders are not sensor calibrations.
        NavigationEKF ekf;ekf.initialize(initial,c);
        const fs::path out=args.at("--output");
        if(fs::exists(out))throw invalid_argument("Output folder already exists; choose a new folder");
        fs::create_directories(out);
        ofstream positions(out/"stationary_position_estimates.csv"),innovations(out/"doppler_innovations.csv"),assumptions(out/"test_assumptions.txt");
        if(!positions||!innovations||!assumptions)throw runtime_error("Cannot create output files");
        assumptions<<"EXPERIMENTAL STATIONARY NO-IMU REPLAY; NOT VALIDATED NAVIGATION ACCURACY\n"
            <<"Receiver velocity exactly zero; no IMU/barometer/magnetic observations.\n"
            <<"Existing 19 nominal/18 error components retained; only r,epsilon,d active.\n"
            <<"Orbit/UTC assumed exact; TX policy and any fixed offset table are recorded below.\n"
            <<"Input navigation_ready flags are NOT changed; uncertainty output is conditional on assumptions.\n"
            <<"Input="<<fs::absolute(args.at("--input")).string()<<"\n";
        for(const auto& item:config)assumptions<<item.first<<'='<<item.second<<'\n';
        if(c.fixed_ellipsoidal_height_m)
            assumptions<<"Height is HARD constrained at the configured WGS84 ellipsoidal height; assumed exact for this experiment.\n";
        printRtlSdrV3Oscillator(assumptions,c);
        assumptions<<oscillator_profile_log.str();
        assumptions<<tx_profile_log.str();
        csv::write(positions,{"time_s","utc_unix_s","latitude_deg","longitude_deg","ellipsoidal_height_m",
            "ecef_x_m","ecef_y_m","ecef_z_m","sigma_x_m","sigma_y_m","sigma_z_m","epsilon","epsilon_dot_s_inv",
            "accepted_doppler","rejected_doppler","mode",
            "sigma_epsilon","sigma_epsilon_dot_s_inv","covariance_epsilon_epsilon_dot_s_inv"});
        csv::write(innovations,{"candidate_id","time_s","norad_id","measured_doppler_hz","predicted_before_hz","predicted_minus_measured_hz","nis","accepted","reason"});
        for(size_t i=0;i<observations.size();++i) {
            const auto& o=observations[i];NavigationInputFrame frame;
            frame.time.monotonic_s=o.time_s;frame.time.monotonic_valid=true;
            frame.time.utc_unix_s=o.utc_unix_s;frame.time.utc_synchronized=true;frame.time.utc_uncertainty_s=0;
            frame.time.utc_unix_ns=o.utc_unix_ns;
            // Propagate to reception time first so diagnostics use the same prior
            // as the subsequent observation. Equal-time frames are supported.
            ekf.step(frame);const double prediction=predictDoppler(ekf.getState(),o.satellite,o.nominal_frequency_hz,*o.transmitter_offset_hz).frequency_hz;
            frame.doppler.push_back(o);ekf.step(frame);
            const auto& s=ekf.getState();const auto g=ecefToGeodetic(s.position_ecef_m);const auto& p=ekf.getCovariance();
            const auto& d=ekf.getDiagnostics();const auto& last=d.last_frame.at(0);
            csv::write(innovations,{csv::get(rows[i],"candidate_id"),csv::number(o.time_s),o.satellite_id,csv::number(o.measured_doppler_hz),
                csv::number(prediction),csv::number(prediction-o.measured_doppler_hz),last.nis?csv::number(*last.nis):"",last.accepted?"1":"0",last.reason});
            csv::write(positions,{csv::number(s.time_s),csv::number(o.utc_unix_s),csv::number(g.latitude_rad*180/earth::Pi),
                csv::number(g.longitude_rad*180/earth::Pi),csv::number(g.height_m),csv::number(s.position_ecef_m.x()),csv::number(s.position_ecef_m.y()),
                csv::number(s.position_ecef_m.z()),csv::number(sqrt(p(0,0))),csv::number(sqrt(p(1,1))),csv::number(sqrt(p(2,2))),
                csv::number(s.fractional_frequency_bias),csv::number(s.fractional_frequency_drift_s_inv),to_string(d.accepted_measurements),
                to_string(d.rejected_measurements),"EXPERIMENTAL_STATIONARY_NO_IMU",
                csv::number(sqrt(p(FrequencyBias,FrequencyBias))),csv::number(sqrt(p(FrequencyDrift,FrequencyDrift))),
                csv::number(p(FrequencyBias,FrequencyDrift))});
        }
        const auto& d=ekf.getDiagnostics();const auto g=ecefToGeodetic(ekf.getState().position_ecef_m);
        cout<<"EXPERIMENTAL fixed receiver; no IMU. Orbit/UTC/TX simplifications are in test_assumptions.txt\n"
            <<"Accepted Doppler="<<d.accepted_measurements<<" rejected="<<d.rejected_measurements<<'\n'
            <<setprecision(17)<<"Final latitude_deg="<<g.latitude_rad*180/earth::Pi<<" longitude_deg="<<g.longitude_rad*180/earth::Pi
            <<" ellipsoidal_height_m="<<g.height_m<<"\nOutput="<<fs::absolute(out).string()<<'\n';
        if(!assumptions)throw runtime_error("Assumption report write failed");
        if(d.accepted_measurements==0)throw runtime_error("No Doppler accepted; output is only the initial position, not a solution");
        return 0;
    }catch(const exception& e){cerr<<"Stationary test failed: "<<e.what()<<'\n';return 1;}
}
