// Supplied anchors are REGRESSION FIXTURES ONLY, never production defaults.
#include "TestSupport.h"
#include "TimedDoppler.h"
#include "frequency_timing.hpp"
#include "iq_reader.hpp"
#include <filesystem>
#include <fstream>
#include <sstream>
using namespace std;
using namespace leo;
namespace fs=std::filesystem;
namespace {
const array<pair<string,int64_t>,3> captures={{{"timed_10s",1795243673038563569LL},
    {"timed_30s",1795243729486285403LL},{"iridium_30s",1795243781657417068LL}}};
fs::path source=SDR_TIMING_INPUT_DIR,output=UTC_TEST_OUTPUT;
void writeFixtures(const fs::path& folder){
    fs::create_directories(folder);
    ofstream examples(folder/"regression_examples.csv");csv::write(examples,sdrutc::columns());
    for(const auto& capture:captures){
        const auto metadata=smalljson::read((source/(capture.first+".metadata.json")).string());
        const auto blocks=csv::read((source/(capture.first+".blocks.csv")).string());
        auto model=sdrutc::startupModel(capture.first,sdrutc::integer(metadata.fields.at("host_utc_before_async_ns").text),
            sdrutc::integer(blocks.front().at("callback_enter_utc_ns")),sdrutc::index(blocks.front().at("num_samples")),2048000,metadata.fields.at("chrony_before").text);
        model.anchor_ns=capture.second;model.quality+=";REGRESSION_FIXTURE_USER_SUPPLIED_ANCHOR";
        model.chrony_bound_ns=max(*model.chrony_bound_ns,sdrutc::chronyBound(metadata.fields.at("chrony_after").text));
        model.anchor_heuristic_plusminus_ns=*model.startup_width_ns/2+*model.chrony_bound_ns;
        model.source="USER_SUPPLIED_TEST_ANCHOR;uncertainty_diagnostics_reconstructed_from_uploaded_sidecars_not_actual_utc_model";
        ofstream out(folder/(capture.first+".utc_model.json"));sdrutc::writeModel(out,model);
        const vector<pair<string,sdrutc::Interval>> cases={{"A_sample_zero",sdrutc::window(0,1)},
            {"B_one_second",sdrutc::window(2048000,1)},{"C_fft1024",sdrutc::window(0,1024)}};
        for(const auto& item:cases){auto row=sdrutc::record(model,item.second,item.first,"timing_regression_only",0,"TIMING_ONLY_NO_RF_DATA");
            row["measured_frequency_hz"]="";row["frequency_uncertainty_status"]="NOT_A_FREQUENCY_MEASUREMENT";csv::write(examples,sdrutc::columns(),row);}
    }
}
sdrutc::Model model(const string& name="iridium_30s"){
    return sdrutc::load((output/(name+".utc_model.json")).string(),2048000,name,(source/(name+".metadata.json")).string());
}
}
int main(int argc,char** argv){
    if(argc==3&&string(argv[1])=="--write-regression-models"){writeFixtures(argv[2]);return 0;}
    if(argc==3&&string(argv[1])=="--verify-frequency-output"){
        try {const fs::path folder=argv[2];const auto rows=csv::read((folder/"frequency_measurements_utc.csv").string());
            test::check(!rows.empty(),"frequency CLI must emit sample-traceable measurements");
            map<string,csv::Row> phases;
            for(const auto& row:rows){const auto s=sdrutc::fromRecord(row);test::check(s.has_value(),"valid integer sample UTC");
                const auto anchor=sdrutc::integer(row.at("sample_zero_utc_estimate_ns"));
                test::check(s->utc_ns==anchor+static_cast<int64_t>(round(s->relative_s*1e9L)),"full epoch never rounded through double");
                if(row.at("estimator_kind")=="phase_regression")phases[row.at("candidate_id")]=row;
            }
            for(const auto& accepted:csv::read((folder/"precise_frequency_estimates.csv").string())){
                const auto& phase=phases.at(accepted.at("candidate_id"));test::near(stod(accepted.at("time_s")),stod(phase.at("measurement_time_relative_s")),1e-12,"main frequency time equals actual phase effective time");
            }
            cout<<"Frequency CLI sample/UTC reconstruction passed for "<<rows.size()<<" estimator outputs\n";return 0;
        }catch(const exception& e){cerr<<e.what()<<'\n';return 1;}
    }
    writeFixtures(output);test::Suite suite;
    suite.run("A sample zero preserves all three supplied integer anchors exactly",[]{
        for(const auto& c:captures)test::check(sdrutc::stamp(model(c.first),sdrutc::window(0,1)).utc_ns==c.second,"exact sample zero");
    });
    suite.run("B 2048000 samples add exactly one integer second",[]{
        for(const auto& c:captures)test::check(sdrutc::stamp(model(c.first),sdrutc::window(2048000,1)).utc_ns==c.second+1000000000,"one second");
    });
    suite.run("C FFT window uses 511.5 and round-to-nearest nanoseconds",[]{
        const auto s=sdrutc::stamp(model(),sdrutc::window(0,1024));test::near(static_cast<double>(s.interval.effective_sample),511.5,0,"half sample preserved");
        test::check(s.utc_ns==captures[2].second+249756,"FFT center UTC, not start or completion");
    });
    suite.run("D real block counters and midpoint times are continuous and increasing",[]{
        for(const auto& c:captures){const auto m=model(c.first);uint64_t expected=0;optional<int64_t> previous;
            for(const auto& row:csv::read((source/(c.first+".blocks.csv")).string())){
                const auto first=sdrutc::index(row.at("first_sample_index")),count=sdrutc::index(row.at("num_samples"));
                test::check(first==expected,"one acquisition counter");expected+=count;
                const auto s=sdrutc::stamp(m,sdrutc::window(first,count));if(previous)test::check(s.utc_ns>*previous,"monotonic physical times");previous=s.utc_ns;
            }test::check(m.recorded_samples&&expected==*m.recorded_samples,"recorded size matches timeline");}
    });
    suite.run("E capture identity prevents accidental cross-recording anchor reuse",[]{
        test::check(model("timed_10s").anchor_ns!=model("timed_30s").anchor_ns,"different anchors");
        test::throws([]{sdrutc::load((output/"timed_10s.utc_model.json").string(),2048000,"iridium_30s");},"wrong capture filename refused");
    });
    suite.run("F oscillator sign stable quadratic and independent drift reference",[]{
        const long double fs=2048000;
        test::check(sdrutc::elapsed(fs,fs,{3e-6L,0})<1&&sdrutc::elapsed(fs,fs,{-3e-6L,0})>1,"physical rate sign");
        for(long double d:{7e-9L,-7e-9L,1e-30L,0.0L}){
            const long double tau=123.456789L,e=2e-6L;
            const long double n=fs*((1+e)*tau+d*tau*tau/2);
            test::check(abs(sdrutc::elapsed(n,fs,{e,d})-tau)<2e-10L,"quadratic reference from known elapsed time");
        }
        const auto m=model();const auto interval=sdrutc::window(20480000,1);const auto s=sdrutc::stamp(m,interval);
        test::near(static_cast<double>(s.sensitivity_epsilon_s),-10,1e-12,"epsilon sensitivity");
        test::near(static_cast<double>(s.sensitivity_drift_s2),-50,1e-12,"drift sensitivity");
        test::throws([&]{sdrutc::elapsed(fs,fs,{0,-1});},"nonphysical negative discriminant rejected");
    });
    suite.run("G missing anchors invalid formats rates indices and malformed JSON fail clearly",[]{
        test::throws([]{sdrutc::load((output/"missing.utc_model.json").string(),2048000);},"missing model");
        test::throws([]{sdrutc::elapsed(0,0);},"zero sample rate");test::throws([]{sdrutc::elapsed(-1,2048000);},"negative sample index");
        test::throws([]{sdrutc::index("-1");},"negative unsigned index");
        test::throws([]{sdrutc::window(UINT64_MAX,2);},"index overflow");
        test::throws([]{sdrutc::stamp(model(),sdrutc::window(61440000,1));},"beyond recording");
        test::throws([]{iq::bytesPerSample("unknown");},"unsupported IQ encoding");
        test::throws([]{const string s="{\"a\":1,\"a\":2}";smalljson::Parser(s).parse();},"ambiguous duplicate JSON keys");
        ofstream bad(output/"no_anchor.utc_model.json");bad<<"{}";bad.close();
        test::throws([]{sdrutc::load((output/"no_anchor.utc_model.json").string(),2048000);},"missing anchor field");
        const auto invalid=sdrutc::record(nullopt,sdrutc::window(0,1024),"1","FFT",1,"test");
        test::check(csv::get(invalid,"measurement_utc_ns").empty()&&invalid.at("timing_quality").find("INVALID")!=string::npos,"no fabricated UTC");
    });
    suite.run("H integer nanoseconds survive JSON ISO CSV and large Unix epochs",[]{
        const auto m=model();test::check(sdrutc::iso(m.anchor_ns)=="2026-11-21T06:49:41.657417068Z","exact supplied ISO");
        test::check(sdrutc::integer(to_string(m.anchor_ns+1))==m.anchor_ns+1,"one nanosecond preserved");
        test::check(sdrutc::iso(m.anchor_ns+1)!=sdrutc::iso(m.anchor_ns),"ISO preserves nanosecond difference");
        const auto row=sdrutc::record(m,sdrutc::window(0,1024),"5","FFT",1626200000,"TEST");const auto stamp=sdrutc::fromRecord(row);
        test::check(stamp&&stamp->utc_ns==m.anchor_ns+249756,"CSV handoff keeps integer precision");
        test::check(sdrutc::iso(-1)=="1969-12-31T23:59:59.999999999Z","signed epoch formatting");
    });
    suite.run("I heuristic anchor and oscillator uncertainties keep provenance and components",[]{
        const auto row=sdrutc::record(model(),sdrutc::window(20480000,1),"5","phase",1626200000,"TEST");
        test::check(row.at("timing_quality").find("UNCALIBRATED")!=string::npos,"uncalibrated-anchor warning");
        test::check(sdrutc::real(row.at("utc_anchor_uncertainty_ns"))>20000000,"recording-specific heuristic range");
        test::check(csv::get(row,"oscillator_timing_uncertainty_ns").empty(),"no invented combined Gaussian sigma");
        test::near(stod(row.at("epsilon_range_timing_ns")),30000,1e-7,"3 ppm range contributes 30 us at 10 s");
        test::check(row.at("frequency_uncertainty_status").find("NOT_CALIBRATED")!=string::npos,"frequency sigma not fabricated");
    });
    suite.run("FIR support and nonuniform OLS effective times map to original IQ",[]{
        const auto span=sdrutc::phaseInterval({100,120,140,160},5);
        test::check(span.first==98&&span.last()==162&&span.effective_sample==130,"symmetric FIR center mapping");
        const auto asymmetric=sdrutc::phaseInterval({100,110,140},5);
        test::check(abs(asymmetric.effective_sample-120)>1,"nonuniform phase fit not blindly interval midpoint");
    });
    suite.run("indexed live callbacks share scanner timing without per-burst resets",[]{
        auto c=frequency_timing::liveConfig(2048000,1626250000);vector<unsigned char> iq(65536*2);
        for(size_t i=0;i<iq.size()/2;++i){const double amplitude=i>8192&&i<45056?40:1;
            const auto z=polar(amplitude,2*precise::PI*100000*i/c.sample_rate);
            iq[i*2]=static_cast<unsigned char>(128+z.real());iq[i*2+1]=static_cast<unsigned char>(128+z.imag());}
        ostringstream whole,chunked;frequency_timing::Live a(c,whole),b(c,chunked);auto m=model();m.recorded_samples.reset();a.setModel(m);b.setModel(m);
        a.push(0,iq.data(),iq.size()/2);for(size_t first=0;first<iq.size()/2;first+=4096)b.push(first,iq.data()+first*2,4096);
        a.finish();b.finish();test::check(whole.str()==chunked.str(),"buffer sizes cannot change UTCs or sample intervals");
        test::check(whole.str().find("coarse_fft")!=string::npos,"live scanner produced timed frequency observations");
        test::throws([&]{b.push(0,iq.data(),1);},"counter reset/discontinuity refused");
    });
    suite.run("EKF handoff uses sample UTC and preserves sign and synchronization policy",[]{
        const auto stamp=sdrutc::stamp(model(),sdrutc::window(2048000,1));bool called=false;
        const auto obs=timedDoppler(stamp,1626104167,1626104166,"TEST",true,[&](int64_t ns){called=true;auto sat=test::doppler(test::state()).satellite;
            sat.satellite_id="TEST";sat.utc_unix_ns=ns;sat.utc_unix_s=sdrutc::orbitSeconds(ns);return sat;});
        const auto event=timedEvent(stamp);test::check(called&&obs.utc_unix_ns==event.utc_unix_ns,"ephemeris queried at sample UTC");
        test::check(!event.utc_synchronized&&!event.utc_uncertainty_s,"heuristic range is not independently validated sigma");
        auto state=test::state();state.time_s=0;state.fractional_frequency_bias=3e-6;
        test::throws([&]{physicalSampleClockFromEkfAtAnchor(state,false);},"unverified RF/sample-clock relation not assumed");
        test::check(physicalSampleClockFromEkfAtAnchor(state,true).epsilon<0,"existing positive RF bias has opposite physical clock sign");
        auto bad_model=model();bad_model.discontinuities.push_back({500000,500001});
        test::check(sdrutc::stamp(bad_model,sdrutc::window(2048000,1)).quality.find("DISCONTINUITY")!=string::npos,"known loss flags all following samples until a new segment");
    });
    return suite.finish();
}
