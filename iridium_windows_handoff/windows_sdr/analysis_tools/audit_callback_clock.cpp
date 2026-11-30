// Audit delivery timing even when no satellite/position was obtained. No UTC
// correction or physical sample-clock calibration is inferred from callbacks.
#include "csv.hpp"
#include "small_json.hpp"
#include <cmath>
#include <filesystem>
#include <iostream>
using namespace std;
int main(int argc,char** argv){try{
    if(argc!=3)throw runtime_error("audit_callback_clock CAPTURE_FOLDER NEW_OUTPUT_CSV");
    const filesystem::path input=argv[1],output=argv[2];if(filesystem::exists(output))throw runtime_error("Output exists");
    const auto meta=smalljson::read((input/"capture.metadata.json").string());
    const auto* fs=meta.find("nominal_sample_rate_sps");if(!fs)throw runtime_error("No sample rate");const long double rate=stold(fs->text);
    const auto rows=csv::read((input/"capture.blocks.csv").string());if(rows.size()<2)throw runtime_error("Too few callbacks");
    const auto base_mono=stoll(rows.front().at("callback_enter_monotonic_raw_ns")),base_utc=stoll(rows.front().at("callback_enter_utc_ns"));
    long double mx=0,my=0,xx=0,xy=0;size_t count=0;uint64_t next=0;
    ofstream out(output);csv::write(out,{"sample_start_s","host_elapsed_s","host_minus_sample_elapsed_s","utc_minus_monotonic_elapsed_s"});
    long double delta=0,host=0,sample=0;
    for(const auto& r:rows){const auto first=stoull(r.at("first_sample_index"));if(first!=next)throw runtime_error("Software index discontinuity");next+=stoull(r.at("num_samples"));
        sample=first/rate;host=(stoll(r.at("callback_enter_monotonic_raw_ns"))-base_mono)/1e9L;delta=host-sample;
        const auto utc_elapsed=(stoll(r.at("callback_enter_utc_ns"))-base_utc)/1e9L;
        ++count;const auto dx=sample-mx;mx+=dx/count;const auto dy=delta-my;my+=dy/count;xx+=dx*(sample-mx);xy+=dx*(delta-my);
        csv::write(out,{csv::number(sample),csv::number(host),csv::number(delta),csv::number(utc_elapsed-host)});
    }
    cout<<"callbacks="<<rows.size()<<" saved_samples="<<next<<" host_minus_sample_elapsed_s="<<setprecision(17)<<static_cast<double>(delta)
        <<" fitted_delivery_excess_ppm="<<static_cast<double>(xy/xx*1e6)<<" (not physical sample/RF calibration)\n";
    return 0;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
