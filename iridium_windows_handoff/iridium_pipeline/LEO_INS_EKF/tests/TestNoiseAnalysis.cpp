// Purpose: SYNTHETIC TEST-ONLY validation of offline PSD normalization, irregular
// likelihoods against dense Gaussian covariance, and recovery of known processes.
// These tests do not extend or fabricate any part of the actual sensor recording.
#include "TestSupport.h"
#include "NoiseAnalysis.h"
#include <Eigen/Cholesky>
#include <random>
using namespace std;
int main() {
    test::Suite suite;
    suite.run("white likelihood reproduces ordinary sample ML mean and variance",[] {
        noise::Series s;
        for(int i=0;i<40;++i){s.t.push_back(i*.04);s.y.push_back(2+sin(i*.7));}
        noise::prepare(s);const auto result=noise::fit(s,noise::Model::White,false);
        test::near(result.center,noise::mean(s.y),1e-14,"white ML mean");
        test::near(result.white_variance,noise::variance(s.y)*39/40,1e-14,"white ML variance");
    });
    suite.run("irregular OU and RW GLS likelihoods equal dense covariance",[] {
        noise::Series s;
        for(int i=0;i<24;++i){s.t.push_back(i*.04+(i/7)*.19);s.y.push_back(3+sin(i*.7)+i*.02);}
        noise::prepare(s);
        for(auto model:{noise::Model::OU,noise::Model::RandomWalk})for(bool trend:{false,true}) {
            const double fraction=.65,tau=.31;
            const auto result=noise::evaluate(s,model,trend,fraction,tau);
            const int n=static_cast<int>(s.y.size()),p=trend?2:1;
            Eigen::MatrixXd C(n,n),X(n,p);Eigen::VectorXd y(n);
            for(int i=0;i<n;++i) {
                y[i]=s.y[i];X(i,0)=1;
                if(trend)X(i,1)=(s.t[i]-(s.t.front()+s.t.back())/2)/(s.t.back()-s.t.front());
                for(int j=0;j<n;++j)C(i,j)=(i==j?1-fraction:0)+
                    (model==noise::Model::OU?fraction*exp(-abs(s.t[i]-s.t[j])/tau):
                        fraction*min(s.t[i]-s.t.front(),s.t[j]-s.t.front())/noise::medianDt(s));
            }
            Eigen::LLT<Eigen::MatrixXd> solver(C);
            const Eigen::MatrixXd normal=X.transpose()*solver.solve(X);
            const Eigen::VectorXd rhs=X.transpose()*solver.solve(y);
            const Eigen::VectorXd beta=normal.ldlt().solve(rhs);
            const Eigen::VectorXd error=y-X*beta;
            const double scale=error.dot(solver.solve(error))/n;
            const Eigen::MatrixXd L=solver.matrixL();double logdet=0;
            for(int i=0;i<n;++i)logdet+=2*log(L(i,i));
            const double expected=.5*(logdet+n*(log(2*noise::Pi*scale)+1));
            test::near(result.nll,expected,1e-10,"dense Gaussian likelihood");
            test::near(result.center,beta[0],1e-11,"GLS intercept");
            if(trend)test::near(result.slope,beta[1]/(s.t.back()-s.t.front()),1e-11,"GLS trend");
        }
    });
    suite.run("one-sided Hann PSD integrates to window-weighted signal variance",[] {
        const int N=16;const double fs=25;vector<double> y;
        for(int i=0;i<N;++i)y.push_back(cos(2*noise::Pi*3*i/N));
        const auto psd=noise::periodogram(y,fs);
        const double integrated=accumulate(psd.begin(),psd.end(),0.0)*fs/N;
        test::near(integrated,.5,1e-14,"Parseval one-sided density normalization");
    });
    suite.run("gap-aware Welch recovers white q without bridging acquisition gaps",[] {
        mt19937 generator(321);normal_distribution<double> gaussian;
        noise::Series s;double t=0;
        for(int run=0;run<200;++run)for(int i=0;i<25;++i) {
            if(!s.t.empty())t+=i==0?.23:.04;
            s.t.push_back(t);s.y.push_back(.2*gaussian(generator));
        }
        noise::prepare(s);const auto result=noise::welch(s);
        test::check(result.windows==400&&result.runs==200&&result.longest_run==25,"no gap-crossing windows");
        const double expected=.2*.2*.04;
        test::near(result.q/expected,1,.12,"q=S_one_sided/2 for white samples");
        test::check(result.q_low<result.q_high,"run-block bootstrap interval");
    });
    suite.run("known irregular stationary OU plus white noise parameters recovered",[] {
        mt19937 generator(456);normal_distribution<double> gaussian;
        constexpr double A=.6,R=.4,tau=.4;
        noise::Series s;double t=0,b=sqrt(A)*gaussian(generator);
        for(int i=0;i<6000;++i) {
            const double dt=i%25==0?.23:.04;
            if(i){t+=dt;const double phi=exp(-dt/tau);b=phi*b+sqrt(A*(1-phi*phi))*gaussian(generator);}
            s.t.push_back(t);s.y.push_back(.03+b+sqrt(R)*gaussian(generator));
        }
        noise::prepare(s);const auto result=noise::fit(s,noise::Model::OU,false);
        test::near(result.tau/tau,1,.3,"OU tau recovery");
        test::near(result.colored_variance/A,1,.25,"OU stationary variance recovery");
        test::near(result.white_variance/R,1,.2,"white observation variance recovery");
        test::near(result.driving_q/(2*A/tau),1,.35,"OU driving PSD relation");
    });
    suite.run("known irregular random walk driving PSD recovered",[] {
        mt19937 generator(789);normal_distribution<double> gaussian;
        constexpr double q=.08,R=.2;
        noise::Series s;double t=0,b=0;
        for(int i=0;i<6000;++i) {
            const double dt=i%25==0?.23:.04;
            if(i){t+=dt;b+=sqrt(q*dt)*gaussian(generator);}
            s.t.push_back(t);s.y.push_back(3+b+sqrt(R)*gaussian(generator));
        }
        noise::prepare(s);const auto result=noise::fit(s,noise::Model::RandomWalk,false);
        test::near(result.driving_q/q,1,.3,"RW driving PSD recovery");
        test::near(result.white_variance/R,1,.2,"RW white component recovery");
    });
    suite.run("bad timestamps and unsupported spectral windows rejected",[] {
        noise::Series s;for(int i=0;i<20;++i){s.t.push_back(i*.04);s.y.push_back(i);}
        test::throws([&]{noise::welch(s,8);},"unsupported candidate band window rejected");
        s.t[2]=s.t[1];test::throws([&]{noise::fit(s,noise::Model::White,false);},"duplicate timestamps rejected");
    });
    suite.run("spike sensitivity flags excursions without modifying primary data",[] {
        noise::Series s;mt19937 generator(222);normal_distribution<double> gaussian;
        for(int i=0;i<200;++i){s.t.push_back(i*.08);s.y.push_back(.01*i+.01*gaussian(generator));}
        s.y[90]+=10;s.y[150]-=10;noise::prepare(s);
        const auto clean=noise::withoutIsolatedSpikes(s);
        test::check(s.y.size()==200&&s.y[90]>9,"primary series unchanged");
        test::check(clean.y.size()<200&&clean.y.size()>185,"only a small diagnostic subset flagged");
        test::check(find(clean.t.begin(),clean.t.end(),s.t[90])==clean.t.end(),"first injected spike flagged");
        test::check(find(clean.t.begin(),clean.t.end(),s.t[150])==clean.t.end(),"second injected spike flagged");
    });
    return suite.finish();
}
