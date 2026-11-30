// Purpose: Complete ECEF ESKF estimation logic. Inputs: calibrated, timestamped SI
// sensor frames and explicit uncertainty configuration. Outputs: 19-component
// nominal state, 18x18 covariance and acceptance/rejection diagnostics.
// Convention: delta x = estimate - truth; C_hat = Exp(delta theta) C_true.
#include "NavigationEKF.h"
#include "NavigationInput.h"
#include "QuaternionUtils.h"
#include "EarthModel.h"
#include "DopplerModel.h"
#include "MagnetometerModel.h"
#include "BarometerModel.h"
#include "CoordinateTransforms.h"
#include <Eigen/Cholesky>
#include <Eigen/Eigenvalues>
#include <unsupported/Eigen/MatrixFunctions>
#include <algorithm>
#include <cmath>
#include <sstream>
#include <stdexcept>
using namespace std;
namespace leo {
namespace {
bool nonnegative(double value) { return isfinite(value)&&value>=0; }
bool positive(double value) { return isfinite(value)&&value>0; }
double required(const optional<double>& value,const string& name,bool strictly_positive=false) {
    if(!value || !(strictly_positive?positive(*value):nonnegative(*value)))
        throw invalid_argument("Missing/invalid "+name);
    return *value;
}
Vector3 decayRates(const BiasConfiguration& bias) {
    if(!bias.mean_reversion_target.allFinite()||(bias.initial_bias&&!bias.initial_bias->allFinite()))
        throw invalid_argument("Non-finite bias mean/initial value");
    if(bias.model==BiasModel::RandomWalk) {
        if(bias.correlation_time_s||bias.correlation_times_s||bias.stationary_variance)
            throw invalid_argument("Random-walk bias has no correlation time/stationary variance");
        return Vector3::Zero();
    }
    if(bias.model==BiasModel::GaussMarkov) {
        if(bias.correlation_time_s&&bias.correlation_times_s)
            throw invalid_argument("Supply scalar OR per-axis bias correlation times");
        if(bias.correlation_times_s) {
            if(!bias.correlation_times_s->allFinite()||(bias.correlation_times_s->array()<=0).any())
                throw invalid_argument("Invalid per-axis bias correlation times");
            return bias.correlation_times_s->cwiseInverse();
        }
        return Vector3::Constant(1.0/required(bias.correlation_time_s,"bias correlation time",true));
    }
    throw invalid_argument("Bias model is unconfigured");
}
Vector3 predictBias(const Vector3& bias,const BiasConfiguration& c,const Vector3& rates,double dt) {
    if(c.model==BiasModel::RandomWalk)return bias;
    return c.mean_reversion_target+(bias-c.mean_reversion_target).cwiseProduct((-rates*dt).array().exp().matrix());
}
void validState(const NavigationState& s) {
    if(!isfinite(s.time_s)||!s.position_ecef_m.allFinite()||s.position_ecef_m.norm()<1
       ||!s.velocity_ecef_m_s.allFinite()||!s.accel_bias_m_s2.allFinite()||!s.gyro_bias_rad_s.allFinite()
       ||!isfinite(s.fractional_frequency_bias)||!isfinite(s.fractional_frequency_drift_s_inv)
       ||!isfinite(s.barometer_bias_m)) throw invalid_argument("Missing/invalid nominal navigation state");
    normalized(s.body_to_ecef);
}
double transmitterOffset(const DopplerObservation& o) {
    if(o.transmitter_already_corrected) {
        if(o.transmitter_offset_hz && *o.transmitter_offset_hz!=0)
            throw invalid_argument("TX offset would be corrected twice");
        return 0; // Explicit caller assertion, not an assumption about the transmitter.
    }
    if(!o.transmitter_offset_hz||!isfinite(*o.transmitter_offset_hz))
        throw invalid_argument("Transmitter frequency correction is uncharacterized");
    return *o.transmitter_offset_hz;
}
void requireCovariance(const Eigen::MatrixXd& value,const string& name) {
    string reason;
    if(!NavigationEKF::covarianceValid(value,&reason)) throw invalid_argument(name+": "+reason);
}
// Retract onto the known-height WGS-84 surface and transform the ENTIRE
// covariance, including position/oscillator cross terms. This is a stationary
// state constraint, not repeated independent copies of a height measurement.
void constrainHeight(NavigationState& state,ErrorMatrix& covariance,double height) {
    auto geo=ecefToGeodetic(state.position_ecef_m);
    const double e2=earth::Flattening*(2-earth::Flattening);
    const double s=sin(geo.latitude_rad),c=cos(geo.latitude_rad);
    const double denominator=1-e2*s*s;
    const double N=earth::SemiMajorAxisM/sqrt(denominator);
    const double M=earth::SemiMajorAxisM*(1-e2)/pow(denominator,1.5);
    if(N+geo.height_m<=0||M+geo.height_m<=0||N+height<=0||M+height<=0)
        throw invalid_argument("Fixed height is outside the local WGS-84 surface chart");
    const double sl=sin(geo.longitude_rad),cl=cos(geo.longitude_rad);
    const Vector3 east(-sl,cl,0),north(-s*cl,-s*sl,c);
    // Exact first derivative of ECEF -> (lat,lon,h_fixed) -> ECEF.
    const Matrix3 J=(N+height)/(N+geo.height_m)*(east*east.transpose())
                   +(M+height)/(M+geo.height_m)*(north*north.transpose());
    ErrorMatrix transform=ErrorMatrix::Identity();
    transform.block<3,3>(Position,Position)=J;
    const ErrorMatrix projected=transform*covariance*transform.transpose();
    covariance=0.5*(projected+projected.transpose());
    geo.height_m=height;state.position_ecef_m=geodeticToEcef(geo);
    validState(state);requireCovariance(covariance,"fixed-height covariance");
}
}

//============================================================
// 1. INITIALIZATION AND EXPLICIT CONFIGURATION VALIDATION
//============================================================
bool NavigationEKF::covarianceValid(const Eigen::MatrixXd& p,string* reason) {
    auto fail=[&](const string& why) {if(reason)*reason=why;return false;};
    if(p.rows()==0||p.rows()!=p.cols()||!p.allFinite()) return fail("non-square or non-finite covariance");
    // Scale to a correlation-like matrix before PSD checks: mixed state units
    // must not let large position variance hide negative frequency variance.
    Eigen::VectorXd inverse_scale(p.rows());
    for(Eigen::Index i=0;i<p.rows();++i) {
        if(p(i,i)<0) return fail("negative diagonal variance");
        if(p(i,i)==0 && (p.row(i).cwiseAbs().maxCoeff()!=0 || p.col(i).cwiseAbs().maxCoeff()!=0))
            return fail("zero variance has nonzero cross-covariance");
        inverse_scale[i]=p(i,i)>0 ? 1.0/sqrt(p(i,i)) : 1.0;
    }
    Eigen::MatrixXd scaled=Eigen::MatrixXd::Zero(p.rows(),p.cols());
    for(Eigen::Index i=0;i<p.rows();++i)
        for(Eigen::Index j=0;j<p.cols();++j)
            scaled(i,j)=inverse_scale[i]*p(i,j)*inverse_scale[j];
    if(!scaled.allFinite()) return fail("covariance scaling overflow");
    constexpr double RelativeRoundoffTolerance=1e-10;
    for(Eigen::Index i=0;i<p.rows();++i)
        for(Eigen::Index j=0;j<i;++j) {
            if(abs(scaled(i,j)-scaled(j,i))>RelativeRoundoffTolerance) return fail("asymmetric covariance");
            const double average=0.5*(scaled(i,j)+scaled(j,i));
            scaled(i,j)=average;scaled(j,i)=average;
        }
    Eigen::SelfAdjointEigenSolver<Eigen::MatrixXd> solver(scaled);
    if(solver.info()!=Eigen::Success || solver.eigenvalues().minCoeff() <
       -RelativeRoundoffTolerance*max(1.0,solver.eigenvalues().maxCoeff()))
        return fail("covariance is not positive semidefinite");
    return true; // Tolerates floating-point roundoff; never projects/clips eigenvalues.
}
vector<string> NavigationEKF::missingConfiguration(const EKFConfiguration& c) {
    vector<string> errors;
    const bool stationary=c.propagation_model==PropagationModel::StationaryNoImu;
    if(c.fixed_ellipsoidal_height_m&&(!stationary||!isfinite(*c.fixed_ellipsoidal_height_m)))
        errors.push_back("fixed ellipsoidal height requires stationary mode and a finite height");
    if(!stationary&&c.propagation_model!=PropagationModel::Inertial)
        errors.push_back("unknown propagation model");
    if(c.initial_fractional_frequency_bias&&!isfinite(*c.initial_fractional_frequency_bias))
        errors.push_back("initial fractional frequency bias must be finite");
    if(c.initial_fractional_frequency_drift_s_inv&&!isfinite(*c.initial_fractional_frequency_drift_s_inv))
        errors.push_back("initial fractional frequency drift must be finite");
    auto checkVector=[&](const optional<Vector3>& p,const string& name) {
        if(!p||!p->allFinite()||(p->array()<0).any()) errors.push_back(name+" PSD (3 axes)");
    };
    if(!stationary) {
        checkVector(c.noise.accel_psd,"accelerometer white noise");
        checkVector(c.noise.gyro_psd,"gyroscope white noise");
        checkVector(c.noise.accel_bias_psd,"accelerometer bias driving noise");
        checkVector(c.noise.gyro_bias_psd,"gyroscope bias driving noise");
        if(!c.noise.barometer_bias_psd||!nonnegative(*c.noise.barometer_bias_psd))
            errors.push_back("barometer bias PSD");
    }
    for(const auto& entry:vector<pair<optional<double>,string>>{
        {c.noise.frequency_psd,"fractional frequency PSD"},
        {c.noise.frequency_drift_psd,"frequency drift PSD"}})
        if(!entry.first||!nonnegative(*entry.first)) errors.push_back(entry.second);
    if(!stationary) {
        for(const auto& entry:vector<pair<BiasConfiguration,string>>{
            {c.accelerometer_bias,"accelerometer"},{c.gyroscope_bias,"gyroscope"}}) {
            try {
                const auto rate=decayRates(entry.first);
                if(entry.first.stationary_variance) {
                    const auto& v=*entry.first.stationary_variance;
                    const auto& q=entry.second=="accelerometer"?c.noise.accel_bias_psd:c.noise.gyro_bias_psd;
                    if(!v.allFinite()||(v.array()<0).any()||!q)
                        throw invalid_argument("Invalid/missing stationary variance or driving PSD");
                    for(int i=0;i<3;++i) {
                        const double expected=2*v[i]*rate[i];
                        if(!isfinite((*q)[i])||abs((*q)[i]-expected)>1e-10*max(abs(expected),abs((*q)[i])))
                            throw invalid_argument("GM q, stationary variance and tau are inconsistent");
                    }
                }
            } catch(const exception& error) {errors.push_back(entry.second+" "+error.what());}
        }
    }
    const bool any_std=any_of(c.initial_error_std.begin(),c.initial_error_std.end(),[](const auto& x){return x.has_value();});
    if(c.initial_covariance) {
        string why;
        if(!covarianceValid(*c.initial_covariance,&why)) errors.push_back("initial covariance: "+why);
        if(any_std) errors.push_back("supply either initial covariance or standard deviations, not both");
    } else {
        for(int i=0;i<ErrorSize;++i)
            if(!c.initial_error_std[i]||!nonnegative(*c.initial_error_std[i]))
                errors.push_back("initial error standard deviation ["+to_string(i)+"]");
    }
    if(!stationary&&(!c.maximum_imu_hold_s||!positive(*c.maximum_imu_hold_s))) errors.push_back("maximum IMU hold time");
    if(!positive(c.maximum_propagation_step_s)) errors.push_back("maximum numerical propagation step");
    return errors;
}
void NavigationEKF::initialize(const NavigationState& initial,const EKFConfiguration& c) {
    const auto errors=missingConfiguration(c);
    if(!errors.empty()) {
        ostringstream message;message<<"Filter initialization refused. Configure:";
        for(const auto& error:errors) message<<"\n - "<<error;
        throw invalid_argument(message.str());
    }
    NavigationState normalized_initial=initial;
    if(c.initial_fractional_frequency_bias)
        normalized_initial.fractional_frequency_bias=*c.initial_fractional_frequency_bias;
    if(c.initial_fractional_frequency_drift_s_inv)
        normalized_initial.fractional_frequency_drift_s_inv=*c.initial_fractional_frequency_drift_s_inv;
    if(c.accelerometer_bias.initial_bias)normalized_initial.accel_bias_m_s2=*c.accelerometer_bias.initial_bias;
    if(c.gyroscope_bias.initial_bias)normalized_initial.gyro_bias_rad_s=*c.gyroscope_bias.initial_bias;
    validState(normalized_initial);
    normalized_initial.body_to_ecef=normalized(initial.body_to_ecef);
    ErrorMatrix initial_p;
    if(c.initial_covariance) initial_p=0.5*(*c.initial_covariance+c.initial_covariance->transpose());
    else {
        initial_p.setZero();
        for(int i=0;i<ErrorSize;++i) initial_p(i,i)=pow(*c.initial_error_std[i],2);
    }
    requireCovariance(initial_p,"initial P");
    if(c.propagation_model==PropagationModel::StationaryNoImu) {
        if(normalized_initial.velocity_ecef_m_s.squaredNorm()!=0)
            throw invalid_argument("Stationary-no-IMU mode requires exactly zero ECEF velocity");
        // Keep the existing 18-error representation. Only position/epsilon/d
        // are active here; nuisance states are not claimed calibrated sensors.
        for(int index=0;index<ErrorSize;++index)
            if(!(index>=Position&&index<Velocity)&&index!=FrequencyBias&&index!=FrequencyDrift)
                if(initial_p.row(index).cwiseAbs().maxCoeff()!=0||initial_p.col(index).cwiseAbs().maxCoeff()!=0)
                    throw invalid_argument("Stationary-no-IMU mode requires inactive covariance rows/columns zero");
    }
    if(c.fixed_ellipsoidal_height_m)
        constrainHeight(normalized_initial,initial_p,*c.fixed_ellipsoidal_height_m);
    // Commit only after every initialization check passed, including overflow.
    state_=normalized_initial;configuration_=c;covariance_=initial_p;
    held_imu_.reset();diagnostics_=EKFDiagnostics{};initialized_=true;
}
const NavigationState& NavigationEKF::getState() const {
    if(!initialized_) throw logic_error("Filter not initialized");
    return state_;
}
const ErrorMatrix& NavigationEKF::getCovariance() const {
    if(!initialized_) throw logic_error("Filter not initialized");
    return covariance_;
}
const EKFDiagnostics& NavigationEKF::getDiagnostics() const { return diagnostics_; }

//============================================================
// 2. NONLINEAR INS STATE PROPAGATION
//============================================================
NavigationState NavigationEKF::propagateNominal(const NavigationState& s,const ImuMeasurement& imu,
                                                double dt,const EKFConfiguration& c) {
    validState(s);
    if(!isfinite(dt)||dt<0||!imu.valid||!imu.specific_force_body_m_s2.allFinite()
       ||!imu.angular_velocity_body_rad_s.allFinite()) throw invalid_argument("Invalid propagation input");
    if(dt==0) return s;
    const Vector3 accel_rate=decayRates(c.accelerometer_bias),gyro_rate=decayRates(c.gyroscope_bias);
    const Vector3 ba_mid=predictBias(s.accel_bias_m_s2,c.accelerometer_bias,accel_rate,dt/2);
    const Vector3 ba_end=predictBias(s.accel_bias_m_s2,c.accelerometer_bias,accel_rate,dt);
    const Vector3 bg_mid=predictBias(s.gyro_bias_rad_s,c.gyroscope_bias,gyro_rate,dt/2);
    const Vector3 omega_body=imu.angular_velocity_body_rad_s-bg_mid;
    // Left Earth rotation and right body rotation. Exact for constant body rate
    // and constant bias; midpoint bias approximation for Gauss-Markov evolution.
    const auto half=rotationExp(-earth::rotationVector()*dt/2)*s.body_to_ecef*rotationExp(omega_body*dt/2);
    const auto end=rotationExp(-earth::rotationVector()*dt)*s.body_to_ecef*rotationExp(omega_body*dt);
    auto acceleration=[&](const Vector3& r,const Vector3& v,const Eigen::Quaterniond& q,const Vector3& ba)->Vector3 {
        return rotationMatrix(q)*(imu.specific_force_body_m_s2-ba)+earth::effectiveGravity(r)
               -2*earth::rotationVector().cross(v);
    };
    // RK4 translation with stage attitudes; centrifugal acceleration appears ONLY
    // in effectiveGravity, and the gravitational model itself excludes it.
    const Vector3 r1=s.velocity_ecef_m_s;
    const Vector3 v1=acceleration(s.position_ecef_m,s.velocity_ecef_m_s,s.body_to_ecef,s.accel_bias_m_s2);
    const Vector3 r2=s.velocity_ecef_m_s+v1*dt/2;
    const Vector3 v2=acceleration(s.position_ecef_m+r1*dt/2,r2,half,ba_mid);
    const Vector3 r3=s.velocity_ecef_m_s+v2*dt/2;
    const Vector3 v3=acceleration(s.position_ecef_m+r2*dt/2,r3,half,ba_mid);
    const Vector3 r4=s.velocity_ecef_m_s+v3*dt;
    const Vector3 v4=acceleration(s.position_ecef_m+r3*dt,r4,end,ba_end);
    NavigationState result=s;
    result.time_s+=dt;
    result.position_ecef_m+=dt/6*(r1+2*r2+2*r3+r4);
    result.velocity_ecef_m_s+=dt/6*(v1+2*v2+2*v3+v4);
    result.body_to_ecef=normalized(end);
    result.accel_bias_m_s2=ba_end;
    result.gyro_bias_rad_s=predictBias(s.gyro_bias_rad_s,c.gyroscope_bias,gyro_rate,dt);
    result.fractional_frequency_bias+=s.fractional_frequency_drift_s_inv*dt;
    validState(result);
    return result;
}

//============================================================
// 3. ERROR-STATE SYSTEM AND CONTINUOUS NOISE MATRICES
//============================================================
ContinuousModel NavigationEKF::linearizeDynamics(const NavigationState& s,const ImuMeasurement& imu,
                                                 const EKFConfiguration& c) {
    validState(s);
    if(!imu.valid||!imu.specific_force_body_m_s2.allFinite()) throw invalid_argument("Invalid IMU for F");
    ContinuousModel model;
    model.F.setZero();model.G.setZero();model.Qc.setZero();
    const Matrix3 C=rotationMatrix(s.body_to_ecef),omega=skew(earth::rotationVector());
    const Vector3 force=C*(imu.specific_force_body_m_s2-s.accel_bias_m_s2);
    model.F.block<3,3>(Position,Velocity)=Matrix3::Identity();
    model.F.block<3,3>(Velocity,Position)=earth::effectiveGravityGradient(s.position_ecef_m);
    model.F.block<3,3>(Velocity,Velocity)=-2*omega;
    model.F.block<3,3>(Velocity,Attitude)=-skew(force);
    model.F.block<3,3>(Velocity,AccelBias)=-C;
    model.F.block<3,3>(Attitude,Attitude)=-omega;
    model.F.block<3,3>(Attitude,GyroBias)=-C;
    model.F.block<3,3>(AccelBias,AccelBias)=(-decayRates(c.accelerometer_bias)).asDiagonal();
    model.F.block<3,3>(GyroBias,GyroBias)=(-decayRates(c.gyroscope_bias)).asDiagonal();
    model.F(FrequencyBias,FrequencyDrift)=1;
    // Measured IMU = true + true_bias + measurement_noise. Hence measurement
    // noise enters estimate-minus-truth with +C; true bias driving noises with -I.
    model.G.block<3,3>(Velocity,0)=C;
    model.G.block<3,3>(Attitude,3)=C;
    model.G.block<3,3>(AccelBias,6)=-Matrix3::Identity();
    model.G.block<3,3>(GyroBias,9)=-Matrix3::Identity();
    model.G(FrequencyBias,12)=-1;model.G(FrequencyDrift,13)=-1;model.G(BaroBias,14)=-1;
    const array<optional<Vector3>,4> noise={c.noise.accel_psd,c.noise.gyro_psd,c.noise.accel_bias_psd,c.noise.gyro_bias_psd};
    for(int group=0;group<4;++group) {
        if(!noise[group]||!noise[group]->allFinite()||(noise[group]->array()<0).any())
            throw invalid_argument("Missing/invalid IMU process PSD");
        model.Qc.block<3,3>(group*3,group*3)=noise[group]->asDiagonal();
    }
    model.Qc(12,12)=required(c.noise.frequency_psd,"fractional frequency PSD");
    model.Qc(13,13)=required(c.noise.frequency_drift_psd,"frequency drift PSD");
    model.Qc(14,14)=required(c.noise.barometer_bias_psd,"barometer bias PSD");
    return model;
}

//============================================================
// 4. VAN LOAN DISCRETIZATION AND COVARIANCE PROPAGATION
//============================================================
DiscreteModel NavigationEKF::discretize(const ErrorMatrix& F,const ErrorMatrix& L,double dt) {
    if(!F.allFinite()||!isfinite(dt)||dt<0) throw invalid_argument("Invalid discretization input");
    requireCovariance(L,"continuous state noise");
    // exp([F L;0 -F^T] dt) = [Phi B;0 Phi^-T], Qd = B Phi^T.
    // Dynamic storage avoids oversized Eigen stack temporaries in the 36x36 exp.
    Eigen::MatrixXd van_loan=Eigen::MatrixXd::Zero(36,36);
    van_loan.topLeftCorner(18,18)=F;
    van_loan.topRightCorner(18,18)=L;
    van_loan.bottomRightCorner(18,18)=-F.transpose();
    const Eigen::MatrixXd exponential=(van_loan*dt).exp();
    if(!exponential.allFinite()) throw runtime_error("Van Loan exponential failed");
    DiscreteModel result;
    result.transition=exponential.topLeftCorner(18,18);
    result.process_covariance=exponential.topRightCorner(18,18)*result.transition.transpose();
    result.process_covariance=0.5*(result.process_covariance+result.process_covariance.transpose()).eval();
    requireCovariance(result.process_covariance,"discrete process noise");
    return result;
}
void NavigationEKF::propagateTo(double time) {
    if(time<state_.time_s) throw invalid_argument("Delayed observation: state history/replay is not implemented");
    if(time==state_.time_s) return;
    if(configuration_.propagation_model==PropagationModel::StationaryNoImu) {
        const double dt=time-state_.time_s;
        ErrorMatrix F=ErrorMatrix::Zero(),L=ErrorMatrix::Zero();
        F(FrequencyBias,FrequencyDrift)=1;
        L(FrequencyBias,FrequencyBias)=*configuration_.noise.frequency_psd;
        L(FrequencyDrift,FrequencyDrift)=*configuration_.noise.frequency_drift_psd;
        const auto discrete=discretize(F,L,dt);
        const ErrorMatrix p=discrete.transition*covariance_*discrete.transition.transpose()+discrete.process_covariance;
        requireCovariance(p,"stationary propagated covariance");
        covariance_=0.5*(p+p.transpose());
        state_.fractional_frequency_bias+=state_.fractional_frequency_drift_s_inv*dt;
        state_.time_s=time;validState(state_);
        ++diagnostics_.propagated_steps;
        return; // No IMU, gravity integration or invented sensor samples.
    }
    if(!held_imu_) throw invalid_argument("No preceding IMU sample for forward-hold propagation");
    if(time-held_imu_->time_s>*configuration_.maximum_imu_hold_s)
        throw invalid_argument("IMU hold exceeds configured maximum: acquisition gap");
    while(state_.time_s<time) {
        const double dt=min(time-state_.time_s,configuration_.maximum_propagation_step_s);
        if(state_.time_s+dt==state_.time_s) throw runtime_error("Propagation time cannot advance");
        // Freeze F,G at the nominal midpoint, not at a stale external observation.
        const auto midpoint=propagateNominal(state_,*held_imu_,dt/2,configuration_);
        const auto continuous=linearizeDynamics(midpoint,*held_imu_,configuration_);
        const ErrorMatrix L=continuous.G*continuous.Qc*continuous.G.transpose();
        const auto discrete=discretize(continuous.F,L,dt);
        const ErrorMatrix predicted=discrete.transition*covariance_*discrete.transition.transpose()+discrete.process_covariance;
        requireCovariance(predicted,"propagated covariance");
        covariance_=0.5*(predicted+predicted.transpose());
        state_=propagateNominal(state_,*held_imu_,dt,configuration_);
        ++diagnostics_.propagated_steps;
    }
    state_.time_s=time;
}

//============================================================
// 5. MEASUREMENT MODELS, SCHEDULING, VALIDATION AND JOSEPH UPDATE
//============================================================
LinearizedMeasurement NavigationEKF::linearizeDoppler(const NavigationState& s,const DopplerObservation& o,double variance) {
    const auto prediction=predictDoppler(s,o.satellite,o.nominal_frequency_hz,transmitterOffset(o));
    LinearizedMeasurement m;
    m.residual=Eigen::VectorXd::Constant(1,prediction.frequency_hz-o.measured_doppler_hz);
    m.H=Eigen::MatrixXd::Zero(1,18);
    m.H.block<1,3>(0,Position)=prediction.receiver_position_sensitivity;
    m.H.block<1,3>(0,Velocity)=prediction.receiver_velocity_sensitivity;
    m.H(0,FrequencyBias)=o.nominal_frequency_hz;
    m.R=Eigen::MatrixXd::Constant(1,1,variance);
    return m;
}
LinearizedMeasurement NavigationEKF::linearizeMagnetometer(const NavigationState& s,const MagnetometerMeasurement& o,
                                                          const Vector3& observed,const Matrix3& covariance) {
    const Matrix3 Ct=rotationMatrix(s.body_to_ecef).transpose();
    LinearizedMeasurement m;
    m.residual=predictMagneticField(s,o.reference_field_ecef)-observed;
    m.H=Eigen::MatrixXd::Zero(3,18);
    m.H.block<3,3>(0,Attitude)=Ct*skew(o.reference_field_ecef);
    if(o.reference_gradient_per_m) m.H.block<3,3>(0,Position)=Ct*(*o.reference_gradient_per_m);
    m.R=covariance;
    return m;
}
LinearizedMeasurement NavigationEKF::linearizeBarometer(const NavigationState& s,const BarometerMeasurement& o,double variance) {
    LinearizedMeasurement m;
    m.residual=Eigen::VectorXd::Constant(1,predictBarometer(s)-o.altitude_m);
    m.H=Eigen::MatrixXd::Zero(1,18);
    m.H.block<1,3>(0,Position)=ellipsoidalHeightGradient(s.position_ecef_m).transpose();
    m.H(0,BaroBias)=1;
    m.R=Eigen::MatrixXd::Constant(1,1,variance);
    return m;
}
void NavigationEKF::reject(const string& type,double time,const string& reason,const string& id) {
    ++diagnostics_.rejected_measurements;
    diagnostics_.last_frame.push_back({type,id,time,false,reason,nullopt});
}
void NavigationEKF::measurementUpdate(const LinearizedMeasurement& m,double gate,const string& type,double time,const string& id) {
    if(!positive(gate)||!m.residual.allFinite()||!m.H.allFinite()||m.H.cols()!=18
       ||m.H.rows()!=m.residual.size()||m.R.rows()!=m.residual.size()||m.R.cols()!=m.residual.size()) {
        reject(type,time,"Invalid measurement, Jacobian or NIS gate",id);return;
    }
    string reason;
    if(!covarianceValid(m.R,&reason)) {reject(type,time,"Invalid measurement covariance: "+reason,id);return;}
    // Require positive definite R, including for 3-axis magnetic measurements.
    Eigen::LDLT<Eigen::MatrixXd> r_solver(m.R);
    if(r_solver.info()!=Eigen::Success || (r_solver.vectorD().array()<=0).any()) {
        reject(type,time,"Measurement covariance must be positive definite",id);return;
    }
    const Eigen::MatrixXd S=m.H*covariance_*m.H.transpose()+m.R;
    if(!S.allFinite()) throw runtime_error("Non-finite innovation covariance");
    Eigen::LDLT<Eigen::MatrixXd> solver(S);
    if(solver.info()!=Eigen::Success||(solver.vectorD().array()<=0).any())
        throw runtime_error("Singular/invalid innovation covariance");
    const double nis=m.residual.dot(solver.solve(m.residual));
    if(!isfinite(nis)||nis<0) throw runtime_error("Invalid NIS");
    if(nis>gate) {
        reject(type,time,"NIS gate exceeded",id);diagnostics_.last_frame.back().nis=nis;return;
    }
    const Eigen::MatrixXd K=solver.solve(m.H*covariance_).transpose();
    if(!K.allFinite()) throw runtime_error("Kalman solve failed");
    const ErrorVector estimated_error=K*m.residual;
    const ErrorMatrix IminusKH=ErrorMatrix::Identity()-K*m.H;
    const ErrorMatrix joseph=IminusKH*covariance_*IminusKH.transpose()+K*m.R*K.transpose();
    requireCovariance(joseph,"Joseph covariance");
    auto corrected=injectError(state_,estimated_error);
    const ErrorMatrix reset=resetJacobian(estimated_error);
    ErrorMatrix corrected_covariance=reset*joseph*reset.transpose();
    requireCovariance(corrected_covariance,"reset covariance");
    if(configuration_.fixed_ellipsoidal_height_m)
        constrainHeight(corrected,corrected_covariance,*configuration_.fixed_ellipsoidal_height_m);
    state_=corrected;covariance_=0.5*(corrected_covariance+corrected_covariance.transpose());
    ++diagnostics_.accepted_measurements;
    diagnostics_.last_frame.push_back({type,id,time,true,"Accepted",nis});
    // estimated_error is local and discarded: error mean is reset to zero, NOT P.
}
void NavigationEKF::updateMagnetometer(const MagnetometerMeasurement& o) {
    optional<LinearizedMeasurement> measurement;
    double gate=0;
    try {
        if(!o.valid||!o.reference_valid) throw invalid_argument("Invalid magnetic measurement/reference");
        const auto& c=configuration_.magnetometer;
        gate=required(c.nis_gate,"magnetometer NIS gate",true);
        const double norm_limit=required(c.maximum_field_norm_error,"magnetic norm consistency limit");
        const Vector3 calibrated=calibratedMagneticField(o,c);
        if(!o.reference_field_ecef.allFinite()||o.reference_field_ecef.norm()==0
           ||abs(calibrated.norm()-o.reference_field_ecef.norm())>norm_limit)
            throw invalid_argument("Magnetic field strength inconsistent with reference");
        auto covariance=o.measurement_covariance ? o.measurement_covariance : c.measurement_covariance;
        if(!covariance && c.sensor_measurement_covariance) {
            if(!c.sensor_covariance_applicability_verified)
                throw invalid_argument("Empirical magnetic covariance applicability not verified for this mode/units/timing");
            if(!c.sensor_to_body_rotation)
                throw invalid_argument("Measured magnetic covariance requires the actual sensor-to-body rotation");
            requireCovariance(*c.sensor_measurement_covariance,"sensor-frame magnetic covariance");
            covariance=sensorCovarianceToBody(*c.sensor_measurement_covariance,*c.sensor_to_body_rotation);
        }
        if(!covariance) throw invalid_argument("Missing magnetometer measurement covariance");
        requireCovariance(*covariance,"magnetometer covariance");
        if(!o.already_calibrated) *covariance=(*c.soft_iron)*(*covariance)*c.soft_iron->transpose();
        if(o.covariance_includes_reference) {
            if(o.reference_covariance_ecef) throw invalid_argument("Magnetic reference uncertainty would be counted twice");
        } else {
            if(!o.reference_covariance_ecef) throw invalid_argument("Magnetic reference uncertainty is uncharacterized");
            requireCovariance(*o.reference_covariance_ecef,"magnetic reference covariance");
            const Matrix3 C=rotationMatrix(state_.body_to_ecef);
            *covariance+=C.transpose()*(*o.reference_covariance_ecef)*C;
        }
        if(o.reference_gradient_per_m&&!o.reference_gradient_per_m->allFinite())
            throw invalid_argument("Invalid magnetic spatial gradient");
        measurement=linearizeMagnetometer(state_,o,calibrated,*covariance);
    } catch(const invalid_argument& error) {reject("magnetometer",o.time_s,error.what());return;}
    measurementUpdate(*measurement,gate,"magnetometer",o.time_s);
}
void NavigationEKF::updateBarometer(const BarometerMeasurement& o) {
    optional<LinearizedMeasurement> measurement;
    double gate=0;
    try {
        if(!o.valid||!isfinite(o.altitude_m)) throw invalid_argument("Invalid barometer measurement");
        if(o.datum!=AltitudeDatum::Wgs84Ellipsoidal) throw invalid_argument("Barometer datum must be preprocessed to WGS-84 ellipsoidal");
        gate=required(configuration_.barometer.nis_gate,"barometer NIS gate",true);
        const auto variance=o.variance_m2 ? o.variance_m2 : configuration_.barometer.measurement_variance_m2;
        measurement=linearizeBarometer(state_,o,required(variance,"barometer variance",true));
    } catch(const invalid_argument& error) {reject("barometer",o.time_s,error.what());return;}
    measurementUpdate(*measurement,gate,"barometer",o.time_s);
}
void NavigationEKF::updateDoppler(const DopplerObservation& o,const EventTime& time) {
    optional<LinearizedMeasurement> measurement;
    double gate=0;
    try {
        if(!o.valid||o.association!=AssociationStatus::Verified||o.satellite_id.empty()
           ||o.satellite.satellite_id!=o.satellite_id) throw invalid_argument("Invalid/unverified satellite association");
        requireEcef(o.satellite);
        if(o.sample_timing&&(o.sample_timing->quality.find("INVALID")!=string::npos||
                            o.sample_timing->quality.find("DISCONTINUITY")!=string::npos))
            throw invalid_argument("Invalid/discontinuous raw-sample timing; re-anchor the segment");
        if(o.utc_unix_ns||o.satellite.utc_unix_ns||time.utc_unix_ns){
            if(!o.utc_unix_ns||!o.satellite.utc_unix_ns||!time.utc_unix_ns||
               *o.utc_unix_ns!=*o.satellite.utc_unix_ns||*o.utc_unix_ns!=*time.utc_unix_ns||
               (o.sample_timing&&o.sample_timing->utc_ns!=*o.utc_unix_ns))
                throw invalid_argument("Sample/observation/satellite/event integer UTC mismatch");
            if(abs(o.utc_unix_s-sdrutc::orbitSeconds(*o.utc_unix_ns))>1e-6)
                throw invalid_argument("Integer UTC and orbit-seconds view differ");
        }
        gate=required(configuration_.doppler.nis_gate,"Doppler NIS gate",true);
        const double maximum_clock_error=required(configuration_.doppler.maximum_utc_uncertainty_s,"UTC uncertainty limit",true);
        if(!time.utc_synchronized||!time.utc_unix_s||!time.utc_uncertainty_s
           ||!isfinite(*time.utc_unix_s)||!nonnegative(*time.utc_uncertainty_s)||*time.utc_uncertainty_s>maximum_clock_error)
            throw invalid_argument("Missing/inadequately synchronized absolute UTC");
        // 1 us only accommodates Unix-double roundoff; no retiming is performed.
        if(!isfinite(o.utc_unix_s)||!isfinite(o.satellite.utc_unix_s)
           ||abs(o.utc_unix_s-*time.utc_unix_s)>1e-6||abs(o.satellite.utc_unix_s-o.utc_unix_s)>1e-6)
            throw invalid_argument("Observation and satellite state UTC differ");
        if(!o.satellite.tle_epoch_utc_s||!o.satellite.tle_age_s
           ||!isfinite(*o.satellite.tle_epoch_utc_s)||!nonnegative(*o.satellite.tle_age_s)
           ||abs(*o.satellite.tle_age_s-abs(o.utc_unix_s-*o.satellite.tle_epoch_utc_s))>1e-6)
            throw invalid_argument("Missing/inconsistent TLE epoch and age");
        if(configuration_.doppler.maximum_tle_age_s &&
           (!nonnegative(*configuration_.doppler.maximum_tle_age_s)||*o.satellite.tle_age_s>*configuration_.doppler.maximum_tle_age_s))
            throw invalid_argument("TLE age exceeds configured bound");
        if(!isfinite(o.measured_doppler_hz)) throw invalid_argument("Non-finite measured Doppler");
        const auto prediction=predictDoppler(state_,o.satellite,o.nominal_frequency_hz,transmitterOffset(o));
        if(o.satellite.covariance) requireCovariance(*o.satellite.covariance,"satellite covariance");
        double variance=0;
        if(o.validated_total_variance_hz2) {
            if(!o.total_variance_model_validated) throw invalid_argument("Total Doppler uncertainty model not validated");
            variance=required(o.validated_total_variance_hz2,"total Doppler variance",true);
        } else {
            const double sdr=required(o.sdr_standard_deviation_hz,"SDR frequency standard deviation",true);
            variance=sdr*sdr+required(o.transmitter_variance_hz2,"TX residual variance")
                             +required(o.other_independent_variance_hz2,"other independent Doppler variance");
            if(o.satellite.covariance) {
                if(o.alternative_orbit_variance_hz2) throw invalid_argument("Orbit variance would be counted twice");
                requireCovariance(*o.satellite.covariance,"satellite covariance");
                variance+=(prediction.satellite_sensitivity*(*o.satellite.covariance)*prediction.satellite_sensitivity.transpose())(0,0);
            } else {
                if(!o.alternative_orbit_model_validated) throw invalid_argument("Satellite covariance/validated alternative orbit model missing");
                variance+=required(o.alternative_orbit_variance_hz2,"alternative orbit variance");
            }
        }
        if(!positive(variance)) throw invalid_argument("Invalid total Doppler variance");
        measurement=linearizeDoppler(state_,o,variance);
    } catch(const invalid_argument& error) {reject("Doppler",o.time_s,error.what(),o.satellite_id);return;}
    measurementUpdate(*measurement,gate,"Doppler",o.time_s,o.satellite_id);
}
void NavigationEKF::step(const NavigationInputFrame& input) {
    if(!initialized_) throw logic_error("Filter not initialized");
    // Transactional fatal-error behavior: bad timing/numerics cannot leave a half
    // advanced state. Rejected individual measurements still produce diagnostics.
    NavigationEKF next=*this;
    next.processFrame(input);
    *this=move(next);
}
void NavigationEKF::processFrame(const NavigationInputFrame& input) {
    validateInputFrameTiming(input);
    if(configuration_.propagation_model==PropagationModel::StationaryNoImu&&
       (input.imu||input.barometer||input.magnetometer))
        throw invalid_argument("Stationary-no-IMU replay accepts Doppler only; no fabricated sensor observations");
    diagnostics_.last_frame.clear();
    propagateTo(input.time.monotonic_s);
    // Corrections at t use the prior IMU interval. New IMU begins [t,next).
    if(input.magnetometer) updateMagnetometer(*input.magnetometer);
    if(input.barometer) updateBarometer(*input.barometer);
    for(const auto& o:input.doppler) updateDoppler(o,input.time);
    if(input.imu) {
        if(input.imu->valid&&input.imu->specific_force_body_m_s2.allFinite()&&input.imu->angular_velocity_body_rad_s.allFinite())
            held_imu_=input.imu;
        else reject("IMU",input.time.monotonic_s,"Invalid IMU sample; previous hold policy still applies");
    }
}

//============================================================
// 6. ERROR INJECTION AND COVARIANCE RESET
//============================================================
NavigationState NavigationEKF::injectError(const NavigationState& s,const ErrorVector& e) {
    if(!e.allFinite()) throw invalid_argument("Non-finite error injection");
    NavigationState corrected=s;
    corrected.position_ecef_m-=e.segment<3>(Position);
    corrected.velocity_ecef_m_s-=e.segment<3>(Velocity);
    corrected.body_to_ecef=correctLeft(s.body_to_ecef,e.segment<3>(Attitude));
    corrected.accel_bias_m_s2-=e.segment<3>(AccelBias);
    corrected.gyro_bias_rad_s-=e.segment<3>(GyroBias);
    corrected.fractional_frequency_bias-=e[FrequencyBias];
    corrected.fractional_frequency_drift_s_inv-=e[FrequencyDrift];
    corrected.barometer_bias_m-=e[BaroBias];
    validState(corrected);
    return corrected;
}
ErrorMatrix NavigationEKF::resetJacobian(const ErrorVector& e) {
    if(!e.allFinite()) throw invalid_argument("Non-finite reset error");
    ErrorMatrix reset=ErrorMatrix::Identity();
    // d Log(Exp(-e_hat) Exp(e_hat + perturbation))/d perturbation
    // = Jr(e_hat) = I - [e_hat]/2 + ... for this estimate-minus-truth convention.
    reset.block<3,3>(Attitude,Attitude)=rightJacobian(e.segment<3>(Attitude));
    return reset;
}
}
