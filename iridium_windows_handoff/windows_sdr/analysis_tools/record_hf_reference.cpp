// Separate real-USB raw recorder for a cabled 5 MHz reference on a V3 HF input.
// No satellite decoder, EKF, retrospective timing adjustment or calibration fit.
#include <rtl-sdr.h>
#include "LiveIqQueue.h"
#include "LivePlatform.h"
#include "OfflineHostUtc.h"
#include "SampleClockMonitor.h"
#include "sdr_utc.hpp"
#include "HfReferenceQuality.h"
#include <atomic>
#include <chrono>
#include <csignal>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <thread>
// Register read export from this project's pinned Osmocom native DLL. Low byte
// is the GPIO register; this is control-state evidence, not a voltage reading.
extern "C" uint16_t rtlsdr_read_reg(rtlsdr_dev_t*,uint8_t,uint16_t,uint8_t);
using namespace std;
namespace fs=std::filesystem;
namespace platform=leo::liveplatform;
constexpr uint32_t SampleRate=2400000,Center=4500000,Reference=5000000;
constexpr double RequestedGain=40,ClockBudget=.1,MaximumLag=2;
volatile sig_atomic_t signal_stop=0;
void stopSignal(int){signal_stop=1;}
bool stopped(){return signal_stop||platform::consoleInterrupted();}
void require(bool good,const string& why){if(!good)throw runtime_error(why);}
struct Device {
    rtlsdr_dev_t* pointer=nullptr;
    ~Device(){if(pointer){rtlsdr_set_bias_tee(pointer,0);rtlsdr_close(pointer);}}
};
struct Capture {
    rtlsdr_dev_t* device=nullptr;
    leo::LiveIqQueue queue{32};
    uint64_t received=0,target=0;
    atomic<bool> done{false},stalled{false};
    atomic<int64_t> last_callback{0};
    void cancel(){if(device)rtlsdr_cancel_async(device);}
};
void callback(unsigned char* data,uint32_t length,void* context){
    auto& c=*static_cast<Capture*>(context);
    try{
        if(stopped()||c.done){c.cancel();return;}
        require(length&&length%2==0,"Odd/empty IQ callback: acquisition discontinuity");
        leo::LiveIqBlock block;block.first=c.received;block.received_samples=length/2;
        block.utc_enter_ns=platform::utcNs();block.mono_enter_ns=platform::monotonicNs();c.last_callback=block.mono_enter_ns;
        const auto keep=min<uint64_t>(length/2,c.target-c.received);
        block.bytes.assign(data,data+keep*2);c.received+=keep;
        if(!c.queue.push(move(block))||c.received==c.target){c.done=true;c.cancel();}
    }catch(const exception& e){c.queue.fail(e.what());c.done=true;c.cancel();}
}
int selfTest(){
    HfReferenceQuality health;vector<unsigned char> bytes(262144);
    uint32_t random=17;
    auto fill=[&](double amplitude,bool tone){for(size_t i=0;i<bytes.size()/2;++i){
        random=1664525*random+1013904223;const double a=(double((random>>16)&255)/255-.5)*2;
        random=1664525*random+1013904223;const double b=(double((random>>16)&255)/255-.5)*2;
        const double phase=2*acos(-1.0)*500013*i/SampleRate;
        bytes[2*i]=static_cast<unsigned char>(clamp(lround(127.5+a+(tone?amplitude*cos(phase):0)),0L,255L));
        bytes[2*i+1]=static_cast<unsigned char>(clamp(lround(127.5+b+(tone?amplitude*sin(phase):0)),0L,255L));}};
    fill(20,true);auto check=health.inspect(bytes,SampleRate,Reference-Center);
    require(check.reference_present&&!check.clipped&&abs(check.peak_baseband_hz-500013)<2,"Synthetic reference detection failed");
    fill(0,false);require(!health.inspect(bytes,SampleRate,Reference-Center).reference_present,"Noise became a reference");
    fill(200,true);require(health.inspect(bytes,SampleRate,Reference-Center).clipped,"Saturation not detected");
    Capture capture;capture.target=17;callback(bytes.data(),64,&capture);capture.queue.close();leo::LiveIqBlock block;
    require(capture.queue.pop(block)&&block.first==0&&block.received_samples==32&&block.bytes.size()==34&&capture.received==17,"Final partial callback corrupted sample evidence");
    require(equal(block.bytes.begin(),block.bytes.end(),bytes.begin()),"Raw IQ bytes were changed");
    cout<<"PASS synthetic continuous-tone/noise/clipping checks and unchanged final partial raw IQ; no hardware claim\n";return 0;
}
int main(int argc,char** argv){try{
    if(argc==2&&string(argv[1])=="--self-test")return selfTest();
    if(argc==2&&string(argv[1])=="--help"){
        cout<<"record_hf_reference --output NEW_FOLDER [--seconds 600 --device-index 0 --require-tone 1]\n"
            <<"V3 HF direct Q: center 4500000 Hz, Fs 2400000 complex samples/s, reference 5000000 Hz.\n"
            <<"Requested tuner gain 40 dB is BYPASSED in direct sampling. Bias tee OFF, AGC OFF, PPM correction 0.\n";return 0;}
    map<string,string> args{{"--seconds","600"},{"--device-index","0"},{"--require-tone","1"}};set<string> seen;
    for(int i=1;i<argc;i+=2){require(i+1<argc,"Expected option/value pairs");const string key=argv[i];
        require((args.count(key)||key=="--output")&&seen.insert(key).second,"Unknown/duplicate argument: "+key);args[key]=argv[i+1];}
    require(args.count("--output"),"Missing --output");
    const auto seconds=sdrutc::real(args.at("--seconds")),device_index=sdrutc::real(args.at("--device-index"));
    require(seconds>=.1&&seconds<=86400,"Duration must be 0.1..86400 seconds");
    require(device_index>=0&&device_index<=UINT32_MAX&&floor(device_index)==device_index,"Invalid device index");
    require(args.at("--require-tone")=="0"||args.at("--require-tone")=="1","--require-tone expects 0 or 1");
    const bool require_tone=args.at("--require-tone")=="1";
    if(const char* disabled=getenv("IRIDIUM_DIAGNOSTIC_DISABLE_WINUSB_RAW_IO"))require(string(disabled)!="1","Serial USB diagnostic override is forbidden for reference recording");
    const fs::path out=fs::absolute(args.at("--output"));require(!fs::exists(out),"Output exists; choose a new folder");
    auto parent=out.parent_path();while(!fs::exists(parent))parent=parent.parent_path();
    const uint64_t target=static_cast<uint64_t>(ceil(seconds*SampleRate));
    require(fs::space(parent).available>target*2+64*1024*1024ULL,"Insufficient free disk space for requested raw IQ");
    const auto count=rtlsdr_get_device_count();require(count>0,"No real RTL-SDR connected");
    require(count==1||seen.count("--device-index"),"Multiple SDRs: explicitly select --device-index");
    require(device_index<count,"Selected SDR is not connected");
    Device device;require(!rtlsdr_open(&device.pointer,static_cast<uint32_t>(device_index)),"Cannot open SDR; close other SDR applications");
    require(!rtlsdr_set_bias_tee(device.pointer,0),"Cannot disable bias tee");
    const auto gpio_output=rtlsdr_read_reg(device.pointer,2,0x3001,1)&255;
    const auto gpio_input=rtlsdr_read_reg(device.pointer,2,0x3002,1)&255;
    require(!(gpio_output&1)&&!(gpio_input&1),"Bias-tee GPIO0 readback is HIGH; acquisition refused");
    char manufacturer[256]{},product[256]{},serial[256]{};
    require(!rtlsdr_get_usb_strings(device.pointer,manufacturer,product,serial),"Cannot identify connected SDR");
    require(string(product).find("V4")==string::npos,"This recorder is for V3 direct sampling; V4 requires its normal HF path");
    require(!rtlsdr_set_sample_rate(device.pointer,SampleRate),"Cannot set sample rate");
    // Configure the requested manual tuner setting before bypassing the tuner.
    // This is explicitly NOT an effective 40 dB HF gain.
    const int number=rtlsdr_get_tuner_gains(device.pointer,nullptr);require(number>0,"Cannot enumerate tuner gain settings");
    vector<int> gains(number);require(rtlsdr_get_tuner_gains(device.pointer,gains.data())==number,"Cannot read tuner gains");
    const int chosen=*min_element(gains.begin(),gains.end(),[](int a,int b){return abs(a-400)<abs(b-400);});
    require(!rtlsdr_set_tuner_gain_mode(device.pointer,1)&&!rtlsdr_set_tuner_gain(device.pointer,chosen),"Cannot configure manual tuner gain");
    require(!rtlsdr_set_testmode(device.pointer,0)&&!rtlsdr_set_agc_mode(device.pointer,0),"Cannot disable test mode/AGC");
    if(rtlsdr_get_freq_correction(device.pointer)!=0)require(!rtlsdr_set_freq_correction(device.pointer,0),"Cannot disable frequency correction");
    require(!rtlsdr_set_direct_sampling(device.pointer,2),"Cannot enable HF direct Q sampling");
    require(!rtlsdr_set_center_freq(device.pointer,Center),"Cannot set HF center frequency");
    require(rtlsdr_get_direct_sampling(device.pointer)==2&&rtlsdr_get_center_freq(device.pointer)==Center&&rtlsdr_get_sample_rate(device.pointer)==SampleRate&&rtlsdr_get_freq_correction(device.pointer)==0&&rtlsdr_get_offset_tuning(device.pointer)==0,"HF configuration readback mismatch");
    require(!(rtlsdr_read_reg(device.pointer,2,0x3001,1)&1)&&!(rtlsdr_read_reg(device.pointer,2,0x3002,1)&1),"Bias-tee readback changed during configuration; acquisition refused");
    const int tuner_readback=rtlsdr_get_tuner_gain(device.pointer);
    HfReferenceQuality health;
    fs::create_directories(out);
    ofstream raw(out/"capture.cu8",ios::binary),blocks(out/"capture.blocks.csv"),quality(out/"reference_health.csv"),clocks(out/"capture.sample_clock.csv"),log(out/"capture.log");
    require(raw&&blocks&&quality&&clocks&&log,"Cannot create recording outputs");
    csv::write(blocks,{"block","first_sample_index","num_samples","callback_enter_utc_ns","callback_enter_monotonic_raw_ns","received_callback_samples"});
    csv::write(quality,{"first_sample_index","fft_samples","sample_time_s","diagnostic_peak_baseband_hz","diagnostic_peak_rf_hz","peak_to_local_median_db","rail_fraction","reference_present","clipped"});
    csv::write(clocks,{"first_sample_index","host_elapsed_s","nominal_elapsed_s","delivery_excess_s","persistent_disagreement_s","engineering_budget_s","status"});
    log<<"purpose=RAW_HF_REFERENCE_RECORDING_NOT_AN_OSCILLATOR_CALIBRATION\nmanufacturer="<<manufacturer<<"\nproduct="<<product<<"\nserial="<<serial
       <<"\ncenter_frequency_hz="<<Center<<"\nsample_rate_sps="<<SampleRate<<"\nreference_frequency_hz="<<Reference
       <<"\nuser_supplied_board_model=RTL-SDR Blog V3C R860 TCXO HF\ninput_mode=direct_sampling_Q_branch\nbias_tee=OFF_GPIO0_LOW_READBACK\n"
       <<"requested_tuner_gain_db=40\nconfigured_tuner_gain_db="<<tuner_readback/10.0<<"\neffective_hf_gain_db=UNKNOWN_FIXED_ANALOG_PATH;TUNER_BYPASSED\n"
       <<"agc=OFF\nppm_correction=0\noffset_tuning=OFF\nIQ_processing=NONE_RAW_DEVICE_BYTES\n"
       <<"generator_waveform=sine\ngenerator_amplitude_vpp=0.001_declared_not_measured\ngenerator_offset_v=0_declared_not_measured\n"
       <<"generator_frequency_accuracy=UNKNOWN\ngenerator_model=UNSPECIFIED\nreceiver_temperature_and_power_on_time=UNKNOWN\n"
       <<"sample_continuity_proven=false\nUTC_accuracy=UNKNOWN_NOT_REQUIRED_AS_A_FREQUENCY_REFERENCE\n";
    platform::installConsoleHandler();signal(SIGTERM,stopSignal);
    if(!platform::Windows)signal(SIGINT,stopSignal);
    [[maybe_unused]] platform::CaptureActivity activity;
    const auto before=platform::monotonicNs(),utc=platform::utcNs(),after=platform::monotonicNs();
    const auto host=platform::OfflineHostUtc::bracketed(utc,before,after);
    Capture capture;capture.device=device.pointer;capture.target=target;capture.last_callback=host.monotonic_ns;
    optional<sdrutc::Model> model;leo::SampleClockMonitor clock(SampleRate,ClockBudget);
    uint64_t stored=0,block_count=0,quality_checks=0,reference_checks=0,rail_bytes=0;
    unsigned missing_reference_checks=0;double maximum_lag=0,last_health=-1;
    require(!rtlsdr_reset_buffer(device.pointer),"Cannot reset acquisition FIFO");
    thread worker([&]{try{
        leo::LiveIqBlock block;
        while(capture.queue.pop(block)){
            require(block.first==stored,"Software sample-index discontinuity");
            raw.write(reinterpret_cast<const char*>(block.bytes.data()),block.bytes.size());
            csv::write(blocks,{to_string(block_count++),to_string(block.first),to_string(block.bytes.size()/2),to_string(block.utc_enter_ns),to_string(block.mono_enter_ns),to_string(block.received_samples)});
            stored+=block.bytes.size()/2;require(raw&&blocks,"Raw IQ/block write failed");
            if(!model){model=sdrutc::startupModel(out.filename().string(),host.utc_ns,host.at(block.mono_enter_ns),block.received_samples,SampleRate,optional<long double>{});
                // This experiment characterizes an unknown clock. Do not carry
                // the satellite experiment's unmeasured 3ppm/drift priors here.
                model->epsilon_range_ppm.reset();model->drift_sigma_per_s.reset();
                model->quality+=";HOST_UTC_HELD_FROM_STARTUP_MONOTONIC;HOST_HOLDOVER_BOUND_UNKNOWN;HF_REFERENCE_NOT_CALIBRATED";
                model->source=(out/"capture.utc_model.json").string();ofstream json(out/"capture.utc_model.json");sdrutc::writeModel(json,*model);}
            const auto timing=clock.observe(block.first+block.received_samples,block.mono_enter_ns);
            csv::write(clocks,{to_string(block.first),csv::number(timing.host_elapsed_s),csv::number(timing.nominal_elapsed_s),csv::number(timing.delivery_excess_s),csv::number(timing.persistent_disagreement_s),csv::number(ClockBudget),!timing.ready?"WARMUP":timing.consistent?"DELIVERY_CONSISTENT_NOT_ADC_VERIFIED":"SAMPLE_CLOCK_DISAGREEMENT"});
            require(timing.consistent,"SAMPLE_CLOCK_DISAGREEMENT: persistent host/sample timeline mismatch; raw retained");
            uint64_t block_rails=0;for(const auto byte:block.bytes)block_rails+=(byte==0||byte==255);rail_bytes+=block_rails;
            require(double(block_rails)/block.bytes.size()<.001,"ADC_CLIPPING: reduce the generator level; raw IQ retained");
            const double elapsed=double(stored)/SampleRate;
            if(block.bytes.size()>=131072&&elapsed-last_health>=1){
                const auto check=health.inspect(block.bytes,SampleRate,Reference-Center);++quality_checks;reference_checks+=check.reference_present;
                missing_reference_checks=check.reference_present?0:missing_reference_checks+1;
                csv::write(quality,{to_string(block.first),"65536",csv::number((block.first+32767.5)/SampleRate),csv::number(check.peak_baseband_hz),csv::number(Center+check.peak_baseband_hz),csv::number(check.peak_to_local_median_db),csv::number(check.clip_fraction),check.reference_present?"1":"0",check.clipped?"1":"0"});
                cout<<fixed<<setprecision(2)<<"RAW HF t="<<elapsed<<"s reference="<<(check.reference_present?"DETECTED":"NOT_DETECTED")<<" peak="<<Center+check.peak_baseband_hz<<" Hz diagnostic_contrast="<<check.peak_to_local_median_db<<" dB clip="<<check.clip_fraction*100<<"% delivery_clock_ms="<<timing.persistent_disagreement_s*1000<<'\n'<<flush;
                raw.flush();blocks.flush();quality.flush();clocks.flush();last_health=elapsed;
                require(!check.clipped,"ADC_CLIPPING: reduce the generator level; raw IQ retained");
                require(!require_tone||elapsed<5||(reference_checks>0&&missing_reference_checks<3),"REFERENCE_NOT_DETECTED: check generator output, cable and HF Q input; raw IQ retained");
            }
            const double lag=(platform::monotonicNs()-block.mono_enter_ns)/1e9;maximum_lag=max(maximum_lag,lag);
            require(lag<=MaximumLag,"NOT_REALTIME: reference recorder worker exceeds 2 second lag limit");
        }
    }catch(const exception& e){capture.queue.fail(e.what());capture.done=true;capture.cancel();}});
    jthread cancellation([&](stop_token stop){while(!stop.stop_requested()){
        if(platform::monotonicNs()-capture.last_callback.load()>10000000000LL){capture.stalled=true;capture.queue.fail("USB_CALLBACK_STALL: no data for 10 seconds");capture.done=true;}
        if(stopped()||capture.done)capture.cancel();
        this_thread::sleep_for(chrono::milliseconds(10));}});
    cout<<"V3 HF direct Q; 4.5 MHz center, 2.4 MS/s. Bias tee OFF; AGC OFF; PPM correction 0.\n"
        <<"Requested 40 dB tuner gain is BYPASSED in HF mode. Saving unchanged raw IQ.\nOutput="<<out.string()<<'\n'<<flush;
    const int async_result=rtlsdr_read_async(device.pointer,callback,&capture,15,262144);
    capture.done=true;capture.queue.close();worker.join();cancellation.request_stop();cancellation.join();
    const auto error=capture.queue.failure();const bool complete=stored==target&&!async_result&&error.empty()&&!stopped();
    const bool reference_seen=reference_checks>0;raw.flush();blocks.flush();quality.flush();clocks.flush();
    if(model){model->recorded_samples=stored;if(!complete)model->quality+=";INCOMPLETE_OR_FAILED_CAPTURE";ofstream json(out/"capture.utc_model.json");sdrutc::writeModel(json,*model);}
    ofstream metadata(out/"capture.metadata.json");
    metadata<<setprecision(17)<<"{\"capture_purpose\":\"HF_REFERENCE_RAW_IQ_NOT_CALIBRATED\",\"center_frequency_hz\":"<<Center<<",\"nominal_sample_rate_sps\":"<<SampleRate
        <<",\"reference_frequency_hz\":"<<Reference<<",\"generator_amplitude_vpp_declared\":0.001,\"generator_dc_offset_v_declared\":0,\"waveform\":\"sine\",\"generator_frequency_accuracy_hz\":null"
        <<",\"input_mode\":\"direct_sampling_Q_branch\",\"direct_sampling_readback\":2,\"requested_tuner_gain_db\":40,\"configured_tuner_gain_db\":"<<tuner_readback/10.0
        <<",\"effective_hf_gain_db\":null,\"tuner_gain_applies\":false,\"bias_tee_enabled\":false,\"bias_tee_gpio0_low_verified\":true,\"agc_enabled\":false,\"ppm_correction\":0"
        <<",\"iq_format\":\"unsigned 8-bit interleaved IQ\",\"requested_samples\":"<<target<<",\"recorded_samples\":"<<stored<<",\"recorded_bytes\":"<<stored*2<<",\"raw_iq_saved\":true"
        <<",\"received_samples\":"<<capture.received<<",\"capture_complete\":"<<(complete?"true":"false")<<",\"reference_detected\":"<<(reference_seen?"true":"false")
        <<",\"reference_check_required\":"<<(require_tone?"true":"false")<<",\"reference_health_checks\":"<<quality_checks<<",\"reference_present_checks\":"<<reference_checks
        <<",\"adc_rail_bytes\":"<<rail_bytes
        <<",\"async_result\":"<<async_result<<",\"interrupted\":"<<(stopped()?"true":"false")<<",\"error\":"<<smalljson::quote(error)
        <<",\"max_processing_lag_s\":"<<maximum_lag<<",\"sample_clock_monitor_ready\":"<<(clock.last().ready?"true":"false")<<",\"sample_clock_monitor_consistent\":"<<(clock.last().consistent?"true":"false")
        <<",\"sample_clock_engineering_budget_s\":"<<ClockBudget<<",\"sample_continuity_proven\":false,\"absolute_utc_accuracy_verified\":false,\"utc_anchor_ns\":"<<(model?to_string(model->anchor_ns):"null")<<"}\n";
    ofstream host_json(out/"capture.host_clock.json");host_json<<"{\"mode\":\"startup_UTC_plus_monotonic_offline_holdover\",\"host_utc_anchor_ns\":"<<host.utc_ns<<",\"monotonic_anchor_ns\":"<<host.monotonic_ns<<",\"clock_read_bracket_ns\":"<<host.read_bracket_ns<<",\"absolute_time_accuracy_verified\":false,\"initial_host_utc_error_bound_ns\":null,\"host_holdover_rate_bound_ppm\":null,\"internet_required_during_capture\":false}\n";
    log<<"recorded_samples="<<stored<<"\nreceived_samples="<<capture.received<<"\nasync_result="<<async_result<<"\ninterrupted="<<stopped()<<"\ncapture_complete="<<complete<<"\nreference_detected="<<reference_seen<<"\nmax_processing_lag_s="<<maximum_lag<<"\nerror="<<error<<'\n';
    metadata.close();host_json.close();log.flush();require(raw&&blocks&&quality&&clocks&&metadata&&host_json&&log,"Final raw/metadata write failed");
    require(fs::file_size(out/"capture.cu8")==stored*2,"Raw IQ size differs from recorded sample count");
    cout<<"Raw IQ="<<(out/"capture.cu8").string()<<"\nSaved samples="<<stored<<" reference_detected="<<reference_seen<<" complete="<<complete<<'\n';
    require(error.empty(),error);require(!async_result,"RTL-SDR asynchronous acquisition failed");
    if(stopped())return 130;
    require(complete,"Incomplete reference acquisition");
    require(!require_tone||reference_seen,"Reference tone was not detected; IQ saved but calibration input is unverified");return 0;
}catch(const exception& e){cerr<<"HF reference recording failed: "<<e.what()<<'\n';return 1;}}
