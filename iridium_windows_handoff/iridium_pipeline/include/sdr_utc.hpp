#pragma once
// Sample-based UTC, independent of CPU processing completion. C++17, no device IO.
#include "small_json.hpp"
#include "csv.hpp"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <ctime>
#include <filesystem>
#include <iomanip>
#include <limits>
#include <optional>
namespace sdrutc {
using namespace std;
inline int64_t integer(const string& s){size_t used=0;long long n=stoll(s,&used);if(used!=s.size())throw runtime_error("Expected integer nanoseconds: "+s);return n;}
inline uint64_t index(const string& s){if(s.empty()||s[0]=='-')throw runtime_error("Invalid sample index: "+s);size_t used=0;auto n=stoull(s,&used);if(used!=s.size())throw runtime_error("Invalid sample index: "+s);return n;}
inline long double real(const string& s){size_t used=0;auto n=stold(s,&used);if(used!=s.size()||!isfinite(n))throw runtime_error("Invalid finite number: "+s);return n;}
inline string text(long double x){ostringstream out;out<<setprecision(numeric_limits<long double>::max_digits10)<<x;return out.str();}
inline string iso(int64_t ns){
    int64_t seconds=ns/1000000000,part=ns%1000000000;if(part<0){part+=1000000000;--seconds;}
    time_t sec=static_cast<time_t>(seconds);tm utc{};
#ifdef _WIN32
    if(gmtime_s(&utc,&sec)!=0)throw runtime_error("UTC outside calendar range");
#else
    if(!gmtime_r(&sec,&utc))throw runtime_error("UTC outside calendar range");
#endif
    ostringstream out;out<<put_time(&utc,"%Y-%m-%dT%H:%M:%S")<<'.'<<setfill('0')<<setw(9)<<part<<'Z';return out.str();
}
inline double orbitSeconds(int64_t ns){return static_cast<double>(ns/1000000000)+static_cast<double>(ns%1000000000)*1e-9;}
struct Interval {
    uint64_t first=0,count=0;
    long double effective_sample=0;
    string method="symmetric_interval_midpoint";
    uint64_t last()const {if(!count||count-1>numeric_limits<uint64_t>::max()-first)throw runtime_error("Invalid/overflowing sample interval");return first+count-1;}
    void validate()const{const auto end=last();if(!isfinite(effective_sample)||effective_sample<first||effective_sample>end)throw runtime_error("Effective sample outside contributing interval");}
};
inline Interval window(uint64_t first,uint64_t count){Interval v{first,count,0,"symmetric_interval_midpoint"};v.effective_sample=static_cast<long double>(first)+(v.last()-first)/2.0L;return v;}
// OLS phase slope has this effective time for locally linear frequency. Uniform
// symmetric sample centers reduce exactly to their midpoint. FIR support is
// included in first/last; computational latency is NOT added to measurement time.
inline Interval phaseInterval(const vector<uint64_t>& centers,size_t taps){
    if(centers.size()<2||!taps||taps%2==0||centers.front()<(taps-1)/2)throw runtime_error("Invalid phase sample mapping");
    const uint64_t delay=(taps-1)/2;
    if(centers.back()>numeric_limits<uint64_t>::max()-delay)throw runtime_error("FIR sample overflow");
    long double mean=0;for(size_t i=0;i<centers.size();++i){if(i&&centers[i]<=centers[i-1])throw runtime_error("Phase indices not increasing");mean+=centers[i]-centers.front();}mean/=centers.size();
    long double m2=0,m3=0;for(auto n:centers){const long double d=static_cast<long double>(n-centers.front())-mean;m2+=d*d;m3+=d*d*d;}
    Interval v=window(centers.front()-delay,centers.back()+delay-(centers.front()-delay)+1);
    v.effective_sample=static_cast<long double>(centers.front())+mean+m3/(2*m2);v.method="OLS_phase_slope_linear_frequency_effective_time_FIR_centers";v.validate();return v;
}
struct Oscillator {
    // Physical sample-rate error: Fs_actual=Fs_nominal*(1+epsilon+d*tau).
    long double epsilon=0,drift_per_s=0;
};
inline long double elapsed(long double sample,long double fs,const Oscillator& o={}){
    if(!isfinite(sample)||sample<0||!isfinite(fs)||fs<=0||!isfinite(o.epsilon)||!isfinite(o.drift_per_s)||1+o.epsilon<=0)
        throw runtime_error("Invalid sample position/rate/physical oscillator model");
    if(sample==0)return 0;
    const long double s=sample/fs,a=1+o.epsilon,linear=s/a,d=o.drift_per_s;
    // Use the linear limit only when the correction is below 0.1 ns.
    if(d==0||abs(d)*linear*linear/(2*a)<1e-10L)return linear;
    const long double discriminant=a*a+2*d*s;
    if(discriminant<=0||!isfinite(discriminant))throw runtime_error("Oscillator model does not give a positive physical sample rate");
    const long double tau=2*s/(a+sqrt(discriminant)); // stable nonnegative root
    if(!isfinite(tau)||tau<0||a+d*tau<=0)throw runtime_error("Invalid physical sample timeline");
    return tau;
}
struct Model {
    string capture_id,segment_id="segment_0",source;
    int64_t anchor_ns=0;long double sample_rate=0;Oscillator oscillator;
    optional<uint64_t> recorded_samples;
    optional<long double> startup_width_ns,startup_uniform_sigma_ns,chrony_bound_ns,anchor_heuristic_plusminus_ns;
    optional<long double> epsilon_range_ppm,drift_sigma_per_s,sample_position_sigma_samples;
    string quality="PROVISIONAL_SOFTWARE_ANCHOR;UNCALIBRATED_STARTUP_BOUNDS;USB_CONTINUITY_UNPROVEN";
    // Explicit segment-local loss markers; no inference that USB reveals all loss.
    vector<pair<uint64_t,uint64_t>> discontinuities;
};
inline optional<long double> optionalNumber(const smalljson::Value& j,const string& key){const auto* v=j.find(key);if(!v||v->kind==smalljson::Value::Null)return nullopt;
    if(v->kind!=smalljson::Value::Number&&v->kind!=smalljson::Value::String)throw runtime_error("Invalid timing field: "+key);
    auto n=real(v->text);if(n<0)throw runtime_error("Negative timing uncertainty: "+key);return n;}
inline Model load(const string& path,long double fs,const string& expected_capture="",const string& metadata_path=""){
    const auto j=smalljson::read(path);if(j.kind!=smalljson::Value::Object)throw runtime_error("UTC model must be a JSON object");
    const auto* anchor=j.find("sample_zero_utc_estimate_ns");
    if(!anchor||(anchor->kind!=smalljson::Value::Number&&anchor->kind!=smalljson::Value::String))throw runtime_error("Missing sample_zero_utc_estimate_ns");
    Model m;m.anchor_ns=integer(anchor->text);m.sample_rate=fs;m.source=path;
    string basename=filesystem::path(path).filename().string();const string suffix=".utc_model.json";
    if(basename.size()>suffix.size()&&basename.substr(basename.size()-suffix.size())==suffix)basename.resize(basename.size()-suffix.size());
    if(!expected_capture.empty()&&basename!=expected_capture)throw runtime_error("UTC model filename belongs to a different capture");
    m.capture_id=basename;if(const auto* v=j.find("capture_id")){if(v->kind!=smalljson::Value::String)throw runtime_error("Invalid capture_id");m.capture_id=v->text;}
    if(const auto* v=j.find("timing_quality")){if(v->kind!=smalljson::Value::String)throw runtime_error("Invalid timing_quality");m.quality+=';'+v->text;}
    if(const auto* v=j.find("segment_id")){if(v->kind!=smalljson::Value::String)throw runtime_error("Invalid segment_id");m.segment_id=v->text;}
    m.startup_width_ns=optionalNumber(j,"startup_window_width_ns");m.startup_uniform_sigma_ns=optionalNumber(j,"startup_window_uniform_sigma_ns");
    m.chrony_bound_ns=optionalNumber(j,"chrony_error_bound_conservative_ns");m.anchor_heuristic_plusminus_ns=optionalNumber(j,"initial_anchor_heuristic_plusminus_ns");
    m.epsilon_range_ppm=optionalNumber(j,"epsilon_assumed_range_ppm");m.drift_sigma_per_s=optionalNumber(j,"epsilon_dot_provisional_sigma_per_s");
    m.sample_position_sigma_samples=optionalNumber(j,"sample_position_sigma_samples");
    if(const auto* v=j.find("epsilon_initial"))m.oscillator.epsilon=real(v->text);
    if(const auto* v=j.find("epsilon_dot_initial_per_s"))m.oscillator.drift_per_s=real(v->text);
    if(const auto* v=j.find("recorded_samples"))m.recorded_samples=index(v->text);
    for(const string key:{"nominal_sample_rate_sps","sample_rate_hz"})if(const auto* v=j.find(key))if(real(v->text)!=fs)throw runtime_error("UTC model sample-rate mismatch");
    if(!metadata_path.empty()){
        string metadata_capture=filesystem::path(metadata_path).filename().string();const string suffix_meta=".metadata.json";
        if(metadata_capture.size()<=suffix_meta.size()||metadata_capture.substr(metadata_capture.size()-suffix_meta.size())!=suffix_meta)
            throw runtime_error("Expected capture-specific .metadata.json filename");
        metadata_capture.resize(metadata_capture.size()-suffix_meta.size());
        if(metadata_capture!=basename)throw runtime_error("UTC model and metadata belong to different captures");
        const auto meta=smalljson::read(metadata_path);const auto* rate=meta.find("nominal_sample_rate_sps");
        if(!rate||real(rate->text)!=fs)throw runtime_error("Capture metadata sample-rate mismatch");
        if(const auto* n=meta.find("recorded_samples"))m.recorded_samples=index(n->text);
        if(const auto* bytes=meta.find("recorded_bytes"))if(m.recorded_samples&&
            (*m.recorded_samples>numeric_limits<uint64_t>::max()/2||index(bytes->text)!=2*(*m.recorded_samples)))throw runtime_error("Incomplete interleaved-u8 recording metadata");
    }
    if(const auto* ranges=j.find("discontinuities")){
        if(ranges->kind!=smalljson::Value::Array)throw runtime_error("discontinuities must be an array");
        for(const auto& r:ranges->items){auto* first=r.find("first_sample_index");auto* last=r.find("last_sample_index");if(!first||!last)throw runtime_error("Incomplete discontinuity range");
            auto a=index(first->text),b=index(last->text);if(b<a)throw runtime_error("Invalid discontinuity range");m.discontinuities.push_back({a,b});}
    }
    (void)elapsed(0,fs,m.oscillator);return m;
}
inline long double chronyBound(const string& report){
    auto field=[&](const string& key){size_t p=report.find(key);if(p==string::npos)throw runtime_error("Chrony report missing "+key);
        p=report.find(':',p);if(p==string::npos)throw runtime_error("Invalid Chrony field");istringstream line(report.substr(p+1));long double n;
        if(!(line>>n)||!isfinite(n))throw runtime_error("Invalid Chrony field: "+key);
        return abs(n);};
    if(report.find("Leap status")==string::npos||report.find("Normal")==string::npos)throw runtime_error("Chrony not synchronized");
    // Diagnostic bound relative to NTP, not an SDR ADC timestamp calibration.
    return (field("System time")+field("Root delay")/2+field("Root dispersion"))*1e9L;
}
inline Model startupModel(const string& capture,int64_t before,int64_t first_callback,uint64_t first_block_samples,
                          long double fs,optional<long double> ntp_bound_ns){
    if(!first_block_samples||before<0||first_callback<before)throw runtime_error("Invalid startup anchor observations");
    const long double duration=elapsed(first_block_samples,fs)*1e9L;
    const long double width=static_cast<long double>(first_callback-before)-duration;
    if(width<0)throw runtime_error("Startup midpoint assumptions inconsistent: no provisional UTC anchor assigned");
    Model m;m.capture_id=capture;m.segment_id=to_string(before);m.sample_rate=fs;
    const auto half=static_cast<int64_t>(round(width/2));
    if(before>numeric_limits<int64_t>::max()-half)throw runtime_error("Startup UTC overflow");
    m.anchor_ns=before+half;m.startup_width_ns=width;m.startup_uniform_sigma_ns=width/sqrt(12.0L);
    m.chrony_bound_ns=ntp_bound_ns;
    if(ntp_bound_ns)m.anchor_heuristic_plusminus_ns=width/2+*ntp_bound_ns;
    else m.quality+=";HOST_UTC_ERROR_BOUND_UNKNOWN";
    m.epsilon_range_ppm=3;m.drift_sigma_per_s=1e-8L;
    m.source=ntp_bound_ns?"live_startup_midpoint;chrony_before;bounds_not_hardware_guaranteed":
        "live_startup_midpoint;windows_time_status_unverified;host_utc_bound_unknown";return m;
}
inline Model startupModel(const string& capture,int64_t before,int64_t first_callback,uint64_t first_block_samples,
                          long double fs,const string& chrony){
    return startupModel(capture,before,first_callback,first_block_samples,fs,optional<long double>(chronyBound(chrony)));
}
inline void writeModel(ostream& out,const Model& m){
    out<<"{\n  \"capture_id\": "<<smalljson::quote(m.capture_id)<<",\n  \"segment_id\": "<<smalljson::quote(m.segment_id)
       <<",\n  \"sample_zero_utc_estimate_ns\": "<<m.anchor_ns<<",\n  \"nominal_sample_rate_sps\": "<<text(m.sample_rate)
       <<",\n  \"epsilon_initial\": "<<text(m.oscillator.epsilon)<<",\n  \"epsilon_dot_initial_per_s\": "<<text(m.oscillator.drift_per_s);
    for(const auto& item:vector<pair<string,optional<long double>>>{{"startup_window_width_ns",m.startup_width_ns},
        {"startup_window_uniform_sigma_ns",m.startup_uniform_sigma_ns},{"chrony_error_bound_conservative_ns",m.chrony_bound_ns},
        {"initial_anchor_heuristic_plusminus_ns",m.anchor_heuristic_plusminus_ns},{"epsilon_assumed_range_ppm",m.epsilon_range_ppm},
        {"epsilon_dot_provisional_sigma_per_s",m.drift_sigma_per_s}})
        out<<",\n  "<<smalljson::quote(item.first)<<": "<<(item.second?text(*item.second):"null");
    out<<",\n  \"sample_continuity_proven\": false,\n  \"timing_quality\": "<<smalljson::quote(m.quality)
       <<",\n  \"anchor_method\": \"startup_window_midpoint_assumed_bounds_not_hardware_calibrated\",\n  \"model_source\": "<<smalljson::quote(m.source);
    if(m.recorded_samples)out<<",\n  \"recorded_samples\": "<<*m.recorded_samples;
    out<<",\n  \"discontinuities\": [";
    for(size_t i=0;i<m.discontinuities.size();++i){if(i)out<<',';out<<"{\"first_sample_index\":"<<m.discontinuities[i].first<<",\"last_sample_index\":"<<m.discontinuities[i].second<<'}';}
    out<<"]\n}\n";if(!out)throw runtime_error("UTC model write failed");
}
struct Stamp {
    string capture_id,segment_id,quality,model_source;Interval interval;
    long double relative_s=0,sensitivity_epsilon_s=0,sensitivity_drift_s2=0;
    int64_t utc_ns=0;
    optional<long double> anchor_heuristic_ns,startup_uniform_sigma_ns,chrony_bound_ns,epsilon_range_timing_ns,epsilon_uniform_sigma_ns,drift_sigma_ns,sample_position_sigma_ns;
};
inline optional<Stamp> fromRecord(const csv::Row& row){
    if(csv::get(row,"measurement_utc_ns").empty())return nullopt;
    Stamp s;s.utc_ns=integer(row.at("measurement_utc_ns"));s.capture_id=csv::get(row,"capture_id");s.segment_id=csv::get(row,"segment_id");
    s.quality=csv::get(row,"timing_quality");s.model_source=csv::get(row,"utc_model_source");
    s.interval={index(row.at("first_sample_index")),index(row.at("number_of_samples")),real(row.at("measurement_sample_index")),csv::get(row,"effective_time_method")};s.interval.validate();
    if(s.interval.last()!=index(row.at("last_sample_index")))throw runtime_error("Inconsistent raw IQ timing span");
    if(csv::get(row,"measurement_utc_iso")!=iso(s.utc_ns))throw runtime_error("UTC ISO/nanosecond mismatch");
    s.relative_s=real(row.at("measurement_time_relative_s"));if(s.relative_s<0)throw runtime_error("Negative relative RF sample time");
    auto value=[&](const string& key)->optional<long double>{auto t=csv::get(row,key);if(t.empty())return nullopt;auto v=real(t);if(v<0)throw runtime_error("Negative timestamp uncertainty");return v;};
    s.anchor_heuristic_ns=value("utc_anchor_uncertainty_ns");s.startup_uniform_sigma_ns=value("startup_window_uniform_sigma_ns");s.chrony_bound_ns=value("chrony_error_bound_conservative_ns");
    s.epsilon_range_timing_ns=value("epsilon_range_timing_ns");s.epsilon_uniform_sigma_ns=value("epsilon_uniform_sigma_timing_ns");s.drift_sigma_ns=value("drift_sigma_timing_ns");s.sample_position_sigma_ns=value("sample_position_sigma_timing_ns");
    s.sensitivity_epsilon_s=real(row.at("d_tau_d_epsilon_s"));s.sensitivity_drift_s2=real(row.at("d_tau_d_epsilon_dot_s2"));return s;
}
inline Stamp stamp(const Model& m,const Interval& interval){
    interval.validate();if(m.recorded_samples&&interval.last()>=*m.recorded_samples)throw runtime_error("Measurement extends beyond recorded samples");
    Stamp s;s.capture_id=m.capture_id;s.segment_id=m.segment_id;s.quality=m.quality;s.model_source=m.source;s.interval=interval;
    s.relative_s=elapsed(interval.effective_sample,m.sample_rate,m.oscillator);
    const long double ns=round(s.relative_s*1e9L);
    if(ns<0||ns>=static_cast<long double>(numeric_limits<int64_t>::max()))throw runtime_error("Elapsed nanoseconds overflow");
    const auto offset=static_cast<int64_t>(ns);
    if(m.anchor_ns>numeric_limits<int64_t>::max()-offset)throw runtime_error("Absolute UTC nanoseconds overflow");
    s.utc_ns=m.anchor_ns+offset;
    const long double endpoint_rate=1+m.oscillator.epsilon+m.oscillator.drift_per_s*s.relative_s;
    s.sensitivity_epsilon_s=-s.relative_s/endpoint_rate;s.sensitivity_drift_s2=-s.relative_s*s.relative_s/(2*endpoint_rate);
    s.anchor_heuristic_ns=m.anchor_heuristic_plusminus_ns;s.startup_uniform_sigma_ns=m.startup_uniform_sigma_ns;s.chrony_bound_ns=m.chrony_bound_ns;
    if(m.epsilon_range_ppm){const long double range=*m.epsilon_range_ppm*1e-6L;
        s.epsilon_range_timing_ns=abs(s.sensitivity_epsilon_s)*range*1e9L;
        s.epsilon_uniform_sigma_ns=*s.epsilon_range_timing_ns/sqrt(3.0L);}
    if(m.drift_sigma_per_s)s.drift_sigma_ns=abs(s.sensitivity_drift_s2)*(*m.drift_sigma_per_s)*1e9L;
    if(m.sample_position_sigma_samples)s.sample_position_sigma_ns=*m.sample_position_sigma_samples/(m.sample_rate*endpoint_rate)*1e9L;
    for(const auto& r:m.discontinuities)if(interval.last()>=r.first){s.quality+=";KNOWN_DISCONTINUITY_AFFECTS_TIMELINE";break;}
    // No fabricated total Gaussian sigma: anchor is common and heuristic;
    // oscillator/timing errors are correlated across a capture and with RF.
    return s;
}
inline vector<string> columns(){return {"capture_id","segment_id","measurement_id","candidate_id","estimator_kind","first_sample_index","last_sample_index","number_of_samples",
    "measurement_sample_index","measurement_time_relative_s","measurement_utc_ns","measurement_utc_iso","measured_frequency_hz","frequency_uncertainty_hz",
    "utc_anchor_uncertainty_ns","oscillator_timing_uncertainty_ns","timing_quality","satellite_id","utc_model_source","effective_time_method",
    "startup_window_uniform_sigma_ns","chrony_error_bound_conservative_ns","epsilon_uniform_sigma_timing_ns","epsilon_range_timing_ns",
    "drift_sigma_timing_ns","sample_position_sigma_timing_ns","d_tau_d_epsilon_s","d_tau_d_epsilon_dot_s2","quality_flag","frequency_uncertainty_status",
    "utc_anchor_uncertainty_kind","startup_window_width_ns","sample_zero_utc_estimate_ns","nominal_sample_rate_sps",
    "epsilon_initial_physical","epsilon_dot_initial_physical_per_s","epsilon_assumed_range_ppm","epsilon_dot_provisional_sigma_per_s"};}
inline string optionalText(const optional<long double>& x){return x?text(*x):"";}
inline vector<string> auditColumns(){auto names=columns();const vector<string> omit={"candidate_id","measured_frequency_hz","quality_flag","estimator_kind","satellite_id"};
    names.erase(remove_if(names.begin(),names.end(),[&](const string& name){return find(omit.begin(),omit.end(),name)!=omit.end();}),names.end());return names;}
inline csv::Row record(const optional<Model>& model,const Interval& interval,const string& candidate,const string& estimator,double rf,const string& quality){
    interval.validate();csv::Row r={{"measurement_id",candidate+":"+estimator},{"candidate_id",candidate},{"estimator_kind",estimator},
        {"first_sample_index",to_string(interval.first)},{"last_sample_index",to_string(interval.last())},{"number_of_samples",to_string(interval.count)},
        {"measurement_sample_index",text(interval.effective_sample)},{"effective_time_method",interval.method},{"measured_frequency_hz",csv::number(rf)},
        {"quality_flag",quality},{"frequency_uncertainty_status","NOT_CALIBRATED;FFT_PHASE_DISAGREEMENT_IS_NOT_SIGMA"}};
    if(!model){r["timing_quality"]="INVALID_UTC_MISSING_CAPTURE_ANCHOR";return r;}
    const auto s=stamp(*model,interval);
    r["capture_id"]=s.capture_id;r["segment_id"]=s.segment_id;r["measurement_time_relative_s"]=text(s.relative_s);
    r["sample_zero_utc_estimate_ns"]=to_string(model->anchor_ns);r["nominal_sample_rate_sps"]=text(model->sample_rate);
    r["epsilon_initial_physical"]=text(model->oscillator.epsilon);r["epsilon_dot_initial_physical_per_s"]=text(model->oscillator.drift_per_s);
    r["epsilon_assumed_range_ppm"]=optionalText(model->epsilon_range_ppm);r["epsilon_dot_provisional_sigma_per_s"]=optionalText(model->drift_sigma_per_s);
    r["utc_anchor_uncertainty_kind"]="HEURISTIC_PLUSMINUS_NOT_GAUSSIAN_SIGMA";r["startup_window_width_ns"]=optionalText(model->startup_width_ns);
    r["measurement_utc_ns"]=to_string(s.utc_ns);r["measurement_utc_iso"]=iso(s.utc_ns);r["timing_quality"]=s.quality;
    r["utc_anchor_uncertainty_ns"]=optionalText(s.anchor_heuristic_ns);r["utc_model_source"]=s.model_source;
    r["startup_window_uniform_sigma_ns"]=optionalText(s.startup_uniform_sigma_ns);r["chrony_error_bound_conservative_ns"]=optionalText(s.chrony_bound_ns);
    r["epsilon_uniform_sigma_timing_ns"]=optionalText(s.epsilon_uniform_sigma_ns);r["epsilon_range_timing_ns"]=optionalText(s.epsilon_range_timing_ns);
    r["drift_sigma_timing_ns"]=optionalText(s.drift_sigma_ns);r["sample_position_sigma_timing_ns"]=optionalText(s.sample_position_sigma_ns);
    r["d_tau_d_epsilon_s"]=text(s.sensitivity_epsilon_s);r["d_tau_d_epsilon_dot_s2"]=text(s.sensitivity_drift_s2);
    // The scalar oscillator_timing_uncertainty_ns stays blank deliberately:
    // range/sigma components and dependencies are retained separately.
    return r;
}
}
