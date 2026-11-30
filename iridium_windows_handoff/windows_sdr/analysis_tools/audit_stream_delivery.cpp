// Read-only C++ audit of the acquisition diagnostic. No ADC clock calibration,
// UTC correction or inference of exact lost sample counts from delivery times.
#include "SampleClockMonitor.h"
#include "csv.hpp"
#include <filesystem>
#include <iostream>
#include <iomanip>
using namespace std;
int main(int argc,char** argv){try{
    if(argc!=2)throw runtime_error("audit_stream_delivery DIAGNOSTIC_FOLDER");
    const filesystem::path p=argv[1];const auto s=csv::read((p/"summary.csv").string());
    if(s.size()!=1)throw runtime_error("Expected one diagnostic summary");
    const double rate=csv::numeric(s[0],"requested_rate_sps");
    leo::SampleClockMonitor monitor(rate,.1);bool would_stop=false;
    double first_bad=-1;size_t count=0;
    for(const auto& r:csv::read((p/"counter.blocks.csv").string())){
        const auto end=(stoull(r.at("first_received_byte_index"))+stoull(r.at("received_bytes")))/2;
        const auto check=monitor.observe(end,stoll(r.at("callback_monotonic_ns")));++count;
        if(!check.consistent&&!would_stop){would_stop=true;first_bad=check.nominal_elapsed_s;}
    }
    cout<<setprecision(17)<<p.filename().string()<<" callbacks="<<count
        <<" mode="<<csv::get(s[0],"input_mode")
        <<" host_minus_sample_elapsed_s="<<monitor.last().delivery_excess_s
        <<" final_persistent_disagreement_s="<<monitor.last().persistent_disagreement_s
        <<" monitor_would_stop="<<would_stop<<" first_bad_nominal_s="<<first_bad<<'\n';return 0;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
