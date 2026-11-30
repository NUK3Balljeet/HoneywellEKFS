#pragma once
// TEST ONLY: included by mock acquisition launchers, never by the
// production Pi build. No device/network access; output is explicitly synthetic.
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <ctime>
#include <vector>
#include <atomic>
#include <cstdlib>
#include <thread>
#include <chrono>
inline std::atomic<uint64_t> mock_elapsed_ns{0};
inline std::atomic<unsigned> mock_clock_reads{0};
inline int mock_clock_gettime(int id,timespec* ts){uint64_t ns=(id==0?1800000000000000000ULL:1000000000000ULL)+mock_elapsed_ns;
    const auto call=++mock_clock_reads;
    // Deterministic test-only lag after the first callback's clock pair.
    // This header is never included in a production Pi target.
    if(id==42&&call>=5)if(const char* delay=std::getenv("MOCK_WORKER_LAG_NS"))ns+=std::strtoull(delay,nullptr,10);
    ts->tv_sec=static_cast<time_t>(ns/1000000000ULL);ts->tv_nsec=static_cast<long>(ns%1000000000ULL);return 0;}
inline FILE* mock_popen(const char*,const char*){FILE* f=tmpfile();if(!f)return nullptr;
    fputs("System time : 0.0001 seconds slow of NTP time\nRoot delay : 0.002 seconds\nRoot dispersion : 0.0002 seconds\nLeap status : Normal\n",f);rewind(f);return f;}
inline int mock_pclose(FILE* f){return fclose(f);}
#ifdef _WIN32
inline tm* mock_gmtime_r(const time_t* t,tm* out){return gmtime_s(out,t)==0?out:nullptr;}
#define gmtime_r mock_gmtime_r
#endif
#define clockid_t int
#define clock_gettime mock_clock_gettime
#ifdef CLOCK_REALTIME
#undef CLOCK_REALTIME
#endif
#define CLOCK_REALTIME 0
#ifdef CLOCK_MONOTONIC_RAW
#undef CLOCK_MONOTONIC_RAW
#endif
#define CLOCK_MONOTONIC_RAW 42
#ifdef popen
#undef popen
#endif
#ifdef pclose
#undef pclose
#endif
#define popen mock_popen
#define pclose mock_pclose
struct rtlsdr_dev_t {std::atomic<bool> cancelled{false};uint32_t rate=2048000;};
inline uint32_t rtlsdr_get_device_count(){return 1;}
inline const char* rtlsdr_get_device_name(uint32_t){return "SYNTHETIC TEST DRIVER, NOT RTL HARDWARE";}
inline int rtlsdr_open(rtlsdr_dev_t** d,uint32_t){*d=new rtlsdr_dev_t;return 0;}
inline int rtlsdr_close(rtlsdr_dev_t* d){delete d;return 0;}
inline int rtlsdr_set_sample_rate(rtlsdr_dev_t* d,uint32_t rate){d->rate=rate;return 0;}
inline uint32_t rtlsdr_get_sample_rate(rtlsdr_dev_t* d){return d->rate;}
inline int rtlsdr_set_center_freq(rtlsdr_dev_t*,uint32_t){return 0;}
inline int rtlsdr_set_tuner_gain_mode(rtlsdr_dev_t*,int){return 0;}
inline int rtlsdr_set_tuner_gain(rtlsdr_dev_t*,int){return 0;}
inline int rtlsdr_reset_buffer(rtlsdr_dev_t*){return 0;}
inline int rtlsdr_cancel_async(rtlsdr_dev_t* d){d->cancelled=true;return 0;}
inline int rtlsdr_read_async(rtlsdr_dev_t* d,void (*callback)(unsigned char*,uint32_t,void*),void* context,uint32_t,uint32_t length){
    std::vector<unsigned char> bytes(length);for(size_t i=0;i<bytes.size()/2;++i){
        bytes[2*i]=static_cast<unsigned char>(128+20*cos(0.31*i));bytes[2*i+1]=static_cast<unsigned char>(128+20*sin(0.31*i));}
    mock_elapsed_ns+=std::getenv("MOCK_STARTUP_EARLY")?0:40000000;
    if(std::getenv("MOCK_REALTIME"))std::this_thread::sleep_for(std::chrono::milliseconds(40));
    for(unsigned i=0;i<100&&!d->cancelled;++i){
        if(i&&std::getenv("MOCK_STALL_AFTER_FIRST")){
            while(!d->cancelled)std::this_thread::sleep_for(std::chrono::milliseconds(5));
            break;
        }
        const auto duration=static_cast<uint64_t>(llround((length/2)*1e9/d->rate));
        if(std::getenv("MOCK_REALTIME"))std::this_thread::sleep_for(std::chrono::nanoseconds(duration));
        mock_elapsed_ns+=duration-(std::getenv("MOCK_STARTUP_EARLY")?1000000:0);
        if(const char* slip=std::getenv("MOCK_STREAM_CLOCK_SLIP_NS"))mock_elapsed_ns+=std::strtoull(slip,nullptr,10);
        callback(bytes.data(),std::getenv("MOCK_ODD_BYTES")?length-1:length,context);
    }
    return d->cancelled?0:-1;
}
