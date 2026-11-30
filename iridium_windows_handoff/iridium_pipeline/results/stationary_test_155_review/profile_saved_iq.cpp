// Diagnostic replay of saved IQ using the unmodified processing algorithms.
// Wall timings are for the machine running this program, not the original Pi.
// This is a workload replay, not a reconstruction of original CPU availability.
#include "LiveStationary.h"
#include "StationarySettings.h"
#include <chrono>
#include <fstream>
#include <iostream>
#include <set>
using namespace std;
namespace fs=std::filesystem;
using Clock=chrono::steady_clock;
double seconds(Clock::time_point start){return chrono::duration<double>(Clock::now()-start).count();}
int main(int argc,char** argv){try{
    if(argc!=4)throw runtime_error("profile_saved_iq INPUT_FOLDER NEW_OUTPUT_FOLDER TLE_FOLDER");
    const fs::path input=argv[1],out=argv[2];if(fs::exists(out))throw runtime_error("Output must be new");
    const auto metadata=smalljson::read((input/"capture.metadata.json").string());
    auto get=[&](const string& key){const auto* value=metadata.find(key);if(!value)throw runtime_error("Missing metadata "+key);return sdrutc::real(value->text);};
    const double rate=static_cast<double>(get("nominal_sample_rate_sps")),center=static_cast<double>(get("center_frequency_hz"));
    auto model=sdrutc::load((input/"capture.utc_model.json").string(),rate,"capture",(input/"capture.metadata.json").string());
    const auto original_frequency=csv::read((input/"frequency_measurements_utc.csv").string());
    if(original_frequency.empty())throw runtime_error("No source timing records");
    // Keep the timing status that was present during acquisition. The final
    // sidecar separately retains the later failure flag. Do not promote either
    // timing model to independent synchronization/calibration truth.
    model.quality=csv::get(original_frequency.front(),"timing_quality");
    const set<string> keys={"initial_latitude_deg","initial_longitude_deg","initial_ellipsoidal_height_m","initial_position_std_m",
        "doppler_standard_deviation_hz","doppler_nis_gate","assume_exact_orbits_for_test","assume_zero_transmitter_error_for_test","assume_input_utc_exact_for_test"};
    ifstream assumptions(input/"test_assumptions.txt");map<string,string> values;string line;
    while(getline(assumptions,line)){const auto at=line.find('=');if(at!=string::npos&&keys.count(line.substr(0,at)))values[line.substr(0,at)]=line.substr(at+1);}
    for(const auto& key:keys)if(!values.count(key))throw runtime_error("Missing archived setting "+key);
    fs::create_directories(out);ofstream ini(out/"archived_settings.ini");for(const auto& [key,value]:values)ini<<key<<'='<<value<<'\n';ini.close();
    ifstream raw(input/"capture.cu8",ios::binary);if(!raw)throw runtime_error("Missing raw IQ");
    ofstream profile(out/"desktop_stage_profile.csv");csv::write(profile,{"first_sample_index","num_samples","sample_time_end_s","raw_read_s",
        "packet_decode_and_seed_s","frequency_estimation_and_log_s","channel3_orbit_ekf_s","worker_wall_s"});
    double available_base=0;auto block_start=Clock::now();
    leo::LiveRadioPipeline pipeline(rate,center,out/"archived_settings.ini",argv[3],out,[&]{return available_base+seconds(block_start);});
    pipeline.setModel(model);vector<unsigned char> bytes(262144);uint64_t first=0;size_t blocks=0;
    double packet_sum=0,frequency_sum=0,nav_sum=0,read_sum=0,worker_sum=0,packet_max=0,frequency_max=0;
    const auto all_start=Clock::now();
    while(true){
        const auto read_start=Clock::now();raw.read(reinterpret_cast<char*>(bytes.data()),bytes.size());const double read=seconds(read_start);
        const auto count=static_cast<size_t>(raw.gcount());if(raw.bad())throw runtime_error("Raw IQ read failed");if(!count)break;
        if(count%2)throw runtime_error("Odd raw IQ byte count");
        const size_t samples=count/2;available_base=(first+samples)/rate;block_start=Clock::now();
        pipeline.push(first,bytes.data(),samples);const double wall=seconds(block_start);const auto stages=pipeline.lastBlockTiming();
        csv::write(profile,{to_string(first),to_string(samples),csv::number(available_base),csv::number(read),
            csv::number(stages.packet_decode_and_seed_s),csv::number(stages.frequency_estimation_and_log_s),csv::number(stages.channel3_orbit_ekf_s),csv::number(wall)});
        packet_sum+=stages.packet_decode_and_seed_s;frequency_sum+=stages.frequency_estimation_and_log_s;nav_sum+=stages.channel3_orbit_ekf_s;
        read_sum+=read;worker_sum+=wall;packet_max=max(packet_max,stages.packet_decode_and_seed_s);frequency_max=max(frequency_max,stages.frequency_estimation_and_log_s);
        first+=samples;++blocks;
    }
    // The source run stopped on an overrun and did not drain pending DSP using
    // synthetic end padding. Match that behavior: flush completed outputs only.
    pipeline.flush();profile.flush();const double elapsed=seconds(all_start);
    if(first!=sdrutc::index(metadata.find("recorded_samples")->text)||first*2!=fs::file_size(input/"capture.cu8"))throw runtime_error("Raw totals mismatch");
    auto original_phase=map<string,csv::Row>{};for(const auto& row:original_frequency)if(csv::get(row,"estimator_kind")=="phase_regression")original_phase.emplace(csv::get(row,"candidate_id"),row);
    const auto replay=csv::read((out/"frequency_measurements_utc.csv").string());size_t phase_count=0;double maximum_frequency_difference=0;
    for(const auto& row:replay)if(csv::get(row,"estimator_kind")=="phase_regression"){
        const auto found=original_phase.find(csv::get(row,"candidate_id"));if(found==original_phase.end()||csv::get(row,"quality_flag")!=csv::get(found->second,"quality_flag"))throw runtime_error("Frequency-candidate reproduction mismatch");
        if(csv::get(row,"measurement_utc_ns")!=csv::get(found->second,"measurement_utc_ns"))throw runtime_error("Sample UTC changed");
        maximum_frequency_difference=max(maximum_frequency_difference,abs(csv::numeric(row,"measured_frequency_hz")-csv::numeric(found->second,"measured_frequency_hz")));++phase_count;
    }
    if(phase_count!=original_phase.size()||maximum_frequency_difference>.05)throw runtime_error("Frequency replay discrepancy");
    const auto packets=csv::read((out/"decoded_ira_review.csv").string());const auto original_packets=csv::read((input/"decoded_ira_review.csv").string());
    if(packets.size()!=original_packets.size())throw runtime_error("IRA count changed");
    for(size_t i=0;i<packets.size();++i)for(const string key:{"satellite_id","spot_beam_id","position_type","x_units_4km","y_units_4km","z_units_4km"})
        if(csv::get(packets[i],key)!=csv::get(original_packets[i],key))throw runtime_error("IRA payload changed");
    ofstream summary(out/"desktop_benchmark.txt");summary<<setprecision(17)
        <<"HOST DESKTOP WORKLOAD REPLAY; THESE ARE NOT PI CPU TIMINGS\n"
        <<"Same saved raw IQ, configured sample rate/center, archived filter settings and dated TLE snapshot.\n"
        <<"Availability uses block-end reception time plus replay processing time; original Pi scheduling is not reproduced.\n"
        <<"No synthetic end padding; same un-drained prefix as the failed source capture.\n"
        <<"samples="<<first<<"\nblocks="<<blocks<<"\nrecorded_seconds="<<first/rate<<"\nreplay_wall_seconds="<<elapsed
        <<"\npacket_stage_seconds="<<packet_sum<<"\nfrequency_stage_seconds="<<frequency_sum<<"\nnavigation_stage_seconds="<<nav_sum
        <<"\nraw_read_seconds="<<read_sum<<"\nworker_sum_seconds="<<worker_sum<<"\nmaximum_packet_block_seconds="<<packet_max<<"\nmaximum_frequency_block_seconds="<<frequency_max
        <<"\nfrequency_share_of_three_stages="<<frequency_sum/(packet_sum+frequency_sum+nav_sum)
        <<"\nphase_rows_reproduced="<<phase_count<<"\nmaximum_phase_RF_difference_hz="<<maximum_frequency_difference
        <<"\nIRA_payloads_reproduced="<<packets.size()<<"\nEKF_updates="<<pipeline.accepted()<<'\n';
    summary.flush();if(!summary||!profile)throw runtime_error("Output write failed");
    cout<<"Host replay wall="<<elapsed<<"s packet="<<packet_sum<<"s frequency="<<frequency_sum<<"s navigation="<<nav_sum
        <<"s; phase rows="<<phase_count<<" max RF difference="<<maximum_frequency_difference<<"Hz; IRA payloads="<<packets.size()<<'\n';return 0;
}catch(const exception& e){cerr<<"Saved-IQ profile failed: "<<e.what()<<'\n';return 1;}}
