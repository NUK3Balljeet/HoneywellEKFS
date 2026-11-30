// Purpose: Offline effective-output calibration for the confirmed stationary V5
// capture. Actual times, finite block averages, correlated noise and covariates
// are explicit. This does not alter or run the navigation EKF.
#pragma once
#include "NoiseAnalysis.h"
#include <Eigen/Core>
#include <Eigen/Cholesky>
#include <Eigen/Eigenvalues>
#include <memory>
#include <map>
#include <cstdint>
#include "ArduinoClock.h"

namespace longcal {
using Clock=leo::ArduinoMicrosecondClock;
struct Bin {
    std::vector<double> times;
    std::int64_t index=0;
    double t=0,t2=0,temperature=0,value=0;
};
struct Kernel {double phi=1,h=1,Q=0,V=0,cross=0;};
struct Grid {
    std::vector<Bin> bins;
    double width=1,dtref=.04;
    double time_reference=0,time_scale=1,temperature_reference=0;
    mutable std::map<double,std::shared_ptr<std::vector<Kernel>>> ou_cache;
};
inline std::shared_ptr<Grid> binSeries(const noise::Series& s,const std::vector<double>& temperature,double width) {
    noise::validate(s);
    if(temperature.size()!=s.y.size()||!(width>0))throw std::invalid_argument("Invalid binning input");
    auto grid=std::make_shared<Grid>();grid->width=width;grid->dtref=noise::medianDt(s);
    std::int64_t previous=-1;
    for(std::size_t i=0;i<s.y.size();++i) {
        if(!std::isfinite(temperature[i]))throw std::invalid_argument("Nonfinite temperature covariate");
        const auto index=static_cast<std::int64_t>(std::floor((s.t[i]-s.t.front())/width));
        if(index!=previous){grid->bins.emplace_back();grid->bins.back().index=index;previous=index;}
        auto& b=grid->bins.back();b.times.push_back(s.t[i]);b.t+=s.t[i];b.t2+=s.t[i]*s.t[i];b.value+=s.y[i];b.temperature+=temperature[i];
    }
    for(auto& b:grid->bins){const double n=static_cast<double>(b.times.size());b.t/=n;b.t2/=n;b.value/=n;b.temperature/=n;}
    grid->time_reference=(grid->bins.front().t+grid->bins.back().t)/2;
    grid->time_scale=grid->bins.back().t-grid->bins.front().t;
    grid->temperature_reference=grid->bins.front().temperature;
    return grid;
}

//============================================================
// 1. EXACT JOINT END-STATE / OBSERVATION-AVERAGE KERNEL
//============================================================
// This integrates the native observation support exactly; an arithmetic block
// mean is not silently treated as an instantaneous OU measurement at its center.
inline Kernel ouKernel(const std::vector<double>& times,double start,double tau) {
    if(times.empty()||!(tau>0)||times.front()<start)throw std::invalid_argument("Invalid OU averaging support");
    const double n=static_cast<double>(times.size()),end=times.back();
    double h=0,back=0,pairs=0,recurrence=0;
    for(std::size_t i=0;i<times.size();++i) {
        h+=std::exp(-(times[i]-start)/tau);back+=std::exp(-(end-times[i])/tau);
        if(i){recurrence=std::exp(-(times[i]-times[i-1])/tau)*(1+recurrence);pairs+=recurrence;}
    }
    Kernel k;k.phi=std::exp(-(end-start)/tau);k.h=h/n;
    k.Q=-std::expm1(-2*(end-start)/tau);
    k.V=(n+2*pairs)/(n*n)-k.h*k.h;
    k.cross=back/n-k.phi*k.h;
    if(k.V<0&&k.V> -1e-12)k.V=0; // Only cancellation roundoff in a nonnegative analytic variance.
    if(k.V<0)throw std::runtime_error("Invalid exact OU block variance");
    return k;
}
inline Kernel rwKernel(const std::vector<double>& times,double start,double dtref) {
    if(times.empty()||times.front()<start||!(dtref>0))throw std::invalid_argument("Invalid RW averaging support");
    const double n=static_cast<double>(times.size());double average=0,covariance_sum=0;
    for(std::size_t i=0;i<times.size();++i) {
        const double t=times[i]-start;average+=t;
        covariance_sum+=(2*(n-i)-1)*t; // Sum_{i,j} min(t_i,t_j).
    }
    Kernel k;k.Q=(times.back()-start)/dtref;k.cross=average/(n*dtref);k.V=covariance_sum/(n*n*dtref);
    return k;
}
inline std::shared_ptr<std::vector<Kernel>> kernels(const Grid& grid,noise::Model model,double tau) {
    if(model==noise::Model::OU) {
        const auto found=grid.ou_cache.find(tau);if(found!=grid.ou_cache.end())return found->second;
    }
    auto result=std::make_shared<std::vector<Kernel>>();double start=grid.bins.front().times.front();
    for(const auto& bin:grid.bins) {
        result->push_back(model==noise::Model::OU?ouKernel(bin.times,start,tau):
                          (model==noise::Model::RandomWalk?rwKernel(bin.times,start,grid.dtref):Kernel{}));
        start=bin.times.back();
    }
    if(model==noise::Model::OU) {
        // Bound memory while retaining repeated shape evaluations during fitting.
        if(grid.ou_cache.size()>=80)grid.ou_cache.erase(grid.ou_cache.begin());
        grid.ou_cache.emplace(tau,result);
    }
    return result;
}
enum class Deterministic { Constant, Time, Temperature, TimeTemperature, QuadraticTimeTemperature };
inline std::string deterministicName(Deterministic d) {
    switch(d){case Deterministic::Constant:return "constant";case Deterministic::Time:return "linear_time";
    case Deterministic::Temperature:return "DPS_temperature_proxy";case Deterministic::TimeTemperature:return "time_and_temperature_proxy";
    default:return "quadratic_time_and_temperature_proxy";}
}
inline int dimension(Deterministic d) {return d==Deterministic::Constant?1:(d==Deterministic::Time||d==Deterministic::Temperature?2:
                                             (d==Deterministic::TimeTemperature?3:4));}
inline Eigen::Vector4d design(const Bin& b,const Grid& g,Deterministic d) {
    const double mid=g.time_reference,span=g.time_scale;
    const double time=(b.t-mid)/span,temp=b.temperature-g.temperature_reference;
    Eigen::Vector4d x=Eigen::Vector4d::Zero();x[0]=1;
    if(d==Deterministic::Time)x[1]=time;
    else if(d==Deterministic::Temperature)x[1]=temp;
    else if(d==Deterministic::TimeTemperature){x[1]=time;x[2]=temp;}
    else if(d==Deterministic::QuadraticTimeTemperature){x[1]=time;x[2]=(b.t2-2*mid*b.t+mid*mid)/(span*span);x[3]=temp;}
    return x;
}
struct Fit {
    noise::Model model=noise::Model::White;
    Deterministic deterministic=Deterministic::Constant;
    double fraction=0,tau=noise::NaN,scale=noise::NaN,nll=std::numeric_limits<double>::infinity(),bic=noise::NaN;
    double white_R=noise::NaN,A=noise::NaN,q=noise::NaN,temperature_slope=noise::NaN;
    double innovation_acf1=noise::NaN,innovation_max_acf20=noise::NaN,innovation_sd=noise::NaN;
    double tau_low=noise::NaN,tau_high=noise::NaN,q_low=noise::NaN,q_high=noise::NaN,A_low=noise::NaN,A_high=noise::NaN;
    bool profile_low_boundary=false,profile_high_boundary=false,uncertainty_available=false;
    Eigen::Vector4d coefficients=Eigen::Vector4d::Zero();
};

//============================================================
// 2. EXACT BLOCK-AVERAGE GAUSSIAN LIKELIHOOD + GLS COVARIATES
//============================================================
inline Fit evaluate(const Grid& g,noise::Model model,Deterministic d,double fraction,double tau,
                    std::vector<double>* innovations=nullptr,std::vector<double>* predictions=nullptr) {
    Fit fit;fit.model=model;fit.deterministic=d;fit.fraction=fraction;fit.tau=tau;
    if(g.bins.size()<12||fraction<0||fraction>1)return fit;
    if(model==noise::Model::White){fraction=0;fit.fraction=0;fit.tau=noise::NaN;}
    const auto support=kernels(g,model,tau);const int p=dimension(d);
    const double offset=g.bins.front().value,R=1-fraction;
    double P=model==noise::Model::OU?fraction:0,by=0,ss=0,logdet=0;
    Eigen::Vector4d bx=Eigen::Vector4d::Zero(),rhs=Eigen::Vector4d::Zero();
    Eigen::Matrix4d M=Eigen::Matrix4d::Zero();
    for(std::size_t i=0;i<g.bins.size();++i) {
        const auto& b=g.bins[i];const auto& k=(*support)[i];
        const double V=fraction*k.V+R/b.times.size();
        const double F=k.h*k.h*P+V;
        if(!(F>0)||!std::isfinite(F))return fit;
        const double cross=k.phi*P*k.h+fraction*k.cross;
        const double u=b.value-offset-k.h*by;
        const Eigen::Vector4d v=design(b,g,d)-k.h*bx;
        for(int j=0;j<p;++j){rhs[j]+=v[j]*u/F;for(int l=0;l<p;++l)M(j,l)+=v[j]*v[l]/F;}
        ss+=u*u/F;logdet+=std::log(F);
        by=k.phi*by+cross/F*u;bx=k.phi*bx+cross/F*v;
        P=k.phi*k.phi*P+fraction*k.Q-cross*cross/F;
        if(P<0&&P> -1e-10)P=0;
        if(P<0)return fit;
    }
    Eigen::LDLT<Eigen::MatrixXd> solver(M.topLeftCorner(p,p));
    if(solver.info()!=Eigen::Success||(solver.vectorD().array()<=0).any())return fit;
    const Eigen::VectorXd beta=solver.solve(rhs.head(p));
    fit.coefficients.head(p)=beta;
    const double scale=(ss-beta.dot(rhs.head(p)))/g.bins.size();
    if(!(scale>0)||!std::isfinite(scale))return fit;
    fit.coefficients[0]+=offset;fit.scale=scale;
    fit.nll=.5*(logdet+g.bins.size()*(std::log(2*noise::Pi*scale)+1));
    const int shape_parameters=model==noise::Model::White?0:(model==noise::Model::OU?2:1);
    fit.bic=2*fit.nll+(p+1+shape_parameters)*std::log(static_cast<double>(g.bins.size()));
    fit.white_R=scale*R;fit.A=model==noise::Model::OU?scale*fraction:noise::NaN;
    fit.q=model==noise::Model::OU?2*scale*fraction/tau:(model==noise::Model::RandomWalk?scale*fraction/g.dtref:0);
    if(d==Deterministic::Temperature)fit.temperature_slope=fit.coefficients[1];
    else if(d==Deterministic::TimeTemperature)fit.temperature_slope=fit.coefficients[2];
    else if(d==Deterministic::QuadraticTimeTemperature)fit.temperature_slope=fit.coefficients[3];
    if(innovations||predictions) {
        if(innovations)innovations->clear();
        if(predictions)predictions->clear();
        P=model==noise::Model::OU?fit.A:0;double state=0;
        for(std::size_t i=0;i<g.bins.size();++i) {
            const auto& b=g.bins[i];const auto& k=(*support)[i];
            const double F=k.h*k.h*P+scale*fraction*k.V+fit.white_R/b.times.size();
            const double cross=k.phi*P*k.h+scale*fraction*k.cross;
            const double predicted=design(b,g,d).dot(fit.coefficients)+k.h*state;
            const double e=b.value-predicted;
            if(innovations)innovations->push_back(e/std::sqrt(F));
            if(predictions)predictions->push_back(predicted);
            state=k.phi*state+cross/F*e;P=k.phi*k.phi*P+scale*fraction*k.Q-cross*cross/F;
            if(P<0&&P> -scale*1e-10)P=0;
        }
    }
    return fit;
}
inline Fit bestFraction(const Grid& g,noise::Model model,Deterministic d,double tau,int steps=12) {
    Fit best;const double upper=model==noise::Model::RandomWalk?1-1e-8:1;
    for(int i=0;i<=steps;++i){auto f=evaluate(g,model,d,upper*i/steps,tau);if(f.nll<best.nll)best=f;}
    double step=1.0/steps;
    for(int iteration=0;iteration<26&&step>1e-6;++iteration) {
        bool improved=false;
        for(double direction:{-1.0,1.0}) {
            auto f=evaluate(g,model,d,std::clamp(best.fraction+direction*step,0.0,upper),tau);
            if(f.nll<best.nll){best=f;improved=true;}
        }
        if(!improved)step/=2;
    }
    return best;
}
inline Fit fit(const Grid& g,noise::Model model,Deterministic d,bool refine=true) {
    if(model==noise::Model::White)return evaluate(g,model,d,0,1);
    if(model==noise::Model::RandomWalk)return bestFraction(g,model,d,1);
    const double low=std::log(g.dtref/10),high=std::log((g.bins.back().t-g.bins.front().t)*100);
    Fit best;constexpr int Steps=28;
    for(int i=0;i<=Steps;++i){auto f=bestFraction(g,model,d,std::exp(low+(high-low)*i/Steps));if(f.nll<best.nll)best=f;}
    double step=(high-low)/Steps;
    if(refine)for(int iteration=0;iteration<24&&step>1e-4;++iteration) {
        bool improved=false;
        for(double direction:{-1.0,1.0}) {
            auto f=bestFraction(g,model,d,std::exp(std::clamp(std::log(best.tau)+direction*step,low,high)));
            if(f.nll<best.nll){best=f;improved=true;}
        }
        if(!improved)step/=2;
    }
    return best;
}
inline void residualDiagnostics(const Grid& g,Fit& fit,std::vector<double>* output=nullptr,std::vector<double>* predicted=nullptr) {
    std::vector<double> values;evaluate(g,fit.model,fit.deterministic,fit.fraction,fit.tau,&values,predicted);
    if(output)*output=values;
    const double center=noise::mean(values);double sum=0;
    for(double v:values)sum+=(v-center)*(v-center);
    fit.innovation_sd=std::sqrt(sum/(values.size()-1));fit.innovation_max_acf20=0;
    for(std::size_t lag=1;lag<=20&&lag<values.size();++lag) {
        double cross=0;for(std::size_t i=lag;i<values.size();++i)cross+=(values[i]-center)*(values[i-lag]-center);
        const double acf=cross/sum;if(lag==1)fit.innovation_acf1=acf;
        fit.innovation_max_acf20=std::max(fit.innovation_max_acf20,std::abs(acf));
    }
}
struct Profile {double tau,nll,fraction;};
inline std::vector<Profile> profile(const Grid& g,Fit& best) {
    const double low=std::log(g.dtref/10),high=std::log((g.bins.back().t-g.bins.front().t)*100);
    std::vector<double> nodes;for(int i=0;i<=45;++i)nodes.push_back(low+(high-low)*i/45);
    for(int i=0;i<=36;++i)nodes.push_back(std::clamp(std::log(best.tau)-1.5+3.0*i/36,low,high));
    nodes.push_back(std::log(best.tau));std::sort(nodes.begin(),nodes.end());nodes.erase(std::unique(nodes.begin(),nodes.end()),nodes.end());
    std::vector<Profile> points;
    for(double node:nodes) {
        const auto f=bestFraction(g,noise::Model::OU,best.deterministic,std::exp(node));points.push_back({f.tau,f.nll,f.fraction});
        if(f.nll-best.nll<=1.920729410347){if(!std::isfinite(best.tau_low))best.tau_low=f.tau;best.tau_high=f.tau;}
    }
    best.profile_low_boundary=best.tau_low<=std::exp(low)*1.001;
    best.profile_high_boundary=best.tau_high>=std::exp(high)*.999;
    return points;
}
// Conditional Gaussian observed-Hessian intervals; no covariance is emitted if
// the variance split is on a boundary, Hessian is indefinite or conditioning poor.
inline void parameterIntervals(const Grid& g,Fit& f) {
    if(f.model==noise::Model::RandomWalk) {
        // Profile q directly when the independent-white variance is on its
        // nonnegative boundary. q can be locally constrained even when a joint
        // logit-fraction Hessian cannot describe that boundary.
        if(f.fraction>1-1e-4) {
            auto profile_q=[&](double q) {
                auto objective=[&](double a) {
                    const auto e=evaluate(g,f.model,f.deterministic,a,1);
                    const double v=q*g.dtref/a;
                    return e.nll+.5*g.bins.size()*(std::log(v/e.scale)+e.scale/v-1);
                };
                double best=std::numeric_limits<double>::infinity(),where=1;
                for(int i=1;i<=32;++i){double a=i/32.0,n=objective(a);if(n<best){best=n;where=a;}}
                double step=1.0/32;
                for(int i=0;i<35;++i) {
                    bool improved=false;
                    for(double direction:{-1.0,1.0}) {
                        const double a=std::clamp(where+direction*step,1e-8,1.0),n=objective(a);
                        if(n<best){best=n;where=a;improved=true;}
                    }
                    if(!improved)step/=2;
                }
                return best;
            };
            auto endpoint=[&](double sign) {
                double inside=0,outside=.125;
                while(outside<16&&profile_q(f.q*std::exp(sign*outside))-f.nll<1.920729410347){inside=outside;outside*=2;}
                if(outside>=16)return noise::NaN;
                for(int i=0;i<28;++i){double middle=(inside+outside)/2;
                    if(profile_q(f.q*std::exp(sign*middle))-f.nll<=1.920729410347)inside=middle;else outside=middle;}
                return f.q*std::exp(sign*(inside+outside)/2);
            };
            f.q_low=endpoint(-1);f.q_high=endpoint(1);
            f.uncertainty_available=std::isfinite(f.q_low)&&std::isfinite(f.q_high);return;
        }
        if(f.fraction<1e-4)return;
        Eigen::Vector2d theta(std::log(f.fraction/(1-f.fraction)),std::log(f.scale));
        auto objective=[&](const Eigen::Vector2d& z) {
            const auto e=evaluate(g,f.model,f.deterministic,1/(1+std::exp(-z[0])),1);
            const double v=std::exp(z[1]);return e.nll+.5*g.bins.size()*(std::log(v/e.scale)+e.scale/v-1);
        };
        constexpr double delta=1e-3;Eigen::Matrix2d H;const double center=objective(theta);
        for(int i=0;i<2;++i)for(int j=0;j<2;++j) {
            Eigen::Vector2d a=Eigen::Vector2d::Zero(),b=a;a[i]=delta;b[j]=delta;
            H(i,j)=i==j?(objective(theta+a)-2*center+objective(theta-a))/(delta*delta):
                (objective(theta+a+b)-objective(theta+a-b)-objective(theta-a+b)+objective(theta-a-b))/(4*delta*delta);
        }
        if(!H.allFinite())return;
        Eigen::SelfAdjointEigenSolver<Eigen::Matrix2d> eig(H);
        if(eig.info()!=Eigen::Success||eig.eigenvalues().minCoeff()<=0||eig.eigenvalues().maxCoeff()/eig.eigenvalues().minCoeff()>1e10)return;
        const Eigen::Matrix2d covariance=H.ldlt().solve(Eigen::Matrix2d::Identity());
        const Eigen::Vector2d gradient(1-f.fraction,1);const double sd=std::sqrt((gradient.transpose()*covariance*gradient)(0,0));
        f.q_low=f.q*std::exp(-1.96*sd);f.q_high=f.q*std::exp(1.96*sd);f.uncertainty_available=true;return;
    }
    if(f.model!=noise::Model::OU||f.fraction<1e-4||f.fraction>1-1e-4)return;
    Eigen::Vector3d theta(std::log(f.tau),std::log(f.fraction/(1-f.fraction)),std::log(f.scale));
    auto nll=[&](const Eigen::Vector3d& z) {
        const auto e=evaluate(g,f.model,f.deterministic,1/(1+std::exp(-z[1])),std::exp(z[0]));
        const double v=std::exp(z[2]);
        return e.nll+.5*g.bins.size()*(std::log(v/e.scale)+e.scale/v-1);
    };
    constexpr double step=1e-3;Eigen::Matrix3d H;const double center=nll(theta);
    for(int i=0;i<3;++i)for(int j=0;j<3;++j) {
        Eigen::Vector3d a=Eigen::Vector3d::Zero(),b=a;a[i]=step;b[j]=step;
        H(i,j)=i==j?(nll(theta+a)-2*center+nll(theta-a))/(step*step):
            (nll(theta+a+b)-nll(theta+a-b)-nll(theta-a+b)+nll(theta-a-b))/(4*step*step);
    }
    if(!H.allFinite())return;
    Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> eig(H);
    if(eig.info()!=Eigen::Success||eig.eigenvalues().minCoeff()<=0||eig.eigenvalues().maxCoeff()/eig.eigenvalues().minCoeff()>1e10)return;
    const Eigen::Matrix3d covariance=H.ldlt().solve(Eigen::Matrix3d::Identity());
    const Eigen::Vector3d dq(-1,1-f.fraction,1),dA(0,1-f.fraction,1);
    const double sq=std::sqrt((dq.transpose()*covariance*dq)(0,0)),sA=std::sqrt((dA.transpose()*covariance*dA)(0,0));
    f.q_low=f.q*std::exp(-1.96*sq);f.q_high=f.q*std::exp(1.96*sq);
    f.A_low=f.A*std::exp(-1.96*sA);f.A_high=f.A*std::exp(1.96*sA);f.uncertainty_available=true;
}
} // namespace longcal
