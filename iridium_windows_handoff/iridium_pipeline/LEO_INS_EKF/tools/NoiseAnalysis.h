// Purpose: Offline scalar noise characterization, NOT navigation-filter tuning.
// Fits white / white+OU / white+random-walk observation models at actual times.
// PSDs use SI signal^2/Hz. q uses E[w(t)w(t')]=q delta(t-t') (two-sided level).
// No synthetic record extension, gap filling, or automatic EKF parameter changes.
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <complex>
#include <limits>
#include <numeric>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

namespace noise {
inline constexpr double Pi=3.141592653589793238462643383279502884;
inline constexpr double NaN=std::numeric_limits<double>::quiet_NaN();
struct Series {
    std::string name,unit;
    std::vector<double> t,y;
    double cached_dt=NaN,cached_mean=NaN; // Set only after all samples are populated.
};
enum class Model { White, OU, RandomWalk };
inline std::string modelName(Model m) {
    return m==Model::White?"white":(m==Model::OU?"white_plus_GM":"white_plus_random_walk");
}
inline double median(std::vector<double> values) {
    if(values.empty())return NaN;
    std::sort(values.begin(),values.end());const auto n=values.size();
    return n%2?values[n/2]:(values[n/2-1]+values[n/2])/2;
}
inline double mean(const std::vector<double>& values) {
    return std::accumulate(values.begin(),values.end(),0.0)/values.size();
}
inline double variance(const std::vector<double>& values) {
    const double center=mean(values);double sum=0;
    for(double value:values)sum+=(value-center)*(value-center);
    return sum/(values.size()-1);
}
inline void validate(const Series& s) {
    if(s.t.size()!=s.y.size()||s.y.size()<8)throw std::invalid_argument("Noise series needs at least 8 paired samples");
    for(std::size_t i=0;i<s.y.size();++i)
        if(!std::isfinite(s.t[i])||!std::isfinite(s.y[i])||(i&&s.t[i]<=s.t[i-1]))
            throw std::invalid_argument("Noise samples must be finite and strictly chronological");
}
inline double medianDt(const Series& s) {
    if(std::isfinite(s.cached_dt))return s.cached_dt;
    std::vector<double> dt;
    for(std::size_t i=1;i<s.t.size();++i)dt.push_back(s.t[i]-s.t[i-1]);
    return median(dt);
}
inline void prepare(Series& s) {
    validate(s);s.cached_dt=NaN;s.cached_dt=medianDt(s);s.cached_mean=mean(s.y);
}
// Sensitivity diagnostic only. Full-data fits remain primary. Flag unusually
// large departures from the straight line through the two temporal neighbors;
// no assertion is made that a flagged observation is a sensor fault.
inline Series withoutIsolatedSpikes(const Series& s) {
    validate(s);std::vector<double> local(s.y.size(),NaN),finite;
    for(std::size_t i=1;i+1<s.y.size();++i) {
        const double fraction=(s.t[i]-s.t[i-1])/(s.t[i+1]-s.t[i-1]);
        local[i]=s.y[i]-((1-fraction)*s.y[i-1]+fraction*s.y[i+1]);finite.push_back(local[i]);
    }
    const double center=median(finite);std::vector<double> deviations;
    for(double v:finite)deviations.push_back(std::abs(v-center));
    const double robust_scale=1.4826*median(deviations);
    Series result;result.name=s.name;result.unit=s.unit;
    for(std::size_t i=0;i<s.y.size();++i)
        if(!(robust_scale>0)||!std::isfinite(local[i])||std::abs(local[i]-center)<=10*robust_scale) {
            result.t.push_back(s.t[i]);result.y.push_back(s.y[i]);
        }
    prepare(result);return result;
}
struct Fit {
    Model model=Model::White;
    bool detrend=false;
    double nll=std::numeric_limits<double>::infinity(),bic=NaN;
    double fraction=0,tau=NaN,scale=NaN,white_variance=NaN,colored_variance=NaN,driving_q=NaN;
    double center=NaN,slope=0,innovation_acf1=NaN,innovation_max_acf10=NaN;
    double tau_low=NaN,tau_high=NaN;
    bool tau_interval_hits_low=false,tau_interval_hits_high=false;
};
struct ProfilePoint {double tau,nll,fraction;};

//============================================================
// 1. EXACT IRREGULAR-TIME TRANSITION AND CONCENTRATED GAUSSIAN ML
//============================================================
// OU: b_i=exp(-dt/tau)b_prev+eta, Var(eta)=A*(1-exp(-2dt/tau)).
// RW: b_i=b_prev+eta, Var(eta)=q_b*dt, b(t0)=0 absorbed by fitted intercept.
// Observation: y=intercept+slope*(t-tmid)+b+independent white error.
// Shape covariance has R=1-fraction; OU A=fraction, RW q=fraction/median_dt.
// Innovation filtering of y AND regression design gives exact GLS mean/trend.
inline Fit evaluate(const Series& s,Model model,bool detrend,double fraction,double tau) {
    Fit result;result.model=model;result.detrend=detrend;result.fraction=fraction;result.tau=tau;
    if(fraction<0||fraction>1||(model==Model::OU&&!(tau>0))
       ||(model==Model::RandomWalk&&fraction>=1))return result;
    if(model==Model::White){fraction=0;result.fraction=0;result.tau=NaN;}
    const double reference_dt=medianDt(s),duration=s.t.back()-s.t.front(),mid=(s.t.front()+s.t.back())/2;
    const double offset=std::isfinite(s.cached_mean)?s.cached_mean:mean(s.y),R=1-fraction;
    double P=model==Model::OU?fraction:0;
    double filtered_y=0,filtered_x0=0,filtered_x1=0;
    double M00=0,M01=0,M11=0,rhs0=0,rhs1=0,ss=0,logdet=0;
    for(std::size_t i=0;i<s.y.size();++i) {
        if(i) {
            const double dt=s.t[i]-s.t[i-1];
            const double phi=model==Model::OU?std::exp(-dt/tau):1;
            filtered_y*=phi;filtered_x0*=phi;filtered_x1*=phi;
            if(model==Model::OU)P=phi*phi*P+fraction*(-std::expm1(-2*dt/tau));
            else if(model==Model::RandomWalk)P+=fraction*dt/reference_dt;
        }
        const double F=P+R;
        if(!(F>0)||!std::isfinite(F))return result;
        const double u=s.y[i]-offset-filtered_y;
        const double x0=1-filtered_x0;
        const double design1=(s.t[i]-mid)/duration;
        const double x1=detrend?design1-filtered_x1:0;
        M00+=x0*x0/F;M01+=x0*x1/F;M11+=x1*x1/F;
        rhs0+=x0*u/F;rhs1+=x1*u/F;ss+=u*u/F;logdet+=std::log(F);
        const double K=P/F;
        filtered_y+=K*u;filtered_x0+=K*x0;
        if(detrend)filtered_x1+=K*x1;
        P*=R/F; // Joseph-equivalent scalar posterior variance, stable at R=0.
    }
    double c0=0,c1=0;
    if(detrend) {
        const double determinant=M00*M11-M01*M01;
        if(!(determinant>0))return result;
        c0=(rhs0*M11-rhs1*M01)/determinant;c1=(rhs1*M00-rhs0*M01)/determinant;
    } else c0=rhs0/M00;
    const double scale=(ss-c0*rhs0-c1*rhs1)/s.y.size();
    if(!(scale>0)||!std::isfinite(scale))return result;
    result.scale=scale;result.center=offset+c0;result.slope=c1/duration;
    result.nll=.5*(logdet+s.y.size()*(std::log(2*Pi*scale)+1));
    const int parameters=(detrend?2:1)+1+(model==Model::OU?2:(model==Model::RandomWalk?1:0));
    result.bic=2*result.nll+parameters*std::log(static_cast<double>(s.y.size()));
    result.white_variance=scale*R;
    result.colored_variance=model==Model::OU?scale*fraction:NaN;
    result.driving_q=model==Model::OU?2*scale*fraction/tau:
                      (model==Model::RandomWalk?scale*fraction/reference_dt:0);
    return result;
}

//============================================================
// 2. BOUNDED GRID + LOCAL REFINEMENT, INCLUDING WHITE BOUNDARY
//============================================================
inline Fit bestFraction(const Series& s,Model model,bool detrend,double tau) {
    Fit best;
    constexpr int FractionSteps=20;
    const double upper=model==Model::RandomWalk?1-1e-8:1;
    for(int i=0;i<=FractionSteps;++i) {
        const auto fit=evaluate(s,model,detrend,upper*i/FractionSteps,tau);
        if(fit.nll<best.nll)best=fit;
    }
    double step=1.0/FractionSteps;
    for(int iteration=0;iteration<32&&step>1e-6;++iteration) {
        bool improved=false;
        for(double direction:{-1.0,1.0}) {
            const double f=std::clamp(best.fraction+direction*step,0.0,upper);
            const auto candidate=evaluate(s,model,detrend,f,tau);
            if(candidate.nll<best.nll){best=candidate;improved=true;}
        }
        if(!improved)step/=2;
    }
    return best;
}
inline Fit fit(const Series& input,Model model,bool detrend) {
    Series s=input;prepare(s);
    if(model==Model::White)return evaluate(s,model,detrend,0,1);
    if(model==Model::RandomWalk)return bestFraction(s,model,detrend,1);
    const double low=std::log(medianDt(s)/10),high=std::log((s.t.back()-s.t.front())*100);
    Fit best;
    constexpr int TauSteps=50;
    for(int i=0;i<=TauSteps;++i) {
        const auto candidate=bestFraction(s,model,detrend,std::exp(low+(high-low)*i/TauSteps));
        if(candidate.nll<best.nll)best=candidate;
    }
    double step=(high-low)/TauSteps;
    for(int iteration=0;iteration<32&&step>1e-5;++iteration) {
        bool improved=false;
        for(double direction:{-1.0,1.0}) {
            const double t=std::exp(std::clamp(std::log(best.tau)+direction*step,low,high));
            const auto candidate=bestFraction(s,model,detrend,t);
            if(candidate.nll<best.nll){best=candidate;improved=true;}
        }
        if(!improved)step/=2;
    }
    return best;
}
inline std::vector<ProfilePoint> profileTau(const Series& s,Fit& best) {
    const double low=std::log(medianDt(s)/10),high=std::log((s.t.back()-s.t.front())*100);
    std::vector<double> nodes;
    for(int i=0;i<=60;++i)nodes.push_back(low+(high-low)*i/60);
    for(int i=0;i<=60;++i)nodes.push_back(std::clamp(std::log(best.tau)-.75+1.5*i/60,low,high));
    nodes.push_back(std::log(best.tau));
    std::sort(nodes.begin(),nodes.end());nodes.erase(std::unique(nodes.begin(),nodes.end()),nodes.end());
    std::vector<ProfilePoint> result;
    // Asymptotic one-parameter likelihood-ratio reference, NOT guaranteed coverage
    // with this short, quantized record or a variance parameter on its boundary.
    constexpr double Likelihood95Reference=1.920729410347;
    for(double node:nodes) {
        const auto candidate=bestFraction(s,Model::OU,best.detrend,std::exp(node));
        result.push_back({candidate.tau,candidate.nll,candidate.fraction});
        if(candidate.nll-best.nll<=Likelihood95Reference) {
            if(!std::isfinite(best.tau_low))best.tau_low=candidate.tau;
            best.tau_high=candidate.tau;
        }
    }
    best.tau_interval_hits_low=std::isfinite(best.tau_low)&&best.tau_low<=std::exp(low)*1.001;
    best.tau_interval_hits_high=std::isfinite(best.tau_high)&&best.tau_high>=std::exp(high)*.999;
    return result;
}
inline std::vector<double> innovations(const Series& s,Fit& fit,std::vector<double>* filtered=nullptr) {
    const double duration=s.t.back()-s.t.front(),mid=(s.t.front()+s.t.back())/2;
    const double dtref=medianDt(s),R=fit.white_variance;
    double b=0,P=fit.model==Model::OU?fit.colored_variance:0;
    std::vector<double> residual;
    if(filtered)filtered->clear();
    for(std::size_t i=0;i<s.y.size();++i) {
        if(i) {
            const double dt=s.t[i]-s.t[i-1];
            const double phi=fit.model==Model::OU?std::exp(-dt/fit.tau):1;
            b*=phi;
            if(fit.model==Model::OU)P=phi*phi*P+fit.colored_variance*(-std::expm1(-2*dt/fit.tau));
            else if(fit.model==Model::RandomWalk)P+=fit.driving_q*dt;
        }
        const double F=P+R;
        const double trend=fit.center+fit.slope*(s.t[i]-mid);
        const double error=s.y[i]-trend-b;
        residual.push_back(error/std::sqrt(F));
        b+=P/F*error;P*=R/F;
        if(filtered)filtered->push_back(trend+b);
    }
    (void)duration;(void)dtref;
    const double center=mean(residual);double denominator=0;
    for(double v:residual)denominator+=(v-center)*(v-center);
    fit.innovation_max_acf10=0;
    for(std::size_t lag=1;lag<=10&&lag<residual.size();++lag) {
        double sum=0;
        for(std::size_t i=lag;i<residual.size();++i)sum+=(residual[i]-center)*(residual[i-lag]-center);
        const double acf=sum/denominator;
        if(lag==1)fit.innovation_acf1=acf;
        fit.innovation_max_acf10=std::max(fit.innovation_max_acf10,std::abs(acf));
    }
    return residual;
}

//============================================================
// 3. GAP-AWARE SHORT-WINDOW WELCH AND RUN-BLOCK BOOTSTRAP
//============================================================
struct Welch {
    std::vector<double> frequency,psd;
    double q=NaN,q_low=NaN,q_high=NaN,log_slope=NaN;
    double q_lower_band=NaN,q_upper_band=NaN;
    std::size_t windows=0,runs=0,longest_run=0;
};
inline std::vector<double> periodogram(const std::vector<double>& y,double fs) {
    const std::size_t N=y.size();
    if(N<2||!std::isfinite(fs)||fs<=0)throw std::invalid_argument("Invalid periodogram input");
    const double center=mean(y);double energy=0;
    std::vector<double> window(N);
    for(std::size_t i=0;i<N;++i){window[i]=.5*(1-std::cos(2*Pi*i/N));energy+=window[i]*window[i];}
    std::vector<double> result(N/2+1);
    for(std::size_t k=0;k<result.size();++k) {
        std::complex<double> sum=0;
        for(std::size_t n=0;n<N;++n)
            sum+=(y[n]-center)*window[n]*std::polar(1.0,-2*Pi*k*n/N);
        const double multiplier=(k==0||(N%2==0&&k==N/2))?1:2;
        result[k]=multiplier*std::norm(sum)/(fs*energy);
    }
    return result;
}
inline Welch welch(const Series& s,std::size_t N=16) {
    validate(s);
    if(N!=16)throw std::invalid_argument("This analysis uses the documented fixed 16-point candidate bands");
    Welch result;const double dt=medianDt(s),fs=1/dt;
    std::vector<std::pair<double,std::size_t>> blocks;
    std::vector<double> totals(N/2+1,0);
    auto consume=[&](std::size_t begin,std::size_t end) {
        ++result.runs;result.longest_run=std::max(result.longest_run,end-begin);
        double qsum=0;std::size_t count=0;
        for(std::size_t j=begin;j+N<=end;j+=N/2) {
            const auto p=periodogram(std::vector<double>(s.y.begin()+j,s.y.begin()+j+N),fs);
            for(std::size_t k=0;k<p.size();++k)totals[k]+=p[k];
            double band=0;
            // For N=16 this is bins 2..6: 3.125..9.375 Hz at 25 samples/s.
            // Explicit candidate band; its flatness is diagnosed, not presumed.
            const std::size_t first=N/8,last=3*N/8;
            for(std::size_t k=first;k<=last;++k)band+=p[k]/2;
            qsum+=band/(last-first+1);++count;++result.windows;
        }
        if(count)blocks.push_back({qsum,count});
    };
    std::size_t first=0;
    for(std::size_t i=1;i<s.t.size();++i)
        if(std::abs((s.t[i]-s.t[i-1])-dt)>.05*dt){consume(first,i);first=i;}
    consume(first,s.t.size());
    if(!result.windows)return result;
    result.psd=totals;
    for(std::size_t k=0;k<totals.size();++k){result.psd[k]/=result.windows;result.frequency.push_back(k*fs/N);}
    double qsum=0;for(const auto& block:blocks)qsum+=block.first;
    result.q=qsum/result.windows;
    double sx=0,sy=0,sxx=0,sxy=0;int count=0;
    for(std::size_t k=N/8;k<=3*N/8;++k) {
        const double x=std::log(result.frequency[k]),y=std::log(result.psd[k]);
        sx+=x;sy+=y;sxx+=x*x;sxy+=x*y;++count;
    }
    result.log_slope=(count*sxy-sx*sy)/(count*sxx-sx*sx);
    result.q_lower_band=(result.psd[2]+result.psd[3]+result.psd[4])/6;
    result.q_upper_band=(result.psd[4]+result.psd[5]+result.psd[6])/6;
    // Resample independent acquisition RUNS, not overlapping windows as if
    // independent observations. These intervals omit systematic/model errors.
    if(blocks.size()>=2) {
        std::mt19937 generator(20261116);
        std::uniform_int_distribution<std::size_t> pick(0,blocks.size()-1);
        std::vector<double> bootstrap;
        for(int repetition=0;repetition<600;++repetition) {
            double sum=0;std::size_t windows=0;
            for(std::size_t b=0;b<blocks.size();++b){const auto& block=blocks[pick(generator)];sum+=block.first;windows+=block.second;}
            bootstrap.push_back(sum/windows);
        }
        std::sort(bootstrap.begin(),bootstrap.end());result.q_low=bootstrap[15];result.q_high=bootstrap[584];
    }
    return result;
}
} // namespace noise
