#pragma once
// Detect a persistently inconsistent delivered-sample timeline. Callback times
// are delivery observations, NOT ADC timestamps or a sample-rate calibration.
// Never adjust sample indices, UTC, measured frequency, or the EKF with this fit.
#include <cmath>
#include <algorithm>
#include <cstdint>
#include <deque>
#include <optional>
#include <stdexcept>
namespace leo {
struct SampleClockCheck {
    double host_elapsed_s=0,nominal_elapsed_s=0,delivery_excess_s=0;
    double persistent_disagreement_s=0;
    bool ready=false,consistent=true;
};
class SampleClockMonitor {
    double rate,budget;
    std::optional<int64_t> first_mono,last_mono;
    uint64_t first_end=0,last_end=0;
    double reference_min=0;
    // Five host-seconds allow initial delivery backlog to settle. A second
    // five-second lower envelope rejects isolated OS/USB delivery latency.
    static constexpr double warmup_s=5,persistence_s=5;
    struct Point {double time,excess;};
    std::deque<Point> minima;
    SampleClockCheck current;
public:
    SampleClockMonitor(double samples_per_second,double maximum_disagreement_s):rate(samples_per_second),budget(maximum_disagreement_s) {
        if(!std::isfinite(rate)||rate<=0||!std::isfinite(budget)||budget<=0)
            throw std::invalid_argument("Invalid sample-clock monitoring rate/budget");
    }
    SampleClockCheck observe(uint64_t received_end,int64_t mono_ns) {
        if(mono_ns<0)throw std::runtime_error("Negative sample-clock delivery timestamp");
        if(!first_mono){first_mono=last_mono=mono_ns;first_end=last_end=received_end;}
        else if(mono_ns<*last_mono||received_end<=last_end)
            throw std::runtime_error("Nonmonotonic sample-clock evidence");
        current.host_elapsed_s=static_cast<double>((static_cast<long double>(mono_ns)-*first_mono)/1e9L);
        current.nominal_elapsed_s=static_cast<double>(static_cast<long double>(received_end-first_end)/rate);
        current.delivery_excess_s=current.host_elapsed_s-current.nominal_elapsed_s;
        if(current.host_elapsed_s<=warmup_s)reference_min=std::min(reference_min,current.delivery_excess_s);
        while(!minima.empty()&&minima.back().excess>=current.delivery_excess_s)minima.pop_back();
        minima.push_back({current.host_elapsed_s,current.delivery_excess_s});
        while(!minima.empty()&&minima.front().time<current.host_elapsed_s-persistence_s)minima.pop_front();
        current.ready=current.host_elapsed_s>=warmup_s+persistence_s;
        current.persistent_disagreement_s=minima.front().excess-reference_min;
        current.consistent=!current.ready||std::abs(current.persistent_disagreement_s)<=budget;
        last_mono=mono_ns;last_end=received_end;return current;
    }
    const SampleClockCheck& last()const{return current;}
    double maximumDisagreementSeconds()const{return budget;}
};
}
