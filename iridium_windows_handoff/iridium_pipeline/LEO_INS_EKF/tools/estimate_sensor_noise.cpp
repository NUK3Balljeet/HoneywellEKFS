// Purpose: Reproducible offline estimates from the supplied short stationary CSV.
// Input: timestamped BNO055/DPS310 samples, gyro deg/s per bundled V5 firmware.
// Outputs: SI candidate PSDs, alternative bias-model fits, likelihood diagnostics
// and a written review. All computations are C++; Python is only for plotting.
#include "NoiseAnalysis.h"
#include "csv.hpp"
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <sstream>
using namespace std;
namespace fs=std::filesystem;
namespace {
string number(double value) {
    if(!isfinite(value))return "";
    ostringstream out;out<<setprecision(17)<<value;return out.str();
}
struct Channel {
    string name,column,unit;
    double conversion;
    bool fresh_only=false,gyro_calibrated_only=false;
};
struct Result {
    noise::Series series;
    noise::Welch spectrum;
    array<noise::Fit,2> white,gm,walk;
};
string assessment(const noise::Series& series,const noise::Fit& gm,const noise::Fit& white) {
    if(white.bic-gm.bic<6)return "GM_not_preferred_to_white";
    if(gm.tau_interval_hits_high||gm.tau_interval_hits_low)return "tau_interval_reaches_search_boundary";
    if(gm.tau<5*noise::medianDt(series))return "fast_correlation_not_demonstrated_bias";
    if(gm.tau>(series.t.back()-series.t.front())/10)return "fewer_than_10_fitted_correlation_times";
    if(gm.innovation_max_acf10>3/sqrt(static_cast<double>(series.y.size())))return "GM_leaves_residual_correlation";
    return "colored_model_fit_only_not_validated_hardware_bias";
}
}
int main(int argc,char** argv) {
    try {
        if(argc<3||argc>4)throw invalid_argument("Usage: estimate_sensor_noise INPUT.csv OUTPUT_FOLDER [--overwrite]");
        const fs::path input=fs::absolute(argv[1]),folder=fs::absolute(argv[2]);
        const bool overwrite=argc==4&&string(argv[3])=="--overwrite";
        if(argc==4&&!overwrite)throw invalid_argument("Unknown option");
        fs::create_directories(folder);
        const vector<string> names={"sensor_noise_estimates.csv","bias_model_fits.csv","welch_spectra.csv",
            "tau_profiles.csv","fitted_series.csv","unavailable_parameters.csv","NOISE_FIT_REPORT.md","barometer_sensitivity.csv"};
        for(const auto& name:names) {
            const auto output=folder/name;
            if(output==input)throw invalid_argument("Output would overwrite input");
            if(fs::exists(output)&&!overwrite)throw invalid_argument("Output already exists; use a new folder or --overwrite: "+output.string());
        }
        const auto rows=csv::read(input.string());
        if(rows.size()<16)throw invalid_argument("Insufficient recording rows");
        const double first_stamp=csv::numeric(rows.front(),"t_us");
        vector<double> times;
        for(const auto& row:rows) {
            const double t=(csv::numeric(row,"t_us")-first_stamp)/1e6;
            if(!isfinite(t)||(!times.empty()&&t<=times.back()))throw invalid_argument("Invalid/wrapped/out-of-order microsecond timestamp");
            times.push_back(t);
        }
        vector<Channel> channels;
        for(const string axis:{"x","y","z"})channels.push_back({"accel_"+axis,"a"+axis,"m/s^2",1});
        for(const string axis:{"x","y","z"})channels.push_back({"gyro_"+axis,"g"+axis,"rad/s",noise::Pi/180,false,true});
        for(const string axis:{"x","y","z"})channels.push_back({"mag_"+axis,"m"+axis,"T",1e-6});
        channels.push_back({"pressure","pressure_hpa","Pa",100,true,false});
        channels.push_back({"altitude","relative_alt_m","m",1,true,false});
        ofstream estimates(folder/names[0]),models(folder/names[1]),spectra(folder/names[2]),profiles(folder/names[3]),series_file(folder/names[4]);
        if(!estimates||!models||!spectra||!profiles||!series_file)throw runtime_error("Cannot create analysis outputs");
        csv::write(estimates,{"channel","signal_unit","samples","duration_s","sample_mean","sample_sigma","median_dt_s",
            "welch_windows","welch_runs","longest_uniform_run_samples","white_q_candidate","white_q_bootstrap_low","white_q_bootstrap_high",
            "white_density_sqrt_q","welch_log_slope","lower_band_q","upper_band_q","GM_tau_s_detrended","GM_tau_low_s","GM_tau_high_s",
            "GM_stationary_variance_detrended","GM_driving_q_detrended","GM_white_sample_variance_detrended",
            "RW_driving_q_detrended","GM_delta_BIC_vs_white","RW_delta_BIC_vs_white","GM_tau_s_without_detrend",
            "GM_q_without_detrend","linear_trend_per_s","GM_innovation_acf1","GM_max_abs_innovation_acf10","assessment","automatic_EKF_application"});
        csv::write(models,{"channel","signal_unit","model","detrended","negative_log_likelihood","BIC","fraction",
            "tau_s","stationary_colored_variance","driving_q","white_sample_variance","white_equivalent_q_R_times_median_dt",
            "fitted_center","trend_per_s","innovation_acf1","max_abs_innovation_acf10","tau_interval_low_s","tau_interval_high_s",
            "tau_interval_hits_low","tau_interval_hits_high"});
        csv::write(spectra,{"channel","frequency_hz","one_sided_psd","signal_unit","windows","candidate_q"});
        csv::write(profiles,{"channel","detrended","tau_s","negative_log_likelihood","delta_nll_from_best","fraction"});
        csv::write(series_file,{"channel","detrended","time_s","measured_value","GLS_mean_or_trend","filtered_colored_model_value","standardized_innovation","signal_unit"});
        ofstream sensitivity(folder/names[7]);
        csv::write(sensitivity,{"channel","diagnostic_only","detrended","original_samples","retained_samples","flagged_samples",
            "GM_tau_s","GM_driving_q","GM_white_sample_variance","RW_driving_q","GM_delta_BIC_vs_white","GM_max_abs_innovation_acf10"});
        vector<Result> results;
        for(const auto& channel:channels) {
            Result result;auto& s=result.series;s.name=channel.name;s.unit=channel.unit;
            for(size_t i=0;i<rows.size();++i) {
                if(channel.fresh_only&&csv::get(rows[i],"baro_new")!="1")continue;
                if(channel.gyro_calibrated_only&&csv::get(rows[i],"cal_gyro")!="3")continue;
                const double value=csv::numeric(rows[i],channel.column)*channel.conversion;
                if(isfinite(value)){s.t.push_back(times[i]);s.y.push_back(value);}
            }
            noise::prepare(s);
            // A standard uniform-window PSD is not reported for irregular fresh
            // barometer timestamps. Their alternative fits use exact time gaps.
            if(!channel.fresh_only)result.spectrum=noise::welch(s);
            cout<<"Fitting "<<s.name<<" N="<<s.y.size()<<" duration="<<s.t.back()-s.t.front()<<" s"<<endl;
            for(int trend=0;trend<=1;++trend) {
                result.white[trend]=noise::fit(s,noise::Model::White,trend);
                result.walk[trend]=noise::fit(s,noise::Model::RandomWalk,trend);
                result.gm[trend]=noise::fit(s,noise::Model::OU,trend);
                const auto profile=noise::profileTau(s,result.gm[trend]);
                for(const auto& point:profile)csv::write(profiles,{s.name,to_string(trend),number(point.tau),number(point.nll),
                    number(point.nll-result.gm[trend].nll),number(point.fraction)});
                for(auto* fit:{&result.white[trend],&result.walk[trend],&result.gm[trend]}) {
                    vector<double> filtered;const auto residual=noise::innovations(s,*fit,&filtered);
                    csv::write(models,{s.name,s.unit,noise::modelName(fit->model),to_string(trend),number(fit->nll),number(fit->bic),
                        number(fit->fraction),number(fit->tau),number(fit->colored_variance),number(fit->driving_q),number(fit->white_variance),
                        number(fit->white_variance*noise::medianDt(s)),number(fit->center),number(fit->slope),number(fit->innovation_acf1),
                        number(fit->innovation_max_acf10),number(fit->tau_low),number(fit->tau_high),
                        fit->tau_interval_hits_low?"1":"0",fit->tau_interval_hits_high?"1":"0"});
                    if(fit->model==noise::Model::OU) {
                        const double mid=(s.t.front()+s.t.back())/2;
                        for(size_t i=0;i<s.y.size();++i)csv::write(series_file,{s.name,to_string(trend),number(s.t[i]),number(s.y[i]),
                            number(fit->center+fit->slope*(s.t[i]-mid)),number(filtered[i]),number(residual[i]),s.unit});
                    }
                }
            }
            const auto& w=result.spectrum;const auto& gm=result.gm[1];const auto& rw=result.walk[1];
            for(size_t k=0;k<w.psd.size();++k)csv::write(spectra,{s.name,number(w.frequency[k]),number(w.psd[k]),s.unit,to_string(w.windows),number(w.q)});
            csv::write(estimates,{s.name,s.unit,to_string(s.y.size()),number(s.t.back()-s.t.front()),number(noise::mean(s.y)),
                number(sqrt(noise::variance(s.y))),number(noise::medianDt(s)),to_string(w.windows),to_string(w.runs),to_string(w.longest_run),
                number(w.q),number(w.q_low),number(w.q_high),number(sqrt(w.q)),number(w.log_slope),number(w.q_lower_band),number(w.q_upper_band),
                number(gm.tau),number(gm.tau_low),number(gm.tau_high),number(gm.colored_variance),number(gm.driving_q),number(gm.white_variance),
                number(rw.driving_q),number(result.white[1].bic-gm.bic),number(result.white[1].bic-rw.bic),number(result.gm[0].tau),
                number(result.gm[0].driving_q),number(gm.slope),number(gm.innovation_acf1),number(gm.innovation_max_acf10),
                assessment(s,gm,result.white[1]),"0"});
            cout<<setprecision(8)<<"  white candidate q="<<w.q<<"; GM tau="<<gm.tau<<"; GM q="<<gm.driving_q
                <<"; RW q="<<rw.driving_q<<"; "<<assessment(s,gm,result.white[1])<<endl;
            if(channel.fresh_only) {
                const auto cleaned=noise::withoutIsolatedSpikes(s);
                cout<<"  spike-sensitivity retained "<<cleaned.y.size()<<" / "<<s.y.size()<<" fresh observations"<<endl;
                for(int trend=0;trend<=1;++trend) {
                    const auto clean_white=noise::fit(cleaned,noise::Model::White,trend);
                    auto clean_gm=noise::fit(cleaned,noise::Model::OU,trend);
                    const auto clean_rw=noise::fit(cleaned,noise::Model::RandomWalk,trend);
                    noise::innovations(cleaned,clean_gm);
                    csv::write(sensitivity,{s.name,"1",to_string(trend),to_string(s.y.size()),to_string(cleaned.y.size()),
                        to_string(s.y.size()-cleaned.y.size()),number(clean_gm.tau),number(clean_gm.driving_q),number(clean_gm.white_variance),
                        number(clean_rw.driving_q),number(clean_white.bic-clean_gm.bic),number(clean_gm.innovation_max_acf10)});
                }
            }
            results.push_back(move(result));
        }
        ofstream missing(folder/names[5]);
        csv::write(missing,{"parameter","value","reason"});
        for(const auto& item:vector<pair<string,string>>{
            {"SDR_frequency_driving_PSD","No SDR reference-time series in sensor recording"},
            {"SDR_frequency_drift_driving_PSD","No SDR reference-time series in sensor recording"},
            {"absolute_accelerometer_bias","Gravity pose scale and calibration not independently known"},
            {"Earth_rate_corrected_gyro_bias","Capture body-to-ECEF pose and mounting not independently known"},
            {"absolute_barometer_bias","Relative altitude has no independently supplied ellipsoidal datum"},
            {"magnetic_hard_soft_iron","Single static pose cannot establish calibration"}})
            csv::write(missing,{item.first,"",item.second});
        ofstream report(folder/names[6]);
        report<<"# Conditional noise estimates from the actual stationary recording\n\n"
            <<"Actual input rows: "<<rows.size()<<"; duration: "<<setprecision(17)<<times.back()-times.front()<<" s. "
            <<"No data repetition, gap filling or artificial recording extension was performed.\n\n"
            <<"All fitted quantities are in original SENSOR axes, after SI conversion. Gyro uses cal_gyro=3 rows only; "
            <<"accel/magnetic data retain their reported uncalibrated status. Barometer uses fresh finite updates only.\n\n"
            <<"## Candidate white measurement intensities\n\n"
            <<"Welch: 16-point periodic Hann, 8-point hop, within runs whose dt is within 5% of median dt. "
            <<"Candidate band bins 2..6 (about 3.125..9.375 Hz), q=mean(one-sided PSD)/2. "
            <<"These are logger-equivalent white candidates, conditional on filtering/aliasing/flatness; not intrinsic hardware certification. "
            <<"95% run-block bootstrap ranges omit model/systematic uncertainty and assume distinct runs are effectively independent.\n\n"
            <<"| Channel | q candidate (signal^2*s) | Bootstrap low | Bootstrap high | Band log slope |\n|---|---:|---:|---:|---:|\n";
        for(const auto& r:results)if(isfinite(r.spectrum.q))
            report<<"| "<<r.series.name<<" | "<<r.spectrum.q<<" | "<<r.spectrum.q_low<<" | "<<r.spectrum.q_high<<" | "<<r.spectrum.log_slope<<" |\n";
        report<<"\n## Conditional colored/bias fits\n\n"
            <<"Models: y=mean+optional linear trend+b(t)+independent sample error. "
            <<"GM uses exact irregular OU transitions and stationary initial variance A; q_b=2A/tau. "
            <<"Random walk uses b(t0)=0 absorbed into mean, increment variance q_b*actual_dt. "
            <<"Mean/trend and common variance scale are profiled by GLS Gaussian likelihood. "
            <<"Fit mean-only and mean+trend separately; neither deterministic trend nor correlated component is proved to be hardware bias.\n\n"
            <<"| Channel | GM tau (s) | GM driving q | RW driving q | GM delta BIC vs white | Assessment |\n|---|---:|---:|---:|---:|---|\n";
        for(const auto& r:results)report<<"| "<<r.series.name<<" | "<<r.gm[1].tau<<" | "<<r.gm[1].driving_q<<" | "
            <<r.walk[1].driving_q<<" | "<<r.white[1].bic-r.gm[1].bic<<" | "<<assessment(r.series,r.gm[1],r.white[1])<<" |\n";
        report<<"\n## Interpretation and limits\n\n"
            <<"- q_white units: accel (m/s^2)^2*s; gyro (rad/s)^2*s; magnetic T^2*s. Density=sqrt(q), in the EKF continuous-intensity convention.\n"
            <<"- q_bias units: accel (m/s^2)^2/s; gyro (rad/s)^2/s; barometric altitude m^2/s. GM and RW q are ALTERNATIVE model results; never add both.\n"
            <<"- GM tau search: median_dt/10 to 100*record duration. A bound is a numerical search limit, not a measured time constant. "
            <<"Profile ranges use delta NLL<=1.920729, an asymptotic reference with no guaranteed boundary/short-record coverage.\n"
            <<"- Short fitted correlation can be output filtering, quantization or sample reuse, not the long-term bias state. "
            <<"Pressure/altitude components also include atmospheric changes. Detrending sensitivity is retained in bias_model_fits.csv.\n"
            <<"- White sample variance R is not q_white. R*median_dt is exported ONLY as an explicitly conditional logging-equivalent conversion, not a noise PSD proof.\n"
            <<"- Innovations are checked for remaining autocorrelation. BIC is only a relative Gaussian-model diagnostic, not physical validation.\n"
            <<"- A zero fitted driving q is a likelihood boundary, NOT proof of zero long-term drift. GM_not_preferred_to_white means its tau is not an established bias time constant.\n"
            <<"- barometer_sensitivity.csv refits after a diagnostic-only 10 robust-sigma local interpolation-residual screen. "
            <<"Possible spikes and affected neighbors are flagged; primary outputs retain every fresh finite observation.\n"
            <<"- No EKF deployment parameter was changed. Per-axis GM fits also cannot automatically fill the current one-tau-per-3-axis configuration.\n"
            <<"- Source hash, executed tests, numerical summary and reviewed plots are documented with the final delivery.\n\n"
            <<"## Reproduce\n\n`estimate_sensor_noise INPUT.csv OUTPUT_FOLDER [--overwrite]`\n\n"
            <<"Methods: https://github.com/ethz-asl/kalibr/wiki/IMU-Noise-Model ; "
            <<"https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.welch.html ; "
            <<"https://arxiv.org/abs/1805.05977 .\n";
        for(auto* file:{&estimates,&models,&spectra,&profiles,&series_file,&missing,&report,&sensitivity}) {
            file->flush();if(!*file)throw runtime_error("Output write failed");
        }
        cout<<"Wrote analysis to "<<folder<<endl;
        return 0;
    }catch(const exception& error){cerr<<"Noise analysis failed: "<<error.what()<<endl;return 1;}
}
