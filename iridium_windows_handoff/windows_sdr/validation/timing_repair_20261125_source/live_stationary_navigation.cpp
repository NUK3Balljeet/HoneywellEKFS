// Windows/Linux live stationary experiment: USB IQ -> IRA identity + precise
// Channel 3 frequency -> same-UTC SGP4 state -> existing stationary ESKF.
// Acquisition only copies into a bounded queue. One worker owns all DSP/files.
#include "LiveStationary.h"
#include "LiveIqQueue.h"
#include "StationarySettings.h"
#include <atomic>
#include <chrono>
#include <thread>
#include <csignal>
#include <cstdio>
#include <ctime>
#include <cstdlib>
#include <iostream>
#include <rtl-sdr.h>
#include "LivePlatform.h"
#include "OfflineHostUtc.h"
#include "SampleClockMonitor.h"
using namespace std;
using namespace leo;
namespace fs=std::filesystem;
namespace {
volatile sig_atomic_t interrupted=0;
void stopSignal(int){interrupted=1;}
bool stopRequested(){return interrupted||liveplatform::consoleInterrupted();}
struct Device {rtlsdr_dev_t* pointer=nullptr;~Device(){if(pointer)rtlsdr_close(pointer);}};
struct Capture {
    rtlsdr_dev_t* device=nullptr;
    LiveIqQueue queue;
    uint64_t received=0,target=0;
    atomic<bool> done{false};
    explicit Capture(size_t capacity):queue(capacity){}
};
void callback(unsigned char* bytes,uint32_t length,void* context){
    auto& c=*static_cast<Capture*>(context);
    try{
        if(stopRequested()||c.done){rtlsdr_cancel_async(c.device);return;}
        if(length%2)throw runtime_error("Odd IQ byte count: acquisition discontinuity");
        const size_t count=static_cast<size_t>(min<uint64_t>(length/2,c.target-c.received));
        LiveIqBlock block;block.first=c.received;block.received_samples=length/2;
        block.utc_enter_ns=liveplatform::utcNs();block.mono_enter_ns=liveplatform::monotonicNs();
        block.bytes.assign(bytes,bytes+count*2);
        // This is the sole acquisition index. Neither DSP branch invents one.
        c.received+=count;
        if(!c.queue.push(move(block))||c.received==c.target){c.done=true;rtlsdr_cancel_async(c.device);}
    }catch(const exception& e){c.queue.fail(e.what());c.done=true;rtlsdr_cancel_async(c.device);}
}
}
int main(int argc,char** argv){
    try{
        if(argc==2&&string(argv[1])=="--help"){
            cout<<"live_stationary_navigation --config stationary_no_imu.ini --tle-dir FOLDER --output NEW_FOLDER\n"
                <<"  [--seconds 1200 --sample-rate 2048000 --frequency 1626250000 --gain 40.2]\n"
                <<"  [--queue-blocks 16 --max-lag-seconds 2 --max-difference-hz 20 --save-iq 1]\n"
                <<"  [--device-index 0 --allow-unverified-host-utc 0]\n"
                <<"  [--max-sample-clock-disagreement-seconds 0.1]\n"
                <<"Windows requires explicit --allow-unverified-host-utc 1 for provisional host timing.\n";return 0;
        }
        map<string,string> args={{"--seconds","1200"},{"--sample-rate","2048000"},{"--frequency","1626250000"},
            {"--gain","40.2"},{"--queue-blocks","16"},{"--max-lag-seconds","2"},{"--max-difference-hz","20"},{"--save-iq","1"},
            {"--device-index","0"},{"--allow-unverified-host-utc","0"},{"--max-sample-clock-disagreement-seconds","0.1"}};
        set<string> seen;
        for(int i=1;i<argc;i+=2){
            if(i+1>=argc)throw invalid_argument("Expected option/value pairs; use --help");
            const string key=argv[i];
            if((!args.count(key)&&key!="--config"&&key!="--tle-dir"&&key!="--output")||!seen.insert(key).second)
                throw invalid_argument("Unknown/duplicate option: "+key);
            args[key]=argv[i+1];
        }
        for(const string key:{"--config","--tle-dir","--output"})if(!args.count(key))throw invalid_argument("Missing "+key);
        auto value=[&](const string& key){return stationary::numeric(args.at(key),key);};
        const double rate=value("--sample-rate"),center=value("--frequency"),gain=value("--gain"),seconds=value("--seconds"),lag=value("--max-lag-seconds"),bound=value("--queue-blocks");
        if(rate<100000||rate>3200000||floor(rate)!=rate||center<=0||center>UINT32_MAX||floor(center)!=center||gain<0||gain>50||seconds<=0||seconds>86400||lag<=0||lag>30||bound<1||bound>1024||floor(bound)!=bound)
            throw invalid_argument("Invalid capture/queue/lag settings");
        if(args.at("--save-iq")!="0"&&args.at("--save-iq")!="1")throw invalid_argument("--save-iq expects 0 or 1");
        if(args.at("--allow-unverified-host-utc")!="0"&&args.at("--allow-unverified-host-utc")!="1")throw invalid_argument("--allow-unverified-host-utc expects 0 or 1");
        const double clock_budget=value("--max-sample-clock-disagreement-seconds");
        if(clock_budget<.001||clock_budget>2)throw invalid_argument("Sample-clock disagreement budget must be 0.001..2 seconds");
        const double device_index=value("--device-index");
        if(device_index<0||device_index>UINT32_MAX||floor(device_index)!=device_index)throw invalid_argument("Invalid --device-index");
        const auto index=static_cast<uint32_t>(device_index);
        if(liveplatform::Windows)if(const char* diagnostic=getenv("IRIDIUM_DIAGNOSTIC_DISABLE_WINUSB_RAW_IO"))
            if(string(diagnostic)=="1")throw runtime_error("WinUSB serial-mode diagnostic override is forbidden for navigation; use the counter diagnostic only");
        const fs::path out=args.at("--output");if(fs::exists(out))throw invalid_argument("Output already exists; choose a new folder");
        const auto before_report=liveplatform::clockReport(args.at("--allow-unverified-host-utc")=="1");
        const auto devices=rtlsdr_get_device_count();
        if(devices>1&&!seen.count("--device-index"))throw runtime_error("Multiple RTL-SDRs: explicitly select --device-index");
        Device device;if(index>=devices||rtlsdr_open(&device.pointer,index))throw runtime_error("Cannot open real RTL-SDR device "+to_string(index));
        if(rtlsdr_set_sample_rate(device.pointer,static_cast<uint32_t>(rate))||rtlsdr_set_center_freq(device.pointer,static_cast<uint32_t>(center))||
           rtlsdr_set_tuner_gain_mode(device.pointer,1)||rtlsdr_set_tuner_gain(device.pointer,static_cast<int>(lround(gain*10))))
            throw runtime_error("RTL-SDR configuration failed");
        if(rtlsdr_get_sample_rate(device.pointer)!=static_cast<uint32_t>(rate))throw runtime_error("Driver sample rate differs from requested rate");
        fs::create_directories(out);
        Capture capture(static_cast<size_t>(bound));capture.device=device.pointer;capture.target=static_cast<uint64_t>(ceil(seconds*rate));
        optional<sdrutc::Model> model;
        int64_t utc_before=0,mono_before=0;
        // All plans, decoder buffers, TLE parsing and settings validation finish
        // before measuring startup latency or starting USB acquisition.
        LiveRadioPipeline pipeline(rate,center,args.at("--config"),args.at("--tle-dir"),out,[&]{
            if(!model)throw logic_error("No live UTC model");
            return static_cast<double>((static_cast<long double>(utc_before-model->anchor_ns)+liveplatform::monotonicNs()-mono_before)/1e9L);
        },value("--max-difference-hz"));
        ofstream iq;if(args.at("--save-iq")=="1")iq.open(out/"capture.cu8",ios::binary);
        ofstream blocks(out/"capture.blocks.csv"),health(out/"live_status.csv"),log(out/"capture.log"),profile(out/"processing_profile.csv"),sample_clock(out/"capture.sample_clock.csv");
        if((args.at("--save-iq")=="1"&&!iq)||!blocks||!health||!log||!profile||!sample_clock)throw runtime_error("Cannot create capture outputs");
        csv::write(sample_clock,{"first_sample_index","received_samples","callback_monotonic_ns","host_elapsed_s","nominal_elapsed_s","delivery_excess_s","persistent_disagreement_s","engineering_budget_s","status"});
        SampleClockMonitor clock_monitor(rate,clock_budget);
        csv::write(blocks,{"block","first_sample_index","num_samples","callback_enter_utc_ns","callback_enter_monotonic_raw_ns"});
        csv::write(health,{"received_time_s","processing_lag_s","queue_blocks","last_doppler_age_s","status"});
        csv::write(profile,{"first_sample_index","num_samples","sample_time_end_s","queue_blocks_at_start","queue_wait_s","raw_and_block_write_s",
            "packet_decode_and_seed_s","frequency_estimation_and_log_s","channel3_orbit_ekf_s","status_and_flush_s","worker_elapsed_s","completion_lag_s","outcome"});
        log<<"Device="<<rtlsdr_get_device_name(index)<<"\ndevice_index="<<index<<'\n'
            <<(liveplatform::Windows?"windows_time_before:\n":"chrony_before:\n")<<before_report;
        log<<"clock_apis="<<liveplatform::clockDescription<<"\nallow_unverified_host_utc="<<args.at("--allow-unverified-host-utc")<<'\n';
        if(liveplatform::Windows){
            ofstream assumptions(out/"acquisition_assumptions.txt");
            assumptions<<"Real USB RTL-SDR acquisition. Software sample UTC is PROVISIONAL.\n"
                <<"Host UTC error bound UNKNOWN; w32tm output is diagnostic, not calibration.\n"
                <<"The navigation configuration assumes exact input UTC for this experiment only.\n"
                <<"FILETIME 100ns ticks converted from 1601 epoch to Unix ns. QPC scaled to ns.\n"
                <<"callback_enter_monotonic_raw_ns retains its legacy name; on Windows it contains QPC ns.\n"
                <<"No ADC hardware counter, PPS calibration, or proven USB continuity.\n";
            if(!assumptions)throw runtime_error("Cannot write acquisition assumptions");
        }
        log<<setprecision(17)<<"sample_rate="<<rate<<"\ncenter_frequency="<<center<<"\ngain_db="<<gain<<"\nsample_continuity_proven=false\n";
        log<<"queue_blocks="<<bound<<"\nmax_lag_seconds="<<lag<<"\nsave_iq="<<args.at("--save-iq")
            <<"\nmax_difference_hz="<<value("--max-difference-hz")<<"\nprofile=processing_profile.csv (wall durations, not CPU-only)\n";
        log<<"sample_clock_engineering_budget_s="<<clock_budget<<"\nsample_clock_policy=5s_startup_settling_then_5s_delivery_lower_envelope;no_timestamp_correction;not_calibrated_ADC_time\n";
        [[maybe_unused]] liveplatform::CaptureActivity capture_activity;
        if(liveplatform::Windows)log<<"windows_capture_activity=system_awake;acquisition_thread_above_normal;session_scoped\n";
        liveplatform::installConsoleHandler();
        if(!liveplatform::Windows)signal(SIGINT,stopSignal);
        signal(SIGTERM,stopSignal);
        uint64_t processed=0,stored=0,block_number=0;
        double maximum_lag=0;
        cout<<"Live stationary experiment. KEEP THE ANTENNA FIXED. Waiting for IRA identity and Channel 3 Doppler.\n"<<flush;
        optional<liveplatform::OfflineHostUtc> offline_host;
        if(liveplatform::Windows){
            const auto before=liveplatform::monotonicNs(),utc=liveplatform::utcNs(),after=liveplatform::monotonicNs();
            offline_host=liveplatform::OfflineHostUtc::bracketed(utc,before,after);
            utc_before=offline_host->utc_ns;mono_before=offline_host->monotonic_ns;
        }else{utc_before=liveplatform::utcNs();mono_before=liveplatform::monotonicNs();}
        // Reset the USB FIFO after all potentially slow DSP initialization.
        // The earliest software startup bound precedes this reset, not a later
        // read_async call that could already find buffered pre-anchor samples.
        if(rtlsdr_reset_buffer(device.pointer))throw runtime_error("RTL-SDR startup buffer reset failed");
        log<<"startup_bound_before_fifo_reset_utc_ns="<<utc_before
            <<"\nstartup_bound_before_fifo_reset_monotonic_ns="<<mono_before<<'\n';log.flush();
        auto write_host_clock=[&](optional<int64_t> end_mono){
            if(!offline_host)return;
            ofstream json(out/"capture.host_clock.json");
            json<<"{\n  \"mode\": \"startup_UTC_plus_monotonic_offline_holdover\",\n"
                <<"  \"host_utc_anchor_ns\": "<<offline_host->utc_ns<<",\n"
                <<"  \"monotonic_anchor_ns\": "<<offline_host->monotonic_ns<<",\n"
                <<"  \"clock_read_bracket_ns\": "<<offline_host->read_bracket_ns<<",\n"
                <<"  \"initial_host_utc_error_bound_ns\": null,\n  \"host_holdover_rate_bound_ppm\": null,\n"
                <<"  \"absolute_time_accuracy_verified\": false,\n  \"holdover_error_bound_ns\": null,\n"
                <<"  \"internet_required_during_capture\": false,\n"
                <<"  \"uncertainty_status\": \"UNKNOWN_PENDING_INDEPENDENT_CHARACTERIZATION\",\n"
                <<"  \"holdover_elapsed_s\": "<<(end_mono?csv::number((*end_mono-offline_host->monotonic_ns)/1e9):"null")<<"\n}\n";
            json.close();if(!json)throw runtime_error("Cannot write offline host-clock evidence");
        };
        write_host_clock(nullopt);
        thread worker([&]{
            try{
                LiveIqBlock block;double last_report=-1;
                while(capture.queue.pop(block)){
                    const auto worker_start=chrono::steady_clock::now();
                    const auto queue_at_start=capture.queue.depth();
                    const double queue_wait=(liveplatform::monotonicNs()-block.mono_enter_ns)/1e9;
                    double raw_write=0,status_flush=0;
                    bool pipeline_entered=false;
                    auto write_profile=[&](const string& outcome){
                        const auto stages=pipeline_entered?pipeline.lastBlockTiming():LiveBlockTiming{};
                        const double worker_s=chrono::duration<double>(chrono::steady_clock::now()-worker_start).count();
                        const double completion=(liveplatform::monotonicNs()-block.mono_enter_ns)/1e9;
                        csv::write(profile,{to_string(block.first),to_string(block.bytes.size()/2),csv::number((block.first+block.bytes.size()/2)/rate),
                            to_string(queue_at_start),csv::number(queue_wait),csv::number(raw_write),csv::number(stages.packet_decode_and_seed_s),
                            csv::number(stages.frequency_estimation_and_log_s),csv::number(stages.channel3_orbit_ekf_s),csv::number(status_flush),
                            csv::number(worker_s),csv::number(completion),outcome});
                        if(outcome!="OK"){
                            profile.flush();
                            cerr<<"BLOCK PROFILE first_sample="<<block.first<<" queue_wait_ms="<<queue_wait*1000
                                <<" raw_write_ms="<<raw_write*1000<<" packet_ms="<<stages.packet_decode_and_seed_s*1000
                                <<" frequency_ms="<<stages.frequency_estimation_and_log_s*1000
                                <<" navigation_ms="<<stages.channel3_orbit_ekf_s*1000<<" status_flush_ms="<<status_flush*1000<<'\n';
                        }
                        if(!profile)throw runtime_error("Processing profile write failed");
                    };
                    try{
                    if(block.first!=processed)throw runtime_error("Live acquisition sample discontinuity");
                    const double start_lag=(liveplatform::monotonicNs()-block.mono_enter_ns)/1e9;
                    if(start_lag>lag)throw runtime_error("NOT_REALTIME: processing queue exceeds maximum lag");
                    const auto raw_start=chrono::steady_clock::now();
                    if(iq.is_open())iq.write(reinterpret_cast<const char*>(block.bytes.data()),static_cast<streamsize>(block.bytes.size()));
                    csv::write(blocks,{to_string(block_number++),to_string(block.first),to_string(block.bytes.size()/2),to_string(block.utc_enter_ns),to_string(block.mono_enter_ns)});
                    raw_write=chrono::duration<double>(chrono::steady_clock::now()-raw_start).count();
                    if((iq.is_open()&&!iq)||!blocks)throw runtime_error("Live IQ/timing write failed");
                    stored+=block.bytes.size()/2;
                    if(!model){
                        // Retain the first IQ/timing evidence even if the anchor
                        // consistency check rejects it. Never repair it by clamping.
                        log<<"first_callback_utc_ns="<<block.utc_enter_ns<<"\nfirst_callback_monotonic_ns="<<block.mono_enter_ns
                            <<"\nfirst_callback_received_samples="<<block.received_samples<<'\n';log.flush();
                        if(liveplatform::Windows){
                            model=sdrutc::startupModel(out.filename().string(),utc_before,offline_host->at(block.mono_enter_ns),block.received_samples,rate,optional<long double>{});
                            model->quality+=";HOST_UTC_HELD_FROM_STARTUP_MONOTONIC;HOST_HOLDOVER_BOUND_UNKNOWN";
                        }
                        else model=sdrutc::startupModel(out.filename().string(),utc_before,block.utc_enter_ns,block.received_samples,rate,before_report);
                        model->source=(out/"capture.utc_model.json").string();pipeline.setModel(*model);
                        ofstream json(out/"capture.utc_model.json");sdrutc::writeModel(json,*model);if(!json)throw runtime_error("Cannot write UTC model");
                        cout<<"Provisional software sample-zero UTC="<<sdrutc::iso(model->anchor_ns)<<" (not hardware calibrated)\n";
                    }
                    const auto clock=clock_monitor.observe(block.first+block.received_samples,block.mono_enter_ns);
                    csv::write(sample_clock,{to_string(block.first),to_string(block.received_samples),to_string(block.mono_enter_ns),
                        csv::number(clock.host_elapsed_s),csv::number(clock.nominal_elapsed_s),csv::number(clock.delivery_excess_s),
                        csv::number(clock.persistent_disagreement_s),csv::number(clock_budget),
                        !clock.ready?"WARMUP":clock.consistent?"DELIVERY_CONSISTENT_NOT_ADC_VERIFIED":"SAMPLE_CLOCK_DISAGREEMENT"});
                    if(!clock.consistent){sample_clock.flush();throw runtime_error("SAMPLE_CLOCK_DISAGREEMENT: persistent host-delivery versus sample-time discrepancy exceeds "+csv::number(clock_budget)+" s; IQ retained, navigation stopped; no UTC repair inferred");}
                    pipeline_entered=true;
                    pipeline.push(block.first,block.bytes.data(),block.bytes.size()/2);processed+=block.bytes.size()/2;
                    const double elapsed=(liveplatform::monotonicNs()-block.mono_enter_ns)/1e9;
                    maximum_lag=max(maximum_lag,elapsed);
                    if(elapsed>lag)throw runtime_error("NOT_REALTIME: DSP block completion exceeds maximum lag");
                    const double time=processed/rate;
                    if(time-last_report>=1){
                        const auto report_start=chrono::steady_clock::now();
                        const auto last=pipeline.estimateTime();
                        const double available=static_cast<double>((static_cast<long double>(utc_before-model->anchor_ns)+liveplatform::monotonicNs()-mono_before)/1e9L);
                        const string age=last?csv::number(available-*last):"";
                        csv::write(health,{csv::number(time),csv::number(elapsed),to_string(capture.queue.depth()),age,pipeline.status()});
                        cout<<"LIVE t="<<fixed<<setprecision(2)<<time<<"s processing_lag="<<elapsed<<"s queue="<<capture.queue.depth()
                            <<" last_Doppler_age_s="<<(age.empty()?"none":age)<<' '<<pipeline.status()<<'\n'<<defaultfloat<<flush;
                        pipeline.flush();
                        blocks.flush();health.flush();profile.flush();sample_clock.flush();last_report=time;
                        status_flush=chrono::duration<double>(chrono::steady_clock::now()-report_start).count();
                    }
                    if((iq.is_open()&&!iq)||!blocks||!health)throw runtime_error("Live recording write failed");
                    write_profile("OK");
                    }catch(const exception& e){
                        // A secondary profile IO failure must not hide the
                        // acquisition/DSP error that caused the stop.
                        try{write_profile(e.what());}catch(const exception& logging){cerr<<"Profile logging also failed: "<<logging.what()<<'\n';}
                        throw;
                    }
                }
                if(capture.queue.failure().empty())pipeline.finish();
                profile.flush();if(!profile)throw runtime_error("Processing profile flush failed");
            }catch(const exception& e){capture.queue.fail(e.what());capture.done=true;rtlsdr_cancel_async(capture.device);}
        });
        // A stop must also cancel when the USB stream stops delivering callbacks.
        jthread cancellation([&](stop_token stop){
            while(!stop.stop_requested()) {
                if(stopRequested()||capture.done)rtlsdr_cancel_async(device.pointer);
                this_thread::sleep_for(chrono::milliseconds(20));
            }
        });
        const int result=rtlsdr_read_async(device.pointer,callback,&capture,15,262144);
        capture.done=true;capture.queue.close();worker.join();
        cancellation.request_stop();cancellation.join();
        const auto utc_after=liveplatform::utcNs(),mono_after=liveplatform::monotonicNs();
        write_host_clock(mono_after);
        if(model){
            model->recorded_samples=stored;
            if(!capture.queue.failure().empty()||result)model->quality+=";CAPTURE_FAILURE_OR_DISCONTINUITY";
            if(abs(static_cast<long double>(utc_after-utc_before)-(mono_after-mono_before))>1000000)model->quality+=";HOST_CLOCK_STEP_OR_SLEW_SUSPECT";
            ofstream json(out/"capture.utc_model.json");sdrutc::writeModel(json,*model);if(!json)throw runtime_error("Cannot finish UTC model");
        }
        log<<"processed_samples="<<processed<<"\nstored_samples="<<stored<<"\nreceived_samples="<<capture.received<<"\nmax_processing_lag_s="<<maximum_lag
            <<"\nasync_result="<<result<<"\ninterrupted="<<stopRequested()<<"\nerror="<<capture.queue.failure()<<"\n";
        log<<"sample_clock_monitor_ready="<<clock_monitor.last().ready<<"\nsample_clock_persistent_disagreement_s="<<clock_monitor.last().persistent_disagreement_s<<'\n';
        log.flush();if(iq.is_open())iq.flush();blocks.flush();health.flush();profile.flush();sample_clock.flush();
        ofstream metadata(out/"capture.metadata.json");
        metadata<<setprecision(17)<<"{\"center_frequency_hz\":"<<center<<",\"nominal_sample_rate_sps\":"<<rate
            <<",\"gain_db\":"<<gain<<",\"iq_format\":\"unsigned 8-bit interleaved IQ\",\"requested_samples\":"<<capture.target
            <<",\"recorded_samples\":"<<stored<<",\"recorded_bytes\":"<<(iq.is_open()?stored*2:0)<<",\"processed_samples\":"<<processed
            <<",\"raw_iq_saved\":"<<(iq.is_open()?"true":"false")<<",\"utc_anchor_ns\":"<<(model?to_string(model->anchor_ns):"null")
            <<",\"queue_blocks\":"<<bound<<",\"max_lag_seconds\":"<<lag<<",\"max_difference_hz\":"<<value("--max-difference-hz")
            <<",\"sample_clock_engineering_budget_s\":"<<clock_budget<<",\"sample_clock_monitor_ready\":"<<(clock_monitor.last().ready?"true":"false")
            <<",\"sample_clock_monitor_consistent\":"<<(clock_monitor.last().consistent?"true":"false")<<",\"sample_continuity_proven\":false}\n";
        metadata.close();if(!metadata||!log||!blocks||!health||!profile||!sample_clock||(iq.is_open()&&!iq))throw runtime_error("Final recording output write failed");
        cout<<pipeline.status()<<"\nOutput="<<fs::absolute(out).string()<<'\n';
        if(!capture.queue.failure().empty())throw runtime_error(capture.queue.failure());
        if(result)throw runtime_error("RTL-SDR async acquisition failed");
        if(!stopRequested()&&processed!=capture.target)throw runtime_error("Incomplete capture");
        if(!pipeline.accepted())throw runtime_error("No Doppler accepted: no position estimate was obtained");
        return 0;
    }catch(const exception& e){cerr<<"Live stationary test failed: "<<e.what()<<'\n';return 1;}
}
