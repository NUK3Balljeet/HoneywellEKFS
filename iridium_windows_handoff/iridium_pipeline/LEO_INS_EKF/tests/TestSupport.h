// Purpose: SYNTHETIC TEST-ONLY fixtures and checks. These numbers are deliberately
// artificial; they are NOT measured calibrations, observations or deployment defaults.
#pragma once
#include "NavigationEKF.h"
#include "NavigationInput.h"
#include "QuaternionUtils.h"
#include "EarthModel.h"
#include "CoordinateTransforms.h"
#include "DopplerModel.h"
#include <cmath>
#include <functional>
#include <iostream>
#include <stdexcept>
#include <string>
namespace test {
inline void check(bool condition,const std::string& why) {if(!condition)throw std::runtime_error(why);}
inline void near(double actual,double expected,double tolerance,const std::string& why) {
    if(!std::isfinite(actual)||std::abs(actual-expected)>tolerance)
        throw std::runtime_error(why+": actual="+std::to_string(actual)+" expected="+std::to_string(expected));
}
template<class Function> void throws(Function function,const std::string& why) {
    bool failed=false;try{function();}catch(const std::exception&){failed=true;}check(failed,why);
}
struct Suite {
    int failures=0,passes=0;
    void run(const std::string& name,const std::function<void()>& body) {
        try{body();++passes;std::cout<<"PASS "<<name<<'\n';}
        catch(const std::exception& e){++failures;std::cerr<<"FAIL "<<name<<": "<<e.what()<<'\n';}
    }
    int finish() const {std::cout<<passes<<" checks passed; "<<failures<<" failed\n";return failures?1:0;}
};
inline leo::EKFConfiguration configuration() {
    leo::EKFConfiguration c;
    c.accelerometer_bias.model=leo::BiasModel::RandomWalk;
    c.gyroscope_bias.model=leo::BiasModel::RandomWalk;
    c.noise.accel_psd=leo::Vector3::Constant(1e-4);
    c.noise.gyro_psd=leo::Vector3::Constant(1e-6);
    c.noise.accel_bias_psd=leo::Vector3::Constant(1e-8);
    c.noise.gyro_bias_psd=leo::Vector3::Constant(1e-10);
    c.noise.frequency_psd=1e-18;c.noise.frequency_drift_psd=1e-20;c.noise.barometer_bias_psd=1e-4;
    const std::array<double,18> sigma={10,10,10,1,1,1,.01,.01,.01,.1,.1,.1,.001,.001,.001,1e-6,1e-8,5};
    for(int i=0;i<18;++i)c.initial_error_std[i]=sigma[i];
    c.maximum_imu_hold_s=2;c.maximum_propagation_step_s=.02;
    c.barometer.nis_gate=100;c.barometer.measurement_variance_m2=1;
    c.magnetometer.nis_gate=100;c.magnetometer.maximum_field_norm_error=1e-5;
    c.magnetometer.supplied_calibration_verified=true;
    c.doppler.nis_gate=100;c.doppler.maximum_utc_uncertainty_s=.001;
    return c;
}
inline leo::NavigationState state() {
    leo::NavigationState s;
    s.time_s=0;s.position_ecef_m=leo::geodeticToEcef({.7,-1.2,100});
    s.velocity_ecef_m_s=leo::Vector3::Zero();s.body_to_ecef=leo::rotationExp({.2,-.1,.3});
    s.accel_bias_m_s2={.02,-.01,.03};s.gyro_bias_rad_s={1e-4,-2e-4,3e-4};
    s.fractional_frequency_bias=2e-7;s.fractional_frequency_drift_s_inv=0;s.barometer_bias_m=3;
    return s;
}
inline leo::ImuMeasurement stationaryImu(const leo::NavigationState& s) {
    leo::ImuMeasurement imu;
    imu.time_s=s.time_s;imu.valid=true;
    const auto C=leo::rotationMatrix(s.body_to_ecef);
    imu.specific_force_body_m_s2=-C.transpose()*leo::earth::effectiveGravity(s.position_ecef_m)+s.accel_bias_m_s2;
    imu.angular_velocity_body_rad_s=C.transpose()*leo::earth::rotationVector()+s.gyro_bias_rad_s;
    return imu;
}
inline leo::NavigationInputFrame frame(double time) {
    leo::NavigationInputFrame f;f.time.monotonic_s=time;f.time.monotonic_valid=true;return f;
}
inline leo::DopplerObservation doppler(const leo::NavigationState& s) {
    leo::DopplerObservation o;
    o.time_s=s.time_s;o.utc_unix_s=1700000000+s.time_s;o.satellite_id="SYNTHETIC-ONLY";
    o.nominal_frequency_hz=1626270833.3333333;
    o.satellite.satellite_id=o.satellite_id;o.satellite.position_m=s.position_ecef_m+leo::Vector3(800000,500000,400000);
    o.satellite.velocity_m_s={-2500,5000,2000};o.satellite.utc_unix_s=o.utc_unix_s;
    o.satellite.tle_epoch_utc_s=o.utc_unix_s-100;o.satellite.tle_age_s=100;
    o.satellite.frame=leo::CoordinateFrame::Ecef;o.satellite.valid=true;
    o.satellite.covariance=leo::SatelliteCovariance::Identity();
    o.association=leo::AssociationStatus::Verified;o.valid=true;
    o.transmitter_offset_hz=0;o.transmitter_variance_hz2=.25;
    o.sdr_standard_deviation_hz=1;o.other_independent_variance_hz2=0;
    o.measured_doppler_hz=leo::predictDoppler(s,o.satellite,o.nominal_frequency_hz,0).frequency_hz;
    return o;
}
inline leo::NavigationInputFrame dopplerFrame(const leo::DopplerObservation& o) {
    auto f=frame(o.time_s);f.time.utc_unix_s=o.utc_unix_s;f.time.utc_uncertainty_s=1e-5;
    f.time.utc_synchronized=true;f.doppler.push_back(o);return f;
}
// Construct an estimate displaced from a fixed truth by an estimate-minus-truth error.
inline leo::NavigationState perturb(const leo::NavigationState& truth,const leo::ErrorVector& error) {
    return leo::NavigationEKF::injectError(truth,-error);
}
inline leo::ErrorVector difference(const leo::NavigationState& a,const leo::NavigationState& b) {
    leo::ErrorVector e;
    e.segment<3>(leo::Position)=a.position_ecef_m-b.position_ecef_m;
    e.segment<3>(leo::Velocity)=a.velocity_ecef_m_s-b.velocity_ecef_m_s;
    e.segment<3>(leo::Attitude)=leo::rotationLog(a.body_to_ecef*b.body_to_ecef.conjugate());
    e.segment<3>(leo::AccelBias)=a.accel_bias_m_s2-b.accel_bias_m_s2;
    e.segment<3>(leo::GyroBias)=a.gyro_bias_rad_s-b.gyro_bias_rad_s;
    e[15]=a.fractional_frequency_bias-b.fractional_frequency_bias;
    e[16]=a.fractional_frequency_drift_s_inv-b.fractional_frequency_drift_s_inv;
    e[17]=a.barometer_bias_m-b.barometer_bias_m;return e;
}
}
