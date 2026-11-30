#pragma once
// Acquisition/time support only. No DSP, association, or navigation math here.
// Microsoft units/epochs: FILETIME is 100 ns since 1601-01-01; QPC is ticks
// at QueryPerformanceFrequency, independent of UTC and external synchronization.
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string>
#include <cstdio>
#include <ctime>
#include <optional>
#if defined(_WIN32) && (!defined(HONEYWELL_MOCK_RTL) || defined(HONEYWELL_TEST_NATIVE_CLOCK))
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <atomic>
#endif
namespace leo::liveplatform {
inline int64_t filetimeUnixNs(uint64_t ticks) {
    constexpr uint64_t epoch=116444736000000000ULL;
    constexpr uint64_t limit=static_cast<uint64_t>(INT64_MAX)/100;
    if(ticks>=epoch) {
        const auto delta=ticks-epoch;
        if(delta>limit)throw std::overflow_error("FILETIME exceeds Unix nanosecond range");
        return static_cast<int64_t>(delta)*100;
    }
    const auto delta=epoch-ticks;
    if(delta>limit)throw std::overflow_error("FILETIME precedes Unix nanosecond range");
    return -static_cast<int64_t>(delta)*100;
}
inline int64_t qpcNanoseconds(int64_t ticks,int64_t frequency) {
    if(ticks<0||frequency<=0)throw std::runtime_error("Invalid QPC ticks/frequency");
    constexpr uint64_t billion=1000000000ULL;
    const auto f=static_cast<uint64_t>(frequency),n=static_cast<uint64_t>(ticks);
    const auto seconds=n/f,remainder=n%f;
    if(seconds>static_cast<uint64_t>(INT64_MAX)/billion)throw std::overflow_error("QPC nanosecond overflow");
    uint64_t fraction=0;
    if(remainder<=UINT64_MAX/billion)fraction=remainder*billion/f;
    else {
        // Exact multiply/divide without overflowing r*1e9, including synthetic
        // frequencies near INT64_MAX. Normal Windows QPC uses the fast branch.
        uint64_t r=0;
        for(int bit=29;bit>=0;--bit) {
            fraction*=2;
            if(r>=f-r){r-=f-r;++fraction;}else r*=2;
            if((billion>>bit)&1) {
                if(r>=f-remainder){r-=f-remainder;++fraction;}else r+=remainder;
            }
        }
    }
    const auto whole=seconds*billion;
    if(fraction>static_cast<uint64_t>(INT64_MAX)-whole)throw std::overflow_error("QPC nanosecond overflow");
    return static_cast<int64_t>(whole+fraction);
}
#if defined(_WIN32) && (!defined(HONEYWELL_MOCK_RTL) || defined(HONEYWELL_TEST_NATIVE_CLOCK))
inline int64_t utcNs() {
    FILETIME ft{};GetSystemTimePreciseAsFileTime(&ft);
    return filetimeUnixNs((uint64_t(ft.dwHighDateTime)<<32)|ft.dwLowDateTime);
}
inline int64_t monotonicNs() {
    static const int64_t frequency=[] {
        LARGE_INTEGER f{};if(!QueryPerformanceFrequency(&f)||f.QuadPart<=0)
            throw std::runtime_error("QueryPerformanceFrequency failed");
        return f.QuadPart;
    }();
    LARGE_INTEGER ticks{};if(!QueryPerformanceCounter(&ticks))throw std::runtime_error("QueryPerformanceCounter failed");
    return qpcNanoseconds(ticks.QuadPart,frequency);
}
inline std::atomic<bool> console_interrupted{false};
inline BOOL WINAPI consoleHandler(DWORD event) {
    // Windows gives close/logoff/shutdown handlers a short, non-guaranteed
    // cleanup window. Ctrl+C/Break are the supported graceful-stop requests.
    if(event!=CTRL_C_EVENT&&event!=CTRL_BREAK_EVENT)return FALSE;
    console_interrupted.store(true);return TRUE;
}
inline void installConsoleHandler() {
    if(!SetConsoleCtrlHandler(consoleHandler,TRUE))throw std::runtime_error("Cannot register console Ctrl+C handler");
}
inline bool consoleInterrupted(){return console_interrupted.load();}
// Session-scoped only: no power-plan, service, registry or system priority edits.
// The input thread runs briefly above the normal-priority DSP worker. Preserve
// and restore both settings on success, Ctrl+C and acquisition exceptions.
class CaptureActivity {
    int priority;
    EXECUTION_STATE execution;
public:
    CaptureActivity():priority(GetThreadPriority(GetCurrentThread())),execution(0) {
        if(priority==THREAD_PRIORITY_ERROR_RETURN)throw std::runtime_error("Cannot read acquisition thread priority");
        execution=SetThreadExecutionState(ES_CONTINUOUS|ES_SYSTEM_REQUIRED);
        if(!execution)throw std::runtime_error("Cannot request system awake during acquisition");
        if(!SetThreadPriority(GetCurrentThread(),THREAD_PRIORITY_ABOVE_NORMAL)) {
            SetThreadExecutionState(execution);
            throw std::runtime_error("Cannot prioritize USB acquisition thread");
        }
    }
    ~CaptureActivity(){SetThreadPriority(GetCurrentThread(),priority);SetThreadExecutionState(execution);}
    CaptureActivity(const CaptureActivity&)=delete;
    CaptureActivity& operator=(const CaptureActivity&)=delete;
};
inline std::string clockReport(bool allow_unverified) {
    if(!allow_unverified)throw std::runtime_error(
        "Windows host UTC accuracy is unverified. Inspect w32tm /query /status /verbose; "
        "use --allow-unverified-host-utc 1 only for the explicitly provisional experiment");
    FILE* pipe=_popen("w32tm /query /status /verbose 2>&1","r");
    std::string report="Windows UTC accuracy/bound UNKNOWN; explicit provisional opt-in.\n";
    if(!pipe)return report+"Cannot query Windows Time status\n";
    char line[512];while(fgets(line,sizeof(line),pipe))report+=line;
    report+="w32tm_exit="+std::to_string(_pclose(pipe))+"\n";
    // Deliberately do not parse localized prose into a fabricated NTP bound.
    return report;
}
inline constexpr bool Windows=true;
inline constexpr const char* clockDescription="GetSystemTimePreciseAsFileTime Unix ns; QueryPerformanceCounter scaled ns (legacy monotonic_raw column)";
#else
inline int64_t clockNs(clockid_t clock) {
    timespec t{};if(clock_gettime(clock,&t))throw std::runtime_error("clock_gettime failed");
    return int64_t(t.tv_sec)*1000000000LL+t.tv_nsec;
}
inline int64_t utcNs(){return clockNs(CLOCK_REALTIME);}
inline int64_t monotonicNs(){return clockNs(CLOCK_MONOTONIC_RAW);}
inline void installConsoleHandler(){}
inline bool consoleInterrupted(){return false;}
class CaptureActivity {};
inline std::string clockReport(bool) {
    FILE* pipe=popen("chronyc tracking 2>&1","r");if(!pipe)throw std::runtime_error("Cannot run chronyc tracking");
    std::string result;char line[512];while(fgets(line,sizeof(line),pipe))result+=line;
    const int status=pclose(pipe);
    if(status||result.find("Leap status")==std::string::npos||result.find("Normal")==std::string::npos)
        throw std::runtime_error("Pi UTC is not synchronized: check chronyc tracking before the test");
    return result;
}
inline constexpr bool Windows=false;
inline constexpr const char* clockDescription="CLOCK_REALTIME Unix ns; CLOCK_MONOTONIC_RAW ns";
#endif
}
