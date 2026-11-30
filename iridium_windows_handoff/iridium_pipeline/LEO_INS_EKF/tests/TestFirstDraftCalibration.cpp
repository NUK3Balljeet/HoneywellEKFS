// Exact USER calibration fidelity plus synthetic mathematical/integration tests.
// External navigation/timing fixtures are test-only. Oscillator defaults are
// separately documented provisional assumptions, not measured calibration.
#include "TestSupport.h"
#include "EKFParameters.example.h"
#include "HoneywellV5CsvInput.h"
#include "BarometerModel.h"
#include <sstream>
using namespace std;
using namespace leo;
namespace {
void exact(const Vector3& actual,const Vector3& expected,const string& name) {
    test::check((actual.array()==expected.array()).all(),name+" full double precision");
}
EKFConfiguration integrationConfig() {
    auto c=exampleParameters().filter;const auto fixture=test::configuration();
    for(int i=0;i<ErrorSize;++i)if(!c.initial_error_std[i])c.initial_error_std[i]=fixture.initial_error_std[i];
    c.maximum_propagation_step_s=fixture.maximum_propagation_step_s;
    c.barometer.nis_gate=fixture.barometer.nis_gate;c.doppler=fixture.doppler;
    return c;
}
NavigationState activeState(const EKFConfiguration& c) {
    NavigationEKF ekf;ekf.initialize(test::state(),c);return ekf.getState();
}
}
int main() {
    test::Suite suite;
    suite.run("all exact supplied constants reach the active deployment profile",[] {
        const auto p=exampleParameters();const auto& c=p.filter;using namespace honeywell_v5;
        exact(*c.accelerometer_bias.initial_bias,Vector3(-0.2134458564625659,0.10562728357143532,0.025344754712728346),"B_A0");
        exact(*c.gyroscope_bias.initial_bias,Vector3(-0.00015757995154609496,-3.8749138851560354e-05,-4.540623218510387e-05),"B_G0");
        exact(*c.noise.accel_psd,Vector3(6.2128699544331315e-06,4.682497229564144e-06,8.656239113850053e-06),"Q_A");
        exact(*c.noise.gyro_psd,Vector3(8.585017184911433e-08,1.8459421561297898e-07,1.8072518736373158e-07),"Q_G");
        exact(*c.noise.gyro_bias_psd,Vector3(1.0145819295939582e-11,3.3095684585050996e-11,4.1039185420696204e-11),"Q_BG");
        exact(*c.noise.accel_bias_psd,Vector3(9.278447305612582e-10,1.3465088988031553e-09,1.3190611983515626e-09),"Q_BA");
        exact(*c.accelerometer_bias.correlation_times_s,Vector3(892.4332014244479,423.46451157028105,804.9798548684231),"TAU_A");
        exact(*c.accelerometer_bias.stationary_variance,Vector3(4.14019721659794e-07,2.8509936657835755e-07,5.309088460058046e-07),"SIGMA_BA2");
        test::near(*c.noise.barometer_bias_psd,0.0006543339135745086,0,"Q_H");
        test::near(*c.barometer.measurement_variance_m2,0.00028042025769192935,0,"R_H");
        test::near(*c.maximum_imu_hold_s,.25,0,"active user-selected IMU hold time");
        exact(GYRO_MINUTE_VARIANCE,Vector3(9.319104238134628e-10,2.590395607055848e-09,2.42615754060035e-09),"minute diagnostics");
        test::near(GRAVITY_REFERENCE,9.799999999999999,0,"gravity provenance");
        test::near(BARO_GM_ALTERNATIVE.tau_s,525.8741160957807,0,"inactive baro GM tau");
        test::near(BARO_GM_ALTERNATIVE.sigma2_m2,0.28251857229258315,0,"inactive baro GM variance");
        test::near(BARO_GM_ALTERNATIVE.q_m2_s,0.0010744722497090019,0,"inactive baro GM q");
        test::check(!TAU_G&&!SIGMA_BG2_LATENT,"no invented gyro stationary parameters");
        printHoneywellV5FirstDraft(cout,c);
    });
    suite.run("active profiles initialize IMU biases and provisional oscillator without changing position",[] {
        auto c=integrationConfig();NavigationEKF ekf;auto s=test::state();const auto external=s;
        s.accel_bias_m_s2.setConstant(Unset);s.gyro_bias_rad_s.setConstant(Unset);ekf.initialize(s,c);
        exact(ekf.getState().accel_bias_m_s2,honeywell_v5::B_A0,"active ba state");
        exact(ekf.getState().gyro_bias_rad_s,honeywell_v5::B_G0,"active bg state");
        exact(ekf.getState().position_ecef_m,external.position_ecef_m,"external position preserved");
        test::near(ekf.getState().barometer_bias_m,external.barometer_bias_m,0,"external barometer bias preserved");
        test::near(ekf.getState().fractional_frequency_bias,rtl_sdr_v3::InitialEpsilon,0,"explicit oscillator initial estimate");
        test::near(ekf.getState().fractional_frequency_drift_s_inv,rtl_sdr_v3::InitialDriftSInv,0,"explicit initial drift");
        for(int i=0;i<3;++i)test::near(ekf.getCovariance()(AccelBias+i,AccelBias+i),honeywell_v5::SIGMA_BA2[i],1e-21,"initial GM deviation variance");
    });
    suite.run("profile preserves supplied full covariance and other tuning",[] {
        auto c=test::configuration();c.initial_covariance=ErrorMatrix::Identity();for(auto& v:c.initial_error_std)v.reset();
        const auto frequency=c.noise.frequency_psd;const auto gate=c.doppler.nis_gate;applyHoneywellV5FirstDraft(c);
        test::check((c.initial_covariance->array()==1.0*ErrorMatrix::Identity().array()).all(),"explicit P0 preserved");
        for(const auto& v:c.initial_error_std)test::check(!v,"no std/P0 conflict introduced");
        test::check(c.noise.frequency_psd==frequency&&c.doppler.nis_gate==gate,"unrelated settings preserved");
        auto d=test::configuration();const auto before=d.initial_error_std;applyHoneywellV5FirstDraft(d);
        test::check(d.initial_error_std==before,"explicit initial sigma tuning preserved");
    });
    suite.run("per-axis GM reverts to measured nonzero mean and gyro stays RW",[] {
        const auto c=integrationConfig();auto s=activeState(c);s.accel_bias_m_s2+=Vector3(.03,-.02,.01);
        s.gyro_bias_rad_s+=Vector3(.0002,.0003,-.0001);const auto imu=test::stationaryImu(s);
        for(double dt:{.04,.120004,.233288,2.5}) {
            const auto n=NavigationEKF::propagateNominal(s,imu,dt,c);
            const Vector3 expected=honeywell_v5::B_A0+(s.accel_bias_m_s2-honeywell_v5::B_A0).cwiseProduct((-dt*honeywell_v5::TAU_A.cwiseInverse()).array().exp().matrix());
            test::near((n.accel_bias_m_s2-expected).norm(),0,1e-16,"nonzero mean exact prediction");
            exact(n.gyro_bias_rad_s,s.gyro_bias_rad_s,"gyro RW nominal hold");
            test::near(n.barometer_bias_m,s.barometer_bias_m,0,"baro RW hold");
        }
        s.accel_bias_m_s2=honeywell_v5::B_A0;
        exact(NavigationEKF::propagateNominal(s,imu,1,c).accel_bias_m_s2,honeywell_v5::B_A0,"mean does not decay toward zero");
        test::check(!c.gyroscope_bias.correlation_time_s&&!c.gyroscope_bias.correlation_times_s&&!c.gyroscope_bias.stationary_variance,"RW has no tau/latent variance");
    });
    suite.run("full F G Qc use correct 18-state 15-noise ordering",[] {
        const auto c=integrationConfig();const auto s=activeState(c);const auto m=NavigationEKF::linearizeDynamics(s,test::stationaryImu(s),c);
        const array<Vector3,4> q={honeywell_v5::Q_A,honeywell_v5::Q_G,honeywell_v5::Q_BA,honeywell_v5::Q_BG};
        for(int group=0;group<4;++group)for(int axis=0;axis<3;++axis)test::near(m.Qc(group*3+axis,group*3+axis),q[group][axis],0,"Qc exact PSD");
        for(int i=0;i<3;++i){test::near(m.F(AccelBias+i,AccelBias+i),-1/honeywell_v5::TAU_A[i],0,"anisotropic decay Jacobian");
            test::near(m.F(GyroBias+i,GyroBias+i),0,0,"no gyro reversion");}
        test::near(m.Qc(12,12),*c.noise.frequency_psd,0,"oscillator ordering unchanged");
        test::near(m.Qc(13,13),*c.noise.frequency_drift_psd,0,"oscillator drift ordering unchanged");
        test::near(m.Qc(14,14),honeywell_v5::Q_H,0,"baro driving PSD last");
        test::near(m.F(BaroBias,BaroBias),0,0,"baro RW not inactive GM alternative");
    });
    suite.run("Van Loan bias increments equal analytic GM RW covariances",[] {
        const auto c=integrationConfig();const auto s=activeState(c);const auto m=NavigationEKF::linearizeDynamics(s,test::stationaryImu(s),c);
        for(double dt:{1e-9,.04,.120004,.233288,2.5}) {
            const auto d=NavigationEKF::discretize(m.F,m.G*m.Qc*m.G.transpose(),dt);
            for(int i=0;i<3;++i) {
                const double qa=honeywell_v5::SIGMA_BA2[i]*(-expm1(-2*dt/honeywell_v5::TAU_A[i]));
                test::near(d.process_covariance(AccelBias+i,AccelBias+i),qa,max(1e-28,qa*2e-12),"exact standalone GM increment inside coupled covariance");
                test::near(d.process_covariance(GyroBias+i,GyroBias+i),honeywell_v5::Q_BG[i]*dt,max(1e-28,honeywell_v5::Q_BG[i]*dt*1e-12),"RW increment");
                test::near(d.transition(AccelBias+i,AccelBias+i),exp(-dt/honeywell_v5::TAU_A[i]),2e-14,"per-axis bias transition");
            }
            test::near(d.process_covariance(BaroBias,BaroBias),honeywell_v5::Q_H*dt,max(1e-24,honeywell_v5::Q_H*dt*1e-12),"baro diffusion separate from R");
            test::check(NavigationEKF::covarianceValid(d.process_covariance),"full Qd PSD");
            test::near((d.process_covariance-d.process_covariance.transpose()).norm(),0,1e-20,"full Qd symmetric");
            test::check(d.process_covariance.block<3,3>(Velocity,AccelBias).norm()>0,"navigation/bias cross covariance retained");
        }
    });
    suite.run("live covariance propagation adds bias diffusion exactly once",[] {
        auto c=integrationConfig();c.initial_covariance=ErrorMatrix::Zero();for(auto& v:c.initial_error_std)v.reset();
        c.maximum_propagation_step_s=.2;NavigationEKF ekf;ekf.initialize(test::state(),c);const auto s=ekf.getState();
        auto f=test::frame(0);f.imu=test::stationaryImu(s);ekf.step(f);ekf.step(test::frame(.120004));
        for(int i=0;i<3;++i) {
            const double expected=honeywell_v5::SIGMA_BA2[i]*(-expm1(-2*.120004/honeywell_v5::TAU_A[i]));
            test::near(ekf.getCovariance()(AccelBias+i,AccelBias+i),expected,expected*2e-12,"no double GM increment");
            test::near(ekf.getCovariance()(GyroBias+i,GyroBias+i),honeywell_v5::Q_BG[i]*.120004,1e-24,"no double gyro increment");
        }
        test::near(ekf.getCovariance()(BaroBias,BaroBias),honeywell_v5::Q_H*.120004,1e-18,"no double baro increment");
        // The active policy accepts the exact boundary and rejects a stale
        // sample beyond it, preserving the last successful state/covariance.
        ekf.step(test::frame(.25));test::near(ekf.getState().time_s,.25,0,"hold boundary accepted");
        const auto before=ekf.getState();const auto P=ekf.getCovariance();
        test::throws([&]{ekf.step(test::frame(.250001));},"hold beyond 0.25 s rejected");
        test::near(test::difference(ekf.getState(),before).norm(),0,0,"over-age state rollback");
        test::near((ekf.getCovariance()-P).norm(),0,0,"over-age covariance rollback");
    });
    suite.run("corrected specific force retains gravity and propagation applies it once",[] {
        const auto c=integrationConfig();const auto s=activeState(c);
        const Vector3 observed=honeywell_v5::B_A0+Vector3(0,0,honeywell_v5::GRAVITY_REFERENCE);
        exact(observed-s.accel_bias_m_s2,Vector3(0,0,honeywell_v5::GRAVITY_REFERENCE),"+Z gravity retained");
        auto imu=test::stationaryImu(s);imu.specific_force_body_m_s2=observed;
        const Vector3 expected_accel=rotationMatrix(s.body_to_ecef)*Vector3(0,0,honeywell_v5::GRAVITY_REFERENCE)+earth::effectiveGravity(s.position_ecef_m);
        const auto next=NavigationEKF::propagateNominal(s,imu,1e-5,c);
        test::near((next.velocity_ecef_m_s/1e-5-expected_accel).norm(),0,2e-8,"rotate specific force and apply established gravity once");
        const auto balanced=NavigationEKF::propagateNominal(s,test::stationaryImu(s),.1,c);
        test::near(balanced.velocity_ecef_m_s.norm(),0,1e-9,"corrected rate and force balance Earth model");
    });
    suite.run("barometer uses R_H and height plus bias sign",[] {
        const auto c=integrationConfig();NavigationEKF ekf;ekf.initialize(test::state(),c);const auto before=ekf.getState();
        BarometerMeasurement o;o.valid=true;o.time_s=0;o.datum=AltitudeDatum::Wgs84Ellipsoidal;
        o.altitude_m=predictBarometer(before)+.01;
        const auto m=NavigationEKF::linearizeBarometer(before,o,*c.barometer.measurement_variance_m2);
        test::near(m.R(0,0),0.00028042025769192935,0,"actual R_H");
        test::near(m.H(0,BaroBias),1,0,"height+bias sign");
        auto f=test::frame(0);f.barometer=o;ekf.step(f);
        test::check(ekf.getDiagnostics().accepted_measurements==1,"baro correction accepted");
        test::check(ekf.getState().barometer_bias_m>before.barometer_bias_m,"positive observed altitude increases bias estimate");
    });
    suite.run("Doppler updates evolving IMU biases instead of resetting corrections",[] {
        auto c=integrationConfig();ErrorMatrix P=ErrorMatrix::Zero();
        for(int i=0;i<ErrorSize;++i)P(i,i)=pow(*c.initial_error_std[i],2);
        for(int index:{AccelBias,GyroBias})P(index,FrequencyBias)=P(FrequencyBias,index)=.1*sqrt(P(index,index)*P(FrequencyBias,FrequencyBias));
        c.initial_covariance=P;for(auto& v:c.initial_error_std)v.reset();NavigationEKF ekf;ekf.initialize(test::state(),c);
        const auto before=ekf.getState();auto o=test::doppler(before);o.measured_doppler_hz+=1;ekf.step(test::dopplerFrame(o));
        test::check(ekf.getDiagnostics().accepted_measurements==1,"Doppler preserved with active calibration");
        const auto corrected=ekf.getState();test::check(corrected.accel_bias_m_s2.x()!=before.accel_bias_m_s2.x(),"accel bias corrected");
        test::check(corrected.gyro_bias_rad_s.x()!=before.gyro_bias_rad_s.x(),"gyro bias corrected");
        auto f=test::frame(0);f.imu=test::stationaryImu(corrected);ekf.step(f);ekf.step(test::frame(.233288));
        test::check(ekf.getState().accel_bias_m_s2.x()!=honeywell_v5::B_A0.x(),"evolved state not reset to B_A0");
        exact(ekf.getState().gyro_bias_rad_s,corrected.gyro_bias_rad_s,"corrected gyro bias survives prediction");
        test::check(NavigationEKF::covarianceValid(ekf.getCovariance()),"post-update propagated covariance PSD");
        cout<<setprecision(17)<<"ACTUAL initialized EKF bias states: ba="<<before.accel_bias_m_s2.transpose()<<" bg="<<before.gyro_bias_rad_s.transpose()<<'\n';
    });
    suite.run("CSV uses raw accel converts gyro once preserves rollover and cached baro",[] {
        istringstream input("seq,t_us,ax,ay,az,gx,gy,gz,baro_new,relative_alt_m,linx,liny,linz\n"
            "90119,4294963340,-.2,.1,9.82,180,90,-45,1,.5,100,100,100\n"
            "90120,36044,-.2,.1,9.82,180,90,-45,0,.5,100,100,100\n"
            "90123,156044,-.2,.1,9.82,180,90,-45,1,.7,100,100,100\n");
        HoneywellV5CsvInput reader(input,HoneywellV5CsvOptions{100});NavigationInputFrame f;
        test::check(reader.getNextInputFrame(f),"first row");exact(f.imu->specific_force_body_m_s2,Vector3(-.2,.1,9.82),"raw force not lin or pre-corrected");
        test::near(f.imu->angular_velocity_body_rad_s.x(),earth::Pi,1e-15,"gyro converted once without subtracting bias upstream");
        test::near(f.barometer->altitude_m,100.5,0,"explicit relative-to-ellipsoidal datum");
        test::check(!f.barometer->variance_m2&&!f.time.utc_synchronized,"R from active filter; PC time not UTC truth");
        test::check(reader.getNextInputFrame(f)&&!f.barometer,"cached baro has no measurement");test::near(f.time.monotonic_s,.04,1e-15,"rollover elapsed");
        test::check(reader.getNextInputFrame(f)&&f.barometer.has_value(),"fresh baro measurement");test::near(f.time.monotonic_s,.16,1e-15,"missing ID gap preserved");
        test::check(reader.clock().wraps==1&&reader.clock().missing==2&&reader.barometerUpdates()==2,"timing/freshness counters");
        test::check(!reader.getNextInputFrame(f),"clean EOF");
    });
    suite.run("CSV never invents absolute altitude datum or accepts invalid clocks",[] {
        const string header="seq,t_us,ax,ay,az,gx,gy,gz,baro_new,relative_alt_m\n";
        istringstream input(header+"1,1000,0,0,9.8,0,0,0,1,0\n2,41000,0,0,9.8,0,0,0,0,0\n");
        HoneywellV5CsvInput reader(input);NavigationInputFrame f;reader.getNextInputFrame(f);
        test::check(!f.barometer&&reader.freshBarometerRowsWithoutDatum()==1,"missing datum reported without invented height");
        istringstream bad(header+"1,1000,0,0,9.8,0,0,0,0,0\n1,41000,0,0,9.8,0,0,0,0,0\n");
        HoneywellV5CsvInput badreader(bad);badreader.getNextInputFrame(f);test::throws([&]{badreader.getNextInputFrame(f);},"duplicate sequence rejected");
    });
    suite.run("inconsistent GM inputs are rejected without changing supplied PSDs",[] {
        auto c=integrationConfig();(*c.accelerometer_bias.stationary_variance)[0]*=2;
        test::check(!NavigationEKF::missingConfiguration(c).empty(),"inconsistent q sigma tau refused");
        c=integrationConfig();c.accelerometer_bias.correlation_time_s=100;
        test::check(!NavigationEKF::missingConfiguration(c).empty(),"ambiguous scalar and per-axis tau refused");
        c=integrationConfig();c.gyroscope_bias.correlation_time_s=100;
        test::check(!NavigationEKF::missingConfiguration(c).empty(),"RW gyro cannot acquire mean reversion");
    });
    return suite.finish();
}
