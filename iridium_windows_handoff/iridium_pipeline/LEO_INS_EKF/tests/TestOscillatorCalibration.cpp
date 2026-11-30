// Configuration/integration checks only; no claim of RF transfer or navigation accuracy.
#include "TestSupport.h"
#include "StationaryNoImu.h"
#include "StationarySettings.h"
#include <filesystem>
#include <fstream>
#include <sstream>
using namespace leo;
using namespace std;
int main(int argc,char** argv){
    if(argc!=3)return 2;
    const filesystem::path profile=argv[1],folder=argv[2];filesystem::create_directories(folder);
    test::Suite suite;
    suite.run("explicit profile initializes the real filter with correct units and preserved position prior",[&]{
        auto c=stationaryNoImuConfiguration(1000,25,279);ostringstream provenance;
        applyOscillatorCalibration(c,profile,provenance);
        test::check(c.initial_covariance.has_value(),"complete P0 supplied");
        for(auto sd:c.initial_error_std)test::check(!sd,"full covariance has no conflicting diagonal initialization");
        test::near((*c.initial_covariance)(Position,Position),1e6,0,"position variance preserved");
        test::near((*c.initial_covariance)(FrequencyBias,FrequencyBias),9e-12,0,"3 ppm bias startup sigma squared");
        test::near((*c.initial_covariance)(FrequencyDrift,FrequencyDrift),1e-18,0,"1e-9/s drift startup sigma squared");
        test::near(*c.initial_fractional_frequency_bias,rtl_sdr_v3::InitialEpsilon,0,"profile/default bias match");
        test::near(*c.initial_fractional_frequency_drift_s_inv,rtl_sdr_v3::InitialDriftSInv,0,"profile/default drift match");
        test::near(*c.noise.frequency_psd,rtl_sdr_v3::EpsilonPsd,0,"profile/default bias Q match");
        test::near(*c.noise.frequency_drift_psd,rtl_sdr_v3::DriftPsd,0,"profile/default drift Q match");
        test::check(provenance.str().find("OPERATOR ASSUMPTION")!=string::npos,"transfer caveat logged");
        NavigationEKF filter;filter.initialize(test::state(),c);
        double e=filter.getState().fractional_frequency_bias,d=filter.getState().fractional_frequency_drift_s_inv;
        test::check(e< -5e-6&&e> -5.5e-6,"fractional bias sign and magnitude");
        test::check(d<0&&abs(d)<1e-10,"fractional drift units");
        test::check(*c.noise.frequency_psd>0&&*c.noise.frequency_psd<1e-17,"measured-path Q configured");
        test::check(*c.noise.frequency_drift_psd>0&&*c.noise.frequency_drift_psd<1e-20,"finite conservative drift Q");
        const double start=filter.getState().time_s;filter.step(test::frame(start+10));
        test::near(filter.getState().fractional_frequency_bias,e+d*10,1e-18,"shared oscillator dynamics receive profile");
        test::check(NavigationEKF::covarianceValid(filter.getCovariance()),"propagated P remains valid");
    });
    suite.run("profile selection is explicit and paths resolve relative to settings",[&]{
        auto c=stationaryNoImuConfiguration(1000,25);ostringstream log;
        stationary::applyOscillatorProfile(c,{},folder/"settings.ini",log);
        test::near(*c.initial_fractional_frequency_bias,rtl_sdr_v3::InitialEpsilon,0,"no-file callers use revised compiled default");
        // Stream-copy the fixture so repeated MinGW/Windows runs do not depend
        // on copy_file's overwrite-existing behavior. Production uses ifstream.
        ifstream profile_input(profile,ios::binary);
        ofstream fixture_output(folder/"local.ini",ios::binary|ios::trunc);
        test::check(bool(profile_input)&&bool(fixture_output),"open relative-path fixture");
        fixture_output<<profile_input.rdbuf();fixture_output.close();
        test::check(!fixture_output.fail(),"write relative-path fixture");
        stationary::applyOscillatorProfile(c,{{"oscillator_calibration_file","local.ini"}},folder/"settings.ini",log);
        test::check(*c.initial_fractional_frequency_bias< -5e-6,"relative profile path used");
    });
    suite.run("invalid profile and conflicting covariance fail before filter initialization",[&]{
        auto c=stationaryNoImuConfiguration(1000,25);ostringstream log;
        test::throws([&]{applyOscillatorCalibration(c,folder/"missing.ini",log);},"missing file rejected");
        ifstream source(profile);string text((istreambuf_iterator<char>(source)),{});
        ofstream duplicate(folder/"duplicate.ini");duplicate<<text<<"epsilon0=0\n";duplicate.close();
        test::throws([&]{applyOscillatorCalibration(c,folder/"duplicate.ini",log);},"duplicate parameter rejected");
        auto at=text.find("covariance_epsilon_drift=0");test::check(at!=string::npos,"fixture covariance field found");
        text.replace(at,string("covariance_epsilon_drift=0").size(),"covariance_epsilon_drift=1");
        ofstream bad(folder/"bad.ini");bad<<text;bad.close();
        test::throws([&]{applyOscillatorCalibration(c,folder/"bad.ini",log);},"non-PSD oscillator block rejected");
        c.initial_covariance=ErrorMatrix::Identity();
        test::throws([&]{applyOscillatorCalibration(c,profile,log);},"explicit full covariance not overwritten");
    });
    return suite.finish();
}
