// Independent CSV invariants for a real recording replay. No truth labels are
// invented: these checks prove internal/causal consistency, not transmitter ID.
#include "Channel3Tracker.h"
#include "OrbitTime.h"
#include "csv.hpp"
#include <cmath>
#include <filesystem>
#include <iostream>
#include <map>
#include <set>
using namespace std;
using namespace leo::orbits;
namespace fs=std::filesystem;
void check(bool value,const string& message){if(!value)throw runtime_error(message);}
int main(int argc,char** argv) {
    try {
        check(argc==3,"Pass original recording folder and Channel 3 output folder");
        const fs::path source=argv[1],output=argv[2];map<string,csv::Row> original,accepted;set<string> all_ids;
        for(const auto& row:csv::read((source/"frequency_measurements.csv").string()))check(original.emplace(row.at("candidate_id"),row).second,"Duplicate source ID");
        const auto rows=csv::read((output/"channel3_measurements.csv").string());
        check(rows.size()==original.size(),"Not exactly one decision per source measurement");
        map<string,unsigned> next_index;map<string,double> last_time;size_t recovered=0;
        for(const auto& row:rows) {
            const string id=row.at("candidate_id");check(all_ids.insert(id).second,"Repeated output measurement ID");
            const auto& input=original.at(id);
            check(csv::numeric(row,"time_s")==csv::numeric(input,"time_s"),"Reception time changed");
            check(csv::numeric(row,"measured_rf_frequency_hz")==csv::numeric(input,"phase_frequency_hz"),"RF measurement changed");
            check(row.at("quality_category")==input.at("quality_category"),"Quality category changed");
            check(row.at("navigation_ready")=="0","Uncalibrated data promoted to navigation-ready");
            if(row.at("accepted")!="1")continue;
            check(row.at("quality_category")=="PASS","Quality-review measurement accepted");
            check(row.at("source_channel")=="3","Wrong measurement carrier");
            check(csv::get(input,"decode_match_status").find("UNIQUE_TIME_FREQUENCY_MATCH")!=0,"Known IRA used as a Channel 3 observation");
            check(csv::numeric(row,"time_s")>=csv::numeric(row,"seed_available_s"),"Identity backfilled before IRA availability");
            check(csv::numeric(row,"last_ira_time_s")<=csv::numeric(row,"time_s"),"Later IRA reception used for earlier measurement");
            const string track=row.at("track_id");
            check(stoul(row.at("track_point_index"))==next_index[track]++,"Nonconsecutive accepted-point index");
            if(last_time.count(track))check(csv::numeric(row,"time_s")>last_time.at(track),"Nonmonotonic accepted reception time");
            last_time[track]=csv::numeric(row,"time_s");
            check(abs(csv::numeric(row,"association_residual_hz"))<=csv::numeric(row,"association_gate_hz"),"Accepted outside association gate");
            check(accepted.emplace(id,row).second,"Duplicate accepted point");recovered+=row.at("original_channel_assignment")=="AMBIGUOUS";
        }
        set<string> nav_ids;const auto observations=csv::read((output/"channel3_doppler_observations.csv").string());
        for(const auto& row:observations) {
            const string id=row.at("candidate_id");check(nav_ids.insert(id).second,"Duplicate navigation candidate");
            const auto& decision=accepted.at(id);
            check(decision.at("radio_confirmed")=="1"&&decision.at("norad_association_status")=="confirmed","Future/final identity used prematurely");
            check(row.at("source_channel")=="3"&&csv::numeric(row,"nominal_frequency_hz")==Channel3NominalHz,"Incorrect nominal carrier");
            check(csv::numeric(row,"measured_rf_frequency_hz")==csv::numeric(decision,"measured_rf_frequency_hz"),"Navigation RF changed");
            const double expected=csv::numeric(row,"measured_rf_frequency_hz")-Channel3NominalHz;
            check(abs(csv::numeric(row,"measured_doppler_hz")-expected)<1e-9,"IRA was subtracted from the Channel 3 Doppler");
            check(row.at("navigation_ready")=="0"&&row.at("sdr_sigma_hz").empty()&&row.at("transmitter_offset_hz").empty(),"Uncharacterized calibration fabricated");
            check(abs(parseUtc(row.at("utc"))-csv::numeric(row,"utc_unix_s"))<=1e-6,"UTC representation inconsistent");
            const double age=abs(csv::numeric(row,"utc_unix_s")-parseUtc(row.at("element_epoch_utc")))/86400;
            check(abs(age-csv::numeric(row,"element_age_days"))<1e-9,"Wrong orbit epoch age");
        }
        check(fs::exists(output/"COMPLETE.txt"),"Replay is incomplete");
        cout<<"PASS: "<<rows.size()<<" unchanged source measurements; "<<accepted.size()<<" causal Channel 3 associations; "<<recovered
            <<" originally ambiguous; "<<observations.size()<<" Channel-3-only Doppler candidates.\n";return 0;
    }catch(const exception& error){cerr<<"Channel 3 validation failed: "<<error.what()<<'\n';return 1;}
}
