// Summarize existing evidence in predicted windows. Never attribute anonymous
// rejected tones to a physical satellite from frequency proximity alone.
#include "csv.hpp"
#include "small_json.hpp"
#include <algorithm>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <set>
using namespace std;
int main(int argc,char** argv){try{
    if(argc!=4)throw runtime_error("summarize_missing_satellite RECORDING VISIBILITY REVIEW");
    filesystem::path input=argv[1],plan=argv[2],out=argv[3];
    if(filesystem::exists(out/"predicted_window_reception.csv"))throw runtime_error("Use a new review");
    const auto model=smalljson::read((input/"capture.utc_model.json").string());
    const long double epoch=stold(model.find("sample_zero_utc_estimate_ns")->text)/1e9L;
    const long double utc_day=floor(epoch/86400)*86400;
    auto relative=[&](const string& iso){return static_cast<double>(utc_day+stoi(iso.substr(11,2))*3600+stoi(iso.substr(14,2))*60+stod(iso.substr(17))-epoch);};
    auto clock=[&](double t){double local=fmod(static_cast<double>(epoch+t)-21600,86400);int s=static_cast<int>(local);char b[24];snprintf(b,sizeof(b),"%02d:%02d:%02d CST",s/3600,(s/60)%60,s%60);return string(b);};
    const auto seeds=csv::read((input/"ira_seed_events.csv").string());
    const auto observations=csv::read((input/"channel3_doppler_observations.csv").string());
    const auto decisions=csv::read((input/"channel3_measurements.csv").string());
    const auto frames=csv::read((input/"all_demodulated_frames.csv").string());
    const auto packets=csv::read((input/"decoded_ira_review.csv").string());
    const auto windows=csv::read((plan/"three_or_more_windows.csv").string());
    map<string,string> identities;for(const auto& r:seeds)if(csv::get(r,"position_match_status")=="eligible_position_match"&&csv::get(r,"norad_status")=="confirmed")identities[csv::get(r,"decoded_satellite_id")]=csv::get(r,"nearest_norad_id");
    ofstream output(out/"predicted_window_reception.csv"),rejections(out/"predicted_window_association_statuses.csv"),decode(out/"predicted_window_frame_results.csv"),totals(out/"decoded_IRA_totals.csv"),prior(out/"prior_unconfirmed_IRA.csv");
    csv::write(output,{"window_start_CST","window_end_CST","predicted_NORAD","usable_confirmed_IRA_packets","usable_C3_measurements"});
    csv::write(rejections,{"window_start_CST","association_status","count","interpretation"});
    csv::write(decode,{"window_start_CST","frame_result","count"});
    csv::write(totals,{"decoded_ID","confirmed_NORAD_later_in_run","header_usable_packets","header_unusable_packets"});
    csv::write(prior,{"decoded_ID","later_confirmed_NORAD","time_s","local_CST","position_type","original_status","note"});
    map<string,pair<size_t,size_t>> packet_totals;
    for(const auto& r:packets){auto& n=packet_totals[csv::get(r,"satellite_id")];if(csv::get(r,"header_id_usable")=="1")++n.first;else ++n.second;}
    for(const auto& [id,n]:packet_totals)csv::write(totals,{id,identities[id],to_string(n.first),to_string(n.second)});
    for(const auto& r:seeds)if(csv::get(r,"norad_status")!="confirmed"){
        const string id=csv::get(r,"decoded_satellite_id");csv::write(prior,{id,identities[id],csv::get(r,"time_s"),clock(csv::numeric(r,"time_s")),csv::get(r,"position_match_status"),csv::get(r,"seed_status"),"Later mapping is explanatory only; not an original confirmed identity or calibration input"});}
    for(const auto& w:windows){if(csv::get(w,"elevation_mask_deg")!="20")continue;
        double a=relative(csv::get(w,"start_utc")),b=relative(csv::get(w,"end_utc_exclusive"));if(b<0||a>=900)continue;
        auto within=[&](const csv::Row& r){double t=csv::numeric(r,"time_s");return t>=a&&t<b;};
        const auto ids=csv::split(csv::get(w,"norad_union_not_simultaneous_set"));string list=csv::get(w,"norad_union_not_simultaneous_set");replace(list.begin(),list.end(),';',',');
        for(const auto& id:csv::split(list)){size_t ira=0,c3=0;
            for(const auto& r:seeds)if(within(r)&&csv::get(r,"norad_status")=="confirmed"&&identities[csv::get(r,"decoded_satellite_id")]==id)++ira;
            for(const auto& r:observations)if(within(r)&&csv::get(r,"norad_id")==id)++c3;
            csv::write(output,{csv::get(w,"start_CST"),csv::get(w,"end_CST_exclusive"),id,to_string(ira),to_string(c3)});
            cout<<csv::get(w,"start_CST")<<" NORAD="<<id<<" IRA="<<ira<<" C3="<<c3<<'\n';}
        map<string,size_t> reasons,results;for(const auto& r:decisions)if(within(r))++reasons[csv::get(r,"association_status")];
        for(const auto& r:frames)if(within(r))++results[csv::get(r,"packet_result")];
        for(const auto& [reason,n]:reasons)csv::write(rejections,{csv::get(w,"start_CST"),reason,to_string(n),"Does not identify the physical satellite of rejected tones"});
        for(const auto& [result,n]:results)csv::write(decode,{csv::get(w,"start_CST"),result,to_string(n)});
    }
    return 0;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
