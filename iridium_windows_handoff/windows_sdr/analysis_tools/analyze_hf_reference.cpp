// Streaming analysis of an unmodified 2.4 MS/s CU8, 4.5 MHz-center / 5 MHz tone.
// Frequency estimation, fitting, stability statistics and CSV creation stay C++.
#include "csv.hpp"
#include "small_json.hpp"
#include "RtlSdrV3Oscillator.h"
#include <Eigen/Dense>
#include <algorithm>
#include <array>
#include <cmath>
#include <complex>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <numeric>
#include <random>
#include <set>
#include <stdexcept>
#include <vector>
namespace fs=std::filesystem;
using namespace std;
constexpr double Pi=3.14159265358979323846, Fs=2400000, Ref=5000000;
struct Moments {size_t n=0;double mean=0,m2=0;void add(double x){++n;double d=x-mean;mean+=d/n;m2+=d*(x-mean);}double sd()const{return n>1?sqrt(max(0.,m2/(n-1))):0;}};
struct Line {
    size_t n=0;long double sx=0,sy=0,sxx=0,sxy=0,syy=0;
    void add(double x,double y){++n;sx+=x;sy+=y;sxx+=x*x;sxy+=x*y;syy+=y*y;}
    double slope()const{return double((sxy-sx*sy/n)/(sxx-sx*sx/n));}
    double intercept()const{return double(sy/n)-slope()*double(sx/n);}
    double rss()const{return max(0.,double(syy-sy*sy/n)-slope()*double(sxy-sx*sy/n));}
};
struct Sample {double t,phase,freq,short_sd,amp;};
set<int> excluded_phase_seconds;
struct Fit {double center=0,a=0,b=0,rms=0,var_a=0,var_b=0,cov_ab=0;};
Fit fit(const vector<Sample>& v,size_t begin,size_t end) {
    Fit f;f.center=(v[begin].t+v[end-1].t)/2;Line l;
    for(size_t i=begin;i<end;++i)l.add(v[i].t-f.center,v[i].freq);
    f.a=l.intercept();f.b=l.slope();f.rms=sqrt(l.rss()/(end-begin));
    double s2=l.rss()/(end-begin-2);f.var_a=s2/(end-begin);f.var_b=s2/double(l.sxx);
    // HAC/Newey-West covariance, 60-second lag: conditional fit errors only.
    Eigen::Matrix2d meat=Eigen::Matrix2d::Zero();
    vector<Eigen::Vector2d> score;
    for(size_t i=begin;i<end;++i){double x=v[i].t-f.center,e=v[i].freq-f.a-f.b*x;score.push_back(Eigen::Vector2d(e,e*x));}
    for(auto s:score)meat+=s*s.transpose();
    for(size_t k=1;k<=60&&k<score.size();++k){double w=1.-double(k)/61;for(size_t i=k;i<score.size();++i)meat+=w*(score[i]*score[i-k].transpose()+score[i-k]*score[i].transpose());}
    Eigen::Matrix2d bread=Eigen::Matrix2d::Zero();bread(0,0)=1./score.size();bread(1,1)=1./double(l.sxx);
    auto c=(bread*meat*bread).eval();f.var_a=c(0,0);f.var_b=c(1,1);f.cov_ab=c(0,1);return f;
}
struct NoiseFit {double qf=0,qd=0,r=0,nll=0;Eigen::Vector3d x;Eigen::Matrix3d p;};
Eigen::Matrix3d transition(double h){Eigen::Matrix3d f;f<<1,h,h*h/2,0,1,h,0,0,1;return f;}
Eigen::Matrix3d noise(double h,double qf,double qd){Eigen::Matrix3d q;
    q<<qf*pow(h,3)/3+qd*pow(h,5)/20,qf*h*h/2+qd*pow(h,4)/8,qd*pow(h,3)/6,
       qf*h*h/2+qd*pow(h,4)/8,qf*h+qd*pow(h,3)/3,qd*h*h/2,
       qd*pow(h,3)/6,qd*h*h/2,qd*h;return q;}
// Phase is nuisance state used ONLY in characterization, never added to EKF.
NoiseFit likelihood(const vector<Sample>& v,size_t end,double qf,double qd,double r,ostream* output=nullptr) {
    NoiseFit n;n.qf=qf;n.qd=qd;n.r=r;n.nll=0;
    n.x<<v[0].phase,v[0].freq,0;n.p=Eigen::Matrix3d::Zero();n.p.diagonal()<<1,1,1e-4;
    Eigen::Matrix3d f=transition(1),q=noise(1,qf,qd),identity=Eigen::Matrix3d::Identity();
    if(output)*output<<"time_s,innovation_cycles,predicted_variance_cycles2,normalized_innovation,filtered_frequency_error_hz,filtered_drift_hz_s,sigma_frequency_hz,sigma_drift_hz_s,used_in_likelihood\n";
    bool reset=false;size_t since_reset=0;
    for(size_t i=1;i<end;++i){
        if(excluded_phase_seconds.count(int(floor(v[i].t)))){reset=true;continue;}
        if(reset){n.x<<v[i].phase,v[i].freq,0;n.p.setZero();n.p.diagonal()<<1,1,1e-4;since_reset=0;reset=false;continue;}
        ++since_reset;n.x=f*n.x;n.p=f*n.p*f.transpose()+q;double e=v[i].phase-n.x(0),s=n.p(0,0)+r;
        if(!(s>0)||!isfinite(s)){n.nll=1e100;return n;}
        // Skip initial diffuse-prior settling; same skip for every candidate.
        if(since_reset>=60)n.nll+=log(s)+e*e/s;
        Eigen::Vector3d k=n.p.col(0)/s;n.x+=k*e;
        Eigen::Matrix3d a=identity;a.col(0)-=k;n.p=a*n.p*a.transpose()+r*k*k.transpose();n.p=(n.p+n.p.transpose()).eval()/2;
        if(output)*output<<v[i].t-.49995<<','<<e<<','<<s<<','<<e/sqrt(s)<<','<<n.x(1)<<','<<n.x(2)<<','<<sqrt(n.p(1,1))<<','<<sqrt(n.p(2,2))<<','<<(since_reset>=60?1:0)<<'\n';
    }return n;
}
NoiseFit optimize(const vector<Sample>& v,size_t end,bool allow_qf=true,bool allow_qd=true){
    NoiseFit best;best.nll=1e100;
    for(int lf=-10;lf<=0;lf+=2)for(int ld=-18;ld<=-4;ld+=2)for(int lr=-10;lr<=-2;lr+=2){
        auto n=likelihood(v,end,allow_qf?pow(10.,lf):0,allow_qd?pow(10.,ld):0,pow(10.,lr));if(n.nll<best.nll)best=n;
    }
    array<double,3> logs={log10(max(1e-30,best.qf)),log10(max(1e-30,best.qd)),log10(best.r)};
    for(double step:{1.,.5,.2,.1,.05})for(int repeat=0;repeat<12;++repeat){bool changed=false;
        for(int k=0;k<3;++k){if((k==0&&!allow_qf)||(k==1&&!allow_qd))continue;for(int sign:{-1,1}){
            auto trial=logs;trial[k]+=sign*step;if(trial[k]<-24||trial[k]>2)continue;
            auto n=likelihood(v,end,allow_qf?pow(10.,trial[0]):0,allow_qd?pow(10.,trial[1]):0,pow(10.,trial[2]));
            if(n.nll<best.nll){best=n;logs=trial;changed=true;}
        }}if(!changed)break;
    }return best;
}
NoiseFit profileDrift(const vector<Sample>& v,size_t end,double qd,double qf,double r){
    auto best=likelihood(v,end,qf,qd,r);array<double,2> logs={log10(qf),log10(r)};
    for(double step:{1.,.5,.2,.1,.05,.02})for(int repeat=0;repeat<15;++repeat){bool changed=false;
        for(int k=0;k<2;++k)for(int sign:{-1,1}){auto trial=logs;trial[k]+=sign*step;
            auto n=likelihood(v,end,pow(10.,trial[0]),qd,pow(10.,trial[1]));if(n.nll<best.nll){logs=trial;best=n;changed=true;}}
        if(!changed)break;
    }return best;
}
void selfTest(){
    // Sign/scale, drift and unwrap checks at raw-rate with independent noise.
    mt19937 g(1625800);normal_distribution<double> z(0,.03);Line l;double prev=0,unwrapped=0;bool first=true;
    constexpr double error=-25.75,drift=.003;
    for(int k=0;k<20000;++k){double t=(k+.5)*.0001;double a=2*Pi*(error*t+drift*t*t/2);double wrapped=atan2(sin(a)+z(g),cos(a)+z(g));
        if(first){unwrapped=wrapped;first=false;}else unwrapped+=remainder(wrapped-prev,2*Pi);prev=wrapped;l.add(t,unwrapped/(2*Pi));}
    if(abs(l.slope()-(error+drift))>.003)throw runtime_error("phase frequency/drift self-test failed");
    if(abs((l.slope()/Ref)*1e6+5.1494)>.001)throw runtime_error("fractional sign/scale self-test failed");
    auto q=noise(2,3e-5,2e-9);if(q.selfadjointView<Eigen::Lower>().eigenvalues().minCoeff()<=0)throw runtime_error("process covariance self-test");
    // Synthetic recovery uses the same continuous process, not real hardware.
    vector<Sample> s;Eigen::Vector3d x=Eigen::Vector3d::Zero();auto f=transition(1);auto root=noise(1,1e-5,2e-9).llt().matrixL().toDenseMatrix();normal_distribution<double> normal(0,1);
    for(int i=0;i<1800;++i){Eigen::Vector3d w(normal(g),normal(g),normal(g));x=f*x+root*w;s.push_back({double(i),x(0)+.001*normal(g),x(1),0,0});}
    auto fit=optimize(s,s.size());if(fit.qf<2e-6||fit.qf>5e-5||fit.qd<2e-10||fit.qd>2e-8)throw runtime_error("synthetic process noise recovery failed");
    cout<<"PASS synthetic phase sign/scale/drift, positive Q, and process-noise recovery\n";
}
void extract(const fs::path& input,const fs::path& output){
    if(fs::exists(output))throw runtime_error("Output already exists");
    fs::create_directories(output);
    ofstream source(output/"source_capture.txt");source<<fs::absolute(input).string()<<'\n';source.close();
    auto m=smalljson::read((input/"capture.metadata.json").string());
    auto val=[&](string k){auto p=m.find(k);if(!p)throw runtime_error("Missing metadata "+k);return p->text;};
    if(val("capture_complete")!="true"||stod(val("center_frequency_hz"))!=4500000||stod(val("nominal_sample_rate_sps"))!=Fs||stod(val("reference_frequency_hz"))!=Ref||stod(val("ppm_correction"))!=0||stod(val("direct_sampling_readback"))!=2)throw runtime_error("Wrong/incomplete/uncompensated capture");
    uint64_t total=stoull(val("recorded_samples"));if(fs::file_size(input/"capture.cu8")!=2*total||total%2400000)throw runtime_error("Raw byte/sample mismatch or noninteger duration");
    ifstream raw(input/"capture.cu8",ios::binary);vector<unsigned char> b(4800000);
    ofstream out(output/"frequency_1s.csv"),phase(output/"phase_1s.csv"),events(output/"phase_step_events.csv");out<<setprecision(17);phase<<setprecision(17);events<<setprecision(17);
    events<<"first_sample_index,time_s,phase_increment_rad,current_amplitude_counts,previous_amplitude_counts\n";
    out<<"time_s,frequency_error_hz,epsilon,bias_ppm,phase_fit_residual_cycles,short_1p9ms_frequency_sd_hz,coherent_amplitude_counts,mean_i_counts,mean_q_counts,rms_counts,rail_bytes\n";
    phase<<"time_s,unwrapped_phase_cycles\n";
    array<complex<double>,24> lut;for(int j=0;j<24;++j)lut[j]=polar(1.,-2*Pi*5*j/24);
    double prev=0,unwrapped=0,maxstep=0,minamp=1e99,previous_amp=0;bool first=true;uint64_t rails=0,event_count=0;double first_phase=0;
    for(uint64_t second=0;second<total/2400000;++second){raw.read(reinterpret_cast<char*>(b.data()),b.size());if(raw.gcount()!=streamsize(b.size()))throw runtime_error("Short raw read");
        Line line,shortline;Moments shortfreq,amps;double si=0,sq=0,power=0,phaseorigin=0;uint64_t sr=0;
        for(int k=0;k<10000;++k){complex<double> sum=0.;
            for(int j=0;j<240;++j){int n=k*240+j;double i=int(b[2*n])-128,q=int(b[2*n+1])-128;sum+=complex<double>(i,q)*lut[j%24];si+=i;sq+=q;power+=i*i+q*q;sr+=(b[2*n]==0||b[2*n]==255)+(b[2*n+1]==0||b[2*n+1]==255);}
            double wrapped=arg(sum);if(first){unwrapped=wrapped;first=false;}else{double step=remainder(wrapped-prev,2*Pi);maxstep=max(maxstep,abs(step));unwrapped+=step;
                if(abs(step)>.25){++event_count;uint64_t index=second*2400000+uint64_t(k)*240;events<<index<<','<<index/Fs<<','<<step<<','<<abs(sum)/240<<','<<previous_amp<<'\n';}}
            prev=wrapped;previous_amp=abs(sum)/240;
            double p=unwrapped/(2*Pi),t=(k+.5)*.0001-.5/Fs,amp=abs(sum)/240;amps.add(amp);minamp=min(minamp,amp);
            if(k==0){phaseorigin=p;if(second==0)first_phase=p;phase<<second+t<<','<<p-first_phase<<'\n';}
            line.add(t,p-phaseorigin);shortline.add((k%20)*.0001,p-phaseorigin);
            if(k%20==19){shortfreq.add(shortline.slope());shortline=Line();}
        }
        rails+=sr;out<<second+.5-.5/Fs<<','<<line.slope()<<','<<line.slope()/Ref<<','<<line.slope()/5<<','<<sqrt(line.rss()/line.n)<<','<<shortfreq.sd()<<','<<amps.mean<<','<<si/Fs+128<<','<<sq/Fs+128<<','<<sqrt(power/Fs)<<','<<sr<<'\n';
        if(second%120==0)cout<<"Extracted "<<second<<" / "<<total/2400000<<" seconds; bias="<<line.slope()/5<<" ppm\n"<<flush;
    }
    ofstream health(output/"extraction_health.txt");health<<setprecision(17)<<"samples="<<total<<"\nrail_bytes="<<rails<<"\nmaximum_100us_phase_increment_rad="<<maxstep<<"\nminimum_100us_amplitude_counts="<<minamp<<"\nphase_unwrap_ambiguity_threshold_rad="<<Pi<<"\nphase_step_events_over_0p25_rad="<<event_count<<"\n";
}
void analyze(const fs::path& out){
    excluded_phase_seconds.clear();
    if(fs::exists(out/"phase_step_events.csv")){
        for(auto& r:csv::read((out/"phase_step_events.csv").string())){
            int second=int(floor(csv::numeric(r,"time_s")));for(int j=second-2;j<=second+2;++j)if(j>=0)excluded_phase_seconds.insert(j);
        }
    }
    ofstream exclusions(out/"excluded_phase_windows.csv");exclusions<<"second_since_start,reason\n";
    for(int second:excluded_phase_seconds)exclusions<<second<<",within_2_seconds_of_phase_increment_over_0p25_rad\n";
    vector<Sample> v;auto freqs=csv::read((out/"frequency_1s.csv").string()),phases=csv::read((out/"phase_1s.csv").string());
    for(size_t i=0;i<freqs.size();++i)v.push_back({csv::numeric(freqs[i],"time_s"),csv::numeric(phases[i],"unwrapped_phase_cycles"),csv::numeric(freqs[i],"frequency_error_hz"),csv::numeric(freqs[i],"short_1p9ms_frequency_sd_hz"),csv::numeric(freqs[i],"coherent_amplitude_counts")});
    if(v.size()<600)throw runtime_error("Too short for intended calibration");
    ofstream fits(out/"linear_fits.csv");fits<<setprecision(17)<<"begin_s,end_s,center_s,bias_hz,drift_hz_s,residual_rms_hz,hac_bias_variance_hz2,hac_drift_variance_hz2_s2,hac_bias_drift_covariance_hz2_s\n";
    auto save=[&](size_t a,size_t b){auto f=fit(v,a,b);fits<<a<<','<<b<<','<<f.center<<','<<f.a<<','<<f.b<<','<<f.rms<<','<<f.var_a<<','<<f.var_b<<','<<f.cov_ab<<'\n';return f;};
    auto full=save(0,v.size()),train=save(0,v.size()/2),late=save(v.size()/2,v.size());
    for(size_t i=0;i+300<=v.size();i+=300)save(i,i+300);
    for(size_t i=0;i+600<=v.size();i+=600)save(i,i+600);
    auto last=fit(v,v.size()-300,v.size());
    ofstream predictions(out/"holdout_predictions.csv");predictions<<setprecision(17)<<"time_s,measured_error_hz,first_half_linear_prediction_hz,first_half_constant_prediction_hz,full_linear_fit_hz,last_300s_fit_hz\n";
    Moments er,ec;double sumsq=0,csumsq=0,maxerror=0;
    for(size_t i=0;i<v.size();++i){double pred=train.a+train.b*(v[i].t-train.center),constant=v[v.size()/2-1].freq;
        predictions<<v[i].t<<','<<v[i].freq<<','<<pred<<','<<constant<<','<<full.a+full.b*(v[i].t-full.center)<<','<<last.a+last.b*(v[i].t-last.center)<<'\n';
        if(i>=v.size()/2){double e=v[i].freq-pred;er.add(e);ec.add(v[i].freq-constant);sumsq+=e*e;csumsq+=pow(v[i].freq-constant,2);maxerror=max(maxerror,abs(e));}}
    ofstream stability(out/"allan_deviation.csv");stability<<setprecision(17)<<"tau_s,overlapping_terms,raw_adev_fractional,detrended_adev_fractional,clean_terms,clean_adev_fractional\n";
    vector<int> bad(v.size()+1,0);for(size_t i=0;i<v.size();++i)bad[i+1]=bad[i]+excluded_phase_seconds.count(int(floor(v[i].t)));
    for(size_t m:{1,2,5,10,20,30,60,120,180,300,600,900}){if(2*m>=v.size())continue;double a=0,d=0,clean=0;size_t count=0,good=0;
        for(size_t i=0;i+2*m<v.size();++i){double step=v[i+2*m].phase-2*v[i+m].phase+v[i].phase;
            a+=pow(step/(m*Ref),2);d+=pow((step-full.b*m*m)/(m*Ref),2);++count;
            if(bad[i+2*m+1]==bad[i]){clean+=pow(step/(m*Ref),2);++good;}}
        stability<<m<<','<<count<<','<<sqrt(a/(2*count))<<','<<sqrt(d/(2*count))<<','<<good<<','<<(good?sqrt(clean/(2*good)):numeric_limits<double>::quiet_NaN())<<'\n';}
    // Profile likelihood at boundary models guards against claiming two separately
    // identified PSDs merely because a 3-parameter optimizer returned numbers.
    cout<<"Fitting oscillator process model (phase nuisance state)...\n"<<flush;
    auto n=optimize(v,v.size()),no_d=optimize(v,v.size(),true,false),no_f=optimize(v,v.size(),false,true),nt=optimize(v,v.size()/2),nl=optimize(vector<Sample>(v.begin()+v.size()/2,v.end()),v.size()-v.size()/2);
    ofstream profile(out/"drift_noise_profile.csv");profile<<setprecision(17)<<"q_drift_1_s3,q_epsilon_1_s,phase_variance_cycles2,negative_twice_log_likelihood_without_constant\n";
    profile<<0<<','<<no_d.qf/(Ref*Ref)<<','<<no_d.r<<','<<no_d.nll<<'\n';
    if(no_d.nll<n.nll)n=no_d;
    vector<NoiseFit> profilefits;
    for(double logqd=-12;logqd<=-5;logqd+=.25){auto trial=profileDrift(v,v.size(),pow(10.,logqd),no_d.qf,no_d.r);profilefits.push_back(trial);
        profile<<trial.qd/(Ref*Ref)<<','<<trial.qf/(Ref*Ref)<<','<<trial.r<<','<<trial.nll<<'\n';if(trial.nll<n.nll)n=trial;}
    // Conservative next sampled profile point beyond the 95% likelihood threshold.
    double upper=0;for(auto f:profilefits)if(f.qd>=n.qd&&f.nll-n.nll>=3.841459){upper=f.qd/(Ref*Ref);break;}
    ofstream models(out/"noise_model_fits.csv");models<<setprecision(17)<<"model,n,q_epsilon_1_s,q_drift_1_s3,white_phase_variance_cycles2,negative_twice_log_likelihood_without_constant,aic_without_constant\n";
    auto nm=[&](const char* name,size_t count,const NoiseFit& f,int k){models<<name<<','<<count<<','<<f.qf/(Ref*Ref)<<','<<f.qd/(Ref*Ref)<<','<<f.r<<','<<f.nll<<','<<f.nll+2*k<<'\n';};
    nm("both_full",v.size(),n,3);nm("no_drift_noise",v.size(),no_d,2);nm("no_bias_noise",v.size(),no_f,2);nm("both_first_half",v.size()/2,nt,3);nm("both_second_half",v.size()-v.size()/2,nl,3);
    ofstream innovations(out/"phase_model_innovations.csv");innovations<<setprecision(17);auto end=likelihood(v,v.size(),n.qf,n.qd,n.r,&innovations);
    // Innovation autocorrelation and held-out innovation score, fitted on train only.
    ofstream held(out/"training_model_innovations.csv");held<<setprecision(17);likelihood(v,v.size(),nt.qf,nt.qd,nt.r,&held);held.close();innovations.close();
    auto rows=csv::read((out/"phase_model_innovations.csv").string());vector<double> z;Moments zm;
    for(size_t i=0;i<rows.size();++i)if(csv::get(rows[i],"used_in_likelihood")=="1"){double x=csv::numeric(rows[i],"normalized_innovation");z.push_back(x);zm.add(x);}
    ofstream ac(out/"innovation_autocorrelation.csv");ac<<setprecision(17)<<"lag_s,correlation\n";double denom=0;for(double x:z)denom+=pow(x-zm.mean,2);
    for(int lag=0;lag<=120;++lag){double num=0;for(size_t i=lag;i<z.size();++i)num+=(z[i]-zm.mean)*(z[i-lag]-zm.mean);ac<<lag<<','<<num/denom<<'\n';}
    ofstream summary(out/"estimates.csv");summary<<setprecision(17)<<"quantity,value,units\n";
    auto s=[&](const char* k,double x,const char* units){summary<<k<<','<<x<<','<<units<<'\n';};
    s("duration",v.size(),"s");s("full_center",full.center,"s");s("full_bias_center",full.a/Ref,"fractional");s("full_drift",full.b/Ref,"1/s");s("full_rms",full.rms,"Hz_at_5MHz");
    s("late_half_drift",late.b/Ref,"1/s");s("first_half_drift",train.b/Ref,"1/s");s("last_300s_center",last.center,"s");s("last_300s_bias",last.a/Ref,"fractional");s("last_300s_drift",last.b/Ref,"1/s");
    s("last_300s_fit_bias_variance",last.var_a/(Ref*Ref),"fractional2");s("last_300s_fit_drift_variance",last.var_b/(Ref*Ref),"1/s2");s("last_300s_fit_cross_covariance",last.cov_ab/(Ref*Ref),"1/s");
    s("holdout_linear_rms",sqrt(sumsq/er.n),"Hz_at_5MHz");s("holdout_linear_max_abs",maxerror,"Hz_at_5MHz");s("holdout_constant_rms",sqrt(csumsq/ec.n),"Hz_at_5MHz");
    s("q_epsilon",n.qf/(Ref*Ref),"1/s");s("q_drift",n.qd/(Ref*Ref),"1/s3");s("phase_measurement_variance",n.r,"cycles2");s("normalized_innovation_mean",zm.mean,"dimensionless");s("normalized_innovation_sd",zm.sd(),"dimensionless");
    s("q_drift_95_profile_upper",upper,"1/s3_conditional_model");
    s("endpoint_filtered_bias",end.x(1)/Ref,"fractional");s("endpoint_filtered_drift",end.x(2)/Ref,"1/s");s("endpoint_conditional_bias_variance",end.p(1,1)/(Ref*Ref),"fractional2");s("endpoint_conditional_drift_variance",end.p(2,2)/(Ref*Ref),"1/s2");s("endpoint_conditional_cross_covariance",end.p(1,2)/(Ref*Ref),"1/s");
    s("endpoint_filter_epoch",v.back().t-.49995,"s");
    double advance=v.size()-last.center;
    s("last_300s_end_bias",(last.a+last.b*advance)/Ref,"fractional");
    s("last_300s_end_fit_bias_variance",(last.var_a+2*advance*last.cov_ab+advance*advance*last.var_b)/(Ref*Ref),"fractional2");
    s("last_300s_end_fit_cross_covariance",(last.cov_ab+advance*last.var_b)/(Ref*Ref),"1/s");
    double operational_q=max({n.qf,nt.qf,nl.qf})/(Ref*Ref);
    double operational_qd=max({upper,nt.qd/(Ref*Ref),nl.qd/(Ref*Ref)});
    s("operational_epsilon0",(last.a+last.b*advance)/Ref,"fractional_provisional");
    s("operational_drift0",last.b/Ref,"1/s_provisional");
    s("operational_q_epsilon",operational_q,"1/s_engineering_envelope");
    s("operational_q_drift",operational_qd,"1/s3_engineering_envelope");
    s("phase_model_excluded_seconds",excluded_phase_seconds.size(),"count");
    auto heldrows=csv::read((out/"training_model_innovations.csv").string());Moments heldnorm;
    for(auto& row:heldrows)if(csv::numeric(row,"time_s")>=v.size()/2&&csv::get(row,"used_in_likelihood")=="1")heldnorm.add(csv::numeric(row,"normalized_innovation"));
    s("heldout_normalized_innovation_mean",heldnorm.mean,"dimensionless");s("heldout_normalized_innovation_sd",heldnorm.sd(),"dimensionless");
    string source_path;ifstream source(out/"source_capture.txt");getline(source,source_path);
    if(source_path.empty())throw runtime_error("Missing source_capture.txt provenance");
    string source_name=fs::path(source_path).filename().string();
    ofstream deployment(out/"rtl_sdr_hf_provisional_20261125.ini");deployment<<setprecision(17)
        <<"# Relative 5 MHz calibration; operator authorized provisional 1.6 GHz reuse.\n"
        <<"# Last 300 s linear fit evaluated at capture end; NOT a cross-run prediction.\n"
        <<"# Q uses an empirical envelope; P0 uses current engineering startup defaults.\n"
        <<"calibration_id=HF_REFERENCE_"<<source_name<<"\n"
        <<"status=PROVISIONAL_HF_TO_LBAND_OPERATOR_ASSUMPTION\n"
        <<"source_capture="<<source_name<<"\n"
        <<"initialization_policy=FIRST_EKF_INITIALIZATION_NO_WALL_TIME_EXTRAPOLATION\n"
        <<"generator_accuracy_verified=false\nhf_to_rf_transfer_verified=false\nsystematic_uncertainty_bounded=false\n"
        <<"epsilon0="<<(last.a+last.b*advance)/Ref<<"\ndrift0_s_inv="<<last.b/Ref
        <<"\nvariance_epsilon="<<leo::rtl_sdr_v3::InitialEpsilonVariance
        <<"\nvariance_drift="<<leo::rtl_sdr_v3::InitialDriftVariance<<"\ncovariance_epsilon_drift=0\n"
        <<"q_epsilon_1_s="<<operational_q<<"\nq_drift_1_s3="<<operational_qd<<'\n';
    Moments shorts;for(auto a:v)shorts.add(a.short_sd);s("mean_short_1p9ms_frequency_sd",shorts.mean,"Hz_at_5MHz");
    cout<<setprecision(12)<<"Full-hour mean bias "<<full.a/5<<" ppm; slope "<<full.b/Ref<<" /s; linear RMS "<<full.rms<<" Hz\n";
    cout<<"q_epsilon="<<n.qf/(Ref*Ref)<<" q_d="<<n.qd/(Ref*Ref)<<"; innovation sd="<<zm.sd()<<"\n";
}
void audit(const fs::path& input,const fs::path& out){
    auto blocks=csv::read((input/"capture.blocks.csv").string());uint64_t expected=0,fail=0,delivered=0;Line elapsed;double t0=0,last_t=0;
    for(size_t i=0;i<blocks.size();++i){auto& b=blocks[i];uint64_t start=stoull(csv::get(b,"first_sample_index")),count=stoull(csv::get(b,"num_samples"));
        if(start!=expected)++fail;
        expected=start+count;delivered+=stoull(csv::get(b,"received_callback_samples"));
        double t=stod(csv::get(b,"callback_enter_monotonic_raw_ns"))*1e-9;if(i==0)t0=t;last_t=t;
        if(i>=100)elapsed.add(start/Fs,t-t0-start/Fs);
    }
    auto monitor=csv::read((input/"capture.sample_clock.csv").string());size_t errors=0;double max_persistent=0;
    for(auto& m:monitor){auto status=csv::get(m,"status");if(status!="WARMUP"&&status!="DELIVERY_CONSISTENT_NOT_ADC_VERIFIED")++errors;max_persistent=max(max_persistent,abs(csv::numeric(m,"persistent_disagreement_s")));}
    ofstream f(out/"timing_audit.csv");f<<setprecision(17)<<"quantity,value,units\n";
    f<<"callback_blocks,"<<blocks.size()<<",count\nindex_discontinuities,"<<fail<<",count\nsaved_samples,"<<expected<<",count\ndelivered_samples,"<<delivered<<",count\n";
    f<<"endpoint_delivery_excess,"<<last_t-t0-stoull(csv::get(blocks.back(),"first_sample_index"))/Fs<<",s\nfitted_delivery_excess_slope,"<<elapsed.slope()*1e6<<",ppm\nmonitor_error_rows,"<<errors<<",count\nmax_persistent_disagreement,"<<max_persistent<<",s\n";
    // Delivery evidence is not a hardware sequence counter or absolute UTC bound.
    if(fail||errors||expected*2!=fs::file_size(input/"capture.cu8"))throw runtime_error("Timing/index audit failed");
}
void eventDetail(const fs::path& input,const fs::path& out){
    auto events=csv::read((out/"phase_step_events.csv").string());ifstream in(input/"capture.cu8",ios::binary);
    ofstream detail(out/"phase_event_detail.csv"),summary(out/"phase_event_summary.csv");detail<<setprecision(17);summary<<setprecision(17);
    detail<<"event,time_relative_s,phase_cycles,coherent_amplitude_counts,pre_step_linear_prediction_cycles\n";
    summary<<"event,event_sample_index,phase_step_cycles,frequency_before_hz,frequency_after_hz,distance_from_previous_callback_start_samples\n";
    for(size_t e=0;e<events.size();++e){uint64_t index=stoull(csv::get(events[e],"first_sample_index")),start=(index/24)*24-240000;
        vector<unsigned char> bytes(960000);in.seekg(streamoff(start*2));in.read(reinterpret_cast<char*>(bytes.data()),bytes.size());
        if(in.gcount()!=streamsize(bytes.size()))throw runtime_error("Event detail read failed");
        vector<double> t,p,amp;double previous=0,unwrapped=0;Line before,after;
        for(size_t j=0;j<bytes.size()/48;++j){complex<double> sum=0.;for(int k=0;k<24;++k){size_t n=j*24+k;sum+=complex<double>(int(bytes[2*n])-128,int(bytes[2*n+1])-128)*polar(1.,-2*Pi*5*k/24);}
            double wrapped=arg(sum);if(j==0)unwrapped=wrapped;else unwrapped+=remainder(wrapped-previous,2*Pi);previous=wrapped;
            double x=(double(start)+j*24+11.5-double(index))/Fs,y=unwrapped/(2*Pi);t.push_back(x);p.push_back(y);amp.push_back(abs(sum)/24);
            if(x>-.08&&x<-.005)before.add(x,y);
            if(x>.005&&x<.08)after.add(x,y);
        }
        for(size_t i=0;i<t.size();++i)detail<<e<<','<<t[i]<<','<<p[i]<<','<<amp[i]<<','<<before.intercept()+before.slope()*t[i]<<'\n';
        summary<<e<<','<<index<<','<<after.intercept()-before.intercept()<<','<<before.slope()<<','<<after.slope()<<','<<index%131072<<'\n';
    }
}
int main(int argc,char** argv){try{
    if(argc==2&&string(argv[1])=="--self-test"){selfTest();return 0;}
    if(argc==3&&string(argv[1])=="--fit-existing"){analyze(argv[2]);return 0;}
    if(argc==4&&string(argv[1])=="--audit"){audit(argv[2],argv[3]);return 0;}
    if(argc==4&&string(argv[1])=="--events"){eventDetail(argv[2],argv[3]);return 0;}
    if(argc!=3)throw runtime_error("Usage: analyze_hf_reference INPUT_CAPTURE NEW_OUTPUT | --fit-existing OUTPUT | --self-test");
    extract(argv[1],argv[2]);audit(argv[1],argv[2]);eventDetail(argv[1],argv[2]);analyze(argv[2]);return 0;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
