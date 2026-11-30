// Purpose: SYNTHETIC-ONLY deterministic propagation, quaternion and coordinate
// tests. No fixture value is a measured IMU property or a real observation.
#include "TestSupport.h"
using namespace std;
using namespace leo;
int main() {
    test::Suite suite;
    suite.run("zero relative rotation and stationary ECEF balance",[] {
        auto s=test::state();const auto original=s;const auto imu=test::stationaryImu(s);
        for(int i=0;i<100;++i)s=NavigationEKF::propagateNominal(s,imu,.01,test::configuration());
        test::near((s.position_ecef_m-original.position_ecef_m).norm(),0,1e-7,"stationary position");
        test::near(s.velocity_ecef_m_s.norm(),0,1e-9,"gravity, force and centrifugal balance");
        test::near(rotationLog(s.body_to_ecef*original.body_to_ecef.conjugate()).norm(),0,1e-10,"Earth-rate cancellation");
        test::near(s.body_to_ecef.norm(),1,1e-14,"quaternion norm");
    });
    suite.run("constant body angular rate uses Hamilton left/right rotations",[] {
        const auto s=test::state();auto imu=test::stationaryImu(s);
        const Vector3 body_rate(.2,-.3,.1);imu.angular_velocity_body_rad_s=body_rate+s.gyro_bias_rad_s;
        const double dt=.2;
        const auto next=NavigationEKF::propagateNominal(s,imu,dt,test::configuration());
        const auto expected=rotationExp(-earth::rotationVector()*dt)*s.body_to_ecef*rotationExp(body_rate*dt);
        test::near(rotationLog(next.body_to_ecef*expected.conjugate()).norm(),0,1e-13,"constant-rate rotation");
    });
    suite.run("bias correction changes acceleration in the correct direction",[] {
        const auto s=test::state();const auto imu=test::stationaryImu(s);
        auto wrong=s;wrong.accel_bias_m_s2.setZero();
        const auto good=NavigationEKF::propagateNominal(s,imu,.01,test::configuration());
        const auto bad=NavigationEKF::propagateNominal(wrong,imu,.01,test::configuration());
        test::check(good.velocity_ecef_m_s.norm()<1e-10,"corrected force balances gravity");
        test::check(bad.velocity_ecef_m_s.norm()>1e-4,"omitting bias must change motion");
    });
    suite.run("Gauss-Markov decay and oscillator deterministic drift",[] {
        auto c=test::configuration();c.accelerometer_bias={BiasModel::GaussMarkov,10};c.gyroscope_bias={BiasModel::GaussMarkov,20};
        auto s=test::state();s.fractional_frequency_drift_s_inv=3e-9;
        const auto n=NavigationEKF::propagateNominal(s,test::stationaryImu(s),.1,c);
        test::near((n.accel_bias_m_s2-s.accel_bias_m_s2*exp(-.01)).norm(),0,1e-14,"accelerometer decay");
        test::near((n.gyro_bias_rad_s-s.gyro_bias_rad_s*exp(-.005)).norm(),0,1e-14,"gyroscope decay");
        test::near(n.fractional_frequency_bias,s.fractional_frequency_bias+3e-10,1e-20,"oscillator drift");
        test::near(n.barometer_bias_m,s.barometer_bias_m,0,"barometric RW has no deterministic decay");
    });
    suite.run("quaternion sign and scalar-first interface",[] {
        const auto q=rotationExp({.3,.2,-.1});auto minus=q;minus.coeffs()=-minus.coeffs();
        test::near((rotationMatrix(q)-rotationMatrix(minus)).norm(),0,1e-14,"q and -q equivalence");
        test::near(scalarFirst(q)[0],q.w(),0,"scalar-first w");
        test::throws([]{normalized(Eigen::Quaterniond(0,0,0,0));},"zero quaternion rejected");
        test::throws([]{normalized(Eigen::Quaterniond(1e308,1e308,0,0));},"quaternion norm overflow rejected");
    });
    suite.run("WGS84 and NED round trips including poles",[] {
        for(const GeodeticPosition g:vector<GeodeticPosition>{{0,0,0},{.7,-1.2,100},{-1,2,10000},{earth::Pi/2,0,150}}) {
            const auto r=geodeticToEcef(g);const auto back=ecefToGeodetic(r);
            test::near((geodeticToEcef(back)-r).norm(),0,1e-6,"geodetic round trip");
            const Vector3 v(1,2,3);
            test::near((nedToEcef(ecefToNed(v,g),g)-v).norm(),0,1e-14,"NED vector round trip");
        }
    });
    return suite.finish();
}
