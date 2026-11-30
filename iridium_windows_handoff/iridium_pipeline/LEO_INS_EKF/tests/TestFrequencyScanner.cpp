// Compare the optimized scanner with the frozen, pre-optimization implementation.
// The reference headers are test-only and are never used by the live receiver.
#include "frequency_stream.hpp"
#include "reference_frequency/frequency_stream.hpp"
#include <iostream>
#include <random>

using namespace std;
using precise::Complex;

static void require(bool ok,const string& why) {
    if(!ok)throw runtime_error(why);
}

template<class Analysis> static string analysisText(const Analysis& a) {
    ostringstream s;s<<hexfloat;
    s<<a.onset_found<<' '<<a.accepted<<' '<<a.onset<<' '<<a.end<<' '
     <<a.tone_start<<' '<<a.tone_stop<<' '<<a.onset_contrast_db<<' '
     <<a.post_contrast_db<<' '<<a.tone_ratio<<' '<<a.post_ratio<<' '
     <<a.channel_snr_db<<' '<<a.baseline_power<<' '<<a.tone_power<<' '
     <<a.duration_matches_expected<<' '<<a.reason<<'\n';
    const auto& t=a.tone;
    s<<t.fft_offset_hz<<' '<<t.phase_offset_hz<<' '<<t.original_bin_offset_hz<<' '
     <<t.original_centroid_offset_hz<<' '<<t.difference_hz<<' '
     <<t.raw_sinusoid_residual_db<<' '<<t.phase_rms_rad<<' '
     <<t.half_difference_hz<<' '<<t.power_cv<<' '<<t.fft_valid<<' '
     <<t.phase_valid<<' '<<t.baseline_valid<<' '<<t.numerically_valid<<' '
     <<t.quality_pass<<' '<<t.reason<<' '<<t.fft_reason<<' '<<t.phase_reason<<'\n';
    const auto& p=t.phase_fit;
    s<<p.frequency_offset_hz<<' '<<p.rms_rad<<' '<<p.half_difference_hz<<' '<<p.power_cv<<'\n';
    for(auto x:p.phase)s<<x<<' ';
    s<<'\n';
    for(auto x:p.fitted_phase)s<<x<<' ';
    s<<'\n';
    for(auto x:p.indices)s<<x<<' ';
    s<<'\n';
    return s.str();
}

struct Record {
    uint64_t id,trigger,first,stop,available;
    double coarse;
    vector<Complex> raw;
    string error,analysis;
    bool operator==(const Record&)const=default;
};

// The same finite, quantized IQ samples feed both implementations. Include
// noise, persistent carriers, switched bursts, both frequency signs and ties.
static vector<Complex> input(double rate) {
    vector<Complex> raw(static_cast<size_t>(rate*.095));
    mt19937 generator(713);
    for(size_t n=0;n<raw.size();++n) {
        const double t=n/rate;
        Complex x(static_cast<int>(generator()%9)-4,static_cast<int>(generator()%9)-4);
        x+=12.0*polar(1.0,2*precise::PI*(-130123.5)*t);
        if(t>.012&&t<.034)x+=45.0*polar(1.0,2*precise::PI*201234.5*t);
        if(t>.050&&t<.072)x+=50.0*polar(1.0,2*precise::PI*(-201234.5)*t);
        raw[n]=Complex(round(x.real()),round(x.imag()))/128.0;
    }
    return raw;
}

template<class Scanner,class Config,class Analyze>
static vector<Record> scan(Config& c,const vector<Complex>& raw,const vector<size_t>& chunks,Analyze analyze,bool inspect,bool expect_retention_failure=false) {
    vector<Record> rows;
    Scanner* active=nullptr;
    Scanner scanner(c,[&](const auto& candidate,const auto& context,const string& error){
        rows.push_back({candidate.id,candidate.trigger,candidate.first,candidate.stop,
            active->samplesProcessed(),candidate.coarse_hz,context,error,
            inspect&&error.empty()?analyze(context,candidate):string{}});
    });
    active=&scanner;
    size_t first=0,chunk=0;
    try {
        while(first<raw.size()) {
            const size_t count=min(chunks[chunk++%chunks.size()],raw.size()-first);
            scanner.pushIndexed(first,raw.data()+first,count);first+=count;
        }
    } catch(const exception& e) {
        if(!expect_retention_failure)throw;
        // An intentionally excessive hop expires retained context in the old
        // implementation. Preserve its failure reason and exact sample index.
        rows.push_back({0,0,0,0,scanner.samplesProcessed(),0,{},e.what(),{}});
        return rows;
    }
    require(!expect_retention_failure,"expected retained-context failure did not occur");
    require(scanner.samplesProcessed()==raw.size(),"sample total changed");
    bool rejected=false;
    try{scanner.pushIndexed(raw.size()+1,raw.data(),0);}catch(const exception&){rejected=true;}
    require(rejected,"discontinuous sample index accepted");
    scanner.finish();return rows;
}

template<class Config> static void configure(Config& c,double rate,size_t n,size_t hop,size_t pending) {
    c.sample_rate=rate;c.center_hz=1626250000;
    c.rf_min_hz=c.center_hz-250000;c.rf_max_hz=c.center_hz+250000;
    c.coarse_fft=n;c.coarse_hop=hop;c.max_pending=pending;
    c.decimation=max<size_t>(1,static_cast<size_t>(rate/100000));
}

int main(){try{
    // Window caching must remain exact when a plan changes input length and
    // zero-padding support, including the full transform after a short input.
    precise::FFT fast(4096);frequency_reference_precise::FFT old(4096);
    const auto raw=input(2024000);
    for(const size_t count:{4096u,1001u,1001u,2048u,4096u}) {
        fast.transform(raw,17,count);old.transform(raw,17,count);
        for(size_t k=0;k<4096;++k)require(fast.power(k)==old.power(k),"FFT/window power changed");
    }
    for(const auto& values:{vector<double>{1,6,4,3},vector<double>{9,1,4,4,7},vector<double>{-5}}) {
        auto work=values;
        require(precise::median(values)==frequency_reference_precise::median(values),"median changed");
        require(precise::medianInPlace(work)==frequency_reference_precise::median(values),"in-place median changed");
    }
    vector<double> empty;
    bool rejected_empty=false;
    try{precise::medianInPlace(empty);}catch(const exception&){rejected_empty=true;}
    require(rejected_empty,"empty median accepted");
    size_t total=0;
    for(const double rate:{1024000.0,2024000.0,2048000.0,2400000.0}) {
        const auto data=input(rate);
        for(const auto& chunks:{vector<size_t>{1,79,4097,65537,17},vector<size_t>{262144}}) {
            precise::Config c;frequency_reference_precise::Config r;
            configure(c,rate,4096,1024,128);configure(r,rate,4096,1024,128);
            precise::ToneEstimator estimator(c);frequency_reference_precise::ToneEstimator reference(r);
            auto a=scan<precise_stream::Scanner>(c,data,chunks,[&](const auto& x,const auto& p){return analysisText(precise_stream::analyze(x,p,estimator,c));},true);
            auto b=scan<frequency_reference_stream::Scanner>(r,data,chunks,[&](const auto& x,const auto& p){return analysisText(frequency_reference_stream::analyze(x,p,reference,r));},true);
            require(!a.empty(),"test generated no candidates");
            require(a==b,"candidate/context/analysis mismatch at rate "+to_string(rate));total+=a.size();
        }
    }
    // Exercise non-power-of-two hops, pending rejection, FFTs crossing ring
    // boundaries, and a hop larger than the entire retained-IQ buffer.
    for(const size_t hop:{333u,100000u}) {
        precise::Config c;frequency_reference_precise::Config r;
        configure(c,2024000,1024,hop,1);configure(r,2024000,1024,hop,1);
        const vector<size_t> chunks={100003,31,777};
        auto unused=[](const auto&,const auto&){return string{};};
        auto a=scan<precise_stream::Scanner>(c,raw,chunks,unused,false,hop==100000);
        auto b=scan<frequency_reference_stream::Scanner>(r,raw,chunks,unused,false,hop==100000);
        require(a==b,"nonstandard hop or pending-cap behavior changed");total+=a.size();
    }
    cout<<"PASS: exact FFT, candidate, IQ-context, analysis and sample-index parity ("<<total<<" candidate records).\n";
    return 0;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
