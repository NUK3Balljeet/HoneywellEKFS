// Synthetic-only checks of explicit stationary constraints, not field accuracy.
#include "TestSupport.h"
#include "StationaryNoImu.h"
#include "StationarySettings.h"
#include "OrbitTime.h"
#include "csv.hpp"
#include <filesystem>
#include <fstream>
using namespace std;
using namespace leo;
namespace {
NavigationState truth(double t) {
    auto s=test::state();s.time_s=t;s.fractional_frequency_bias=7e-7+5e-10*t;
    s.fractional_frequency_drift_s_inv=5e-10;return s;
}
DopplerObservation synthetic(double t,int satellite) {
    const auto s=truth(t);auto o=test::doppler(s);
    const Vector3 base[]={Vector3(900000,300000,600000),Vector3(-500000,1000000,700000),Vector3(200000,-900000,1100000)};
    const Vector3 velocity[]={Vector3(-3000,6000,1000),Vector3(4000,-2000,5000),Vector3(-5000,-3000,2000)};
    o.satellite_id="SYNTHETIC-"+to_string(satellite);o.satellite.satellite_id=o.satellite_id;
    o.satellite.position_m=s.position_ecef_m+base[satellite]+t*velocity[satellite];
    o.satellite.velocity_m_s=velocity[satellite];o.satellite.covariance=SatelliteCovariance::Zero();
    o.transmitter_offset_hz=0;o.transmitter_variance_hz2=0;o.other_independent_variance_hz2=0;o.sdr_standard_deviation_hz=1;
    o.nominal_frequency_hz=1626104166.6666667;
    o.measured_doppler_hz=predictDoppler(s,o.satellite,o.nominal_frequency_hz,0).frequency_hz;
    return o;
}
NavigationInputFrame input(const DopplerObservation& o) {
    auto f=test::dopplerFrame(o);f.time.utc_uncertainty_s=0;return f;
}
void fixture(const string& directory) {
    namespace fs=std::filesystem;fs::create_directories(directory);
    const auto g=ecefToGeodetic(truth(0).position_ecef_m+Vector3(1000,-500,300));
    ofstream cfg(fs::path(directory)/"test.ini");cfg<<setprecision(17)
        <<"initial_latitude_deg="<<g.latitude_rad*180/earth::Pi<<"\ninitial_longitude_deg="<<g.longitude_rad*180/earth::Pi
        <<"\ninitial_ellipsoidal_height_m="<<g.height_m<<"\ninitial_position_std_m=2000\ndoppler_standard_deviation_hz=1\ndoppler_nis_gate=1000000\n"
        <<"assume_exact_orbits_for_test=true\nassume_zero_transmitter_error_for_test=true\nassume_input_utc_exact_for_test=true\n";
    ofstream out(fs::path(directory)/"doppler.csv");
    csv::write(out,{"candidate_id","source_channel","norad_id","time_s","utc_unix_s","nominal_frequency_hz","measured_rf_frequency_hz",
        "measured_doppler_hz","ecef_x_m","ecef_y_m","ecef_z_m","ecef_vx_m_s","ecef_vy_m_s","ecef_vz_m_s","element_epoch_utc","navigation_ready"});
    for(int k=0;k<60;++k)for(int satellite=0;satellite<3;++satellite) {
        const auto o=synthetic(k*5,satellite);const auto& s=o.satellite;
        csv::write(out,{to_string(k*3+satellite),"3",o.satellite_id,csv::number(o.time_s),csv::number(o.utc_unix_s),csv::number(o.nominal_frequency_hz),
            csv::number(o.nominal_frequency_hz+o.measured_doppler_hz),csv::number(o.measured_doppler_hz),csv::number(s.position_m.x()),
            csv::number(s.position_m.y()),csv::number(s.position_m.z()),csv::number(s.velocity_m_s.x()),csv::number(s.velocity_m_s.y()),
            csv::number(s.velocity_m_s.z()),orbits::formatUtc(*s.tle_epoch_utc_s),"0"});
    }
    if(!cfg||!out)throw runtime_error("Cannot write synthetic CLI fixtures");
}
}
int main(int argc,char** argv) {
    if(argc==3&&string(argv[1])=="--write-fixture"){fixture(argv[2]);return 0;}
    test::Suite suite;
    suite.run("no IMU parameters or hold policy required in explicit stationary mode",[] {
        const auto c=stationaryNoImuConfiguration(1000,25);
        test::check(NavigationEKF::missingConfiguration(c).empty(),"only active parameters required");
        test::check(!c.noise.accel_psd&&!c.noise.gyro_psd&&!c.maximum_imu_hold_s,"unused IMU noise/hold not fabricated");
        auto inertial=c;inertial.propagation_model=PropagationModel::Inertial;
        test::check(!NavigationEKF::missingConfiguration(inertial).empty(),"default inertial guards remain");
    });
    suite.run("stationary propagation holds position and evolves oscillator without fake IMU",[] {
        auto c=stationaryNoImuConfiguration(1000,25);c.initial_fractional_frequency_bias=0;c.initial_fractional_frequency_drift_s_inv=2e-9;
        auto s=test::state();NavigationEKF ekf;ekf.initialize(s,c);const auto original=ekf.getState();
        ekf.step(test::frame(120));
        test::near((ekf.getState().position_ecef_m-original.position_ecef_m).norm(),0,0,"no gravity/inertial integration");
        test::near(ekf.getState().velocity_ecef_m_s.norm(),0,0,"known zero Earth-fixed velocity");
        test::near(ekf.getState().fractional_frequency_bias,2e-9*120,1e-20,"drift evolves across long gap");
        test::check(ekf.getCovariance()(FrequencyDrift,FrequencyDrift)>pow(*c.initial_error_std[FrequencyDrift],2),"oscillator uncertainty grows");
        test::check(ekf.getDiagnostics().accepted_measurements==0,"no invented observations");
    });
    suite.run("known height is optional, stationary only and uses ellipsoidal metres",[] {
        test::check(!stationary::fixedHeight({}),"old settings remain unconstrained");
        test::near(*stationary::fixedHeight({{"fixed_ellipsoidal_height_m","279"}}),279,0,"explicit known height");
        test::throws([]{stationary::fixedHeight({{"fixed_ellipsoidal_height_m","nan"}});},"nonfinite height rejected");
        auto c=stationaryNoImuConfiguration(1000,25,279);auto s=test::state();NavigationEKF ekf;ekf.initialize(s,c);
        test::near(ecefToGeodetic(ekf.getState().position_ecef_m).height_m,279,1e-6,"initial state projected onto known height");
        auto inertial=test::configuration();inertial.fixed_ellipsoidal_height_m=279;
        test::check(!NavigationEKF::missingConfiguration(inertial).empty(),"cannot enable stationary constraint in moving INS");
        c.fixed_ellipsoidal_height_m=NAN;test::check(!NavigationEKF::missingConfiguration(c).empty(),"bad height refused before initialization");
    });
    suite.run("height projection transports full covariance with its numerical Jacobian",[] {
        for(const double latitude:{-.8,.7,earth::Pi/2}) {
            auto seed=test::state();seed.position_ecef_m=geodeticToEcef({latitude,-1.3,2200});
            auto c=stationaryNoImuConfiguration(1000,25,279);
            for(auto& sigma:c.initial_error_std)sigma.reset();
            ErrorMatrix A=ErrorMatrix::Zero();A(0,0)=1000;A(1,1)=2000;A(2,2)=3000;
            A(FrequencyBias,0)=2e-7;A(FrequencyBias,FrequencyBias)=1e-6;A(FrequencyDrift,FrequencyDrift)=1e-8;
            c.initial_covariance=A*A.transpose();NavigationEKF ekf;ekf.initialize(seed,c);
            Matrix3 J;
            for(int axis=0;axis<3;++axis) {
                auto a=seed,b=seed;a.position_ecef_m[axis]+=.25;b.position_ecef_m[axis]-=.25;
                NavigationEKF plus,minus;plus.initialize(a,c);minus.initialize(b,c);
                J.col(axis)=(plus.getState().position_ecef_m-minus.getState().position_ecef_m)/.5;
            }
            ErrorMatrix transform=ErrorMatrix::Identity();transform.block<3,3>(Position,Position)=J;
            const ErrorMatrix expected=transform*(*c.initial_covariance)*transform.transpose();
            test::check((expected-ekf.getCovariance()).norm()/expected.norm()<1e-7,"projected covariance matches finite differences, including poles");
            test::near(ekf.getCovariance()(FrequencyBias,FrequencyBias),(*c.initial_covariance)(FrequencyBias,FrequencyBias),1e-25,"oscillator variance not arbitrarily reset");
            test::check((expected.block<3,1>(Position,FrequencyBias)-ekf.getCovariance().block<3,1>(Position,FrequencyBias)).norm()<1e-10,"position/clock cross covariance transported");
            test::check(NavigationEKF::covarianceValid(ekf.getCovariance()),"rank-deficient constrained covariance is PSD");
        }
    });
    suite.run("height stays fixed during horizontal Doppler correction and gaps",[] {
        auto seed=truth(0);seed.position_ecef_m+=Vector3(1000,-500,300);
        const auto c=stationaryNoImuConfiguration(2000,1e6,100);NavigationEKF ekf;ekf.initialize(seed,c);
        const auto start=ekf.getState().position_ecef_m;
        for(int k=0;k<60;++k)for(int satellite=0;satellite<3;++satellite) {
            ekf.step(input(synthetic(k*5,satellite)));
            const auto& state=ekf.getState();const auto geo=ecefToGeodetic(state.position_ecef_m);
            test::near(geo.height_m,100,1e-6,"actual state height constrained after each accepted update");
            const Vector3 up=-ecefToNedRotation(geo.latitude_rad,geo.longitude_rad).row(2).transpose();
            test::check((up.transpose()*ekf.getCovariance().block<3,18>(Position,0)).norm()<1e-6,"no uncertainty/cross covariance in constrained height direction");
            test::check(NavigationEKF::covarianceValid(ekf.getCovariance()),"constrained update remains PSD");
        }
        test::check((ekf.getState().position_ecef_m-start).norm()>100,"horizontal position remains free to change");
        test::check((ekf.getState().position_ecef_m-truth(0).position_ecef_m).norm()<25,"synthetic diverse geometry still converges horizontally");
        const auto p=ekf.getCovariance().block<3,3>(Position,Position).eval();ekf.step(test::frame(600));
        test::near((ekf.getCovariance().block<3,3>(Position,Position)-p).norm(),0,1e-8,"height is not repeatedly counted as new sensor evidence during gaps");
        test::near(ecefToGeodetic(ekf.getState().position_ecef_m).height_m,100,1e-6,"fixed physical height through gaps");
    });
    suite.run("inactive covariance and velocity constraints are enforced",[] {
        auto c=stationaryNoImuConfiguration(1000,25);auto s=test::state();NavigationEKF ekf;
        s.velocity_ecef_m_s.x()=1;test::throws([&]{ekf.initialize(s,c);},"moving initial state rejected");
        s.velocity_ecef_m_s.setZero();c.initial_error_std[Velocity]=1;
        test::throws([&]{ekf.initialize(s,c);},"velocity cannot quietly become an estimated free state");
        c=stationaryNoImuConfiguration(1000,25);c.initial_error_std[Attitude]=.1;
        test::throws([&]{ekf.initialize(s,c);},"unused attitude covariance rejected");
    });
    suite.run("unexpected sensor or delayed frame rolls back stationary event",[] {
        auto c=stationaryNoImuConfiguration(1000,25);NavigationEKF ekf;ekf.initialize(test::state(),c);
        auto frame=test::frame(1);frame.imu=test::stationaryImu(test::state());frame.imu->time_s=1;
        test::throws([&]{ekf.step(frame);},"synthetic IMU not accepted");
        test::near(ekf.getState().time_s,0,0,"transaction unchanged");
        ekf.step(test::frame(2));test::throws([&]{ekf.step(test::frame(1));},"old reception rejected");
        test::near(ekf.getState().time_s,2,0,"time not rolled backward");
    });
    suite.run("diverse synthetic Doppler geometry corrects displaced stationary seed",[] {
        const auto c=stationaryNoImuConfiguration(2000,1e6);auto seed=truth(0);
        seed.position_ecef_m+=Vector3(1000,-500,300);NavigationEKF ekf;ekf.initialize(seed,c);
        const double original=(seed.position_ecef_m-truth(0).position_ecef_m).norm();
        for(int k=0;k<60;++k)for(int satellite=0;satellite<3;++satellite)ekf.step(input(synthetic(k*5,satellite)));
        const double error=(ekf.getState().position_ecef_m-truth(0).position_ecef_m).norm();
        cout<<"Synthetic stationary initial error="<<original<<" m final error="<<error<<" m\n";
        test::check(error<25&&error<original/10,"Doppler improves position with no reference-position observations");
        test::check(ekf.getDiagnostics().accepted_measurements==180,"all synthetic observations accepted");
        test::near(ekf.getState().velocity_ecef_m_s.norm(),0,0,"Doppler cannot alter constrained velocity");
        test::check(NavigationEKF::covarianceValid(ekf.getCovariance()),"full singular covariance remains PSD");
        for(int j=Velocity;j<FrequencyBias;++j)test::near(ekf.getCovariance().row(j).norm(),0,0,"inactive errors remain frozen");
        test::near(ekf.getCovariance().row(BaroBias).norm(),0,0,"unused barometer covariance remains frozen");
    });
    return suite.finish();
}
