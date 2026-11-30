// Purpose: SYNTHETIC-ONLY central finite differences of the complete 18x18 F,
// gravity, sensor and satellite Jacobians, and attitude covariance reset map.
#include "TestSupport.h"
#include "MagnetometerModel.h"
#include "BarometerModel.h"
using namespace std;
using namespace leo;
namespace {
// Independent nonlinear error-rate construction, not a copy of the F blocks.
// Attitude is perturbed on SO(3); its Log derivative uses the inverse left Jacobian.
ErrorVector errorRate(const NavigationState& estimate,const NavigationState& truth,
                      const ImuMeasurement& imu,const EKFConfiguration& c) {
    const Matrix3 Ce=rotationMatrix(estimate.body_to_ecef),Ct=rotationMatrix(truth.body_to_ecef);
    const Matrix3 O=skew(earth::rotationVector());
    auto acceleration=[&](const NavigationState& s,const Matrix3& C)->Vector3 {
        return C*(imu.specific_force_body_m_s2-s.accel_bias_m_s2)
            +earth::gravitationalAcceleration(s.position_ecef_m)
            -2*earth::rotationVector().cross(s.velocity_ecef_m_s)
            -earth::rotationVector().cross(earth::rotationVector().cross(s.position_ecef_m));
    };
    const Matrix3 CdotE=Ce*skew(imu.angular_velocity_body_rad_s-estimate.gyro_bias_rad_s)-O*Ce;
    const Matrix3 CdotT=Ct*skew(imu.angular_velocity_body_rad_s-truth.gyro_bias_rad_s)-O*Ct;
    const Matrix3 E=Ce*Ct.transpose();
    const Matrix3 Edot=CdotE*Ct.transpose()+Ce*CdotT.transpose();
    const Matrix3 A=Edot*E.transpose();
    const Vector3 angular((A(2,1)-A(1,2))/2,(A(0,2)-A(2,0))/2,(A(1,0)-A(0,1))/2);
    const Vector3 theta=rotationLog(estimate.body_to_ecef*truth.body_to_ecef.conjugate());
    const double a=theta.norm();
    const double coefficient=a<1e-3 ? 1.0/12+a*a/720 : 1/(a*a)-(1+cos(a))/(2*a*sin(a));
    const Matrix3 leftInverse=Matrix3::Identity()-.5*skew(theta)+coefficient*skew(theta)*skew(theta);
    ErrorVector rate=ErrorVector::Zero();
    rate.segment<3>(Position)=estimate.velocity_ecef_m_s-truth.velocity_ecef_m_s;
    rate.segment<3>(Velocity)=acceleration(estimate,Ce)-acceleration(truth,Ct);
    rate.segment<3>(Attitude)=leftInverse*angular;
    if(c.accelerometer_bias.model==BiasModel::GaussMarkov) {
        const Vector3 tau=c.accelerometer_bias.correlation_times_s?*c.accelerometer_bias.correlation_times_s:Vector3::Constant(*c.accelerometer_bias.correlation_time_s);
        rate.segment<3>(AccelBias)=-(estimate.accel_bias_m_s2-truth.accel_bias_m_s2).cwiseQuotient(tau);
    }
    if(c.gyroscope_bias.model==BiasModel::GaussMarkov) {
        const Vector3 tau=c.gyroscope_bias.correlation_times_s?*c.gyroscope_bias.correlation_times_s:Vector3::Constant(*c.gyroscope_bias.correlation_time_s);
        rate.segment<3>(GyroBias)=-(estimate.gyro_bias_rad_s-truth.gyro_bias_rad_s).cwiseQuotient(tau);
    }
    rate[FrequencyBias]=estimate.fractional_frequency_drift_s_inv-truth.fractional_frequency_drift_s_inv;
    return rate;
}
}
int main() {
    test::Suite suite;
    suite.run("complete F finite differences, RW and GM, manifold attitude",[] {
        for(int mode:{0,1,2}) {
            auto c=test::configuration();
            if(mode==1){c.accelerometer_bias={BiasModel::GaussMarkov,30};c.gyroscope_bias={BiasModel::GaussMarkov,40};}
            if(mode==2){c.accelerometer_bias.model=BiasModel::GaussMarkov;c.accelerometer_bias.correlation_times_s=Vector3(20,30,50);
                c.accelerometer_bias.mean_reversion_target={.3,-.2,.1};c.gyroscope_bias.model=BiasModel::GaussMarkov;
                c.gyroscope_bias.correlation_times_s=Vector3(25,45,80);c.gyroscope_bias.mean_reversion_target={.01,.02,-.03};}
            auto s=test::state();s.velocity_ecef_m_s={40,-20,3};
            auto imu=test::stationaryImu(s);imu.angular_velocity_body_rad_s+=Vector3(.2,.3,-.1);
            imu.specific_force_body_m_s2+=Vector3(1,2,3);
            const auto F=NavigationEKF::linearizeDynamics(s,imu,c).F;
            const array<double,18> eps={1,1,1,.01,.01,.01,1e-5,1e-5,1e-5,.001,.001,.001,1e-6,1e-6,1e-6,1e-7,1e-8,.01};
            ErrorMatrix finite;
            for(int j=0;j<18;++j) {
                ErrorVector e=ErrorVector::Zero();e[j]=eps[j];
                finite.col(j)=(errorRate(test::perturb(s,e),s,imu,c)-errorRate(test::perturb(s,-e),s,imu,c))/(2*eps[j]);
            }
            test::near((finite-F).cwiseAbs().maxCoeff(),0,2e-7,"full F central difference");
        }
    });
    suite.run("analytic J2 plus centrifugal gravity gradient",[] {
        const Vector3 r=test::state().position_ecef_m;Matrix3 finite;
        for(int j=0;j<3;++j) {
            Vector3 d=Vector3::Zero();d[j]=10;
            finite.col(j)=(earth::effectiveGravity(r+d)-earth::effectiveGravity(r-d))/20;
        }
        test::near((finite-earth::effectiveGravityGradient(r)).norm(),0,1e-14,"gravity derivative");
    });
    suite.run("full F agrees with finite differences of implemented nominal flow",[] {
        auto s=test::state();s.velocity_ecef_m_s={20,30,-5};
        auto imu=test::stationaryImu(s);imu.angular_velocity_body_rad_s+=Vector3(.1,-.2,.15);
        auto c=test::configuration();c.accelerometer_bias={BiasModel::GaussMarkov,30};
        c.gyroscope_bias={BiasModel::GaussMarkov,40};
        const double dt=.001;
        const auto F=NavigationEKF::linearizeDynamics(s,imu,c).F;
        const auto truth_next=NavigationEKF::propagateNominal(s,imu,dt,c);
        ErrorMatrix finite;
        const array<double,18> steps={10,10,10,.1,.1,.1,1e-3,1e-3,1e-3,.01,.01,.01,1e-4,1e-4,1e-4,1e-7,1e-8,.01};
        for(int j=0;j<18;++j) {
            ErrorVector e=ErrorVector::Zero();e[j]=steps[j];
            const auto a=NavigationEKF::propagateNominal(test::perturb(s,e),imu,dt,c);
            const auto b=NavigationEKF::propagateNominal(test::perturb(s,-e),imu,dt,c);
            finite.col(j)=(test::difference(a,truth_next)-test::difference(b,truth_next))/(2*steps[j]);
        }
        // First-order transition comparison has O(dt^2) truncation and ECEF
        // subtraction roundoff. This tests the actual integrator, not only equations.
        test::near((finite-(ErrorMatrix::Identity()+F*dt)).cwiseAbs().maxCoeff(),0,1e-5,"nominal flow versus full F");
    });
    suite.run("Doppler receiver position velocity and oscillator derivatives",[] {
        const auto s=test::state();const auto o=test::doppler(s);
        const auto H=NavigationEKF::linearizeDoppler(s,o,1).H;
        for(int j=0;j<18;++j) {
            const double eps=j<3?1:(j==15?1e-8:1e-4);
            ErrorVector e=ErrorVector::Zero();e[j]=eps;
            const double plus=predictDoppler(test::perturb(s,e),o.satellite,o.nominal_frequency_hz,0).frequency_hz;
            const double minus=predictDoppler(test::perturb(s,-e),o.satellite,o.nominal_frequency_hz,0).frequency_hz;
            test::near((plus-minus)/(2*eps),H(0,j),j==15?1e-3:1e-6,"Doppler H column "+to_string(j));
        }
    });
    suite.run("satellite six-state sensitivity",[] {
        const auto s=test::state();const auto o=test::doppler(s);
        const auto p=predictDoppler(s,o.satellite,o.nominal_frequency_hz,0);
        for(int j=0;j<6;++j) {
            auto plus=o.satellite,minus=o.satellite;
            const double eps=j<3?1:.01;
            if(j<3){plus.position_m[j]+=eps;minus.position_m[j]-=eps;}
            else{plus.velocity_m_s[j-3]+=eps;minus.velocity_m_s[j-3]-=eps;}
            const double fd=(predictDoppler(s,plus,o.nominal_frequency_hz,0).frequency_hz-
                             predictDoppler(s,minus,o.nominal_frequency_hz,0).frequency_hz)/(2*eps);
            test::near(fd,p.satellite_sensitivity[j],1e-7,"satellite derivative");
        }
    });
    suite.run("magnetic attitude and optional spatial-gradient Jacobians",[] {
        const auto s=test::state();MagnetometerMeasurement m;
        m.reference_field_ecef={2e-5,-1e-5,4e-5};
        m.reference_gradient_per_m=(Matrix3()<<1e-10,2e-10,0,0,2e-10,0,1e-10,0,-1e-10).finished();
        const auto H=NavigationEKF::linearizeMagnetometer(s,m,Vector3::Zero(),Matrix3::Identity()).H;
        for(int j=0;j<18;++j) {
            const double eps=j<3?1:1e-5;ErrorVector e=ErrorVector::Zero();e[j]=eps;
            const auto a=test::perturb(s,e),b=test::perturb(s,-e);
            const Vector3 Ba=m.reference_field_ecef+(*m.reference_gradient_per_m)*(a.position_ecef_m-s.position_ecef_m);
            const Vector3 Bb=m.reference_field_ecef+(*m.reference_gradient_per_m)*(b.position_ecef_m-s.position_ecef_m);
            const Vector3 fd=(predictMagneticField(a,Ba)-predictMagneticField(b,Bb))/(2*eps);
            test::near((fd-H.col(j)).norm(),0,1e-13,"magnetic H column");
        }
    });
    suite.run("ellipsoidal altitude and bias Jacobians",[] {
        const auto s=test::state();BarometerMeasurement m;
        const auto H=NavigationEKF::linearizeBarometer(s,m,1).H;
        for(int j=0;j<18;++j) {
            const double eps=.1;ErrorVector e=ErrorVector::Zero();e[j]=eps;
            const double fd=(predictBarometer(test::perturb(s,e))-predictBarometer(test::perturb(s,-e)))/(2*eps);
            test::near(fd,H(0,j),2e-8,"barometer H column");
        }
    });
    suite.run("left attitude injection and exact local covariance reset",[] {
        const auto truth=test::state();ErrorVector e=ErrorVector::Zero();e.segment<3>(Attitude)=Vector3(.2,-.1,.15);
        const auto estimate=test::perturb(truth,e);
        const auto corrected=NavigationEKF::injectError(estimate,e);
        test::near(test::difference(corrected,truth).norm(),0,1e-12,"injection cancels known error");
        const auto reset=NavigationEKF::resetJacobian(e);
        for(int j=0;j<3;++j) {
            Vector3 d=Vector3::Zero();d[j]=1e-6;
            const Vector3 theta=e.segment<3>(Attitude);
            const Vector3 plus=rotationLog(rotationExp(-theta)*rotationExp(theta+d));
            const Vector3 minus=rotationLog(rotationExp(-theta)*rotationExp(theta-d));
            test::near(((plus-minus)/2e-6-reset.block<3,1>(Attitude,Attitude+j)).norm(),0,1e-9,"reset derivative");
        }
    });
    return suite.finish();
}
