#include "SampleClockMonitor.h"
#include "csv.hpp"
#include "small_json.hpp"
#include <iostream>
#include <filesystem>
using namespace leo;
void check(bool ok,const char* message){if(!ok)throw std::runtime_error(message);}
template<class Action> void fails(Action action){bool caught=false;try{action();}catch(const std::exception&){caught=true;}check(caught,"Invalid evidence must fail");}
int main(int argc,char** argv){try{
    // Optional read-only audit uses the exact production monitor on archived
    // callback evidence. It never rewrites sample UTC or infers missing counts.
    if(argc>1){for(int a=1;a<argc;++a){const std::filesystem::path p=argv[a];
        const auto meta=smalljson::read((p/"capture.metadata.json").string());
        const double rate=std::stod(meta.find("nominal_sample_rate_sps")->text);
        SampleClockMonitor monitor(rate,.1);bool stopped=false;
        for(const auto& row:csv::read((p/"capture.blocks.csv").string())){
            const auto end=std::stoull(row.at("first_sample_index"))+std::stoull(row.at("num_samples"));
            const auto result=monitor.observe(end,std::stoll(row.at("callback_enter_monotonic_raw_ns")));
            if(!result.consistent){std::cout<<p.filename().string()<<": WOULD_STOP sample_s="<<end/rate<<" persistent_disagreement_s="<<result.persistent_disagreement_s<<'\n';stopped=true;break;}}
        if(!stopped)std::cout<<p.filename().string()<<": NO_PERSISTENT_DELIVERY_DISAGREEMENT; not ADC continuity proof\n";
    }return 0;}
    constexpr uint64_t step=131072;constexpr double rate=2024000;
    SampleClockMonitor good(rate,.1),lost(rate,.1),fast(rate,.1),jitter(rate,.1);
    bool loss_detected=false,fast_detected=false;
    for(uint64_t i=0;i<10000;++i){
        const double t=i*step/rate;const auto mono=1000000000LL+static_cast<int64_t>(std::llround(t*1e9));
        check(good.observe((i+1)*step,mono).consistent,"A correct sample clock must remain usable");
        // 2000 ppm time compression, like field evidence; not an RF calibration.
        const auto l=lost.observe((i+1)*step,mono+static_cast<int64_t>(std::llround(t*.002*1e9)));
        loss_detected|=!l.consistent;
        const auto f=fast.observe((i+1)*step,mono-static_cast<int64_t>(std::llround(t*.002*1e9)));
        fast_detected|=!f.consistent;
        // One 200ms callback delivery pause, then catch-up; no persistent loss.
        const double stall=(t>=30&&t<30.25)?(30.25-t):0;
        const auto j=jitter.observe((i+1)*step,mono+static_cast<int64_t>(std::llround(stall*1e9)));
        check(j.consistent,"Isolated delivery stall must not be called sample loss");
    }
    check(loss_detected&&fast_detected,"Persistent slow/fast timelines must be stopped");
    SampleClockMonitor settling(rate,.1);
    for(uint64_t i=0;i<400;++i){const double t=i*step/rate;
        // Initial delivery backlog drains smoothly within the settling window.
        const double host=t-.2*std::min(1.0,t/2);
        check(settling.observe((i+1)*step,static_cast<int64_t>(std::llround((1+host)*1e9))).consistent,"Startup backlog must settle without false stop");}
    fails([]{SampleClockMonitor bad(0,.1);});fails([]{SampleClockMonitor bad(rate,0);});
    SampleClockMonitor invalid(rate,.1);invalid.observe(step,1000);
    fails([&]{invalid.observe(step,2000);});fails([&]{invalid.observe(step*2,999);});
    std::cout<<"PASS sample-clock monitor: persistent compression/expansion, transient latency, startup backlog and invalid evidence\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
