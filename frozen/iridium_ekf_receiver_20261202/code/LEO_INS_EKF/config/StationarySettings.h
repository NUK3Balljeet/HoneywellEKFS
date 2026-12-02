#pragma once
#include "OscillatorCalibration.h"
#include "TransmitterCalibration.h"
#include <cmath>
#include <fstream>
#include <map>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
namespace leo::stationary {
using namespace std;
inline string trim(string s) {
    const auto first=s.find_first_not_of(" \t\r\n");
    return first==string::npos?string():s.substr(first,s.find_last_not_of(" \t\r\n")-first+1);
}
inline double numeric(const string& s,const string& name) {
    size_t end=0;double value;
    try {value=stod(s,&end);}catch(const exception&){throw invalid_argument("Missing/invalid "+name+": "+s);}
    if(end!=s.size()||!isfinite(value))throw invalid_argument("Invalid "+name);
    return value;
}
inline map<string,string> settings(const string& path) {
    ifstream in(path);if(!in)throw invalid_argument("Cannot read settings: "+path);
    const set<string> required={"initial_latitude_deg","initial_longitude_deg","initial_ellipsoidal_height_m",
        "initial_position_std_m","doppler_standard_deviation_hz","doppler_nis_gate",
        "assume_exact_orbits_for_test","assume_zero_transmitter_error_for_test","assume_input_utc_exact_for_test"};
    const set<string> optional_keys={"fixed_ellipsoidal_height_m","oscillator_calibration_file","transmitter_calibration_file","ira_position_confirmations",
        "transmitter_calibration_first","tx_calibration_add_satellites","calibration_latitude_deg","calibration_longitude_deg","calibration_ellipsoidal_height_m",
        "assume_calibration_position_exact_for_test","tx_calibration_min_points","tx_calibration_min_satellites",
        "tx_calibration_min_span_s","tx_calibration_max_residual_hz","tx_calibration_validity_s"};
    map<string,string> result;string line;
    while(getline(in,line)) {
        line=trim(line.substr(0,line.find('#')));if(line.empty())continue;
        const auto at=line.find('=');if(at==string::npos)throw invalid_argument("Expected key=value in settings");
        const string key=trim(line.substr(0,at)),value=trim(line.substr(at+1));
        if((!required.count(key)&&!optional_keys.count(key))||!result.emplace(key,value).second)throw invalid_argument("Unknown/duplicate setting: "+key);
    }
    if(in.bad())throw runtime_error("Settings read failed");
    for(const auto& key:required)if(!result.count(key))throw invalid_argument("Missing setting: "+key);
    if(result.count("ira_position_confirmations")){
        const double n=numeric(result.at("ira_position_confirmations"),"ira_position_confirmations");
        if(n<1||n>128||floor(n)!=n)throw invalid_argument("ira_position_confirmations must be an integer from 1 to 128");
    }
    for(const string key:{"assume_exact_orbits_for_test","assume_input_utc_exact_for_test"})
        if(result.at(key)!="true")throw invalid_argument(key+" must explicitly be true for this simplified test executable");
    const bool table=result.count("transmitter_calibration_file")!=0;
    const auto first=result.find("transmitter_calibration_first");
    if(first!=result.end()&&first->second!="true"&&first->second!="false")throw invalid_argument("Invalid transmitter_calibration_first");
    const bool calibration=first!=result.end()&&first->second=="true";
    const auto additions=result.find("tx_calibration_add_satellites");
    if(additions!=result.end()&&(additions->second!="true"&&additions->second!="false"))throw invalid_argument("Invalid tx_calibration_add_satellites");
    if(additions!=result.end()&&additions->second=="true"&&!calibration)throw invalid_argument("Adding satellites requires known-position calibration-first mode");
    if(table&&calibration)throw invalid_argument("Cannot select calibration-first and an external TX table together");
    if(result.at("assume_zero_transmitter_error_for_test")!=((table||calibration)?"false":"true"))
        throw invalid_argument("Select either explicit zero-TX test assumption or a transmitter calibration file, never both");
    if(calibration){
        for(const string key:{"calibration_latitude_deg","calibration_longitude_deg","calibration_ellipsoidal_height_m","assume_calibration_position_exact_for_test"})
            if(!result.count(key))throw invalid_argument("Calibration-first requires "+key);
        if(result.at("assume_calibration_position_exact_for_test")!="true")throw invalid_argument("Known-position calibration requires the explicit exact-position test assumption");
    }
    return result;
}
inline bool transmitterCalibrationFirst(const map<string,string>& values){
    auto i=values.find("transmitter_calibration_first");return i!=values.end()&&i->second=="true";
}
inline optional<double> fixedHeight(const map<string,string>& values) {
    const auto found=values.find("fixed_ellipsoidal_height_m");
    return found==values.end()?nullopt:optional<double>(numeric(found->second,found->first));
}
inline void applyOscillatorProfile(EKFConfiguration& c,const map<string,string>& values,const filesystem::path& ini,ostream& log) {
    auto found=values.find("oscillator_calibration_file");if(found==values.end())return;
    if(found->second.empty())throw invalid_argument("Empty oscillator_calibration_file");
    auto path=filesystem::path(found->second);if(path.is_relative())path=ini.parent_path()/path;
    applyOscillatorCalibration(c,path.lexically_normal(),log);
}
inline optional<TransmitterCalibration> transmitterProfile(const map<string,string>& values,const filesystem::path& ini,ostream& log){
    const auto found=values.find("transmitter_calibration_file");
    if(found==values.end()){log<<"TX policy=ASSUMED_ZERO_FOR_TEST_NOT_MEASURED; no transmitter calibration applied.\n";return nullopt;}
    if(found->second.empty())throw invalid_argument("Empty transmitter_calibration_file");
    auto path=filesystem::path(found->second);if(path.is_relative())path=ini.parent_path()/path;
    return TransmitterCalibration::load(path.lexically_normal(),log);
}
}
