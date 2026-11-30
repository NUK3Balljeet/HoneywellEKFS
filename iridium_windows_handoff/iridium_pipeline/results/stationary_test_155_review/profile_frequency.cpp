// Host-only breakdown of the same saved IQ's frequency-scanner workload.
// Calls the existing scanner/analyze functions; no production source changes.
#include "frequency_timing.hpp"
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
using namespace std;
using namespace precise;
using namespace precise_stream;
namespace fs=std::filesystem;
using Clock=chrono::steady_clock;
int main(int argc,char** argv){try{
    if(argc!=3)throw runtime_error("profile_frequency INPUT_FOLDER NEW_REPORT");
    const fs::path input=argv[1],report=argv[2];if(fs::exists(report))throw runtime_error("Report exists");
    auto c=frequency_timing::liveConfig(2024000,1626250000);ToneEstimator estimator(c);
    map<uint64_t,csv::Row> expected;for(const auto& r:csv::read((input/"frequency_measurements_utc.csv").string()))
        if(csv::get(r,"estimator_kind")=="phase_regression")expected.emplace(sdrutc::index(csv::get(r,"candidate_id")),r);
    double analysis_s=0,maximum_frequency_difference=0;size_t candidates=0,phase_rows=0;
    struct Key{uint64_t onset,id;double frequency;};vector<Key> recent;
    Scanner scanner(c,[&](const Candidate& candidate,const vector<Complex>& raw,const string& early){
        const auto start=Clock::now();Analysis a;if(early.empty())a=analyze(raw,candidate,estimator,c);else a.reason=early;
        analysis_s+=chrono::duration<double>(Clock::now()-start).count();++candidates;
        recent.erase(remove_if(recent.begin(),recent.end(),[&](const Key& k){return candidate.trigger>k.onset&&candidate.trigger-k.onset>c.sample_rate*.04;}),recent.end());
        if(a.accepted)for(const auto& k:recent)if(abs(static_cast<double>(a.onset)-k.onset)<c.sample_rate*.001&&abs(a.tone.fft_offset_hz-k.frequency)<100){
            a.accepted=false;a.reason="duplicate_of_candidate_"+to_string(k.id);break;}
        if(a.accepted)recent.push_back({a.onset,candidate.id,a.tone.fft_offset_hz});
        if(a.tone.phase_valid){const auto found=expected.find(candidate.id);if(found==expected.end()||a.reason!=csv::get(found->second,"quality_flag"))throw runtime_error("Phase candidate/quality changed");
            maximum_frequency_difference=max(maximum_frequency_difference,abs(c.center_hz+a.tone.phase_offset_hz-csv::numeric(found->second,"measured_frequency_hz")));++phase_rows;}
    });
    ifstream raw(input/"capture.cu8",ios::binary);vector<unsigned char> bytes(262144);vector<Complex> iq(131072);uint64_t first=0;
    double scan_s=0,decode_s=0;
    while(raw.read(reinterpret_cast<char*>(bytes.data()),bytes.size())||raw.gcount()){
        const size_t count=static_cast<size_t>(raw.gcount())/2;auto start=Clock::now();
        for(size_t i=0;i<count;++i)iq[i]={decodeByte(bytes[2*i],true),decodeByte(bytes[2*i+1],true)};
        decode_s+=chrono::duration<double>(Clock::now()-start).count();start=Clock::now();scanner.pushIndexed(first,iq.data(),count);
        scan_s+=chrono::duration<double>(Clock::now()-start).count();first+=count;
    }
    if(phase_rows!=expected.size()||maximum_frequency_difference>.05)throw runtime_error("Frequency reproduction mismatch");
    ofstream out(report);out<<setprecision(17)<<"HOST DESKTOP ONLY; NOT PI TIMINGS\n"
        <<"Same scanner and candidate analysis; this breakdown omits frequency-audit CSV formatting/writes.\n"
        <<"scanner_seconds="<<scan_s<<"\ncandidate_analysis_seconds="<<analysis_s
        <<"\nscanner_outside_candidate_analysis_seconds="<<scan_s-analysis_s
        <<"\nu8_conversion_seconds="<<decode_s<<"\ncandidate_count="<<candidates<<"\nphase_rows_reproduced="<<phase_rows
        <<"\nmaximum_phase_RF_difference_hz="<<maximum_frequency_difference<<'\n';out.flush();if(!out)throw runtime_error("Cannot write report");
    cout<<"Host scanner="<<scan_s<<"s analyze="<<analysis_s<<"s outside analyze="<<scan_s-analysis_s<<"s; reproduced "<<phase_rows<<" phase rows\n";return 0;
}catch(const exception& e){cerr<<"Frequency profile failed: "<<e.what()<<'\n';return 1;}}
