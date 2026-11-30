// Real USB transport diagnostic using the RTL2832 byte-counter test mode.
// Counter bytes are NOT antenna IQ. No processing/EKF changes or EEPROM writes.
#include <rtl-sdr.h>
#include "LivePlatform.h"
#include "csv.hpp"
#include "LiveIqQueue.h"
#include "frequency_timing.hpp"
#include "packet_stream.hpp"
#include <atomic>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <thread>
using namespace std;
namespace fs=std::filesystem;
namespace platform=leo::liveplatform;
struct CounterAudit {
    bool initialized=false;
    unsigned char expected=0;
    uint64_t bytes=0,mismatches=0,modular_jumps=0;
    void consume(const unsigned char* data,size_t size){
        if(!initialized&&size){expected=data[0];initialized=true;}
        for(size_t i=0;i<size;++i){
            if(data[i]!=expected){++mismatches;modular_jumps+=static_cast<unsigned char>(data[i]-expected);}
            expected=static_cast<unsigned char>(data[i]+1);
        }
        bytes+=size;
    }
};
struct Device {
    rtlsdr_dev_t* pointer=nullptr;
    bool test_mode=false;
    ~Device(){if(pointer){if(test_mode)rtlsdr_set_testmode(pointer,0);rtlsdr_close(pointer);}}
};
struct Capture {
    rtlsdr_dev_t* device=nullptr;
    CounterAudit counter;
    ofstream blocks;
    leo::LiveIqQueue queue{32};
    atomic<bool> done{false},stalled{false};
    atomic<int64_t> last_callback{0};
    int64_t before=0,first=0,last=0;
    uint64_t block_count=0,first_total=0;
    string error;
    unsigned callback_delay_us=0;
    bool rf_input=false;
    // Bounded online least squares, after five host-seconds of warm-up.
    uint64_t fit_count=0;
    long double mean_x=0,mean_y=0,sxx=0,sxy=0;
};
// Replay is workload only. Counter bytes NEVER go into radio/navigation DSP,
// and replay output NEVER receives live UTC or satellite/navigation identity.
struct ReplayLoad {
    ifstream input;
    ofstream frequencies,raw_counter;
    PacketStream packets;
    frequency_timing::Live scanner;
    vector<unsigned char> iq;
    uint64_t first=0;
    ReplayLoad(const fs::path& source,const fs::path& out,double rate,bool rf):input(source,ios::binary),
        frequencies(out/"REPLAY_frequency_without_UTC.csv"),raw_counter(out/(rf?"USB_RF_acquisition_only.cu8":"USB_counter_NOT_RF.bin"),ios::binary),
        packets(out,rate,1626250000,{}),scanner(frequency_timing::liveConfig(rate,1626250000),frequencies) {
        if(!input||!frequencies||!raw_counter)throw runtime_error("Cannot initialize explicit replay workload");
        ofstream label(out/"REPLAY_WORKLOAD_ONLY.txt");
        label<<"NOT A LIVE RF OR NAVIGATION RESULT. No reception UTC assigned to replay.\n"
            <<"Archived source="<<fs::absolute(source).string()<<"\nUSB source="<<(rf?"real antenna IQ, acquisition timing diagnostic only":"real USB byte counter, not RF")<<'\n';
    }
    void push(const vector<unsigned char>& counter){
        raw_counter.write(reinterpret_cast<const char*>(counter.data()),counter.size());
        iq.resize(counter.size());input.read(reinterpret_cast<char*>(iq.data()),iq.size());
        if(static_cast<size_t>(input.gcount())!=iq.size())throw runtime_error("Replay load exhausted: choose a longer archived IQ file");
        packets.push(first,iq.data(),iq.size()/2);scanner.push(first,iq.data(),iq.size()/2);first+=iq.size()/2;
        if(!raw_counter)throw runtime_error("Counter workload raw write failed");
    }
    void finish(){packets.finish();scanner.finish();frequencies.flush();raw_counter.flush();
        if(!frequencies||!raw_counter)throw runtime_error("Replay workload flush failed");}
};
void callback(unsigned char* data,uint32_t length,void* context){
    auto& c=*static_cast<Capture*>(context);
    try{
        if(c.done||platform::consoleInterrupted()){rtlsdr_cancel_async(c.device);return;}
        if(!length||length%2)throw runtime_error("Invalid/odd callback byte count");
        const auto utc=platform::utcNs(),mono=platform::monotonicNs();c.last_callback=mono;
        leo::LiveIqBlock block;block.first=c.block_count++;block.utc_enter_ns=utc;block.mono_enter_ns=mono;
        block.bytes.assign(data,data+length);
        if(!c.queue.push(move(block))){c.done=true;rtlsdr_cancel_async(c.device);}
        if(c.callback_delay_us)this_thread::sleep_for(chrono::microseconds(c.callback_delay_us));
    }catch(const exception& e){c.queue.fail(e.what());c.done=true;rtlsdr_cancel_async(c.device);}
}
void consume(Capture& c,const leo::LiveIqBlock& block){
        const auto length=block.bytes.size();const auto utc=block.utc_enter_ns,mono=block.mono_enter_ns;
        const auto old_mismatch=c.counter.mismatches,old_jumps=c.counter.modular_jumps;
        if(c.rf_input)c.counter.bytes+=length;else c.counter.consume(block.bytes.data(),length);
        if(!block.first){c.first=mono;c.first_total=c.counter.bytes;}
        c.last=mono;
        const long double x=(mono-c.first)/1e9L,y=c.counter.bytes/2.0L;
        if(x>=5){
            ++c.fit_count;const auto dx=x-c.mean_x;c.mean_x+=dx/c.fit_count;
            const auto dy=y-c.mean_y;c.mean_y+=dy/c.fit_count;
            c.sxx+=dx*(x-c.mean_x);c.sxy+=dx*(y-c.mean_y);
        }
        csv::write(c.blocks,{to_string(block.first),to_string(c.counter.bytes-length),to_string(length),to_string(utc),to_string(mono),
            to_string(c.counter.mismatches-old_mismatch),to_string(c.counter.modular_jumps-old_jumps)});
}
int selfTest(){
    auto check=[](bool ok){if(!ok)throw runtime_error("Counter self-test failed");};
    unsigned char good[1024];for(size_t i=0;i<sizeof(good);++i)good[i]=static_cast<unsigned char>(i);
    CounterAudit contiguous;contiguous.consume(good,317);contiguous.consume(good+317,707);check(contiguous.bytes==1024&&contiguous.mismatches==0);
    CounterAudit skipped;skipped.consume(good,100);skipped.consume(good+107,200);check(skipped.mismatches==1&&skipped.modular_jumps==7);
    CounterAudit invisible;invisible.consume(good,100);invisible.consume(good+356,200);check(invisible.mismatches==0);
    cout<<"PASS counter crosses callback boundaries, detects a 7-byte jump, and explicitly cannot detect a 256-byte-period skip\n";return 0;
}
int main(int argc,char** argv){try{
    if(argc==2&&string(argv[1])=="--self-test")return selfTest();
    if(argc!=4&&argc!=5)throw runtime_error("rtl_stream_diagnostic RATE HOST_SECONDS NEW_OUTPUT_FOLDER [ARCHIVED_IQ_FOR_LOAD_ONLY] | --self-test");
    const double requested=stod(argv[1]),seconds=stod(argv[2]);
    if(!isfinite(requested)||requested<900001||requested>3200000||floor(requested)!=requested||!isfinite(seconds)||seconds<10||seconds>1800)
        throw runtime_error("Rate must be integer 900001..3200000 and host duration 10..1800 s");
    const auto rate=static_cast<uint32_t>(requested);const fs::path out=argv[3];
    const char* rf_option=getenv("IRIDIUM_DIAGNOSTIC_RF_INPUT");const bool rf_input=rf_option&&string(rf_option)=="1";
    if(fs::exists(out))throw runtime_error("Output exists; use a new directory");
    const auto count=rtlsdr_get_device_count();if(count!=1)throw runtime_error("Expected exactly one connected real RTL-SDR; detected "+to_string(count));
    Device device;if(rtlsdr_open(&device.pointer,0))throw runtime_error("Cannot open the connected SDR; close other SDR applications");
    if(rtlsdr_set_sample_rate(device.pointer,rate)||rtlsdr_set_center_freq(device.pointer,1626250000)||
        rtlsdr_set_tuner_gain_mode(device.pointer,1)||rtlsdr_set_tuner_gain(device.pointer,400)||rtlsdr_set_testmode(device.pointer,rf_input?0:1))
        throw runtime_error("Cannot configure real RTL counter mode");
    device.test_mode=!rf_input;
    if(rtlsdr_get_sample_rate(device.pointer)!=rate)throw runtime_error("Driver rate differs from requested rate");
    fs::create_directories(out);Capture c;c.rf_input=rf_input;c.device=device.pointer;c.blocks.open(out/"counter.blocks.csv");
    csv::write(c.blocks,{"block","first_received_byte_index","received_bytes","callback_utc_ns","callback_monotonic_ns","counter_mismatches","modular_counter_jump_bytes"});
    unique_ptr<ReplayLoad> load;
    if(argc==5)load=make_unique<ReplayLoad>(fs::path(argv[4]),out,rate,rf_input);
    if(const char* delay=getenv("IRIDIUM_DIAGNOSTIC_CALLBACK_DELAY_US")){
        const auto value=stoul(delay);if(value>20000)throw runtime_error("Diagnostic callback delay must be <=20000 us");c.callback_delay_us=value;
    }
    ofstream assumptions(out/"diagnostic_assumptions.txt");
    assumptions<<(rf_input?"REAL ANTENNA IQ; DELIVERY TIMING DIAGNOSTIC; NO NAVIGATION; NO HARDWARE CONTINUITY COUNTER\n":"REAL RTL2832 USB BYTE-COUNTER MODE; NOT RF IQ AND NOT NAVIGATION\n")
        <<"Counter repeats every 256 bytes: zero mismatches cannot exclude skipped multiples of 256 bytes.\n"
        <<"Nonzero mismatches can indicate lost, corrupted or reordered bytes; modular jumps are not exact lost-byte totals.\n"
        <<"Delivered samples per host second are NOT an RF oscillator or physical ADC sample-clock calibration.\n"
        <<"No raw antenna IQ or production configuration is changed. Test mode is disabled before device close.\n";
    assumptions<<"replay_load="<<(load?"archived_IQ_DSP_and_counter_disk_writes_NOT_live_RF":"none")<<"\ncallback_artificial_delay_us="<<c.callback_delay_us<<'\n';
    assumptions.close();if(!assumptions)throw runtime_error("Cannot write diagnostic assumptions");
    platform::installConsoleHandler();platform::CaptureActivity capture_activity;
    c.before=platform::monotonicNs();c.last_callback=c.before;
    if(rtlsdr_reset_buffer(device.pointer))throw runtime_error("Cannot reset USB buffer");
    thread worker([&]{try{leo::LiveIqBlock block;while(c.queue.pop(block)){consume(c,block);if(load)load->push(block.bytes);}
        if(load)load->finish();
    }catch(const exception& e){c.queue.fail(e.what());c.done=true;rtlsdr_cancel_async(c.device);}});
    jthread cancellation([&](stop_token stop){
        while(!stop.stop_requested()){
            const auto now=platform::monotonicNs();
            if(now-c.last_callback.load()>10000000000LL){c.stalled=true;c.done=true;}
            if(now-c.before>=seconds*1e9||platform::consoleInterrupted())c.done=true;
            if(c.done)rtlsdr_cancel_async(device.pointer);
            this_thread::sleep_for(chrono::milliseconds(2));
        }
    });
    const int result=rtlsdr_read_async(device.pointer,callback,&c,15,262144);
    c.done=true;cancellation.request_stop();cancellation.join();c.queue.close();worker.join();c.error=c.queue.failure();c.blocks.close();
    const double span=(c.last-c.first)/1e9;
    const double endpoint_rate=span>0?(c.counter.bytes-c.first_total)/2.0/span:0;
    const double fit_rate=c.sxx>0?static_cast<double>(c.sxy/c.sxx):0;
    ofstream summary(out/"summary.csv");
    csv::write(summary,{"requested_rate_sps","requested_host_seconds","callbacks","received_bytes","first_to_last_callback_s","counter_mismatches","modular_counter_jump_bytes","endpoint_delivered_rate_sps","warmup_excluded_fitted_delivery_rate_sps","fitted_delivery_rate_offset_ppm","async_result","usb_stall","interrupted","error","input_mode"});
    csv::write(summary,{to_string(rate),csv::number(seconds),to_string(c.block_count),to_string(c.counter.bytes),csv::number(span),rf_input?"":to_string(c.counter.mismatches),rf_input?"":to_string(c.counter.modular_jumps),csv::number(endpoint_rate),csv::number(fit_rate),csv::number(fit_rate?(fit_rate/rate-1)*1e6:0),to_string(result),c.stalled?"1":"0",platform::consoleInterrupted()?"1":"0",c.error,rf_input?"real_RF_without_hardware_counter":"RTL_byte_counter_NOT_RF"});
    summary.close();if(!c.blocks||!summary)throw runtime_error("Counter recording write failed");
    cout<<"REAL USB diagnostic: callbacks="<<c.block_count<<" counter_mismatches="<<c.counter.mismatches
        <<" modular_counter_jump_bytes="<<c.counter.modular_jumps<<" fitted_delivered_rate="<<fit_rate
        <<" sps (not calibrated ADC rate)\nOutput="<<fs::absolute(out).string()<<'\n';
    if(result||c.stalled||!c.error.empty()||!c.block_count)throw runtime_error("Counter acquisition failed or stalled; inspect preserved files");
    if(c.counter.mismatches){cerr<<"COUNTER_DISCONTINUITIES_OBSERVED: investigate transport before navigation\n";return 2;}
    cout<<(rf_input?"RF delivery timing observed; no hardware continuity counter or ADC timing calibration\n":"No counter mismatches observed; counter periodicity and timing limitations remain\n");return 0;
}catch(const exception& e){cerr<<"Stream diagnostic failed: "<<e.what()<<'\n';return 1;}}
