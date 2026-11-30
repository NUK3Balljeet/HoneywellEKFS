// Numerical conversions and actual host API checks; never a USB/UTC calibration.
#include "LivePlatform.h"
#include "OfflineHostUtc.h"
#include "sdr_utc.hpp"
#include <iostream>
#include <thread>
#include <chrono>
using namespace leo::liveplatform;
void check(bool ok,const char* reason){if(!ok)throw std::runtime_error(reason);}
template<class F> void fails(F f){bool caught=false;try{f();}catch(const std::exception&){caught=true;}check(caught,"Expected conversion rejection");}
int main(){try{
    constexpr uint64_t epoch=116444736000000000ULL;
    check(filetimeUnixNs(epoch)==0,"Unix epoch");
    check(filetimeUnixNs(epoch+1)==100&&filetimeUnixNs(epoch-1)==-100,"100ns ticks and pre-epoch sign");
    check(filetimeUnixNs(epoch+17954992958643946ULL)==1795499295864394600LL,"Known run162 UTC rounded to FILETIME precision");
    fails([]{filetimeUnixNs(0);});fails([]{filetimeUnixNs(UINT64_MAX);});
    check(filetimeUnixNs(epoch+uint64_t(INT64_MAX)/100)==INT64_MAX-7,"Maximum convertible FILETIME");
    fails([&]{filetimeUnixNs(epoch+uint64_t(INT64_MAX)/100+1);});
    check(qpcNanoseconds(10,3)==3333333333LL,"Fractional QPC tick scaling floors sub-ns");
    check(qpcNanoseconds(10000001,10000000)==1000000100LL,"10MHz QPC");
    check(qpcNanoseconds(INT64_MAX-1,INT64_MAX)==999999999,"Overflow-safe fractional product");
    check(qpcNanoseconds(INT64_MAX,1000000000)==INT64_MAX,"Maximum convertible QPC");
    fails([]{qpcNanoseconds(INT64_MAX,1);});fails([]{qpcNanoseconds(-1,100);});fails([]{qpcNanoseconds(0,0);});
    const auto before=monotonicNs(),utc=utcNs();
    std::this_thread::sleep_for(std::chrono::milliseconds(10));
    check(monotonicNs()>before,"Native monotonic API advances");
    const auto seconds=std::time(nullptr);
    check(std::abs(static_cast<long double>(utc)-static_cast<long double>(seconds)*1e9L)<5e9L,"Native UTC agrees with system epoch");
    const auto model=sdrutc::startupModel("TEST",1000000000,1200000000,100000,1000000,std::optional<long double>{});
    check(model.anchor_ns==1050000000,"Startup midpoint unchanged");
    check(!model.chrony_bound_ns&&!model.anchor_heuristic_plusminus_ns,"Unknown UTC error remains absent");
    check(model.quality.find("HOST_UTC_ERROR_BOUND_UNKNOWN")!=std::string::npos,"Unknown timing quality explicit");
    if(Windows)fails([]{clockReport(false);});
#if defined(_WIN32)
    const auto old_priority=GetThreadPriority(GetCurrentThread());
    {CaptureActivity activity;check(GetThreadPriority(GetCurrentThread())==THREAD_PRIORITY_ABOVE_NORMAL,"Acquisition thread priority applied");}
    check(GetThreadPriority(GetCurrentThread())==old_priority,"Acquisition thread priority restored");
#endif
    auto offline=OfflineHostUtc::bracketed(1700000000000000000LL,1000,1200);
    check(offline.monotonic_ns==1100&&offline.read_bracket_ns==200,"Bracketed startup clock pairing");
    check(offline.at(1000001100LL)==1700000001000000000LL,"Offline UTC advances from monotonic elapsed time");
    // No wall-clock argument exists: a later OS/NTP clock step cannot change it.
    check(offline.at(600000001100LL)==1700000600000000000LL,"Ten minutes of offline holdover");
    check(!offline.errorBoundAt(600000001100LL),"Unmeasured holdover accuracy remains unknown");
    offline.initial_error_bound_ns=1000000;offline.rate_error_bound_ppm=10;
    check(*offline.errorBoundAt(600000001100LL)==7000100,"Synthetic bounded holdover error grows with elapsed time");
    fails([&]{offline.at(1099);});offline.rate_error_bound_ppm=-1;
    fails([&]{offline.errorBoundAt(1200);});
    auto overflow=OfflineHostUtc::bracketed(INT64_MAX-1,0,0);fails([&]{overflow.at(2);});
    std::cout<<"PASS platform conversions, overflow, native clocks and unknown UTC provenance; no hardware claim\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
