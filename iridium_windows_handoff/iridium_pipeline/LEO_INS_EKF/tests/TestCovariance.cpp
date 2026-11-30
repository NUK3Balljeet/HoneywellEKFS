// Purpose: SYNTHETIC-ONLY exact linear-system Van Loan checks, mixed-unit
// covariance validation and recursive PSD checks. No stochastic flight claims.
#include "TestSupport.h"
using namespace std;
using namespace leo;
int main() {
    test::Suite suite;
    suite.run("zero dynamics gives Phi=I and Qd=L*dt",[] {
        const ErrorMatrix F=ErrorMatrix::Zero(),L=ErrorMatrix::Identity()*2;
        const auto d=NavigationEKF::discretize(F,L,.3);
        test::near((d.transition-ErrorMatrix::Identity()).norm(),0,1e-14,"identity transition");
        test::near((d.process_covariance-L*.3).norm(),0,1e-14,"white-noise integral");
    });
    suite.run("integrated random walk has exact dt^3/3 cross covariance",[] {
        ErrorMatrix F=ErrorMatrix::Zero(),L=ErrorMatrix::Zero();F(15,16)=1;L(16,16)=2;
        const double dt=.4;const auto d=NavigationEKF::discretize(F,L,dt);
        test::near(d.transition(15,16),dt,1e-14,"oscillator transition");
        test::near(d.process_covariance(15,15),2*pow(dt,3)/3,1e-14,"integrated variance");
        test::near(d.process_covariance(15,16),dt*dt,1e-14,"cross variance");
        test::near(d.process_covariance(16,16),2*dt,1e-14,"drift variance");
    });
    suite.run("scalar Gauss-Markov exact noise integral",[] {
        ErrorMatrix F=ErrorMatrix::Zero(),L=ErrorMatrix::Zero();F(9,9)=-.2;L(9,9)=3;
        const auto d=NavigationEKF::discretize(F,L,.5);
        test::near(d.transition(9,9),exp(-.1),1e-14,"GM transition");
        test::near(d.process_covariance(9,9),3*(1-exp(-.2))/.4,1e-13,"GM Qd");
    });
    suite.run("PSD validation detects small invalid frequency block",[] {
        ErrorMatrix p=ErrorMatrix::Identity();p(0,0)=1e12;p(15,15)=1e-18;p(16,16)=1e-18;
        p(15,16)=p(16,15)=2e-18;
        test::check(!NavigationEKF::covarianceValid(p),"large position units must not hide indefinite small block");
        p(15,16)=0;test::check(!NavigationEKF::covarianceValid(p),"asymmetry rejected");
        p(16,15)=0;test::check(NavigationEKF::covarianceValid(p),"valid mixed-scale diagonal accepted");
    });
    suite.run("recursive no-satellite covariance remains symmetric PSD",[] {
        const auto s=test::state();NavigationEKF filter;filter.initialize(s,test::configuration());
        auto f=test::frame(0);f.imu=test::stationaryImu(s);filter.step(f);
        for(int i=1;i<=20;++i) {
            filter.step(test::frame(.01*i));
            const auto& P=filter.getCovariance();
            test::check(NavigationEKF::covarianceValid(P),"propagated P PSD");
            test::near((P-P.transpose()).norm(),0,1e-13,"P symmetric");
        }
        test::check(filter.getDiagnostics().accepted_measurements==0,"no invented satellite update");
    });
    suite.run("noise dimensions rotations and continuous PSD",[] {
        const auto s=test::state();const auto m=NavigationEKF::linearizeDynamics(s,test::stationaryImu(s),test::configuration());
        test::check(m.F.rows()==18&&m.G.rows()==18&&m.G.cols()==15&&m.Qc.rows()==15,"matrix dimensions");
        test::near((m.G.block<3,3>(Velocity,0)-rotationMatrix(s.body_to_ecef)).norm(),0,1e-14,"measurement noise +C");
        test::near((m.G.block<3,3>(AccelBias,6)+Matrix3::Identity()).norm(),0,1e-14,"true-bias noise -I");
        test::check(NavigationEKF::covarianceValid(m.G*m.Qc*m.G.transpose()),"continuous state noise PSD");
    });
    suite.run("missing noise P and GM correlation time rejected",[] {
        NavigationEKF f;test::throws([&]{f.initialize(test::state(),EKFConfiguration{});},"blank configuration refused");
        auto c=test::configuration();c.noise.frequency_psd.reset();
        test::throws([&]{f.initialize(test::state(),c);},"missing noise refused");
        c=test::configuration();c.accelerometer_bias={BiasModel::GaussMarkov,nullopt};
        test::throws([&]{f.initialize(test::state(),c);},"missing GM tau refused");
        c=test::configuration();for(auto& sigma:c.initial_error_std)sigma.reset();
        test::throws([&]{f.initialize(test::state(),c);},"missing initial P refused");
        c.initial_covariance=ErrorMatrix::Identity();f.initialize(test::state(),c);
        test::check(f.getCovariance().rows()==18,"explicit full covariance supported");
    });
    suite.run("failed reinitialization cannot corrupt an existing filter",[] {
        NavigationEKF f;const auto s=test::state();auto c=test::configuration();f.initialize(s,c);
        const ErrorMatrix old=f.getCovariance();c.initial_error_std[0]=1e308;
        test::throws([&]{f.initialize(s,c);},"overflowed covariance refused");
        test::near((f.getCovariance()-old).norm(),0,0,"previous P preserved");
        test::near(test::difference(f.getState(),s).norm(),0,1e-15,"previous state preserved");
    });
    return suite.finish();
}
