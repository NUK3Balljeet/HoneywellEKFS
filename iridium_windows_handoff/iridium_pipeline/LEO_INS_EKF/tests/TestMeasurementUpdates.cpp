// Purpose: SYNTHETIC-ONLY measurement signs, gated Joseph updates, unavailable
// calibration/orbit handling and explicit sensor-model uncertainty contracts.
#include "TestSupport.h"
#include "BarometerModel.h"
#include "MagnetometerModel.h"
#include "SatelliteEphemeris.h"
using namespace std;
using namespace leo;
namespace {
MagnetometerMeasurement magnetic(const NavigationState& s) {
    MagnetometerMeasurement m;m.time_s=s.time_s;m.valid=true;m.reference_valid=true;m.already_calibrated=true;
    m.reference_field_ecef={2e-5,-1e-5,4e-5};m.field_body=predictMagneticField(s,m.reference_field_ecef);
    m.measurement_covariance=Matrix3::Identity()*1e-12;m.reference_covariance_ecef=Matrix3::Identity()*1e-14;
    return m;
}
}
int main() {
    test::Suite suite;
    suite.run("receding satellite is negative Doppler; positive RX bias adds Hz",[] {
        auto s=test::state();s.fractional_frequency_bias=0;
        auto o=test::doppler(s);
        const Vector3 u=(o.satellite.position_m-s.position_ecef_m).normalized();
        o.satellite.velocity_m_s=s.velocity_ecef_m_s+100*u;
        test::near(predictDoppler(s,o.satellite,o.nominal_frequency_hz,0).frequency_hz,
                   -o.nominal_frequency_hz/earth::SpeedOfLightMps*100,1e-10,"Doppler sign");
        auto biased=s;biased.fractional_frequency_bias=1e-6;
        test::near(predictDoppler(biased,o.satellite,o.nominal_frequency_hz,0).frequency_hz-
                   predictDoppler(s,o.satellite,o.nominal_frequency_hz,0).frequency_hz,
                   o.nominal_frequency_hz*1e-6,1e-10,"oscillator sign");
    });
    suite.run("barometer subtracts estimated error and keeps reset covariance",[] {
        const auto truth=test::state();auto estimate=truth;
        estimate.position_ecef_m+=5*ellipsoidalHeightGradient(truth.position_ecef_m);
        NavigationEKF ekf;ekf.initialize(estimate,test::configuration());
        auto f=test::frame(0);BarometerMeasurement m;m.time_s=0;m.valid=true;
        m.datum=AltitudeDatum::Wgs84Ellipsoidal;m.altitude_m=predictBarometer(truth);f.barometer=m;
        const double before=abs(predictBarometer(estimate)-m.altitude_m);ekf.step(f);
        test::check(abs(predictBarometer(ekf.getState())-m.altitude_m)<before,"innovation reduced");
        test::check(ekf.getDiagnostics().accepted_measurements==1,"barometer accepted");
        test::check(ekf.getCovariance().trace()>0&&NavigationEKF::covarianceValid(ekf.getCovariance()),"P not reset to zero");
    });
    suite.run("Doppler update reduces oscillator error",[] {
        const auto truth=test::state();auto estimate=truth;estimate.fractional_frequency_bias+=1e-8;
        const auto o=test::doppler(truth);NavigationEKF ekf;ekf.initialize(estimate,test::configuration());
        const double old=abs(predictDoppler(estimate,o.satellite,o.nominal_frequency_hz,0).frequency_hz-o.measured_doppler_hz);
        ekf.step(test::dopplerFrame(o));
        test::check(ekf.getDiagnostics().accepted_measurements==1,"Doppler accepted");
        const double now=abs(predictDoppler(ekf.getState(),o.satellite,o.nominal_frequency_hz,0).frequency_hz-o.measured_doppler_hz);
        test::check(now<old,"Doppler innovation reduced");
        test::check(NavigationEKF::covarianceValid(ekf.getCovariance()),"Joseph/reset P PSD");
    });
    suite.run("magnetic vector update reduces attitude error",[] {
        const auto truth=test::state();ErrorVector e=ErrorVector::Zero();e.segment<3>(Attitude)=Vector3(.001,-.001,.001);
        const auto estimate=test::perturb(truth,e);const auto m=magnetic(truth);
        NavigationEKF ekf;ekf.initialize(estimate,test::configuration());auto f=test::frame(0);f.magnetometer=m;
        const double old=(predictMagneticField(estimate,m.reference_field_ecef)-m.field_body).norm();ekf.step(f);
        test::check(ekf.getDiagnostics().accepted_measurements==1,"magnetic accepted");
        test::check((predictMagneticField(ekf.getState(),m.reference_field_ecef)-m.field_body).norm()<old,"magnetic innovation reduced");
        test::check(NavigationEKF::covarianceValid(ekf.getCovariance()),"magnetic P PSD");
    });
    suite.run("missing orbit covariance rejected; validated alternative allowed",[] {
        const auto s=test::state();auto o=test::doppler(s);o.satellite.covariance.reset();
        NavigationEKF ekf;ekf.initialize(s,test::configuration());ekf.step(test::dopplerFrame(o));
        test::check(ekf.getDiagnostics().rejected_measurements==1,"missing satellite covariance rejected");
        o.alternative_orbit_variance_hz2=2;o.alternative_orbit_model_validated=true;
        ekf.step(test::dopplerFrame(o));test::check(ekf.getDiagnostics().accepted_measurements==1,"validated alternative accepted");
    });
    suite.run("validated total Doppler R replaces component sum",[] {
        const auto s=test::state();auto o=test::doppler(s);
        o.validated_total_variance_hz2=4;o.total_variance_model_validated=true;
        o.satellite.covariance.reset();o.sdr_standard_deviation_hz.reset();o.transmitter_variance_hz2.reset();
        o.other_independent_variance_hz2.reset();NavigationEKF ekf;ekf.initialize(s,test::configuration());
        ekf.step(test::dopplerFrame(o));test::check(ekf.getDiagnostics().accepted_measurements==1,"validated total variance sufficient");
    });
    suite.run("unconfigured gates do not accept measurements",[] {
        const auto s=test::state();auto c=test::configuration();c.doppler.nis_gate.reset();
        NavigationEKF ekf;ekf.initialize(s,c);ekf.step(test::dopplerFrame(test::doppler(s)));
        test::check(ekf.getDiagnostics().accepted_measurements==0&&ekf.getDiagnostics().rejected_measurements==1,"missing gate rejected");
    });
    suite.run("invalid Doppler prerequisites individually rejected",[] {
        const auto s=test::state();const auto good=test::doppler(s);
        vector<function<void(DopplerObservation&)>> changes={
            [](auto& o){o.transmitter_offset_hz.reset();},
            [](auto& o){o.association=AssociationStatus::Unverified;},
            [](auto& o){o.satellite.frame=CoordinateFrame::Teme;},
            [](auto& o){o.satellite.utc_unix_s+=1;},
            [](auto& o){o.sdr_standard_deviation_hz=-1;},
            [](auto& o){(*o.satellite.covariance)(0,0)=-1;},
            [](auto& o){o.measured_doppler_hz=Unset;},
            [](auto& o){o.alternative_orbit_variance_hz2=1;},
            [](auto& o){o.satellite.tle_age_s=0;}};
        for(const auto& change:changes) {
            auto o=good;change(o);NavigationEKF ekf;ekf.initialize(s,test::configuration());ekf.step(test::dopplerFrame(o));
            test::check(ekf.getDiagnostics().accepted_measurements==0&&ekf.getDiagnostics().rejected_measurements==1,"bad Doppler input accepted");
        }
    });
    suite.run("magnetic calibration reference covariance and datum safeguards",[] {
        const auto s=test::state();auto c=test::configuration();c.magnetometer.supplied_calibration_verified=false;
        NavigationEKF ekf;ekf.initialize(s,c);auto f=test::frame(0);f.magnetometer=magnetic(s);ekf.step(f);
        test::check(ekf.getDiagnostics().rejected_measurements==1,"unverified calibration rejected");
        c=test::configuration();ekf.initialize(s,c);f.magnetometer->reference_covariance_ecef.reset();ekf.step(f);
        test::check(ekf.getDiagnostics().rejected_measurements==1,"unknown reference noise rejected");
        f=test::frame(0);BarometerMeasurement b;b.time_s=0;b.altitude_m=100;b.valid=true;b.datum=AltitudeDatum::Pressure;f.barometer=b;
        ekf.step(f);test::check(ekf.getDiagnostics().rejected_measurements==2,"pressure datum rejected");
    });
    suite.run("NIS outlier rejected without state correction",[] {
        const auto s=test::state();auto o=test::doppler(s);o.measured_doppler_hz+=1e7;
        NavigationEKF ekf;ekf.initialize(s,test::configuration());const ErrorMatrix old=ekf.getCovariance();
        ekf.step(test::dopplerFrame(o));test::check(ekf.getDiagnostics().rejected_measurements==1,"outlier rejected");
        test::near(test::difference(ekf.getState(),s).norm(),0,1e-15,"state unchanged");
        test::near((ekf.getCovariance()-old).norm(),0,0,"P unchanged");
        test::check(ekf.getDiagnostics().last_frame.back().nis.has_value(),"NIS diagnostic retained");
    });
    suite.run("calibration and pressure conversion helpers require explicit data",[] {
        MagnetometerMeasurement m;m.field_body={2,3,4};MagnetometerConfiguration c;
        test::throws([&]{calibratedMagneticField(m,c);},"unknown magnetic calibration refused");
        c.hard_iron=Vector3(1,1,1);c.soft_iron=2*Matrix3::Identity();
        test::near((calibratedMagneticField(m,c)-Vector3(2,4,6)).norm(),0,0,"explicit calibration");
        test::throws([]{pressureToEllipsoidalAltitude(100000,{});},"unknown pressure reference refused");
        PressureCalibration p;p.reference_pressure_pa=100000;p.reference_temperature_k=290;p.temperature_lapse_k_per_m=.006;
        p.specific_gas_constant_j_kg_k=287;p.gravity_m_s2=9.8;p.reference_ellipsoidal_height_m=100;
        test::near(pressureToEllipsoidalAltitude(100000,p),100,0,"pressure reference altitude");
        p.specific_gas_constant_j_kg_k=1e308;
        test::throws([&]{pressureToEllipsoidalAltitude(110000,p);},"pressure model overflow reported");
    });
    suite.run("SGP4 backend explicitly unavailable",[] {
        SatelliteEphemeris ephemeris;
        test::check(ephemeris.getEcefState("test",1700000000,{}).status==EphemerisStatus::BackendUnavailable,"no fabricated ephemeris");
        test::throws([&]{ephemeris.setBackend({});},"unvalidated backend refused");
    });
    return suite.finish();
}
