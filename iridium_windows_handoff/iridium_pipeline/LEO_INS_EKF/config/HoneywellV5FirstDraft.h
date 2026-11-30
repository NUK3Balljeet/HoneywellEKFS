// User-selected first-draft calibration, supplied 2026-11-17. No re-estimation.
// Source asserted by operator: HoneywellV5_20261117_005329.csv, stationary,
// calibrated, level, +Z up. The navigation body axes are the recorded axes.
// These are deliberately ACTIVE provisional parameters, not certified values.
#pragma once
#include "NavigationConfig.h"
#include <cmath>
#include <iomanip>
#include <ostream>
namespace leo {
namespace honeywell_v5 {
inline constexpr const char* Profile="HoneywellV5FirstDraft_20261117";
inline const Vector3 B_A0(-0.2134458564625659,0.10562728357143532,0.025344754712728346);
inline const Vector3 B_G0(-0.00015757995154609496,-3.8749138851560354e-05,-4.540623218510387e-05);
inline const Vector3 Q_A(6.2128699544331315e-06,4.682497229564144e-06,8.656239113850053e-06);
inline const Vector3 Q_G(8.585017184911433e-08,1.8459421561297898e-07,1.8072518736373158e-07);
inline const Vector3 Q_BG(1.0145819295939582e-11,3.3095684585050996e-11,4.1039185420696204e-11);
inline const Vector3 Q_BA(9.278447305612582e-10,1.3465088988031553e-09,1.3190611983515626e-09);
inline const Vector3 TAU_A(892.4332014244479,423.46451157028105,804.9798548684231);
inline const Vector3 SIGMA_BA2(4.14019721659794e-07,2.8509936657835755e-07,5.309088460058046e-07);
inline constexpr double Q_H=0.0006543339135745086;
inline constexpr double R_H=0.00028042025769192935;
inline constexpr double GRAVITY_REFERENCE=9.799999999999999;
inline constexpr BiasModel GYRO_BIAS_MODEL=BiasModel::RandomWalk;
inline constexpr BiasModel ACCEL_BIAS_MODEL=BiasModel::GaussMarkov;
inline constexpr BiasModel BARO_BIAS_MODEL=BiasModel::RandomWalk;
inline const std::optional<Vector3> TAU_G=std::nullopt;
inline const std::optional<Vector3> SIGMA_BG2_LATENT=std::nullopt;
// Diagnostics only: never used as latent RW variance or process-noise inputs.
inline const Vector3 GYRO_MINUTE_VARIANCE(9.319104238134628e-10,2.590395607055848e-09,2.42615754060035e-09);
struct BarometerGMAlternative {double tau_s,sigma2_m2,q_m2_s;};
inline constexpr BarometerGMAlternative BARO_GM_ALTERNATIVE{525.8741160957807,0.28251857229258315,0.0010744722497090019};
}

inline void applyHoneywellV5FirstDraft(EKFConfiguration& c) {
    using namespace honeywell_v5;
    c.noise.accel_psd=Q_A;c.noise.gyro_psd=Q_G;
    c.noise.accel_bias_psd=Q_BA;c.noise.gyro_bias_psd=Q_BG;
    c.noise.barometer_bias_psd=Q_H;c.barometer.measurement_variance_m2=R_H;
    c.accelerometer_bias=BiasConfiguration{};
    c.accelerometer_bias.model=ACCEL_BIAS_MODEL;
    c.accelerometer_bias.correlation_times_s=TAU_A;
    c.accelerometer_bias.mean_reversion_target=B_A0;
    c.accelerometer_bias.initial_bias=B_A0;
    c.accelerometer_bias.stationary_variance=SIGMA_BA2;
    c.gyroscope_bias=BiasConfiguration{};
    c.gyroscope_bias.model=GYRO_BIAS_MODEL;
    c.gyroscope_bias.initial_bias=B_G0;
    // Supply only absent accel-bias initial deviations. Preserve explicit P0,
    // gyro initialization uncertainty and every unrelated navigation setting.
    if(!c.initial_covariance)for(int i=0;i<3;++i)
        if(!c.initial_error_std[AccelBias+i])c.initial_error_std[AccelBias+i]=std::sqrt(SIGMA_BA2[i]);
}

inline void printHoneywellV5FirstDraft(std::ostream& out,const EKFConfiguration& c) {
    const auto precision=out.precision();out<<std::setprecision(17);
    out<<"ACTIVE provisional profile="<<honeywell_v5::Profile<<" (user-selected; not certified)\n"
       <<"B_A0="<<c.accelerometer_bias.initial_bias->transpose()<<" m/s^2\n"
       <<"B_G0="<<c.gyroscope_bias.initial_bias->transpose()<<" rad/s\n"
       <<"Q_A="<<c.noise.accel_psd->transpose()<<" m^2/s^3\n"
       <<"Q_G="<<c.noise.gyro_psd->transpose()<<" rad^2/s\n"
       <<"Q_BA="<<c.noise.accel_bias_psd->transpose()<<" m^2/s^5\n"
       <<"Q_BG="<<c.noise.gyro_bias_psd->transpose()<<" rad^2/s^3\n"
       <<"TAU_A="<<c.accelerometer_bias.correlation_times_s->transpose()<<" s\n"
       <<"SIGMA_BA2="<<c.accelerometer_bias.stationary_variance->transpose()<<" m^2/s^4\n"
       <<"accel_mean_target="<<c.accelerometer_bias.mean_reversion_target.transpose()<<" m/s^2\n"
       <<"gyro_model=random_walk; accel_model=gauss_markov; baro_model=random_walk\n"
       <<"TAU_G=not_applicable; SIGMA_BG2_LATENT=not_applicable\n"
       <<"Q_H="<<*c.noise.barometer_bias_psd<<" m^2/s; R_H="<<*c.barometer.measurement_variance_m2<<" m^2\n"
       <<"GRAVITY_REFERENCE="<<honeywell_v5::GRAVITY_REFERENCE<<" m/s^2 (offset provenance only; ECEF gravity unchanged)\n"
       <<"GYRO_MINUTE_VARIANCE="<<honeywell_v5::GYRO_MINUTE_VARIANCE.transpose()<<" rad^2/s^2 (diagnostic only)\n"
       <<"BARO_GM_ALTERNATIVE inactive: tau_s="<<honeywell_v5::BARO_GM_ALTERNATIVE.tau_s
       <<" sigma2_m2="<<honeywell_v5::BARO_GM_ALTERNATIVE.sigma2_m2
       <<" q_m2_s="<<honeywell_v5::BARO_GM_ALTERNATIVE.q_m2_s<<'\n';
    out.precision(precision);
}
}
