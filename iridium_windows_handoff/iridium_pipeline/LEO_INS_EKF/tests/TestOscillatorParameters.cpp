// Synthetic mathematical checks of provisional assumptions; no claim of
// experimental oscillator characterization or real navigation performance.
#include "TestSupport.h"
#include "EKFParameters.example.h"
#include <sstream>
using namespace std;
using namespace leo;
namespace {
EKFConfiguration configuredProfile() {
    auto c=exampleParameters().filter;
    const auto fixture=test::configuration();
    // Only the unrelated missing navigation uncertainties are synthetic.
    for(int i=0;i<ErrorSize;++i)
        if(!c.initial_error_std[i])c.initial_error_std[i]=fixture.initial_error_std[i];
    return c;
}
void relativeNear(double actual,double expected,const string& name) {
    test::near(actual,expected,abs(expected)*1e-10+1e-60,name);
}
Eigen::Matrix2d expectedNoise(double h,double qe,double qd) {
    Eigen::Matrix2d q;
    q<<qe*h+qd*h*h*h/3,qd*h*h/2,qd*h*h/2,qd*h;
    return q;
}
}
int main() {
    test::Suite suite;
    suite.run("deployed oscillator assumptions and all state/noise indices",[] {
        const auto p=exampleParameters();const auto& c=p.filter;
        static_assert(ErrorSize==18&&NoiseSize==15&&FrequencyBias==15&&FrequencyDrift==16);
        test::check(!p.initial_state,"other navigation initialization is still required");
        test::near(*c.initial_fractional_frequency_bias,-5.2484590723438594e-6,0,"calibrated epsilon default");
        test::near(*c.initial_fractional_frequency_drift_s_inv,-1.0044365484823976e-11,0,"local calibrated drift default");
        relativeNear(pow(*c.initial_error_std[FrequencyBias],2),9e-12,"3 ppm Gaussian-convention variance");
        relativeNear(pow(*c.initial_error_std[FrequencyDrift],2),1e-18,"1e-9/s drift sigma squared");
        relativeNear(*c.noise.frequency_psd,3.1773129388971288e-19,"relative q epsilon in 1/s");
        relativeNear(*c.noise.frequency_drift_psd,4.488073817207852e-22,"relative q drift in 1/s^3");
        const auto missing=NavigationEKF::missingConfiguration(c);
        test::check(missing.size()==13,"only thirteen initial deviations remain missing");
        for(const auto& name:missing)
            test::check(name.find("PSD")==string::npos,"all continuous PSDs now configured");
        ostringstream out;printRtlSdrV3Oscillator(out,c);
        test::check(out.str().find("PROVISIONAL")!=string::npos,"startup labels assumptions");
    });
    suite.run("actual initialization replaces placeholder means with calibration and startup covariance",[] {
        auto c=configuredProfile();auto s=test::state();
        s.fractional_frequency_bias=Unset;s.fractional_frequency_drift_s_inv=Unset;
        NavigationEKF ekf;ekf.initialize(s,c);
        test::near(ekf.getState().fractional_frequency_bias,-5.2484590723438594e-6,0,"actual epsilon state");
        test::near(ekf.getState().fractional_frequency_drift_s_inv,-1.0044365484823976e-11,0,"actual drift state");
        relativeNear(ekf.getCovariance()(FrequencyBias,FrequencyBias),9e-12,"actual P epsilon");
        relativeNear(ekf.getCovariance()(FrequencyDrift,FrequencyDrift),1e-18,"actual P drift");
        test::near(ekf.getCovariance()(FrequencyBias,FrequencyDrift),0,0,"initial independent prior");
        test::check(NavigationEKF::covarianceValid(ekf.getCovariance()),"full initial P PSD");
        test::near((ekf.getState().position_ecef_m-s.position_ecef_m).norm(),0,0,"position untouched");
    });
    suite.run("generic callers retain their initial states and explicit full P0",[] {
        auto c=test::configuration();auto s=test::state();s.fractional_frequency_drift_s_inv=2e-9;
        c.initial_covariance=ErrorMatrix::Identity();
        (*c.initial_covariance)(FrequencyBias,FrequencyBias)=9e-12;
        (*c.initial_covariance)(FrequencyDrift,FrequencyDrift)=4e-16;
        (*c.initial_covariance)(FrequencyBias,FrequencyDrift)=2e-15;
        (*c.initial_covariance)(FrequencyDrift,FrequencyBias)=2e-15;
        for(auto& sd:c.initial_error_std)sd.reset();
        NavigationEKF generic;generic.initialize(s,c);
        test::near(generic.getState().fractional_frequency_bias,s.fractional_frequency_bias,0,"no implicit global override");
        applyRtlSdrV3Oscillator(c);
        NavigationEKF configured;configured.initialize(s,c);
        test::near((configured.getCovariance()-*c.initial_covariance).norm(),0,0,"explicit full P0 remains authoritative");
        test::near(configured.getState().fractional_frequency_bias,rtl_sdr_v3::InitialEpsilon,0,"configured prior overrides initial scalar");
        for(const auto& sd:c.initial_error_std)test::check(!sd,"no full P0/std conflict");
    });
    suite.run("priors and PSDs remain replaceable without altering models",[] {
        auto c=configuredProfile();
        c.initial_fractional_frequency_bias=-4e-7;c.initial_fractional_frequency_drift_s_inv=2e-9;
        c.initial_error_std[FrequencyBias]=2e-6;c.initial_error_std[FrequencyDrift]=3e-9;
        c.noise.frequency_psd=5e-17;c.noise.frequency_drift_psd=8e-20;
        NavigationEKF ekf;ekf.initialize(test::state(),c);
        test::near(ekf.getState().fractional_frequency_bias,-4e-7,0,"replaceable bias prior");
        test::near(ekf.getState().fractional_frequency_drift_s_inv,2e-9,0,"replaceable drift prior");
        relativeNear(ekf.getCovariance()(FrequencyDrift,FrequencyDrift),9e-18,"replaceable variance");
        const auto model=NavigationEKF::linearizeDynamics(ekf.getState(),test::stationaryImu(ekf.getState()),c);
        test::near(model.Qc(12,12),5e-17,0,"replaceable frequency PSD");
        test::near(model.Qc(13,13),8e-20,0,"replaceable drift PSD");
        c.initial_fractional_frequency_bias=Unset;
        test::check(!NavigationEKF::missingConfiguration(c).empty(),"nonfinite configured prior rejected");
        c.initial_fractional_frequency_bias=0;c.initial_fractional_frequency_drift_s_inv=Unset;
        test::check(!NavigationEKF::missingConfiguration(c).empty(),"nonfinite configured drift rejected");
    });
    suite.run("Van Loan equals exact two-noise oscillator Q for variable seconds",[] {
        auto c=configuredProfile();const auto s=test::state();
        const auto m=NavigationEKF::linearizeDynamics(s,test::stationaryImu(s),c);
        test::near(m.F(FrequencyBias,FrequencyDrift),1,0,"continuous epsilon derivative is drift");
        test::near(m.G(FrequencyBias,12),-1,0,"estimate-minus-truth noise sign");
        test::near(m.G(FrequencyDrift,13),-1,0,"drift noise sign");
        test::near(m.Qc(12,13),0,0,"independent noise inputs");
        for(double h:{1e-9,0.0004,0.04,0.25,1.0,30.0}) {
            const auto d=NavigationEKF::discretize(m.F,m.G*m.Qc*m.G.transpose(),h);
            const auto expected=expectedNoise(h,*c.noise.frequency_psd,*c.noise.frequency_drift_psd);
            test::near(d.transition(FrequencyBias,FrequencyDrift),h,h*1e-11,"Phi off diagonal uses seconds");
            for(int i=0;i<2;++i)for(int j=0;j<2;++j)
                relativeNear(d.process_covariance(FrequencyBias+i,FrequencyBias+j),expected(i,j),"exact full-system oscillator Q entry");
            const Eigen::Matrix2d actual=d.process_covariance.block<2,2>(FrequencyBias,FrequencyBias);
            test::check(NavigationEKF::covarianceValid(actual),"oscillator Q symmetric PSD");
            test::check(NavigationEKF::covarianceValid(d.process_covariance),"full Qd symmetric PSD");
            test::check(actual.determinant()>0,"positive time and both PSDs give positive determinant");
        }
        const auto q30=expectedNoise(30,*c.noise.frequency_psd,*c.noise.frequency_drift_psd);
        relativeNear(sqrt(q30(0,0)),sqrt(3.1773129388971288e-19*30+4.488073817207852e-22*9000),"calibrated 30-second epsilon process sigma");
        relativeNear(sqrt(q30(1,1)),sqrt(4.488073817207852e-22*30),"calibrated 30-second drift process sigma");
    });
    suite.run("substepped propagation retains stochastic growth at zero mean",[] {
        auto c=configuredProfile();c.initial_fractional_frequency_bias=0;c.initial_fractional_frequency_drift_s_inv=0;
        NavigationEKF ekf;ekf.initialize(test::state(),c);
        const auto initial=ekf.getState();const auto initial_p=ekf.getCovariance().block<2,2>(FrequencyBias,FrequencyBias).eval();
        auto first=test::frame(initial.time_s);first.imu=test::stationaryImu(initial);ekf.step(first);
        for(double h:{0.04,0.13,0.25}) {
            ekf.step(test::frame(initial.time_s+h));
            Eigen::Matrix2d phi;phi<<1,h,0,1;
            const Eigen::Matrix2d expected=phi*initial_p*phi.transpose()+expectedNoise(h,*c.noise.frequency_psd,*c.noise.frequency_drift_psd);
            for(int i=0;i<2;++i)for(int j=0;j<2;++j)
                relativeNear(ekf.getCovariance()(FrequencyBias+i,FrequencyBias+j),expected(i,j),"recursive oscillator P");
            test::near(ekf.getState().fractional_frequency_bias,0,0,"no random kicks to nominal epsilon");
            test::near(ekf.getState().fractional_frequency_drift_s_inv,0,0,"drift nominal remains zero");
        }
        test::check(ekf.getCovariance()(FrequencyDrift,FrequencyDrift)>initial_p(1,1),"zero drift estimate has growing nonzero variance");
    });
    suite.run("oscillator profile preserves all other F G and Qc entries",[] {
        auto c=test::configuration();const auto s=test::state();const auto imu=test::stationaryImu(s);
        const auto before=NavigationEKF::linearizeDynamics(s,imu,c);
        const auto doppler=test::doppler(s);const auto frequency=predictDoppler(s,doppler.satellite,doppler.nominal_frequency_hz,0).frequency_hz;
        applyRtlSdrV3Oscillator(c);const auto after=NavigationEKF::linearizeDynamics(s,imu,c);
        test::near((before.F-after.F).norm(),0,0,"all dynamics unchanged");
        test::near((before.G-after.G).norm(),0,0,"all noise mappings unchanged");
        auto difference=(after.Qc-before.Qc).eval();difference(12,12)=difference(13,13)=0;
        test::near(difference.norm(),0,0,"only oscillator PSD entries changed");
        test::near(predictDoppler(s,doppler.satellite,doppler.nominal_frequency_hz,0).frequency_hz,frequency,0,"Doppler model unchanged");
    });
    return suite.finish();
}
