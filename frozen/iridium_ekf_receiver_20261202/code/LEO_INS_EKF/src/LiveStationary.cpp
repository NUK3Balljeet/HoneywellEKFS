#include "LiveStationary.h"
#include "StationaryNoImu.h"
#include "StationarySettings.h"
#include "KnownPositionTransmitterCalibration.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include "TimedDoppler.h"
#include "DopplerModel.h"
#include "OrbitTime.h"
#include "packet_stream.hpp"
#include <iostream>
#include <chrono>
#include <sstream>
using namespace std;
using namespace leo;
using namespace leo::orbits;
namespace fs=std::filesystem;
namespace {
// Preserve the duration even if a stage throws. This is a diagnostic clock,
// separate from the acquisition/sample UTC clocks used by the navigation code.
template<class Action> void timeStage(double& elapsed,Action action){
    const auto start=chrono::steady_clock::now();
    try{action();}catch(...){elapsed=chrono::duration<double>(chrono::steady_clock::now()-start).count();throw;}
    elapsed=chrono::duration<double>(chrono::steady_clock::now()-start).count();
}
}
namespace {
vector<string> observationColumns(){
    vector<string> names={"candidate_id","source_channel","norad_id","time_s","utc_unix_s","nominal_frequency_hz",
        "measured_rf_frequency_hz","measured_doppler_hz","ecef_x_m","ecef_y_m","ecef_z_m","ecef_vx_m_s","ecef_vy_m_s","ecef_vz_m_s","element_epoch_utc","navigation_ready"};
    for(const auto& name:sdrutc::columns())if(find(names.begin(),names.end(),name)==names.end())names.push_back(name);
    return names;
}
}
struct LiveStationaryEstimator::Implementation {
    OrbitCatalog catalog;
    AssociationTable identities;
    Channel3Tracker tracker;
    FrameOptions frames;
    NavigationEKF filter;
    NavigationState seed;
    EKFConfiguration config;
    optional<sdrutc::Model> model;
    bool initialized=false;
    optional<double> last_update_time;
    double sigma=0;
    size_t packets=0,pass=0,updates=0;
    ofstream positions,innovations,seeds,measurements,assumptions;
    ofstream observations,navigation_observations,tx_diagnostics,calibration_evidence;
    vector<string> observation_columns=observationColumns();
    optional<TransmitterCalibration> tx_table;
    optional<KnownPositionTransmitterCalibration> calibration;
    optional<KnownPositionTransmitterCalibration> additional_calibration;
    bool add_satellites=false;
    optional<uint64_t> calibration_last_sample;
    optional<uint64_t> navigation_last_sample;
    ofstream additional_evidence,additional_validation;
    map<string,string> run_settings;
    fs::path output_folder;
    string navigation_wait_reason;
    Implementation(const fs::path& ini,const fs::path& folder,const fs::path& out) {
        const auto settings=stationary::settings(ini.string());
        run_settings=settings;output_folder=out;
        add_satellites=settings.count("tx_calibration_add_satellites")&&settings.at("tx_calibration_add_satellites")=="true";
        auto value=[&](const string& key){return stationary::numeric(settings.at(key),key);};
        MatchOptions identity_options;
        if(settings.count("ira_position_confirmations"))identity_options.confirmations_required=static_cast<unsigned>(value("ira_position_confirmations"));
        identities=AssociationTable(identity_options);
        const double lat=value("initial_latitude_deg"),lon=value("initial_longitude_deg");
        if(abs(lat)>90||abs(lon)>180)throw invalid_argument("Initial coordinates out of range");
        sigma=value("doppler_standard_deviation_hz");if(sigma<=0)throw invalid_argument("Positive Doppler sigma required");
        config=stationaryNoImuConfiguration(value("initial_position_std_m"),value("doppler_nis_gate"),stationary::fixedHeight(settings));
        ostringstream oscillator_profile_log;
        stationary::applyOscillatorProfile(config,settings,ini,oscillator_profile_log);
        ostringstream tx_profile_log;
        if(stationary::transmitterCalibrationFirst(settings)){
            KnownPositionTxPolicy policy;
            double clat=value("calibration_latitude_deg"),clon=value("calibration_longitude_deg");
            if(abs(clat)>90||abs(clon)>180)throw invalid_argument("Calibration reference coordinates out of range");
            policy.reference_ecef_m=geodeticToEcef({clat*earth::Pi/180,clon*earth::Pi/180,value("calibration_ellipsoidal_height_m")});
            policy.epsilon0=*config.initial_fractional_frequency_bias;policy.drift0=*config.initial_fractional_frequency_drift_s_inv;
            auto setting=[&](const string& key,double fallback){return settings.count(key)?value(key):fallback;};
            auto count=[&](const string& key,double fallback,double lower,double upper){double v=setting(key,fallback);if(floor(v)!=v||v<lower||v>upper)throw invalid_argument("Invalid "+key);return static_cast<size_t>(v);};
            policy.minimum_points=count("tx_calibration_min_points",30,10,4096);
            policy.minimum_satellites=count("tx_calibration_min_satellites",2,2,128);
            policy.minimum_span_s=setting("tx_calibration_min_span_s",30);
            policy.maximum_holdout_rms_hz=setting("tx_calibration_max_residual_hz",sigma);
            policy.validity_s=setting("tx_calibration_validity_s",600);calibration.emplace(policy);
            tx_profile_log<<"TX policy=KNOWN_POSITION_CALIBRATION_THEN_BLIND_NAVIGATION; conditional effective offsets, NOT isolated transmitter oscillator bias.\n"
                <<"Calibration reference is operator-declared exact FOR TEST and is never an EKF position observation.\n"
                <<"Receiver reference epsilon(t)=epsilon0+d0*t, anchored at this capture's sample zero; no wall-time extrapolation.\n"
                <<"Rolling window=120s, max4096 points/satellite, 70% training then later holdout, 10ms/sample-span separation.\n"
                <<"Freeze requires recent qualifying tracks; no calibration samples are reused for navigation.\n"
                <<"Frozen offset coefficients are treated exact FOR TEST; parameter error remains correlated and unmodeled.\n";
            if(add_satellites)tx_profile_log<<"Additional satellites may qualify at the SAME stationary known site after startup; existing corrections never refit. Calibration and navigation IQ remain disjoint.\n";
            cout<<"CALIBRATION FIRST: remain at the configured known site; waiting for "<<policy.minimum_satellites
                <<" satellite tracks with independent later validation. No position estimate yet.\n";
        }else tx_table=stationary::transmitterProfile(settings,ini,tx_profile_log);
        seed.time_s=0;seed.position_ecef_m=geodeticToEcef({lat*earth::Pi/180,lon*earth::Pi/180,value("initial_ellipsoidal_height_m")});
        seed.velocity_ecef_m_s=Vector3::Zero();seed.body_to_ecef=Eigen::Quaterniond::Identity();
        seed.accel_bias_m_s2=Vector3::Zero();seed.gyro_bias_rad_s=Vector3::Zero();seed.barometer_bias_m=0;
        seed.fractional_frequency_bias=*config.initial_fractional_frequency_bias;
        seed.fractional_frequency_drift_s_inv=*config.initial_fractional_frequency_drift_s_inv;
        const auto selected=newestElementFile(folder);catalog=OrbitCatalog::load(selected.path);frames.approximate=true;
        positions.open(out/"stationary_position_estimates.csv");innovations.open(out/"doppler_innovations.csv");
        seeds.open(out/"ira_seed_events.csv");measurements.open(out/"channel3_measurements.csv");assumptions.open(out/"test_assumptions.txt");
        observations.open(out/"channel3_doppler_observations.csv");navigation_observations.open(out/"navigation_doppler_observations.csv");
        tx_diagnostics.open(out/"transmitter_residual_diagnostics.csv");calibration_evidence.open(out/"transmitter_calibration_observations.csv");
        if(!positions||!innovations||!seeds||!measurements||!assumptions||!observations||!navigation_observations||!tx_diagnostics||!calibration_evidence)throw runtime_error("Cannot create live navigation outputs");
        csv::write(observations,observation_columns);csv::write(navigation_observations,observation_columns);
        csv::write(tx_diagnostics,{"candidate_id","time_s","utc_ns","norad_id","geometry_hz_at_prior_position","receiver_term_hz_at_prior","apparent_tx_plus_model_residual_hz",
            "applied_offset_hz","independent_tx_residual_std_hz","tx_status","calibration_id","classification"});
        csv::write(calibration_evidence,{"candidate_id","time_s","utc_ns","norad_id","apparent_effective_offset_hz","classification","training_points","holdout_points","training_rms_hz","holdout_rms_hz","status"});
        if(add_satellites){
            additional_evidence.open(out/"additional_transmitter_calibration_observations.csv");
            additional_validation.open(out/"additional_transmitter_calibration_validation.csv");
            if(!additional_evidence||!additional_validation)throw runtime_error("Cannot create additional-satellite calibration evidence");
            csv::write(additional_evidence,{"candidate_id","time_s","utc_ns","norad_id","apparent_effective_offset_hz","classification","training_points","holdout_points","training_rms_hz","holdout_rms_hz","status"});
            csv::write(additional_validation,{"norad_id","training_points","holdout_points","offset_hz","training_rms_hz","holdout_rms_hz","holdout_mean_hz","train_start_s","train_end_s","holdout_start_s","holdout_end_s","status","added_time_s","last_calibration_sample"});
        }
        csv::write(positions,{"time_s","utc_ns","latitude_deg","longitude_deg","ellipsoidal_height_m","sigma_x_m","sigma_y_m","sigma_z_m",
            "epsilon","epsilon_dot_s_inv","accepted_doppler","rejected_doppler","mode",
            "sigma_epsilon","sigma_epsilon_dot_s_inv","covariance_epsilon_epsilon_dot_s_inv"});
        csv::write(innovations,{"candidate_id","time_s","utc_ns","norad_id","measured_doppler_hz","predicted_minus_measured_hz","nis","accepted","reason"});
        csv::write(seeds,{"demod_id","time_s","available_s","decoded_satellite_id","nearest_norad_id","distance_m","position_match_status","norad_status","seed_status"});
        csv::write(measurements,{"candidate_id","time_s","available_s","rf_frequency_hz","quality_flag","association_status","decoded_satellite_id",
            "norad_id","norad_status","radio_confirmed","association_residual_hz","association_gate_hz","track_id","track_point_index","ekf_status"});
        assumptions<<"EXPERIMENTAL LIVE STATIONARY NO-IMU; NOT VALIDATED POSITION ACCURACY\n"
            <<"Receiver must remain stationary. Existing 19 nominal/18 error components retained.\n"
            <<"Orbit and software UTC assumed exact for test; TX policy is recorded below.\n"
            <<"Approximate EOP (UT1=UTC, zero polar motion/LOD); newest dated TLE selected once per run.\n"
            <<"No validated clock/RF calibration or position-observability guarantee implied.\n"
            <<"Identity requires "<<identity_options.confirmations_required<<" eligible spacecraft-position packet(s) and causal Channel 3 confirmation.\n"
            <<"A one-packet identity policy removes independent repeat-position confirmation; header, geometry, ambiguity and radio-continuity gates still apply.\n"
            <<"IRA frequency anchor uses original decoder integer-Hz estimate; Channel 3 uses PASS phase regression.\n"
            <<"selected_tle="<<fs::absolute(selected.path).string()<<'\n';
        for(const auto& [key,v]:settings)assumptions<<key<<'='<<v<<'\n';
        if(config.fixed_ellipsoidal_height_m) {
            assumptions<<"Height is HARD constrained at the configured WGS84 ellipsoidal height; assumed exact for this experiment.\n"
                <<"No barometer/IMU measurements are fabricated. Horizontal position remains estimated.\n";
            cout<<"Stationary WGS84 ellipsoidal height FIXED at "<<*config.fixed_ellipsoidal_height_m<<" m (experimental exact-height assumption).\n";
        }
        printRtlSdrV3Oscillator(assumptions,config);
        assumptions<<oscillator_profile_log.str();
        assumptions<<tx_profile_log.str();
    }
    void writeObservation(ostream& out,const DopplerObservation& o,const Channel3Decision& d,const sdrutc::Stamp& stamp){
        auto row=sdrutc::record(model,stamp.interval,d.measurement.candidate_id,"phase_regression",d.measurement.frequency_hz,d.measurement.quality_flag);
        if(sdrutc::integer(row.at("measurement_utc_ns"))!=stamp.utc_ns)throw runtime_error("Observation export changed the original sample UTC");
        row["source_channel"]="3";row["norad_id"]=o.satellite_id;row["time_s"]=csv::number(o.time_s);row["utc_unix_s"]=csv::number(o.utc_unix_s);
        row["nominal_frequency_hz"]=csv::number(o.nominal_frequency_hz);row["measured_rf_frequency_hz"]=csv::number(d.measurement.frequency_hz);row["measured_doppler_hz"]=csv::number(o.measured_doppler_hz);
        row["ecef_x_m"]=csv::number(o.satellite.position_m.x());row["ecef_y_m"]=csv::number(o.satellite.position_m.y());row["ecef_z_m"]=csv::number(o.satellite.position_m.z());
        row["ecef_vx_m_s"]=csv::number(o.satellite.velocity_m_s.x());row["ecef_vy_m_s"]=csv::number(o.satellite.velocity_m_s.y());row["ecef_vz_m_s"]=csv::number(o.satellite.velocity_m_s.z());
        row["element_epoch_utc"]=o.satellite.tle_epoch_utc_s?orbits::formatUtc(*o.satellite.tle_epoch_utc_s):"";row["navigation_ready"]="0";
        vector<string> fields;for(const auto& name:observation_columns)fields.push_back(csv::get(row,name));csv::write(out,fields);
    }
    void freezeCalibration(const sdrutc::Stamp& stamp){
        tx_table=calibration->table();tx_table->save(output_folder/"transmitter_calibration.csv");
        if(add_satellites)additional_calibration.emplace(calibration->pendingAdditional());
        ofstream checks(output_folder/"transmitter_calibration_validation.csv");
        csv::write(checks,{"norad_id","training_points","holdout_points","offset_hz","training_rms_hz","holdout_rms_hz","holdout_mean_hz","train_start_s","train_end_s","holdout_start_s","holdout_end_s","status"});
        for(const auto& c:calibration->checks(static_cast<double>(stamp.relative_s)))csv::write(checks,{c.norad_id,to_string(c.training_points),to_string(c.holdout_points),csv::number(c.offset_hz),csv::number(c.training_rms_hz),csv::number(c.holdout_rms_hz),csv::number(c.holdout_mean_hz),csv::number(c.train_start_s),csv::number(c.train_end_s),csv::number(c.holdout_start_s),csv::number(c.holdout_end_s),c.status});
        if(!checks)throw runtime_error("Cannot write calibration validation evidence");
        assumptions<<"CALIBRATION_FROZEN sample_utc_ns="<<stamp.utc_ns<<" relative_s="<<csv::number(static_cast<double>(stamp.relative_s))
            <<" last_calibration_sample="<<*calibration_last_sample<<'\n';
        cout<<"CALIBRATION FROZEN: effective satellite corrections saved; starting BLIND navigation on new measurements from your configured initial guess.\n";
    }
    string calibrateAdditional(const DopplerObservation& o,const Channel3Decision& d,const sdrutc::Stamp& stamp){
        const auto guard=static_cast<uint64_t>(ceil(.01L*model->sample_rate));
        // Reserve independent raw evidence in BOTH directions while existing
        // satellites continue navigating. A rejected EKF input still counts as
        // navigation evidence and is not subsequently used for calibration.
        if(navigation_last_sample&&stamp.interval.first<=*navigation_last_sample+guard)
            return "ADDITIONAL_CALIBRATION_IQ_OVERLAPS_NAVIGATION";
        if(!additional_calibration->observe(o,d.measurement.candidate_id))return "REJECTED_DUPLICATE_OR_OLD_CALIBRATION_OBSERVATION";
        calibration_last_sample=max(*calibration_last_sample,stamp.interval.last());
        for(const auto& c:additional_calibration->checks(o.time_s))if(c.norad_id==d.norad_id){
            csv::write(additional_evidence,{d.measurement.candidate_id,csv::number(o.time_s),to_string(stamp.utc_ns),d.norad_id,
                csv::number(additional_calibration->apparentOffset(o)),"ADDITIONAL_KNOWN_POSITION_EFFECTIVE_OFFSET_NOT_ISOLATED_TX_BIAS",
                to_string(c.training_points),to_string(c.holdout_points),csv::number(c.training_rms_hz),csv::number(c.holdout_rms_hz),c.status});
            if(c.status!="QUALIFIED_EFFECTIVE_OFFSET_FOR_TEST")return "CALIBRATING_ADDITIONAL_SATELLITE_NO_NAVIGATION_REUSE";
            TransmitterCalibrationEntry e;e.norad_id=d.norad_id;e.nominal_hz=o.nominal_frequency_hz;e.offset_hz=c.offset_hz;
            e.from_utc_s=o.utc_unix_s;e.until_utc_s=e.from_utc_s+additional_calibration->policy().validity_s;
            e.calibration_id="ADDITIONAL_KNOWN_POSITION_EFFECTIVE_OFFSET_NOT_ISOLATED_TX_BIAS";
            tx_table->addFixedForTest(e,output_folder/"transmitter_calibration.csv");
            csv::write(additional_validation,{c.norad_id,to_string(c.training_points),to_string(c.holdout_points),csv::number(c.offset_hz),
                csv::number(c.training_rms_hz),csv::number(c.holdout_rms_hz),csv::number(c.holdout_mean_hz),csv::number(c.train_start_s),
                csv::number(c.train_end_s),csv::number(c.holdout_start_s),csv::number(c.holdout_end_s),c.status,csv::number(o.time_s),to_string(*calibration_last_sample)});
            additional_evidence.flush();additional_validation.flush();
            if(!additional_evidence||!additional_validation)throw runtime_error("Additional-satellite calibration evidence write failed");
            assumptions<<"ADDITIONAL_SATELLITE_CALIBRATION_FROZEN norad="<<e.norad_id<<" time_s="<<csv::number(o.time_s)
                <<" last_calibration_sample="<<*calibration_last_sample<<" calibrated_satellites="<<tx_table->size()<<"; same known-site reference; no EKF residual fit.\n";
            cout<<"ADDITIONAL SATELLITE CALIBRATED norad="<<e.norad_id<<" calibrated_satellites="<<tx_table->size()<<"; using only new independent observations.\n";
            return "ADDITIONAL_CALIBRATION_FROZEN_WAITING_FOR_NEW_OBSERVATIONS";
        }
        throw logic_error("Additional calibration check missing");
    }
    void saveNavigationStartup(double time_s){
        if(!calibration)return;
        // Match the calibration receiver reference within THIS capture only.
        // The position seed stays at the operator's offset initial guess.
        config.initial_fractional_frequency_bias=calibration->receiverEpsilon(time_s);
        seed.fractional_frequency_bias=*config.initial_fractional_frequency_bias;
        ofstream profile(output_folder/"navigation_oscillator_profile.ini");profile<<setprecision(17)
            <<"calibration_id=CAPTURE_RELATIVE_HF_PRIOR_AT_NAVIGATION_START\nstatus=PROVISIONAL_HF_TO_LBAND_OPERATOR_ASSUMPTION\n"
            <<"source_capture="<<model->capture_id<<"\ninitialization_policy=FIRST_EKF_INITIALIZATION_NO_WALL_TIME_EXTRAPOLATION\n"
            <<"generator_accuracy_verified=false\nhf_to_rf_transfer_verified=false\nsystematic_uncertainty_bounded=false\n"
            <<"epsilon0="<<*config.initial_fractional_frequency_bias<<"\ndrift0_s_inv="<<*config.initial_fractional_frequency_drift_s_inv
            <<"\nvariance_epsilon="<<(config.initial_covariance?(*config.initial_covariance)(FrequencyBias,FrequencyBias):pow(*config.initial_error_std[FrequencyBias],2))
            <<"\nvariance_drift="<<(config.initial_covariance?(*config.initial_covariance)(FrequencyDrift,FrequencyDrift):pow(*config.initial_error_std[FrequencyDrift],2))
            <<"\ncovariance_epsilon_drift="<<(config.initial_covariance?(*config.initial_covariance)(FrequencyBias,FrequencyDrift):0)
            <<"\nq_epsilon_1_s="<<*config.noise.frequency_psd<<"\nq_drift_1_s3="<<*config.noise.frequency_drift_psd<<'\n';
        auto settings=run_settings;
        for(auto it=settings.begin();it!=settings.end();)if(it->first=="transmitter_calibration_first"||it->first=="ira_position_confirmations"||it->first.rfind("calibration_",0)==0||it->first.rfind("tx_calibration_",0)==0||it->first=="assume_calibration_position_exact_for_test")it=settings.erase(it);else ++it;
        settings["oscillator_calibration_file"]="navigation_oscillator_profile.ini";settings["transmitter_calibration_file"]="transmitter_calibration.csv";settings["assume_zero_transmitter_error_for_test"]="false";
        ofstream ini(output_folder/"navigation_settings.ini");for(const auto& [key,value]:settings)ini<<key<<'='<<value<<'\n';
        if(!profile||!ini)throw runtime_error("Cannot save frozen navigation startup");
        assumptions<<"NAVIGATION_START time_s="<<csv::number(time_s)<<"; reference position is not used in the EKF.\n";
        printRtlSdrV3Oscillator(assumptions,config);
    }
    string update(const Channel3Decision& d,const sdrutc::Stamp& stamp) {
        if(!d.accepted||!d.radio_confirmed||d.norad_status!="confirmed")return "WAITING_FOR_CONFIRMED_IDENTITY_AND_CONTINUITY";
        if(initialized&&d.measurement.time_s<filter.getState().time_s)return "REJECTED_OLD_RECEPTION_TIME";
        auto o=timedDoppler(stamp,d.measurement.frequency_hz,Channel3NominalHz,d.norad_id,true,[&](int64_t ns){
            auto sat=temeToEcef(catalog.teme(d.norad_id,sdrutc::orbitSeconds(ns)),frames);
            sat.utc_unix_ns=ns;sat.covariance=SatelliteCovariance::Zero();return sat;
        });
        // Same explicit experimental uncertainty policy as stationary replay.
        o.sdr_standard_deviation_hz=sigma;o.transmitter_offset_hz=0;
        o.transmitter_variance_hz2=0;o.other_independent_variance_hz2=0;
        writeObservation(observations,o,d,stamp);
        if(calibration&&!calibration->frozen()){
            if(!calibration->observe(o,d.measurement.candidate_id))return "REJECTED_DUPLICATE_OR_OLD_CALIBRATION_OBSERVATION";
            calibration_last_sample=calibration_last_sample?max(*calibration_last_sample,stamp.interval.last()):stamp.interval.last();
            for(const auto& c:calibration->checks(o.time_s))if(c.norad_id==d.norad_id)
                csv::write(calibration_evidence,{d.measurement.candidate_id,csv::number(o.time_s),to_string(stamp.utc_ns),d.norad_id,csv::number(calibration->apparentOffset(o)),"KNOWN_POSITION_EFFECTIVE_OFFSET_NOT_ISOLATED_TX_BIAS",to_string(c.training_points),to_string(c.holdout_points),csv::number(c.training_rms_hz),csv::number(c.holdout_rms_hz),c.status});
            if(calibration->tryFreeze(o.time_s)){freezeCalibration(stamp);return "CALIBRATION_FROZEN_WAITING_FOR_NEW_OBSERVATIONS";}
            return "CALIBRATING_EFFECTIVE_SATELLITE_OFFSETS_NO_POSITION_ESTIMATE";
        }
        if(additional_calibration&&!tx_table->contains(o.satellite_id,o.nominal_frequency_hz)&&o.time_s>calibration->cutoff())
            return calibrateAdditional(o,d,stamp);
        if(calibration&&(o.time_s<=calibration->cutoff()||
            stamp.interval.first<=*calibration_last_sample+static_cast<uint64_t>(ceil(.01L*model->sample_rate))))
            return "CALIBRATION_SAMPLES_NOT_REUSED_FOR_NAVIGATION";
        string tx_status="ASSUMED_ZERO_FOR_TEST_NOT_MEASURED",tx_source;
        if(tx_table&&!tx_table->apply(o,tx_status,tx_source)){navigation_wait_reason=tx_status;return tx_status;}
        navigation_wait_reason.clear();
        navigation_last_sample=navigation_last_sample?max(*navigation_last_sample,stamp.interval.last()):stamp.interval.last();
        writeObservation(navigation_observations,o,d,stamp);
        if(!initialized){saveNavigationStartup(o.time_s);seed.time_s=o.time_s;filter.initialize(seed,config);initialized=true;}
        NavigationInputFrame frame;frame.time=timedEvent(stamp);
        frame.time.utc_synchronized=true;frame.time.utc_uncertainty_s=0;frame.doppler.push_back(o);
        NavigationInputFrame prior;prior.time=frame.time;filter.step(prior);
        const auto uncorrected=predictDoppler(filter.getState(),o.satellite,o.nominal_frequency_hz,0);
        const double residual=uncorrected.frequency_hz+*o.transmitter_offset_hz-o.measured_doppler_hz;
        const double receiver_term=o.nominal_frequency_hz*filter.getState().fractional_frequency_bias;
        csv::write(tx_diagnostics,{d.measurement.candidate_id,csv::number(o.time_s),to_string(stamp.utc_ns),d.norad_id,
            csv::number(uncorrected.frequency_hz-receiver_term),csv::number(receiver_term),csv::number(o.measured_doppler_hz-uncorrected.frequency_hz),
            csv::number(*o.transmitter_offset_hz),csv::number(sqrt(*o.transmitter_variance_hz2)),tx_status,tx_source,"APPARENT_TX_PLUS_POSITION_RECEIVER_ORBIT_TIMING_ERROR_NOT_A_TX_ESTIMATE"});
        filter.step(frame);
        const auto& diagnostics=filter.getDiagnostics();const auto& last=diagnostics.last_frame.at(0);
        const auto& s=filter.getState();const auto& covariance=filter.getCovariance();const auto g=ecefToGeodetic(s.position_ecef_m);
        csv::write(innovations,{d.measurement.candidate_id,csv::number(o.time_s),to_string(stamp.utc_ns),d.norad_id,
            csv::number(o.measured_doppler_hz),csv::number(residual),last.nis?csv::number(*last.nis):"",last.accepted?"1":"0",last.reason});
        if(last.accepted){++updates;last_update_time=o.time_s;}
        csv::write(positions,{csv::number(s.time_s),to_string(stamp.utc_ns),csv::number(g.latitude_rad*180/earth::Pi),csv::number(g.longitude_rad*180/earth::Pi),
            csv::number(g.height_m),csv::number(sqrt(covariance(0,0))),csv::number(sqrt(covariance(1,1))),csv::number(sqrt(covariance(2,2))),
            csv::number(s.fractional_frequency_bias),csv::number(s.fractional_frequency_drift_s_inv),to_string(diagnostics.accepted_measurements),
            to_string(diagnostics.rejected_measurements),updates?"EXPERIMENTAL_STATIONARY_ESTIMATE":"PRIOR_ONLY_NO_ACCEPTED_DOPPLER",
            csv::number(sqrt(covariance(FrequencyBias,FrequencyBias))),csv::number(sqrt(covariance(FrequencyDrift,FrequencyDrift))),
            csv::number(covariance(FrequencyBias,FrequencyDrift))});
        if(last.accepted)cout<<setprecision(10)<<"POSITION sample_utc="<<sdrutc::iso(stamp.utc_ns)
            <<" lat="<<g.latitude_rad*180/earth::Pi<<" lon="<<g.longitude_rad*180/earth::Pi<<" height_m="<<g.height_m
            <<" accepted="<<updates<<" [EXPERIMENTAL, NOT ACCURACY VALIDATED]\n";
        return last.accepted?"DOPPLER_ACCEPTED":last.reason;
    }
};
LiveStationaryEstimator::LiveStationaryEstimator(const fs::path& settings,const fs::path& tle,const fs::path& out):p(make_unique<Implementation>(settings,tle,out)){}
LiveStationaryEstimator::~LiveStationaryEstimator()=default;
void LiveStationaryEstimator::setModel(const sdrutc::Model& model){if(p->model)throw invalid_argument("Cannot change live timing segment");p->model=model;}
void LiveStationaryEstimator::ira(const csv::Row& row,double available) {
    if(!p->model)throw runtime_error("Live navigation requires this capture's UTC anchor");
    ++p->packets;
    // Decoder time is a correlated unique-word position, referenced to original
    // sample zero. Convert that coordinate through the SAME UTC model as phase.
    const long double n=stationary::numeric(csv::get(row,"time_ms"),"IRA time_ms")*p->model->sample_rate/1000;
    if(n<0||n>numeric_limits<uint64_t>::max()-2)throw invalid_argument("IRA sample coordinate out of range");
    auto interval=sdrutc::window(static_cast<uint64_t>(floor(n)),2);interval.effective_sample=n;interval.method="correlated_unique_word_sample_coordinate";
    const auto stamp=sdrutc::stamp(*p->model,interval);
    DecodedPosition position;position.utc_s=sdrutc::orbitSeconds(stamp.utc_ns);position.decoded_id=csv::get(row,"satellite_id");
    position.position_type=csv::get(row,"position_type");position.review_status=csv::get(row,"review_status");
    position.header_usable=csv::get(row,"header_id_usable")=="1";
    position.ecef_m=1000*Vector3(csv::numeric(row,"ecef_x_km"),csv::numeric(row,"ecef_y_km"),csv::numeric(row,"ecef_z_km"));
    const auto match=matchPosition(position,p->catalog,p->frames,{});p->identities.observe(match);
    IraFrequencySeed seed;seed.packet_id=csv::get(row,"demod_id");seed.decoded_id=position.decoded_id;
    seed.time_s=static_cast<double>(stamp.relative_s);seed.available_s=available;
    seed.frequency_hz=stationary::numeric(csv::get(row,"frequency_hz"),"IRA frequency_hz");
    seed.header_usable=position.header_usable;seed.spacecraft_position=position.position_type=="spacecraft_position"&&position.ecef_m.norm()>6500000&&position.ecef_m.norm()<10000000;
    const auto found=p->identities.entries().find(seed.decoded_id);
    if(found!=p->identities.entries().end()){seed.norad_id=found->second.norad_id;seed.norad_status=found->second.status;}
    const auto result=p->tracker.seed(seed);
    csv::write(p->seeds,{seed.packet_id,csv::number(seed.time_s),csv::number(available),seed.decoded_id,match.nearest_norad,
        csv::number(match.distance_m),match.status,seed.norad_status,result.status});
}
void LiveStationaryEstimator::frequencies(vector<LiveFrequencyPoint> points,double available) {
    stable_sort(points.begin(),points.end(),[](const auto& a,const auto& b){return a.measurement.time_s<b.measurement.time_s;});
    for(size_t first=0;first<points.size();) {
        size_t end=first+1;while(end<points.size()&&points[end].measurement.time_s-points[first].measurement.time_s<=.002)++end;
        vector<Channel3Measurement> batch;for(size_t i=first;i<end;++i){batch.push_back(points[i].measurement);if(batch.back().quality_pass)++p->pass;}
        const auto decisions=p->tracker.process(batch,available);
        vector<size_t> order;for(size_t i=0;i<decisions.size();++i)order.push_back(i);
        // Reserve a new satellite's calibration evidence first in a simultaneous
        // batch, so ongoing navigation cannot starve its enrollment forever.
        // Navigation observations retain their original relative time order.
        if(p->additional_calibration){auto pending=[&](size_t i){const auto& d=decisions[i];return d.accepted&&d.radio_confirmed&&d.norad_status=="confirmed"&&!p->tx_table->contains(d.norad_id,Channel3NominalHz);};
            stable_sort(order.begin(),order.end(),[&](size_t a,size_t b){return pending(a)>pending(b);});}
        for(size_t i:order){const auto& d=decisions[i];
            const string status=p->update(d,points[first+i].timing);
            csv::write(p->measurements,{d.measurement.candidate_id,csv::number(d.measurement.time_s),csv::number(available),
                csv::number(d.measurement.frequency_hz),d.measurement.quality_flag,d.status,d.decoded_id,d.norad_id,d.norad_status,d.radio_confirmed?"1":"0",
                csv::number(d.residual_hz),csv::number(d.gate_hz),d.accepted?to_string(d.track_id):"",d.accepted?to_string(d.track_point_index):"",status});
        }first=end;
    }
}
void LiveStationaryEstimator::flush(){for(auto* s:{&p->positions,&p->innovations,&p->seeds,&p->measurements,&p->assumptions,&p->observations,&p->navigation_observations,&p->tx_diagnostics,&p->calibration_evidence}){s->flush();if(!*s)throw runtime_error("Live output write failed");}
    if(p->add_satellites)for(auto* s:{&p->additional_evidence,&p->additional_validation}){s->flush();if(!*s)throw runtime_error("Additional calibration write failed");}}
string LiveStationaryEstimator::status()const {
    size_t confirmed=0;for(const auto& [id,entry]:p->identities.entries())if(entry.status=="confirmed")++confirmed;
    string mode=p->updates?"ESTIMATING":"WAITING_FOR_USABLE_DOPPLER";
    if(!p->navigation_wait_reason.empty())mode="WAITING_FOR_CALIBRATED_SATELLITE "+p->navigation_wait_reason;
    if(p->calibration&&!p->calibration->frozen()){
        size_t qualified=0;double latest=0;for(const auto& c:p->calibration->checks(0))latest=max(latest,c.last_time_s);
        for(const auto& c:p->calibration->checks(latest))if(c.status=="QUALIFIED_EFFECTIVE_OFFSET_FOR_TEST")++qualified;
        mode="CALIBRATING_EFFECTIVE_OFFSETS qualified="+to_string(qualified)+"/"+to_string(p->calibration->policy().minimum_satellites);
    }
    if(p->additional_calibration){
        size_t pending=0;for(const auto& c:p->additional_calibration->checks(0))if(!p->tx_table->contains(c.norad_id,Channel3NominalHz))++pending;
        mode+=" calibrated_satellites="+to_string(p->tx_table->size())+" additional_pending="+to_string(pending);
    }
    return mode+" IRA="+to_string(p->packets)+" NORAD_confirmed="+to_string(confirmed)+" PASS="+to_string(p->pass)+" Doppler_accepted="+to_string(p->updates);
}
size_t LiveStationaryEstimator::accepted()const{return p->updates;}
optional<double> LiveStationaryEstimator::estimateTime()const{return p->last_update_time;}
const NavigationState& LiveStationaryEstimator::state()const{if(!p->updates)throw logic_error("No Doppler-based position yet");return p->filter.getState();}

struct LiveRadioPipeline::Implementation {
    LiveStationaryEstimator navigation;
    function<double()> available;
    ofstream frequencies;
    vector<LiveFrequencyPoint> pending;
    precise::Config config;
    frequency_timing::Live scanner;
    PacketStream packets;
    LiveBlockTiming last_timing;
    bool anchored=false;
    Implementation(double fs,double center,const fs::path& settings,const fs::path& tle,const fs::path& out,function<double()> clock,double limit):
        navigation(settings,tle,out),available(move(clock)),frequencies(out/"frequency_measurements_utc.csv"),
        config([&]{auto c=frequency_timing::liveConfig(fs,center);if(!isfinite(limit)||limit<0)throw invalid_argument("Invalid frequency disagreement limit");c.max_estimator_difference_hz=limit;return c;}()),
        scanner(config,frequencies,[this](const auto& candidate,const auto& analysis,const auto& stamp){
            LiveFrequencyPoint point;point.timing=stamp;auto& m=point.measurement;
            m.candidate_id=to_string(candidate.id);m.time_s=static_cast<double>(stamp.relative_s);m.available_s=available();
            m.frequency_hz=config.center_hz+analysis.tone.phase_offset_hz;m.snr_db=analysis.channel_snr_db;
            m.quality_flag=analysis.reason;m.quality_pass=analysis.reason=="PASS_TONE_COHERENCE";pending.push_back(move(point));
        }),packets(out,fs,center,[this](const auto& row){navigation.ira(row,available());}) {
        if(!frequencies)throw runtime_error("Cannot create live frequency CSV");
    }
    void deliver(){if(!pending.empty()){navigation.frequencies(move(pending),available());pending.clear();}}
};
LiveRadioPipeline::LiveRadioPipeline(double fs,double center,const fs::path& ini,const fs::path& tle,const fs::path& out,function<double()> clock,double limit):
    p(make_unique<Implementation>(fs,center,ini,tle,out,move(clock),limit)){}
LiveRadioPipeline::~LiveRadioPipeline()=default;
void LiveRadioPipeline::setModel(const sdrutc::Model& model){p->navigation.setModel(model);p->scanner.setModel(model);p->anchored=true;}
void LiveRadioPipeline::push(uint64_t first,const unsigned char* iq,size_t count){
    p->last_timing={};
    if(!p->anchored)throw runtime_error("Cannot navigate without a valid capture UTC model");
    timeStage(p->last_timing.packet_decode_and_seed_s,[&]{p->packets.push(first,iq,count);});
    timeStage(p->last_timing.frequency_estimation_and_log_s,[&]{p->scanner.push(first,iq,count);});
    timeStage(p->last_timing.channel3_orbit_ekf_s,[&]{p->deliver();});
}
LiveBlockTiming LiveRadioPipeline::lastBlockTiming()const{return p->last_timing;}
void LiveRadioPipeline::flush(){p->navigation.flush();p->packets.flush();p->frequencies.flush();if(!p->frequencies)throw runtime_error("Frequency output write failed");}
void LiveRadioPipeline::finish(){p->packets.finish();p->scanner.finish();p->deliver();p->navigation.flush();p->frequencies.flush();if(!p->frequencies)throw runtime_error("Frequency output write failed");}
string LiveRadioPipeline::status()const{return p->navigation.status();}
size_t LiveRadioPipeline::accepted()const{return p->navigation.accepted();}
optional<double> LiveRadioPipeline::estimateTime()const{return p->navigation.estimateTime();}
