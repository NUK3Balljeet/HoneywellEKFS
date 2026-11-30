// Check exported data independently of the plotting program.
#include "csv.hpp"
#include <cmath>
#include <filesystem>
#include <iostream>
#include <set>
using namespace std;
namespace fs=std::filesystem;
void require(bool value,const string& what){if(!value)throw runtime_error(what);}
int main(int argc,char** argv) {
    try {
        require(argc>=2&&argc<=4,"Use: validate_outputs RESULTS [PREVIOUS_PRECISE_CSV] [PREVIOUS_IRA_CSV]");
        fs::path root=argv[1];
        auto points=csv::read((root/"frequency_measurements.csv").string());
        auto packets=csv::read((root/"decoded_ira_review.csv").string());
        auto messages=csv::read((root/"decoded_ims_review.csv").string());
        auto hypotheses=csv::read((root/"channel_offset_hypotheses.csv").string());
        auto activity=csv::read((root/"detection_activity.csv").string());
        auto reject=csv::read((root/"frequency/rejected_candidates.csv").string());
        map<string,csv::Row> by_id,packet_ids;
        for(const auto& row:packets)require(packet_ids.emplace(row.at("demod_id"),row).second,"Duplicate packet ID");
        set<string> attached;
        size_t passed=0,review=0,matched=0,parity_review=0;
        size_t bodies=0;for(const auto& row:messages)if(row.at("body_valid")=="1")++bodies;
        for(const auto& row:points) {
            require(by_id.emplace(row.at("candidate_id"),row).second,"Duplicate frequency ID");
            string quality=row.at("quality_category");require(quality=="PASS"||quality=="REVIEW","Unexpected quality");
            quality=="PASS"?++passed:++review;
            double fft=csv::numeric(row,"fft_frequency_hz"),phase=csv::numeric(row,"phase_frequency_hz");
            require(isfinite(phase)&&isfinite(fft),"Non-finite frequency");
            require(abs(abs(fft-phase)-csv::numeric(row,"estimator_difference_hz"))<1e-5,"FFT/phase disagreement mismatch");
            if(!csv::get(row,"decoded_satellite_id").empty()) {
                const auto& packet=packet_ids.at(row.at("decode_demod_id"));
                require(packet.at("header_id_usable")=="1"&&packet.at("header_parity_failures")=="0","Unusable header attached");
                require(packet.at("satellite_id")==row.at("decoded_satellite_id"),"Attached ID differs from packet bits");
                require(attached.insert(row.at("decode_demod_id")).second,"Packet attached more than once");++matched;
            }
        }
        for(const auto& row:packets) {
            for(const string key:{"x","y","z"})require(csv::numeric(row,"ecef_"+key+"_km")==4*csv::numeric(row,key+"_units_4km"),"Coordinate scale mismatch");
            double height=csv::numeric(row,"wgs84_model_altitude_km");
            string expected=abs(height)<=50?"spot_beam_ground_position":height>=100&&height<=2000?"spacecraft_position":"undetermined";
            require(row.at("position_type")==expected,"Position label did not use WGS84 height");
            if(row.at("header_id_usable")!="1")++parity_review;
        }
        for(const auto& row:hypotheses) {
            const auto& point=by_id.at(row.at("candidate_id"));
            require(point.at("phase_frequency_hz")==row.at("phase_frequency_hz"),"Hypothesis changed measured frequency");
            require(abs(csv::numeric(row,"phase_frequency_hz")-csv::numeric(row,"nominal_frequency_hz")-csv::numeric(row,"frequency_offset_hz"))<1e-6,"Offset calculation mismatch");
        }
        size_t p=0,r=0,j=0;
        for(const auto& row:activity){p+=stoull(row.at("pass_count"));r+=stoull(row.at("review_count"));j+=stoull(row.at("rejected_count"));}
        require(p==passed&&r==review&&j==reject.size(),"Activity counts do not reconcile");
        if(argc>=3) {
            auto old=csv::read(argv[2]);require(old.size()==points.size(),"Regression changed output count");
            for(const auto& row:old)for(const string key:{"time_s","fft_frequency_hz","phase_frequency_hz","estimator_difference_hz","snr_db","phase_rms_rad","quality_flag"})
                require(by_id.at(row.at("candidate_id")).at(key)==row.at(key),"Regression changed "+key+" of "+row.at("candidate_id"));
            cout<<"All "<<old.size()<<" previous precise records match exactly in timestamps, frequencies, SNR, phase RMS and quality flags.\n";
        }
        if(argc==4) {
            auto old_packets=csv::read(argv[3]);size_t common=0,changed=0;
            for(const auto& row:old_packets) {
                auto found=packet_ids.find(row.at("demod_id"));if(found==packet_ids.end())continue;
                ++common;bool different=false;
                for(const string key:{"satellite_id","spot_beam_id","x_units_4km","y_units_4km","z_units_4km","ring_alert_interval_units_90ms"})
                    if(row.at(key)!=found->second.at(key))different=true;
                if(different)++changed;
            }
            cout<<"Decoder comparison: "<<common<<" common old/new IRA records; "<<changed<<" common headers changed; "
                <<packets.size()-common<<" newly decoded; "<<old_packets.size()-common<<" previously decoded but not recovered by new RF branch.\n";
            require(changed==0,"Investigate changed header fields between RF implementations");
        }
        require(fs::exists(root/"COMPLETE.txt"),"Run has no completion marker");
        size_t plots=0;for(const auto& entry:fs::directory_iterator(root/"plots"))if(entry.path().extension()==".png") {
            require(entry.file_size()>1000,"Empty plot file");++plots;
        }
        cout<<"PASS: "<<passed<<" PASS, "<<review<<" review, "<<packets.size()<<" IRA, "<<matched
            <<" unique usable ID matches, "<<parity_review<<" header-review packets, "<<plots<<" PNGs.\n";
        cout<<"IMS/MSG rows: "<<messages.size()<<"; valid body fragments: "<<bodies<<".\n";
        return 0;
    } catch(const exception& error){cerr<<"VALIDATION FAILED: "<<error.what()<<'\n';return 1;}
}
