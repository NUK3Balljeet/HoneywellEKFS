// Audit real acquisition block indices WITHOUT requiring or inventing RF samples.
#include "sdr_utc.hpp"
#include <iostream>
#include <set>
using namespace std;
int main(int argc,char** argv){try{
    map<string,string> args;const set<string> allowed={"--utc-model","--metadata","--blocks","--output"};
    if(argc==2&&string(argv[1])=="--help"){cout<<"sdr_timestamp_audit --utc-model CAPTURE.utc_model.json --metadata CAPTURE.metadata.json --blocks CAPTURE.blocks.csv --output NEW.csv\n";return 0;}
    for(int i=1;i<argc;i+=2){if(i+1>=argc||!allowed.count(argv[i])||!args.emplace(argv[i],argv[i+1]).second)throw runtime_error("Invalid/duplicate option");}
    if(args.size()!=allowed.size())throw runtime_error("Missing options; use --help");
    const auto meta=smalljson::read(args.at("--metadata"));const auto* rate=meta.find("nominal_sample_rate_sps");if(!rate)throw runtime_error("Missing capture sample rate");
    auto model=sdrutc::load(args.at("--utc-model"),sdrutc::real(rate->text),"",args.at("--metadata"));
    const auto blocks=csv::read(args.at("--blocks"));if(blocks.empty())throw runtime_error("Empty block timeline");
    uint64_t expected_next=0;vector<csv::Row> rows;
    for(const auto& block:blocks){const auto first=sdrutc::index(block.at("first_sample_index")),count=sdrutc::index(block.at("num_samples"));
        if(first!=expected_next||count>numeric_limits<uint64_t>::max()-first)throw runtime_error("Known block counter discontinuity/overflow; new segment required");
        const auto interval=sdrutc::window(first,count);expected_next=interval.last()+1;
        auto row=sdrutc::record(model,interval,block.at("block"),"block_interval_audit",0,"TIMING_AUDIT_ONLY_NOT_RF");
        row["measured_frequency_hz"]="";row["frequency_uncertainty_status"]="NOT_A_FREQUENCY_MEASUREMENT";
        rows.push_back(move(row));
    }
    if(model.recorded_samples&&expected_next!=*model.recorded_samples)throw runtime_error("Block count and recording length disagree");
    if(filesystem::exists(args.at("--output")))throw runtime_error("Refusing to overwrite output");
    ofstream out(args.at("--output"));if(!out)throw runtime_error("Cannot create audit output");csv::write(out,sdrutc::columns());
    for(const auto& row:rows)csv::write(out,sdrutc::columns(),row);
    out.close();if(!out)throw runtime_error("Audit write failed");
    cout<<"Timing-only audit: "<<blocks.size()<<" blocks, "<<expected_next<<" complex samples. No RF data or frequency was synthesized.\n";return 0;
}catch(const exception& e){cerr<<"UTC audit failed: "<<e.what()<<'\n';return 1;}}
