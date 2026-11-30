// Explicit application configuration only. Shared EKF/Doppler/time math unchanged.
#pragma once
#include "NavigationConfig.h"
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <map>
#include <ostream>
#include <set>
#include <stdexcept>
#include <string>
namespace leo {
inline void applyOscillatorCalibration(EKFConfiguration& c,const std::filesystem::path& path,std::ostream& log) {
    std::ifstream in(path);if(!in)throw std::invalid_argument("Cannot read oscillator calibration: "+path.string());
    auto trim=[](std::string s){auto a=s.find_first_not_of(" \t\r\n");return a==std::string::npos?std::string():s.substr(a,s.find_last_not_of(" \t\r\n")-a+1);};
    const std::set<std::string> keys={"calibration_id","status","source_capture","initialization_policy",
        "generator_accuracy_verified","hf_to_rf_transfer_verified","systematic_uncertainty_bounded",
        "epsilon0","drift0_s_inv","variance_epsilon","variance_drift","covariance_epsilon_drift","q_epsilon_1_s","q_drift_1_s3"};
    std::map<std::string,std::string> p;std::string line;
    while(std::getline(in,line)){
        line=trim(line.substr(0,line.find('#')));if(line.empty())continue;auto at=line.find('=');
        if(at==std::string::npos)throw std::invalid_argument("Expected key=value in oscillator calibration");
        auto k=trim(line.substr(0,at)),v=trim(line.substr(at+1));
        if(!keys.count(k)||v.empty()||!p.emplace(k,v).second)throw std::invalid_argument("Unknown/empty/duplicate oscillator calibration key: "+k);
    }
    if(in.bad()||p.size()!=keys.size())throw std::invalid_argument("Incomplete oscillator calibration");
    if(p.at("status")!="PROVISIONAL_HF_TO_LBAND_OPERATOR_ASSUMPTION"||
       p.at("generator_accuracy_verified")!="false"||p.at("hf_to_rf_transfer_verified")!="false"||
       p.at("systematic_uncertainty_bounded")!="false"||
       p.at("initialization_policy")!="FIRST_EKF_INITIALIZATION_NO_WALL_TIME_EXTRAPOLATION")
        throw std::invalid_argument("Unsupported oscillator calibration validation/epoch policy");
    auto number=[&](const char* k){size_t used=0;double x=std::stod(p.at(k),&used);if(used!=p.at(k).size()||!std::isfinite(x))throw std::invalid_argument(std::string("Invalid calibration ")+k);return x;};
    double bias=number("epsilon0"),drift=number("drift0_s_inv"),pv=number("variance_epsilon"),dv=number("variance_drift"),cross=number("covariance_epsilon_drift"),q=number("q_epsilon_1_s"),qd=number("q_drift_1_s3");
    if(pv<=0||dv<=0||cross*cross>pv*dv||q<0||qd<0)throw std::invalid_argument("Invalid oscillator covariance or PSD");
    // Do not guess how an explicit user covariance should be merged. The profile
    // is applied to the application's complete diagonal stationary configuration.
    if(c.initial_covariance)throw std::invalid_argument("Oscillator profile conflicts with explicit full P0");
    ErrorMatrix initial=ErrorMatrix::Zero();
    for(int i=0;i<ErrorSize;++i){if(!c.initial_error_std[i]||!std::isfinite(*c.initial_error_std[i])||*c.initial_error_std[i]<0)throw std::invalid_argument("Complete initial deviations required before applying oscillator calibration");initial(i,i)=std::pow(*c.initial_error_std[i],2);}
    initial(FrequencyBias,FrequencyBias)=pv;initial(FrequencyDrift,FrequencyDrift)=dv;
    initial(FrequencyBias,FrequencyDrift)=initial(FrequencyDrift,FrequencyBias)=cross;
    c.initial_fractional_frequency_bias=bias;c.initial_fractional_frequency_drift_s_inv=drift;
    c.noise.frequency_psd=q;c.noise.frequency_drift_psd=qd;c.initial_covariance=initial;
    for(auto& s:c.initial_error_std)s.reset();
    log<<"Explicit oscillator profile="<<std::filesystem::absolute(path).string()<<'\n';
    for(const auto& [k,v]:p)log<<"oscillator_calibration."<<k<<'='<<v<<'\n';
    log<<"HF reference and generator errors are inseparable here. HF-to-L-band transfer is an OPERATOR ASSUMPTION.\n"
       <<"P0 is an engineering startup/reuse prior; it is NOT a measured absolute error bound.\n"
       <<"No absolute-wall-time extrapolation, SDR PPM correction, resampling or UTC correction is applied.\n";
}
}
