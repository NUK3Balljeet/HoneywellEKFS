#pragma once
#include "frequency_stream.hpp"
#include "sdr_utc.hpp"
namespace frequency_timing {
using namespace std;
using namespace precise;
using namespace precise_stream;
inline sdrutc::Interval primaryInterval(const Analysis& a,const Config& c){
    if(a.tone.phase_valid)return sdrutc::phaseInterval(a.tone.phase_fit.indices,c.narrow_taps);
    if(a.tone_stop<=a.tone_start)throw runtime_error("No frequency measurement interval");
    return sdrutc::window(a.tone_start,a.tone_stop-a.tone_start);
}
inline void write(ostream& out,const optional<sdrutc::Model>& model,const Candidate& candidate,const Analysis& a,const Config& c){
    auto emit=[&](const sdrutc::Interval& interval,const string& estimator,double frequency){
        if(!isfinite(frequency))return;
        auto row=sdrutc::record(model,interval,to_string(candidate.id),estimator,frequency,a.reason);
        row["measurement_time_relative_s"]=sdrutc::text(sdrutc::elapsed(interval.effective_sample,c.sample_rate,model?model->oscillator:sdrutc::Oscillator{}));
        csv::write(out,sdrutc::columns(),row);
    };
    // Candidate trigger was historically rounded to an integer. Recover the
    // actual FFT support and use its half-integer center without changing DSP.
    if(candidate.trigger>=c.coarse_fft/2)
        emit(sdrutc::window(candidate.trigger-c.coarse_fft/2,c.coarse_fft),"coarse_fft",c.center_hz+candidate.coarse_hz);
    if(a.tone.fft_valid)emit(sdrutc::window(a.tone_start,a.tone_stop-a.tone_start),"interpolated_fft",c.center_hz+a.tone.fft_offset_hz);
    if(a.tone.phase_valid)emit(primaryInterval(a,c),"phase_regression",c.center_hz+a.tone.phase_offset_hz);
    if(a.tone.baseline_valid){const auto span=sdrutc::window(a.tone_start,min<uint64_t>(4096,a.tone_stop-a.tone_start));
        emit(span,"baseline_fft_bin",c.center_hz+a.tone.original_bin_offset_hz);
        emit(span,"baseline_fft_centroid",c.center_hz+a.tone.original_centroid_offset_hz);}
}
// Adapter called by the ORIGINAL acquisition callback, with its original
// written_samples index. It owns DSP buffers, not another acquisition counter.
class Live {
    Config config;ToneEstimator estimator;ostream& output;
    optional<sdrutc::Model> model;
    function<void(const Candidate&,const Analysis&,const sdrutc::Stamp&)> observer;
    struct Key {uint64_t onset,id;double frequency;};
    vector<Key> recent;
    Scanner scanner;
public:
    Live(Config c,ostream& out,function<void(const Candidate&,const Analysis&,const sdrutc::Stamp&)> callback={}):
        config(move(c)),estimator(config),output(out),observer(move(callback)),
        scanner(config,[this](const Candidate& candidate,const vector<Complex>& raw,const string& early){
            Analysis a;if(early.empty())a=analyze(raw,candidate,estimator,config);else a.reason=early;
            // Same duplicate guard as the existing file scanner. Repeated FFT
            // triggers on one tone must not become independent EKF observations.
            recent.erase(remove_if(recent.begin(),recent.end(),[&](const Key& k){
                return candidate.trigger>k.onset&&candidate.trigger-k.onset>config.sample_rate*.04;
            }),recent.end());
            if(a.accepted)for(const auto& k:recent)
                if(abs(static_cast<double>(a.onset)-k.onset)<config.sample_rate*.001&&abs(a.tone.fft_offset_hz-k.frequency)<100){
                    a.accepted=false;a.reason="duplicate_of_candidate_"+to_string(k.id);break;
                }
            if(a.accepted)recent.push_back({a.onset,candidate.id,a.tone.fft_offset_hz});
            write(output,model,candidate,a,config);
            if(observer&&model&&a.accepted&&a.tone.phase_valid)
                observer(candidate,a,sdrutc::stamp(*model,primaryInterval(a,config)));
        }){csv::write(output,sdrutc::columns());}
    void setModel(const sdrutc::Model& value){if(scanner.samplesProcessed())throw runtime_error("Cannot replace live anchor mid-segment");model=value;}
    void push(uint64_t acquisition_first_sample,const unsigned char* iq,size_t complex_samples){
        if(!iq&&complex_samples)throw runtime_error("Null live IQ buffer");
        if(complex_samples>numeric_limits<uint64_t>::max()-acquisition_first_sample)throw runtime_error("Live sample interval overflow");
        vector<Complex> decoded(complex_samples);
        for(size_t i=0;i<complex_samples;++i)decoded[i]={decodeByte(iq[2*i],true),decodeByte(iq[2*i+1],true)};
        scanner.pushIndexed(acquisition_first_sample,decoded.data(),decoded.size());
    }
    void finish(){scanner.finish();}
};
inline Config liveConfig(double sample_rate,double center){
    Config c;c.sample_rate=sample_rate;c.center_hz=center;
    c.rf_min_hz=max(1626000000.0,center-sample_rate/2+sample_rate/4096);
    c.rf_max_hz=min(1626500000.0,center+sample_rate/2-sample_rate/4096);
    if(!isfinite(sample_rate)||sample_rate<100000||sample_rate>50000000||c.rf_min_hz>=c.rf_max_hz)throw runtime_error("Invalid live frequency sample rate/band");
    c.decimation=max<size_t>(1,llround(sample_rate/100000));
    c.narrow_taps=max<size_t>(3,static_cast<size_t>(llround(769*sample_rate/2400000))|1);
    c.wide_taps=max<size_t>(3,static_cast<size_t>(llround(257*sample_rate/2400000))|1);
    while(c.fine_fft<c.tone_seconds*sample_rate*2)c.fine_fft*=2;
    c.post_context_seconds=c.onset_search_seconds+c.tone_seconds+c.expected_bpsk_seconds+c.expected_data_seconds+.004;
    return c;
}
}
