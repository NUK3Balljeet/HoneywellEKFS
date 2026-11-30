// Purpose: SYNTHETIC TEST-ONLY checks for actual clock unwrapping, exact joint
// averaging kernels, GLS covariates, stochastic recovery and fail-closed bundles.
#include "TestSupport.h"
#include "LongCalibration.h"
#include "CalibrationBundle.h"
using namespace std;
int main() {
    test::Suite suite;
    suite.run("supported rollover and missing IDs preserve elapsed time",[] {
        longcal::Clock c;test::near(c.push(90119,4294963340u),0,0,"first epoch");
        test::near(c.push(90120,36044),.04,1e-15,"modular rollover delta");
        test::near(c.push(90123,156044),.16,1e-15,"missing IDs remain a gap");
        test::check(c.wraps==1&&c.missing==2,"rollover and missing counters");
    });
    suite.run("clock resets duplicate IDs and repeated ticks rejected",[] {
        longcal::Clock c;c.push(1,1000000);
        test::throws([&]{c.push(2,100);},"non-boundary reset refused");
        longcal::Clock d;d.push(3,123);test::throws([&]{d.push(3,124);},"duplicate ID refused");
        test::throws([&]{d.push(4,123);},"duplicate tick refused");
    });
    suite.run("exact OU average kernel equals direct covariance sums",[] {
        const vector<double> t={.04,.08,.12,.35,.39};const double tau=.7,start=0;
        const auto k=longcal::ouKernel(t,start,tau);double h=0,s=0,cross=0;
        for(double a:t){h+=exp(-a/tau);cross+=exp(-(t.back()-a)/tau);for(double b:t)s+=exp(-abs(a-b)/tau);}
        h/=t.size();s/=t.size()*t.size();cross/=t.size();
        test::near(k.h,h,1e-14,"OU average observation coefficient");
        test::near(k.V,s-h*h,1e-14,"conditional average variance");
        test::near(k.cross,cross-k.phi*h,1e-14,"state-observation noise covariance");
        test::check(k.Q*k.V-k.cross*k.cross>=-1e-14,"joint covariance PSD");
    });
    suite.run("exact RW average kernel equals direct min-time covariance",[] {
        const vector<double> t={.04,.08,.12,.35,.39};const auto k=longcal::rwKernel(t,0,.04);
        double average=0,sum=0;for(double a:t){average+=a;for(double b:t)sum+=min(a,b);}
        test::near(k.cross,average/(t.size()*.04),1e-13,"RW cross covariance");
        test::near(k.V,sum/(t.size()*t.size()*.04),1e-13,"RW average variance");
    });
    suite.run("block-average OU RW likelihood and temperature GLS equal dense covariance",[] {
        noise::Series s;vector<double> temp;double t=0;
        for(int i=0;i<360;++i){if(i)t+=i%25==0?.23:.04;s.t.push_back(t);temp.push_back(24+.3*sin(t*.7));s.y.push_back(9+.1*sin(i*.71)+.03*t+.04*temp.back());}
        noise::prepare(s);const auto g=longcal::binSeries(s,temp,.6);
        for(auto model:{noise::Model::OU,noise::Model::RandomWalk}) {
            const double fraction=.65,tau=1.7;const auto fit=longcal::evaluate(*g,model,longcal::Deterministic::QuadraticTimeTemperature,fraction,tau);
            const int n=static_cast<int>(g->bins.size());Eigen::MatrixXd C(n,n),X(n,4);Eigen::VectorXd y(n);
            for(int i=0;i<n;++i) {
                const auto& a=g->bins[i];y[i]=a.value;X.row(i)=longcal::design(a,*g,longcal::Deterministic::QuadraticTimeTemperature).transpose();
                for(int j=0;j<n;++j) {
                    const auto& b=g->bins[j];double value=0;
                    for(double ta:a.times)for(double tb:b.times)value+=model==noise::Model::OU?exp(-abs(ta-tb)/tau):min(ta-s.t.front(),tb-s.t.front())/g->dtref;
                    C(i,j)=fraction*value/(a.times.size()*b.times.size())+(i==j?(1-fraction)/a.times.size():0);
                }
            }
            Eigen::LLT<Eigen::MatrixXd> solver(C);const Eigen::MatrixXd M=X.transpose()*solver.solve(X);
            const Eigen::VectorXd beta=M.ldlt().solve(X.transpose()*solver.solve(y));const Eigen::VectorXd e=y-X*beta;
            const double v=e.dot(solver.solve(e))/n;const Eigen::MatrixXd L=solver.matrixL();double logdet=0;for(int i=0;i<n;++i)logdet+=2*log(L(i,i));
            test::near(fit.nll,.5*(logdet+n*(log(2*noise::Pi*v)+1)),1e-7,"exact aggregated likelihood");
            test::near((fit.coefficients-beta).norm(),0,1e-7,"GLS time quadratic and temperature coefficients");
        }
    });
    suite.run("all samples retained by occupied actual-time bins",[] {
        noise::Series s;vector<double> temperature;for(int i=0;i<120;++i){s.t.push_back(i*.04+(i/25)*.2);s.y.push_back(i);temperature.push_back(24);}
        noise::prepare(s);for(double width:{.08,.64,1.0,4.0}) {
            auto g=longcal::binSeries(s,temperature,width);size_t count=0;for(const auto& b:g->bins)count+=b.times.size();
            test::check(count==s.y.size(),"no gap filling or native sample deletion");
        }
    });
    suite.run("known OU plus temperature process recovered from irregular block averages",[] {
        mt19937 rng(991);normal_distribution<double> random;noise::Series s;vector<double> temp;
        constexpr double A=.04,R=.02,tau=3;double t=0,b=sqrt(A)*random(rng);
        for(int i=0;i<9000;++i) {
            const double dt=i%25==0?.23:.04;if(i){t+=dt;const double phi=exp(-dt/tau);b=phi*b+sqrt(A*(1-phi*phi))*random(rng);}
            const double T=24+.5*sin(t/70);s.t.push_back(t);temp.push_back(T);s.y.push_back(2+.2*(T-24)+b+sqrt(R)*random(rng));
        }
        noise::prepare(s);auto g=longcal::binSeries(s,temp,.25);auto f=longcal::fit(*g,noise::Model::OU,longcal::Deterministic::Temperature);
        test::near(f.tau/tau,1,.5,"tau recovery with averaging");test::near(f.q/(2*A/tau),1,.35,"driving PSD recovery");
        test::near(f.white_R/R,1,.4,"native white variance recovery");longcal::parameterIntervals(*g,f);
        test::check(f.uncertainty_available&&f.q_low<f.q_high,"conditional parameter uncertainty");
    });
    suite.run("RW driving PSD retains profile uncertainty at zero white variance boundary",[] {
        mt19937 rng(187);normal_distribution<double> normal;noise::Series s;vector<double> temp;
        double t=0,b=0;
        for(int i=0;i<1500;++i){double dt=i%25==0?.23:.04;if(i){t+=dt;b+=sqrt(.07*dt)*normal(rng);}
            s.t.push_back(t);s.y.push_back(b);temp.push_back(24);}
        noise::prepare(s);auto g=longcal::binSeries(s,temp,.5);
        auto f=longcal::evaluate(*g,noise::Model::RandomWalk,longcal::Deterministic::Constant,1,1);
        longcal::parameterIntervals(*g,f);
        test::check(f.uncertainty_available&&f.q_low<f.q&&f.q_high>f.q,"finite conditional profile interval");
        test::check(!isfinite(f.A),"RW stationary variance remains undefined");
    });
    suite.run("calibration bundle candidates cannot silently configure production",[] {
        leo::CalibrationBundle b;b.accelerometer[0].white_psd.estimate=1e-6;
        test::check(!b.production_approved&&!b.approved_configuration.noise.accel_psd,"candidate remains separate");
        test::check(!b.approved_configuration.noise.frequency_psd,"unmeasured oscillator noise remains missing");
    });
    return suite.finish();
}
