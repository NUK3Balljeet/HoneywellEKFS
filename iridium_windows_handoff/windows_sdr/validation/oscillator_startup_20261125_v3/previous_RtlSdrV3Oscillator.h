// User-selected RTL-SDR Blog V3 oscillator assumptions, 2026-11-23.
// These are configurable engineering priors, NOT measured/manufacturer PSDs.
// epsilon is fractional reported-frequency error; d is its rate, NOT clock time.
#pragma once
#include "NavigationConfig.h"
#include <cmath>
#include <iomanip>
#include <ostream>

namespace leo {
namespace rtl_sdr_v3 {
inline constexpr double InitialEpsilon = 0.0;
inline constexpr double InitialDriftSInv = 0.0;
// Uniform [-3 ppm,+3 ppm] assumed range, not a +/-3-sigma statement.
inline constexpr double EpsilonMaximum = 3e-6;
inline constexpr double InitialEpsilonVariance = EpsilonMaximum*EpsilonMaximum/3.0;
inline constexpr double InitialDriftStdSInv = 1e-8;
inline constexpr double InitialDriftVariance = InitialDriftStdSInv*InitialDriftStdSInv;
// Independent continuous-white-noise covariance intensities.
inline constexpr double EpsilonPsd = (1e-7*1e-7)/30.0; // 1/s
inline constexpr double DriftPsd = (1e-8*1e-8)/30.0;   // 1/s^3
}

inline void applyRtlSdrV3Oscillator(EKFConfiguration& c) {
    using namespace rtl_sdr_v3;
    c.initial_fractional_frequency_bias=InitialEpsilon;
    c.initial_fractional_frequency_drift_s_inv=InitialDriftSInv;
    c.noise.frequency_psd=EpsilonPsd;
    c.noise.frequency_drift_psd=DriftPsd;
    // The deployment uses diagonal-P0 initialization. An explicitly supplied
    // full P0 remains authoritative, including its other cross-covariances.
    if(!c.initial_covariance) {
        c.initial_error_std[FrequencyBias]=std::sqrt(InitialEpsilonVariance);
        c.initial_error_std[FrequencyDrift]=InitialDriftStdSInv;
    }
}

inline void printRtlSdrV3Oscillator(std::ostream& out,const EKFConfiguration& c) {
    const auto precision=out.precision();out<<std::setprecision(17);
    out<<"ACTIVE RTL-SDR Blog V3 oscillator: PROVISIONAL; explicit profile provenance, if selected, follows\n"
       <<"epsilon_0="<<*c.initial_fractional_frequency_bias<<" dimensionless\n"
       <<"epsilon_dot_0="<<*c.initial_fractional_frequency_drift_s_inv<<" 1/s\n"
       <<"legacy_uncalibrated_assumed_uniform_fractional_range=+/-"<<rtl_sdr_v3::EpsilonMaximum<<" (not +/-3 sigma; superseded by explicit profile if selected)\n";
    if(c.initial_covariance)
        out<<"P_epsilon_0="<<(*c.initial_covariance)(FrequencyBias,FrequencyBias)<<" dimensionless^2"
           <<" P_epsilon_dot_0="<<(*c.initial_covariance)(FrequencyDrift,FrequencyDrift)<<" 1/s^2 (explicit full P0)\n";
    else
        out<<"P_epsilon_0="<<std::pow(*c.initial_error_std[FrequencyBias],2)<<" dimensionless^2"
           <<" P_epsilon_dot_0="<<std::pow(*c.initial_error_std[FrequencyDrift],2)<<" 1/s^2\n";
    out<<"q_epsilon="<<*c.noise.frequency_psd<<" 1/s\n"
       <<"q_d="<<*c.noise.frequency_drift_psd<<" 1/s^3\n"
       <<"Oscillator states represent frequency error/rate, not receiver clock time.\n";
    out.precision(precision);
}
}
