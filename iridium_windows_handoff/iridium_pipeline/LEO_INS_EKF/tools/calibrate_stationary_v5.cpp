// Purpose: Analyze the FULL confirmed-stationary Honeywell V5 recording in C++.
// Input: original CSV, operator confirmation, nominal V5 producer units and SHA.
// Outputs: timing, multiscale/ACF/PSD/temperature/model diagnostics and a typed
// calibration bundle. No production EKF configuration is changed.
#include "LongCalibration.h"
#include "CalibrationBundle.h"
#include "csv.hpp"
#include <unsupported/Eigen/FFT>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <set>
#include <sstream>
using namespace std;
namespace fs=std::filesystem;
using longcal::Deterministic;
namespace {
string num(double value){if(!isfinite(value))return "";ostringstream s;s<<setprecision(17)<<value;return s.str();}
string jnum(double value){return isfinite(value)?num(value):"null";}
string json(const string& value){string out="\"";for(char c:value){if(c=='"'||c=='\\')out+='\\';if(c=='\n')out+="\\n";else out+=c;}return out+'"';}
void row(ofstream& stream,const vector<string>& values){csv::write(stream,values);}
struct Record {uint64_t seq=0;uint32_t raw=0;double t=0;vector<double> v;};
struct Data {
    vector<string> header;map<string,size_t> index;vector<Record> records;
    longcal::Clock clock;
    size_t full_calibration=0,status_ok=0,baro_new=0,changed_when_cached=0,equal_flagged_updates=0;
    double get(const Record& r,const string& name)const{return r.v.at(index.at(name));}
};
uint64_t integer(const string& text,uint64_t maximum) {
    size_t n=0;const double v=stod(text,&n);
    if(n!=text.size()||!isfinite(v)||v<0||v>maximum||floor(v)!=v)throw invalid_argument("Invalid integer clock/sequence field");
    return static_cast<uint64_t>(v);
}
Data load(const string& path,const fs::path& folder) {
    ifstream input(path);if(!input)throw runtime_error("Cannot open source CSV");string line;getline(input,line);
    Data data;data.header=csv::split(line);
    for(size_t i=0;i<data.header.size();++i)data.index.emplace(data.header[i],i);
    for(const string name:{"seq","t_us","ax","ay","az","gx","gy","gz","mx","my","mz","temperature_c",
         "pressure_hpa","relative_alt_m","baro_new","cal_sys","cal_gyro","cal_accel","cal_mag","gravx","gravy","gravz","qw","qx","qy","qz"})
        if(!data.index.count(name))throw invalid_argument("Missing CSV column: "+name);
    ofstream timing(folder/"timing.csv");row(timing,{"row","seq","raw_t_us","elapsed_s","dt_s","missing_before","rollover","host_receipt_utc","full_calibration"});
    while(getline(input,line)) {
        if(line.empty())continue;
        const auto fields=csv::split(line);if(fields.size()!=data.header.size())throw invalid_argument("CSV row width mismatch");
        Record r;r.seq=integer(fields[data.index.at("seq")],uint64_t{1}<<53);
        r.raw=static_cast<uint32_t>(integer(fields[data.index.at("t_us")],0xffffffffu));
        const auto before_wrap=data.clock.wraps,before_missing=data.clock.missing;
        r.t=data.clock.push(r.seq,r.raw);r.v.resize(fields.size(),noise::NaN);
        for(size_t j=0;j<fields.size();++j)if(data.header[j]!="pc_received_utc") {
            size_t consumed=0;r.v[j]=stod(fields[j],&consumed);if(consumed!=fields[j].size())throw invalid_argument("Malformed numeric field");
        }
        const bool calibrated=data.get(r,"cal_sys")==3&&data.get(r,"cal_gyro")==3&&data.get(r,"cal_accel")==3&&data.get(r,"cal_mag")==3;
        data.full_calibration+=calibrated;
        data.status_ok+=data.get(r,"sys_status")==5&&data.get(r,"self_test")==15&&data.get(r,"sys_error")==0;
        const bool fresh=data.get(r,"baro_new")==1;data.baro_new+=fresh;
        if(!data.records.empty()) {
            const auto& previous=data.records.back();const bool same=data.get(r,"pressure_hpa")==data.get(previous,"pressure_hpa")&&data.get(r,"temperature_c")==data.get(previous,"temperature_c");
            data.changed_when_cached+=!fresh&&!same;data.equal_flagged_updates+=fresh&&same;
        }
        row(timing,{to_string(data.records.size()),to_string(r.seq),to_string(r.raw),num(r.t),
            data.records.empty()?"":num(r.t-data.records.back().t),to_string(data.clock.missing-before_missing),
            data.clock.wraps!=before_wrap?"1":"0",fields[data.index.at("pc_received_utc")],calibrated?"1":"0"});
        data.records.push_back(move(r));
    }
    if(input.bad()||data.records.size()<100)throw runtime_error("Invalid/incomplete recording");
    return data;
}
struct Channel {string name,column,unit;double scale,nominal_quantum;bool baro=false;};
struct Spectrum {
    double q=noise::NaN,low=noise::NaN,high=noise::NaN,slope=noise::NaN,band_ratio=noise::NaN;
    size_t windows=0,runs=0,longest=0,covered=0;
    vector<double> frequency,psd;
};
Spectrum nativeSpectrum(const noise::Series& s,ofstream& spectra,ofstream& stability) {
    Spectrum result;const size_t N=16,hop=8;const double dt=noise::medianDt(s),fsample=1/dt;
    vector<bool> covered(s.y.size(),false);
    vector<double> sum(9,0);vector<pair<double,size_t>> minute(static_cast<size_t>(s.t.back()/60)+1,{0,0});
    auto consume=[&](size_t first,size_t end) {
        ++result.runs;result.longest=max(result.longest,end-first);
        vector<size_t> starts;for(size_t j=first;j+N<=end;j+=hop)starts.push_back(j);
        if(!starts.empty()&&starts.back()+N<end)starts.push_back(end-N);
        for(size_t j:starts) {
            for(size_t n=j;n<j+N;++n)covered[n]=true;
            const auto p=noise::periodogram(vector<double>(s.y.begin()+j,s.y.begin()+j+N),fsample);
            for(size_t k=0;k<p.size();++k)sum[k]+=p[k];
            double band=0;for(size_t k=2;k<=6;++k)band+=p[k]/10;
            auto& block=minute[static_cast<size_t>((s.t[j]+s.t[j+N-1])/120)];block.first+=band;++block.second;++result.windows;
        }
    };
    size_t begin=0;for(size_t i=1;i<s.y.size();++i)if(abs(s.t[i]-s.t[i-1]-dt)>.05*dt){consume(begin,i);begin=i;}consume(begin,s.y.size());
    result.covered=count(covered.begin(),covered.end(),true);
    if(!result.windows)return result;
    for(size_t k=0;k<sum.size();++k){result.frequency.push_back(k*fsample/N);result.psd.push_back(sum[k]/result.windows);
        row(spectra,{s.name,"native_gap_free_16",num(k*fsample/N),num(result.psd.back()),s.unit,to_string(result.windows),"conditional_local_spectrum"});}
    double sx=0,sy=0,sxx=0,sxy=0;for(size_t k=2;k<=6;++k){const double x=log(result.frequency[k]),y=log(result.psd[k]);sx+=x;sy+=y;sxx+=x*x;sxy+=x*y;}
    result.slope=(5*sxy-sx*sy)/(5*sxx-sx*sx);
    const double lower=(result.psd[2]+result.psd[3]+result.psd[4])/6,upper=(result.psd[4]+result.psd[5]+result.psd[6])/6;
    result.band_ratio=max(lower,upper)/min(lower,upper);
    double total=0;vector<pair<double,size_t>> blocks;
    for(size_t i=0;i<minute.size();++i)if(minute[i].second){blocks.push_back(minute[i]);total+=minute[i].first;
        row(stability,{s.name,num(i*60.0),num((i+1)*60.0),to_string(minute[i].second),num(minute[i].first/minute[i].second)});}
    result.q=total/result.windows;
    mt19937 rng(20261117);uniform_int_distribution<size_t> pick(0,blocks.size()-1);vector<double> samples;
    for(int b=0;b<600;++b){double sum_q=0;size_t count=0;for(size_t i=0;i<blocks.size();++i){const auto& part=blocks[pick(rng)];sum_q+=part.first;count+=part.second;}samples.push_back(sum_q/count);}
    sort(samples.begin(),samples.end());result.low=samples[15];result.high=samples[584];return result;
}
void binnedSpectrum(const longcal::Grid& grid,const string& name,const string& unit,ofstream& out) {
    // This is the spectrum OF occupied 1-second window statistics, not a
    // relabeling/interpolation of native samples onto a 25-Hz grid.
    for(const size_t N:{size_t{1024},size_t{4096}}) {
        if(grid.bins.size()<N)continue;
        vector<double> sum(N/2+1,0);size_t count=0;
        vector<size_t> starts;for(size_t j=0;j+N<=grid.bins.size();j+=N/2)starts.push_back(j);
        if(starts.back()+N<grid.bins.size())starts.push_back(grid.bins.size()-N);
        for(size_t j:starts) {
            bool contiguous=true;for(size_t i=j+1;i<j+N;++i)
                if(grid.bins[i].index!=grid.bins[i-1].index+1)contiguous=false;
            if(!contiguous)continue;
            vector<double> values;for(size_t i=j;i<j+N;++i)values.push_back(grid.bins[i].value);
            const double center=noise::mean(values);vector<double> windowed(N);double energy=0;
            for(size_t i=0;i<N;++i){const double w=.5*(1-cos(2*noise::Pi*i/N));windowed[i]=(values[i]-center)*w;energy+=w*w;}
            Eigen::FFT<double> fft;vector<complex<double>> transform;fft.fwd(transform,windowed);
            const double fsample=1/grid.width;
            for(size_t k=0;k<sum.size();++k)sum[k]+=(k==0||k==N/2?1:2)*norm(transform[k])/(fsample*energy);
            ++count;
        }
        if(count)for(size_t k=0;k<sum.size();++k)row(out,{name,"one_second_observed_means_"+to_string(N),num(k/(grid.width*N)),num(sum[k]/count),unit,to_string(count),"window_statistic_PSD_not_native_PSD"});
    }
}
longcal::Grid subGrid(const longcal::Grid& grid,double start,double end) {
    longcal::Grid result;result.width=grid.width;result.dtref=grid.dtref;result.time_reference=grid.time_reference;
    result.time_scale=grid.time_scale;result.temperature_reference=grid.temperature_reference;
    for(const auto& bin:grid.bins)if(bin.t>=start&&bin.t<end)result.bins.push_back(bin);
    return result;
}
struct AxisResult {
    Channel channel;Spectrum spectrum;double mean=0,sigma=0,q_zoh=noise::NaN,sub_q_ratio=noise::NaN,sub_tau_ratio=noise::NaN,rebin_q_ratio=noise::NaN;
    longcal::Fit selected,constant_gm,temperature_gm,gm_alternative;
    double best_white_bic=0,best_rw_bic=0,best_gm_bic=0;
    string quality,nonidentification;
};
void writeFit(ofstream& out,const string& channel,const string& scope,const longcal::Grid& g,const longcal::Fit& f) {
    row(out,{channel,scope,num(g.width),to_string(g.bins.size()),noise::modelName(f.model),longcal::deterministicName(f.deterministic),
        num(f.nll),num(f.bic),num(f.fraction),num(f.white_R),num(f.A),num(f.q),num(f.tau),num(f.q_low),num(f.q_high),
        num(f.tau_low),num(f.tau_high),num(f.A_low),num(f.A_high),num(f.temperature_slope),num(f.innovation_acf1),num(f.innovation_max_acf20),num(f.innovation_sd)});
}
double correlation(const vector<double>& a,const vector<double>& b) {
    const double ma=noise::mean(a),mb=noise::mean(b);double aa=0,bb=0,ab=0;
    for(size_t i=0;i<a.size();++i){const double da=a[i]-ma,db=b[i]-mb;aa+=da*da;bb+=db*db;ab+=da*db;}
    return aa>0&&bb>0?ab/sqrt(aa*bb):noise::NaN;
}
void diagnostics(const noise::Series& s,const vector<double>& temperature,const longcal::Grid& selected_grid,
                 const longcal::Fit& selected,ofstream& acf,ofstream& multiscale,ofstream& associations,ofstream& hysteresis) {
    vector<double> residual=s.y;
    for(size_t i=0;i<s.y.size();++i){longcal::Bin b;b.t=s.t[i];b.t2=b.t*b.t;b.temperature=temperature[i];
        residual[i]-=longcal::design(b,selected_grid,selected.deterministic).dot(selected.coefficients);}
    for(int corrected=0;corrected<=1;++corrected) {
        const auto& values=corrected?residual:s.y;const double center=noise::mean(values),var=noise::variance(values);
        for(double lag=noise::medianDt(s);lag<(s.t.back()-s.t.front())/3;lag*=2) {
            size_t j=0,count=0;double cross=0,actual=0;
            for(size_t i=0;i<s.t.size();++i) {
                const double target=s.t[i]+lag;if(target>s.t.back())break;
                while(j<s.t.size()&&s.t[j]<target)++j;
                if(j==s.t.size())break;
                size_t match=j;if(j>i+1&&abs(s.t[j-1]-target)<abs(s.t[j]-target))match=j-1;
                const double delta=s.t[match]-s.t[i];
                if(match>i&&abs(delta-lag)<=max(noise::medianDt(s)/2,.1*lag)) {
                    cross+=(values[i]-center)*(values[match]-center);actual+=delta;++count;
                }
            }
            if(count)row(acf,{s.name,corrected?"deterministic_residual":"raw",num(lag),num(actual/count),to_string(count),num(cross/count/var),"actual_time_nearest_lag_pairs_not_independent"});
        }
    }
    vector<double> scales={.08,.16,.32,.64,1,1.28,2.56,4,5.12,8,10.24,20.48,40.96,60,81.92,163.84,327.68,655.36};
    for(double width:scales) {
        if(width>(s.t.back()-s.t.front())/5)continue;
        auto g=longcal::binSeries(s,temperature,width);vector<double> values;double av=0,white_weight=0;size_t pairs=0,used=0;
        for(size_t j=0;j<g->bins.size();++j) {
            const auto& b=g->bins[j];values.push_back(b.value);used+=b.times.size();
            if(j&&b.index==g->bins[j-1].index+1){const double d=b.value-g->bins[j-1].value;
                av+=.5*d*d;white_weight+=.5*(1.0/b.times.size()+1.0/g->bins[j-1].times.size());++pairs;}
        }
        row(multiscale,{s.name,num(width),to_string(g->bins.size()),to_string(used),to_string(pairs),
            num(noise::variance(values)),pairs?num(av/pairs):"",pairs?num(sqrt(av/pairs)):"",
            pairs?num(white_weight/pairs):"",pairs?num(av/white_weight):"","actual_time_window_mean_difference_not_standard_uniform_Allan"});
    }
    vector<double> time_residual=s.y,temp_residual=temperature;
    const double mt=noise::mean(s.t),my=noise::mean(s.y),mT=noise::mean(temperature);double tt=0,ty=0,tT=0;
    for(size_t i=0;i<s.y.size();++i){const double t=s.t[i]-mt;tt+=t*t;ty+=t*(s.y[i]-my);tT+=t*(temperature[i]-mT);}
    for(size_t i=0;i<s.y.size();++i){time_residual[i]-=my+ty/tt*(s.t[i]-mt);temp_residual[i]-=mT+tT/tt*(s.t[i]-mt);}
    row(associations,{s.name,"native",to_string(s.y.size()),num(*min_element(temperature.begin(),temperature.end())),
        num(*max_element(temperature.begin(),temperature.end())),num(correlation(s.y,temperature)),num(correlation(time_residual,temp_residual)),
        "DPS_temperature_proxy_not_IMU_die_temperature_not_causal"});
    auto minute=longcal::binSeries(s,temperature,60);size_t minimum=0;
    for(size_t i=1;i<minute->bins.size();++i)if(minute->bins[i].temperature<minute->bins[minimum].temperature)minimum=i;
    const double turn=minute->bins[minimum].t;
    map<pair<int,int>,vector<double>> groups;
    for(const auto& b:selected_grid.bins)groups[{static_cast<int>(floor(b.temperature/.025)),b.t<turn?0:1}].push_back(b.value);
    for(const auto& group:groups)row(hysteresis,{s.name,num((group.first.first+.5)*.025),group.first.second?"after_temperature_minimum":"before_temperature_minimum",
        to_string(group.second.size()),num(noise::mean(group.second)),group.second.size()>1?num(sqrt(noise::variance(group.second))):"",num(turn)});
}
vector<string> fitHeader(){return {"channel","scope","bin_width_s","observed_bins","stochastic_model","deterministic_model","negative_log_likelihood","BIC","colored_fraction",
    "native_white_variance_component","stationary_colored_variance","driving_PSD","tau_s","q_conditional_low","q_conditional_high","tau_profile_low","tau_profile_high",
    "variance_conditional_low","variance_conditional_high","temperature_proxy_slope","innovation_acf1","max_abs_innovation_acf20","innovation_sd"};}
void quantityRow(ofstream& out,const string& channel,const string& parameter,double value,double low,double high,const string& units,const string& model,
                 const string& method,const string& quality,const string& reason) {
    row(out,{channel,parameter,num(value),units,num(low),num(high),model,method,quality,reason,"0"});
}
void cppQuantity(ofstream& out,const string& field,double value,double low,double high,const string& units,const string& model,const string& quality) {
    out<<"    "<<field<<" = {"<<(isfinite(value)?num(value):"std::nullopt")<<", "<<(isfinite(low)?num(low):"std::nullopt")<<", "
       <<(isfinite(high)?num(high):"std::nullopt")<<", "<<json(units)<<", "<<json(model)<<", "<<json(quality)<<"};\n";
}
void crossAxis(const Data& data,const string& group,double scale,const string& unit,ofstream& out) {
    vector<Eigen::Vector3d> values;vector<double> times;
    const string prefix=group=="accelerometer"?"a":(group=="gyroscope"?"g":"m");
    Eigen::Vector3d mean=Eigen::Vector3d::Zero();
    for(const auto& r:data.records) {
        Eigen::Vector3d v(data.get(r,prefix+"x")*scale,data.get(r,prefix+"y")*scale,data.get(r,prefix+"z")*scale);
        if(!v.allFinite())continue;
        values.push_back(v);times.push_back(r.t);mean+=v;
    }
    mean/=values.size();Eigen::Matrix3d covariance=Eigen::Matrix3d::Zero(),q=Eigen::Matrix3d::Zero();
    for(const auto& v:values)covariance+=(v-mean)*(v-mean).transpose();
    covariance/=values.size()-1;
    vector<double> dt;for(size_t i=1;i<times.size();++i)dt.push_back(times[i]-times[i-1]);const double reference=noise::median(dt),fsample=1/reference;
    double energy=0;array<double,16> window{};for(int i=0;i<16;++i){window[i]=.5*(1-cos(2*noise::Pi*i/16));energy+=window[i]*window[i];}
    size_t windows=0;
    auto consume=[&](size_t first,size_t end) {
        vector<size_t> starts;for(size_t j=first;j+16<=end;j+=8)starts.push_back(j);if(!starts.empty()&&starts.back()+16<end)starts.push_back(end-16);
        for(size_t j:starts) {
            Eigen::Vector3d center=Eigen::Vector3d::Zero();for(size_t n=j;n<j+16;++n)center+=values[n];center/=16;
            for(int k=2;k<=6;++k) {
                Eigen::Vector3cd X=Eigen::Vector3cd::Zero();
                for(int n=0;n<16;++n)X+=(values[j+n]-center).cast<complex<double>>()*window[n]*polar(1.0,-2*noise::Pi*k*n/16);
                q+=(X*X.adjoint()).real()/(5*fsample*energy);
            }
            ++windows;
        }
    };
    size_t start=0;for(size_t i=1;i<times.size();++i)if(abs(times[i]-times[i-1]-reference)>.05*reference){consume(start,i);start=i;}consume(start,times.size());
    if(windows)q/=windows;
    for(int i=0;i<3;++i)for(int j=0;j<3;++j)row(out,{group,string(1,static_cast<char>('x'+i))+string(1,static_cast<char>('x'+j)),num(covariance(i,j)),
        windows?num(q(i,j)):"",unit,"effective_sensor_axes_no_calibration_or_temporal_independence_assumed"});
}
} // namespace

int main(int argc,char** argv) {
    try {
        if(argc!=4)throw invalid_argument("Usage: calibrate_stationary_v5 INPUT.csv OUTPUT_FOLDER SHA256");
        const fs::path folder=fs::absolute(argv[2]);fs::create_directories(folder);
        const string source_hash=argv[3];if(source_hash.size()!=64||source_hash.find_first_not_of("0123456789abcdefABCDEF")!=string::npos)
            throw invalid_argument("Supply the independently calculated source SHA256");
        const auto data=load(argv[1],folder);cout<<"Read "<<data.records.size()<<" rows; duration="<<data.records.back().t<<" s; wraps="<<data.clock.wraps<<"; missing IDs="<<data.clock.missing<<endl;
        ofstream descriptions(folder/"channel_statistics.csv"),spectra(folder/"spectra.csv"),white_stability(folder/"white_noise_by_minute.csv"),
            fits(folder/"model_fits.csv"),profiles(folder/"tau_profiles.csv"),subs(folder/"subrecord_fits.csv"),rebin(folder/"rebin_fits.csv"),
            acf(folder/"autocorrelation.csv"),multi(folder/"multiscale_averaging.csv"),temperature(folder/"temperature_associations.csv"),
            hysteresis(folder/"temperature_hysteresis.csv"),drift(folder/"drift.csv"),residuals(folder/"model_residuals.csv"),parameters(folder/"parameter_estimates.csv"),
            internal(folder/"fusion_consistency.csv"),cross_cov(folder/"cross_axis_covariances.csv");
        ofstream substats(folder/"subrecord_statistics.csv");
        ofstream sensitivity(folder/"excursion_sensitivity.csv");
        row(descriptions,{"channel","unit","samples","apparent_mean","sample_sigma","minimum","maximum","unique_levels","minimum_positive_level_spacing",
            "nominal_effective_quantum","white_q_candidate","white_q_low","white_q_high","white_band_log_slope","white_subband_ratio","q_ZOH_iid_equivalent",
            "median_dt_s","native_spectral_windows","spectrally_covered_samples","native_gap_free_runs","longest_run_samples","excursions_beyond_6_full_record_sd"});
        row(spectra,{"channel","process","frequency_hz","one_sided_PSD","signal_unit","windows","scope"});
        row(white_stability,{"channel","start_s","end_s","windows","white_q_candidate"});row(fits,fitHeader());row(subs,fitHeader());row(rebin,fitHeader());
        row(profiles,{"channel","stochastic_model","deterministic_model","tau_s","delta_negative_log_likelihood","colored_fraction","conditional_only"});
        row(acf,{"channel","residual_type","requested_lag_s","mean_actual_lag_s","pairs","normalized_covariance","interpretation"});
        row(multi,{"channel","window_s","occupied_bins","samples_used","adjacent_occupied_pairs","bin_mean_variance","Allan_style_variance","Allan_style_deviation",
            "iid_white_average_weight","white_R_if_only_iid_noise","interpretation"});
        row(temperature,{"channel","scope","samples","DPS_temperature_min_C","DPS_temperature_max_C","raw_correlation","linear_time_partial_correlation","interpretation"});
        row(hysteresis,{"channel","DPS_temperature_bin_C","phase","time_bins","mean_output","within_group_sd","temperature_turn_time_s"});
        row(drift,{"channel","time_s","native_samples","mean_output","DPS_temperature_C","bin_start_s","bin_end_s"});
        row(residuals,{"channel","time_s","bin_mean","one_step_prediction","standardized_innovation","deterministic_model","stochastic_model"});
        row(parameters,{"channel","parameter","estimate","units","uncertainty_lower","uncertainty_upper","fitted_model","estimation_method","diagnostic_quality","limitations","production_applied"});
        row(internal,{"time_s","accel_norm","gravity_norm","accel_minus_gravity_x","accel_minus_gravity_y","accel_minus_gravity_z","quaternion_norm","internal_angle_from_first_deg"});
        row(cross_cov,{"group","axes","native_sample_covariance","native_white_PSD_candidate","signal_unit_squared","interpretation"});
        row(substats,{"channel","sixth","start_s","end_s","samples","apparent_mean","sample_sd","DPS_temperature_mean_C"});
        row(sensitivity,{"channel","excluded_only_for_sensitivity","remaining_samples","sensitivity_white_q","primary_white_q","sensitivity_bias_q",
            "primary_bias_q","sensitivity_tau","primary_tau","stochastic_model","deterministic_model","interpretation"});
        crossAxis(data,"accelerometer",1,"(m/s^2)^2",cross_cov);crossAxis(data,"gyroscope",noise::Pi/180,"(rad/s)^2",cross_cov);crossAxis(data,"magnetometer",1e-6,"T^2",cross_cov);
        Eigen::Quaterniond first_q;bool first=true;
        for(size_t i=0;i<data.records.size();i+=20) {
            const auto& r=data.records[i];Eigen::Vector3d a(data.get(r,"ax"),data.get(r,"ay"),data.get(r,"az")),g(data.get(r,"gravx"),data.get(r,"gravy"),data.get(r,"gravz"));
            Eigen::Quaterniond q(data.get(r,"qw"),data.get(r,"qx"),data.get(r,"qy"),data.get(r,"qz"));
            const double length=q.norm();double angle=noise::NaN;
            if(length>0&&isfinite(length)){q.normalize();if(first){first_q=q;first=false;}const auto dq=q*first_q.conjugate();angle=2*atan2(dq.vec().norm(),abs(dq.w()))*180/noise::Pi;}
            row(internal,{num(r.t),num(a.norm()),num(g.norm()),num(a.x()-g.x()),num(a.y()-g.y()),num(a.z()-g.z()),num(length),num(angle)});
        }
        vector<Channel> channels;
        for(const string axis:{"x","y","z"})channels.push_back({"accel_"+axis,"a"+axis,"m/s^2",1,.01});
        for(const string axis:{"x","y","z"})channels.push_back({"gyro_"+axis,"g"+axis,"rad/s",noise::Pi/180,noise::Pi/(180*16)});
        for(const string axis:{"x","y","z"})channels.push_back({"mag_"+axis,"m"+axis,"T",1e-6,1e-6/16});
        channels.push_back({"pressure","pressure_hpa","Pa",100,.1,true});channels.push_back({"altitude","relative_alt_m","m",1,.001,true});
        vector<AxisResult> results;
        for(const auto& channel:channels) {
            cout<<"Analyzing "<<channel.name<<endl;
            noise::Series s;s.name=channel.name;s.unit=channel.unit;vector<double> temp;
            for(const auto& r:data.records) {
                if(channel.baro&&data.get(r,"baro_new")!=1)continue;
                const double value=data.get(r,channel.column)*channel.scale,T=data.get(r,"temperature_c");
                if(isfinite(value)&&isfinite(T)){s.t.push_back(r.t);s.y.push_back(value);temp.push_back(T);}
            }
            noise::prepare(s);AxisResult result;result.channel=channel;result.mean=noise::mean(s.y);result.sigma=sqrt(noise::variance(s.y));
            if(!channel.baro)result.spectrum=nativeSpectrum(s,spectra,white_stability);
            double duration=0,weighted=0;for(size_t i=1;i<s.t.size();++i){const double dt=s.t[i]-s.t[i-1];duration+=dt;weighted+=dt*dt;}
            if(isfinite(result.spectrum.q))result.q_zoh=result.spectrum.q/noise::medianDt(s)*weighted/duration;
            set<double> levels(s.y.begin(),s.y.end());double minimum_spacing=numeric_limits<double>::infinity(),previous=noise::NaN;
            for(double v:levels){if(isfinite(previous))minimum_spacing=min(minimum_spacing,v-previous);previous=v;}
            size_t excursions=0;for(double v:s.y)if(abs(v-result.mean)>6*result.sigma)++excursions;
            row(descriptions,{channel.name,channel.unit,to_string(s.y.size()),num(result.mean),num(result.sigma),num(*min_element(s.y.begin(),s.y.end())),
                num(*max_element(s.y.begin(),s.y.end())),to_string(levels.size()),num(minimum_spacing),num(channel.nominal_quantum),
                num(result.spectrum.q),num(result.spectrum.low),num(result.spectrum.high),num(result.spectrum.slope),num(result.spectrum.band_ratio),num(result.q_zoh),
                num(noise::medianDt(s)),to_string(result.spectrum.windows),to_string(result.spectrum.covered),to_string(result.spectrum.runs),
                to_string(result.spectrum.longest),to_string(excursions)});
            auto grid=longcal::binSeries(s,temp,4),fine=longcal::binSeries(s,temp,1);
            binnedSpectrum(*fine,channel.name,channel.unit,spectra);
            for(const auto& b:fine->bins)row(drift,{channel.name,num(b.t),to_string(b.times.size()),num(b.value),num(b.temperature),num(b.times.front()),num(b.times.back())});
            vector<longcal::Fit> alternatives;
            for(auto deterministic:{Deterministic::Constant,Deterministic::Time,Deterministic::Temperature,Deterministic::TimeTemperature,Deterministic::QuadraticTimeTemperature}) {
                cout<<"  full-record "<<longcal::deterministicName(deterministic)<<endl;
                for(auto model:{noise::Model::White,noise::Model::RandomWalk,noise::Model::OU}) {
                    auto f=longcal::fit(*grid,model,deterministic);longcal::residualDiagnostics(*grid,f);
                    if(deterministic==Deterministic::Constant&&model==noise::Model::OU)result.constant_gm=f;
                    if(deterministic==Deterministic::TimeTemperature&&model==noise::Model::OU)result.temperature_gm=f;
                    alternatives.push_back(f);
                }
            }
            auto select_model=[&](noise::Model m){longcal::Fit f;bool set=false;for(const auto& candidate:alternatives)if(candidate.model==m&&(!set||candidate.bic<f.bic)){f=candidate;set=true;}return f;};
            const auto best_white=select_model(noise::Model::White),best_rw=select_model(noise::Model::RandomWalk);
            auto best_gm=select_model(noise::Model::OU);result.best_white_bic=best_white.bic;result.best_rw_bic=best_rw.bic;result.best_gm_bic=best_gm.bic;
            result.selected=best_white;if(best_rw.bic<result.selected.bic)result.selected=best_rw;if(best_gm.bic<result.selected.bic)result.selected=best_gm;
            const auto points=longcal::profile(*grid,best_gm);longcal::parameterIntervals(*grid,best_gm);
            result.gm_alternative=best_gm;
            for(const auto& p:points)row(profiles,{channel.name,"white_plus_GM",longcal::deterministicName(best_gm.deterministic),num(p.tau),num(p.nll-best_gm.nll),num(p.fraction),"1"});
            if(result.selected.model==noise::Model::OU)result.selected=best_gm;
            else longcal::parameterIntervals(*grid,result.selected);
            for(auto& f:alternatives){if(f.model==best_gm.model&&f.deterministic==best_gm.deterministic)f=best_gm;
                if(f.model==result.selected.model&&f.deterministic==result.selected.deterministic)f=result.selected;
                writeFit(fits,channel.name,"entire_record",*grid,f);}
            vector<double> innovations,predicted;longcal::residualDiagnostics(*grid,result.selected,&innovations,&predicted);
            for(size_t i=0;i<grid->bins.size();++i)row(residuals,{channel.name,num(grid->bins[i].t),num(grid->bins[i].value),num(predicted[i]),num(innovations[i]),
                longcal::deterministicName(result.selected.deterministic),noise::modelName(result.selected.model)});
            diagnostics(s,temp,*grid,result.selected,acf,multi,temperature,hysteresis);
            vector<double> sub_q,sub_tau;
            for(int part=0;part<6;++part) {
                const double start=s.t.front()+duration*part/6,end=s.t.front()+duration*(part+1)/6+1e-6;
                vector<double> ypart,Tpart;for(size_t i=0;i<s.t.size();++i)if(s.t[i]>=start&&s.t[i]<end){ypart.push_back(s.y[i]);Tpart.push_back(temp[i]);}
                row(substats,{channel.name,to_string(part+1),num(start),num(end),to_string(ypart.size()),num(noise::mean(ypart)),
                    num(sqrt(noise::variance(ypart))),num(noise::mean(Tpart))});
                const auto sub=subGrid(*grid,start,end);
                for(auto model:{noise::Model::White,noise::Model::RandomWalk,noise::Model::OU}) {
                    auto f=longcal::fit(sub,model,result.selected.deterministic);longcal::residualDiagnostics(sub,f);
                    writeFit(subs,channel.name,"sixth_"+to_string(part+1),sub,f);
                    if(model==result.selected.model&&isfinite(f.q)&&f.q>0){sub_q.push_back(f.q);if(model==noise::Model::OU&&isfinite(f.tau))sub_tau.push_back(f.tau);}
                }
            }
            auto ratio=[](const vector<double>& values){return values.empty()?noise::NaN:*max_element(values.begin(),values.end())/ *min_element(values.begin(),values.end());};
            result.sub_q_ratio=ratio(sub_q);result.sub_tau_ratio=ratio(sub_tau);
            vector<double> rebin_q;
            for(double width:{1.0,8.0}) {
                auto other=width==1?fine:longcal::binSeries(s,temp,width);
                auto f=longcal::fit(*other,result.selected.model,result.selected.deterministic);longcal::residualDiagnostics(*other,f);
                writeFit(rebin,channel.name,"averaging_support_sensitivity",*other,f);if(f.q>0)rebin_q.push_back(f.q);
            }
            if(result.selected.q>0)rebin_q.push_back(result.selected.q);
            result.rebin_q_ratio=ratio(rebin_q);
            const auto& f=result.selected;
            if(excursions) {
                noise::Series clean;clean.name=channel.name+"_excursion_sensitivity";clean.unit=s.unit;vector<double> cleanT;
                for(size_t i=0;i<s.y.size();++i)if(abs(s.y[i]-result.mean)<=6*result.sigma){clean.t.push_back(s.t[i]);clean.y.push_back(s.y[i]);cleanT.push_back(temp[i]);}
                noise::prepare(clean);auto sg=longcal::binSeries(clean,cleanT,4);
                auto sf=longcal::fit(*sg,f.model,f.deterministic);longcal::residualDiagnostics(*sg,sf);
                Spectrum sp;if(!channel.baro)sp=nativeSpectrum(clean,spectra,white_stability);
                row(sensitivity,{channel.name,to_string(excursions),to_string(clean.y.size()),num(sp.q),num(result.spectrum.q),
                    f.model==noise::Model::White?"":num(sf.q),f.model==noise::Model::White?"":num(f.q),
                    f.model==noise::Model::OU?num(sf.tau):"",f.model==noise::Model::OU?num(f.tau):"",noise::modelName(f.model),
                    longcal::deterministicName(f.deterministic),"diagnostic_only_primary_retains_every_measurement_threshold_not_physical_glitch_proof"});
                writeFit(fits,channel.name,"six_full_record_SD_exclusion_sensitivity_only",*sg,sf);
            }
            result.quality="exploratory_effective_output_model";
            vector<string> reasons;
            if(f.model==noise::Model::White||f.fraction<1e-5)reasons.push_back("bias_process_not_selected_or_zero_boundary");
            if(f.model==noise::Model::OU&&(f.profile_high_boundary||f.profile_low_boundary))reasons.push_back("tau_profile_reaches_search_boundary");
            if(f.model==noise::Model::OU&&f.tau<2*grid->width)reasons.push_back("fast_correlation_not_unique_slow_bias");
            if(f.model==noise::Model::OU&&f.tau>duration/10)reasons.push_back("fewer_than_ten_correlation_times");
            if(f.innovation_max_acf20>max(.05,3/sqrt(static_cast<double>(grid->bins.size()))))reasons.push_back("residual_correlation");
            if(result.sub_q_ratio>3)reasons.push_back("subrecord_q_instability");
            if(result.sub_tau_ratio>5)reasons.push_back("subrecord_tau_instability");
            if(result.rebin_q_ratio>2)reasons.push_back("averaging_scale_sensitivity");
            if(f.model!=noise::Model::White&&!f.uncertainty_available)reasons.push_back("driving_q_interval_unavailable_boundary_or_weak_curvature");
            if(f.model==noise::Model::OU&&result.constant_gm.q>0&&result.temperature_gm.q>0&&
               max(result.constant_gm.q,result.temperature_gm.q)/min(result.constant_gm.q,result.temperature_gm.q)>2)
                reasons.push_back("deterministic_time_temperature_confounding");
            if(reasons.empty())result.quality="supported_effective_in_record_not_production_approved";
            for(size_t i=0;i<reasons.size();++i){if(i)result.nonidentification+=';';result.nonidentification+=reasons[i];}
            if(channel.baro){if(!result.nonidentification.empty())result.nonidentification+=';';result.nonidentification+="combined_atmospheric_and_sensor_process;software_freshness_proxy";}
            else {if(!result.nonidentification.empty())result.nonidentification+=';';result.nonidentification+="NDOF_correction_filtering_not_separately_identified";}
            quantityRow(parameters,channel.name,"white_measurement_q",result.spectrum.q,result.spectrum.low,result.spectrum.high,"("+channel.unit+")^2*s","local_output_spectrum",
                "gap_free_16_sample_Hann_60s_block_bootstrap","preliminary_effective_band_estimate","filter_alias_quantization_and_sample_hold_mapping_unverified");
            quantityRow(parameters,channel.name,"bias_driving_q",f.model==noise::Model::White?noise::NaN:f.q,f.q_low,f.q_high,"("+channel.unit+")^2/s",noise::modelName(f.model),
                "exact_irregular_block_average_ML_conditional_Hessian_or_RW_boundary_profile_interval",result.quality,result.nonidentification);
            quantityRow(parameters,channel.name,"bias_correlation_tau",f.model==noise::Model::OU?f.tau:noise::NaN,f.tau_low,f.tau_high,"s",noise::modelName(f.model),
                "conditional_profile_likelihood",result.quality,f.model==noise::Model::OU?result.nonidentification:"not_defined_for_selected_white_or_RW_model");
            quantityRow(parameters,channel.name,"stationary_bias_variance",f.model==noise::Model::OU?f.A:noise::NaN,f.A_low,f.A_high,"("+channel.unit+")^2",noise::modelName(f.model),
                "conditional_observed_Hessian",result.quality,f.model==noise::Model::OU?result.nonidentification:"RW_has_no_stationary_variance_white_has_no_selected_bias");
            for(const auto& item:vector<pair<string,array<double,3>>>{{"GM_alternative_driving_q",{best_gm.q,best_gm.q_low,best_gm.q_high}},
                {"GM_alternative_tau",{best_gm.tau,best_gm.tau_low,best_gm.tau_high}},
                {"GM_alternative_stationary_variance",{best_gm.A,best_gm.A_low,best_gm.A_high}}}) {
                const string units=item.first=="GM_alternative_tau"?"s":("("+channel.unit+")^2"+(item.first=="GM_alternative_driving_q"?"/s":""));
                quantityRow(parameters,channel.name,item.first,item.second[0],item.second[1],item.second[2],units,"white_plus_GM/"+longcal::deterministicName(best_gm.deterministic),
                    "exact_block_average_ML_profile_and_conditional_Hessian","exploratory_alternative_not_automatically_selected",result.nonidentification);
            }
            cout<<"  q_white="<<result.spectrum.q<<" selected="<<noise::modelName(f.model)<<"/"<<longcal::deterministicName(f.deterministic)
                <<" q_bias="<<f.q<<" tau="<<f.tau<<" quality="<<result.quality<<endl;
            results.push_back(move(result));
        }
        // Bundle/report writing follows below; all estimates remain explicitly
        // separate from the approved deployment configuration.
        ofstream summary(folder/"summary.csv");row(summary,{"channel","mean","sample_sigma","white_q","white_low","white_high","q_ZOH_iid","white_band_ratio","selected_model",
            "deterministic_model","bias_q","q_low","q_high","tau","tau_low","tau_high","stationary_variance","variance_low","variance_high","innovation_max_acf20",
            "subrecord_q_ratio","subrecord_tau_ratio","rebin_q_ratio","quality","limitations"});
        for(const auto& r:results){const auto& f=r.selected;row(summary,{r.channel.name,num(r.mean),num(r.sigma),num(r.spectrum.q),num(r.spectrum.low),num(r.spectrum.high),num(r.q_zoh),
            num(r.spectrum.band_ratio),noise::modelName(f.model),longcal::deterministicName(f.deterministic),f.model==noise::Model::White?"":num(f.q),num(f.q_low),num(f.q_high),f.model==noise::Model::OU?num(f.tau):"",num(f.tau_low),num(f.tau_high),num(f.A),
            num(f.A_low),num(f.A_high),num(f.innovation_max_acf20),num(r.sub_q_ratio),num(r.sub_tau_ratio),num(r.rebin_q_ratio),r.quality,r.nonidentification});}
        ofstream diagnostic(folder/"recording_diagnostics.json");diagnostic<<"{\n  \"source_sha256\": "<<json(source_hash)<<",\n  \"rows\": "<<data.records.size()
            <<",\n  \"duration_s\": "<<jnum(data.records.back().t)<<",\n  \"rollovers\": "<<data.clock.wraps<<",\n  \"missing_sequence_IDs\": "<<data.clock.missing
            <<",\n  \"full_calibration_rows\": "<<data.full_calibration<<",\n  \"health_status_ok_rows\": "<<data.status_ok<<",\n  \"baro_new_rows\": "<<data.baro_new
            <<",\n  \"pressure_temperature_changed_while_cached\": "<<data.changed_when_cached<<",\n  \"equal_flagged_pressure_temperature_pairs\": "<<data.equal_flagged_updates
            <<",\n  \"operator_confirmed_stationary_fixed_pose_Z_up_fixed_height\": true,\n  \"fusion_outputs_are_independent_truth\": false,\n  \"temperature_source\": \"DPS310 proxy; not BNO die temperature\"\n}\n";
        ofstream bundle(folder/"calibration.json");bundle<<"{\n  \"schema\": \"Honeywell.EffectiveOutputCalibration.v1\",\n  \"source_sha256\": "<<json(source_hash)
            <<",\n  \"production_approved\": false,\n  \"axes\": \"recorded_sensor_axes; mounting_not_assumed\",\n  \"process_noise_convention\": \"E[w(t)w(t_prime)^T]=Qc*delta(t-t_prime)\",\n"
            <<"  \"approved_ekf_configuration\": {\"noise\":{\"accel_psd\":null,\"gyro_psd\":null,\"accel_bias_psd\":null,\"gyro_bias_psd\":null,\"frequency_psd\":null,\"frequency_drift_psd\":null,\"barometer_bias_psd\":null}},\n"
            <<"  \"uncertainty\": \"white band: 60s block bootstrap; tau: conditional profile; q and variance: conditional Hessian, RW white-boundary q: profile; no model-discrepancy coverage guarantee\",\n"
            <<"  \"estimates\": [\n";
        for(size_t i=0;i<results.size();++i){const auto& r=results[i];const auto& f=r.selected;if(i)bundle<<",\n";
            bundle<<"    {\"channel\":"<<json(r.channel.name)<<",\"signal_unit\":"<<json(r.channel.unit)<<",\"white_q_candidate\":"<<jnum(r.spectrum.q)
                <<",\"white_q_interval\":["<<jnum(r.spectrum.low)<<","<<jnum(r.spectrum.high)<<"],\"q_ZOH_iid_candidate\":"<<jnum(r.q_zoh)
                <<",\"model\":"<<json(noise::modelName(f.model))<<",\"deterministic\":"<<json(longcal::deterministicName(f.deterministic))
                <<",\"bias_q\":"<<jnum(f.model==noise::Model::White?noise::NaN:f.q)<<",\"bias_q_interval\":["<<jnum(f.q_low)<<","<<jnum(f.q_high)
                <<"],\"tau_s\":"<<jnum(f.model==noise::Model::OU?f.tau:noise::NaN)<<",\"tau_interval_s\":["<<jnum(f.tau_low)<<","<<jnum(f.tau_high)
                <<"],\"stationary_variance\":"<<jnum(f.A)<<",\"stationary_variance_interval\":["<<jnum(f.A_low)<<","<<jnum(f.A_high)
                <<"],\"white_sample_variance_component\":"<<jnum(f.white_R)<<",\"quality\":"<<json(r.quality)<<",\"limitations\":"<<json(r.nonidentification)<<"}";}
        bundle<<"\n  ],\n  \"missing\": [\"absolute physical accelerometer/gyro bias\",\"verified sensor-to-body mapping\",\"absolute barometric datum\",\"SDR oscillator noise\",\"initial navigation state/covariance\"]\n}\n";
        ofstream header(folder/"HoneywellV5Calibration.h");header<<"// Generated offline result. Candidates are NOT automatically approved for production.\n#pragma once\n#include \"CalibrationBundle.h\"\nnamespace leo {\ninline CalibrationBundle honeywellV5Calibration() {\n    CalibrationBundle result;\n    result.source_sha256 = "<<json(source_hash)<<";\n    result.scope = \"stationary NDOF effective recorded-output process; sensor axes\";\n";
        for(const auto& r:results) {
            string prefix;if(r.channel.name.rfind("accel_",0)==0)prefix="result.accelerometer["+to_string(r.channel.name.back()-'x')+"]";
            else if(r.channel.name.rfind("gyro_",0)==0)prefix="result.gyroscope["+to_string(r.channel.name.back()-'x')+"]";
            else if(r.channel.name=="altitude")prefix="result.barometer";else continue;
            const auto& f=r.selected;
            cppQuantity(header,prefix+".white_psd",r.spectrum.q,r.spectrum.low,r.spectrum.high,"("+r.channel.unit+")^2*s","local_output_spectrum","exploratory_band_and_mapping_conditions");
            cppQuantity(header,prefix+".bias_driving_psd",f.model==noise::Model::White?noise::NaN:f.q,f.q_low,f.q_high,"("+r.channel.unit+")^2/s",noise::modelName(f.model),r.quality);
            cppQuantity(header,prefix+".correlation_time",f.model==noise::Model::OU?f.tau:noise::NaN,f.tau_low,f.tau_high,"s",noise::modelName(f.model),r.quality);
            cppQuantity(header,prefix+".stationary_bias_variance",f.A,f.A_low,f.A_high,"("+r.channel.unit+")^2",noise::modelName(f.model),r.quality);
        }
        header<<"    // approved_configuration intentionally retains the existing unconfigured contract.\n    return result;\n}\n}\n";
        for(auto* f:{&descriptions,&spectra,&white_stability,&fits,&profiles,&subs,&rebin,&acf,&multi,&temperature,&hysteresis,&drift,&residuals,&parameters,&internal,&cross_cov,&substats,&sensitivity,&summary,&diagnostic,&bundle,&header}) {
            f->flush();if(!*f)throw runtime_error("Calibration output write failed");
        }
        cout<<"Complete: "<<folder<<endl;return 0;
    }catch(const exception& e){cerr<<"V5 calibration failed: "<<e.what()<<endl;return 1;}
}
