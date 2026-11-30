// Diagnostic comparison to the decoded nominal repeat interval. This does not
// calibrate timestamps or prove the hardware lost samples. C++ analysis only.
#include "csv.hpp"
#include <algorithm>
#include <cmath>
#include <filesystem>
#include <iostream>
using namespace std;
int main(int argc,char** argv){try{
    if(argc!=3)throw runtime_error("check_ira_cadence INPUT NEW_OUTPUT_CSV");
    const filesystem::path input=argv[1],output=argv[2];
    if(filesystem::exists(output))throw runtime_error("Refusing to overwrite cadence output");
    const auto packets=csv::read((input/"decoded_ira_review.csv").string());
    const auto blocks=csv::read((input/"capture.blocks.csv").string());
    vector<double> block_times,utc;
    const long long utc0=stoll(blocks.front().at("callback_enter_utc_ns"));
    for(const auto& b:blocks){block_times.push_back(stod(b.at("first_sample_index"))/2024000.0);utc.push_back((stoll(b.at("callback_enter_utc_ns"))-utc0)/1e9);}
    auto hostTime=[&](double t){const auto it=upper_bound(block_times.begin(),block_times.end(),t);const size_t i=static_cast<size_t>(max<ptrdiff_t>(0,it-block_times.begin()-1));return utc[i]+t-block_times[i];};
    ofstream out(output);csv::write(out,{"satellite_id","spot_beam_id","first_time_s","second_time_s","decoded_period_s","nearest_cycles","sample_elapsed_s","host_delivery_elapsed_s","nominal_cycles_s","sample_minus_nominal_s","host_minus_nominal_s","diagnostic_interval_match"});
    map<string,csv::Row> previous;
    for(const auto& row:packets){if(csv::get(row,"header_id_usable")!="1")continue;
        const auto key=row.at("satellite_id")+":"+row.at("spot_beam_id");
        if(previous.count(key)){
            const auto& prior=previous.at(key);const double a=stod(prior.at("time_s")),b=stod(row.at("time_s")),period=stod(row.at("ring_alert_interval_ms"))/1000;
            const double delta=b-a,cycles=period>0?round(delta/period):0,nominal=period*cycles;
            const bool matched=cycles>=1&&abs(delta-nominal)<period*.1&&prior.at("ring_alert_interval_ms")==row.at("ring_alert_interval_ms");
            csv::write(out,{row.at("satellite_id"),row.at("spot_beam_id"),csv::number(a),csv::number(b),csv::number(period),csv::number(cycles),csv::number(delta),csv::number(hostTime(b)-hostTime(a)),csv::number(nominal),csv::number(delta-nominal),csv::number(hostTime(b)-hostTime(a)-nominal),matched?"consistent_cycle_hypothesis":"not_a_repeat_interval_match"});
        }previous[key]=row;
    }
    cout<<"Saved decoded repeat-interval diagnostic, without changing sample UTC\n";return 0;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
