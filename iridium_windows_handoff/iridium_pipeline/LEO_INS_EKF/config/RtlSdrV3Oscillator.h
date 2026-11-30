// One-hour HF-relative calibration and operator-selected RF transfer, 2026-11-25.
// P0 is an engineering startup prior; generator/RF transfer remain unverified.
// epsilon is fractional reported-frequency error; d is its rate, NOT clock time.
#pragma once
#include "NavigationConfig.h"
#include <cmath>
#include <iomanip>
#include <ostream>

namespace leo {
namespace rtl_sdr_v3 {
inline constexpr double InitialEpsilon = -5.2484590723438594e-6;
inline constexpr double InitialDriftSInv = -1.0044365484823976e-11;
// Standard deviation, NOT a bounded uniform +/- range or measured error bound.
// Broad enough to allow disagreement with the unverified HF-to-RF transfer.
inline constexpr double InitialEpsilonStd = 3e-6; // 3 ppm, 1 sigma
inline constexpr double InitialEpsilonVariance = InitialEpsilonStd*InitialEpsilonStd;
// Three sigma covers the largest measured 10s-window drift deviation (2.582e-9/s).
// Startup/power-cycle repeatability is not established by that single record.
inline constexpr double InitialDriftStdSInv = 1e-9; // 0.001 ppm/s, 1 sigma
inline constexpr double InitialDriftVariance = InitialDriftStdSInv*InitialDriftStdSInv;
// Independent continuous-white-noise covariance intensities.
inline constexpr double EpsilonPsd = 3.1773129388971288e-19; // 1/s
inline constexpr double DriftPsd = 4.488073817207852e-22;    // 1/s^3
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
    out<<"ACTIVE RTL-SDR Blog V3 oscillator: PROVISIONAL HF-to-L-band transfer; startup prior revision 3\n"
       <<"epsilon_0="<<*c.initial_fractional_frequency_bias<<" dimensionless\n"
       <<"epsilon_dot_0="<<*c.initial_fractional_frequency_drift_s_inv<<" 1/s\n"
       <<"default_oscillator_source=function_generator_5MHz_20261125_175400_14b74f\n"
       <<"Startup uncertainties are engineering standard deviations, not measured absolute error bounds.\n";
    if(c.initial_covariance)
        out<<"P_epsilon_0="<<(*c.initial_covariance)(FrequencyBias,FrequencyBias)<<" dimensionless^2"
           <<" P_epsilon_dot_0="<<(*c.initial_covariance)(FrequencyDrift,FrequencyDrift)<<" 1/s^2 (explicit full P0)\n";
    else
        out<<"P_epsilon_0="<<std::pow(*c.initial_error_std[FrequencyBias],2)<<" dimensionless^2"
           <<" P_epsilon_dot_0="<<std::pow(*c.initial_error_std[FrequencyDrift],2)<<" 1/s^2\n";
    out<<"q_epsilon="<<*c.noise.frequency_psd<<" 1/s\n"
       <<"q_d="<<*c.noise.frequency_drift_psd<<" 1/s^3\n"
       <<"Oscillator states represent frequency error/rate, not receiver clock time.\n";
    const double pv=c.initial_covariance?(*c.initial_covariance)(FrequencyBias,FrequencyBias):std::pow(*c.initial_error_std[FrequencyBias],2);
    const double dv=c.initial_covariance?(*c.initial_covariance)(FrequencyDrift,FrequencyDrift):std::pow(*c.initial_error_std[FrequencyDrift],2);
    out<<"sigma_epsilon_0="<<std::sqrt(pv)<<" fractional ("<<std::sqrt(pv)*1e6<<" ppm)\n"
       <<"sigma_epsilon_dot_0="<<std::sqrt(dv)<<" 1/s ("<<std::sqrt(dv)*1e6<<" ppm/s)\n";
    out.precision(precision);
}
}
