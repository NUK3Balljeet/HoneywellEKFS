#pragma once
// Continuous-sine diagnostics only. No Iridium burst/onset gate, RF correction,
// oscillator calibration, or edits to recorded bytes. FFT interpolation is a
// coarse health check; oscillator fitting must use the saved original IQ.
#include <fftw3.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <stdexcept>
#include <vector>
struct HfReferenceCheck {
    double peak_baseband_hz=0,peak_to_local_median_db=0,clip_fraction=0;
    bool reference_present=false,clipped=false;
};
class HfReferenceQuality {
    static constexpr size_t size=65536;
    fftw_complex* buffer;
    fftw_plan plan;
    std::vector<double> window,power;
public:
    HfReferenceQuality():buffer(fftw_alloc_complex(size)),plan(nullptr),window(size),power(size) {
        if(!buffer)throw std::runtime_error("Cannot allocate reference FFT");
        plan=fftw_plan_dft_1d(size,buffer,buffer,FFTW_FORWARD,FFTW_ESTIMATE);
        if(!plan){fftw_free(buffer);throw std::runtime_error("Cannot initialize reference FFT");}
        for(size_t i=0;i<size;++i)window[i]=.5*(1-std::cos(2*std::acos(-1.0)*i/(size-1)));
    }
    ~HfReferenceQuality(){fftw_destroy_plan(plan);fftw_free(buffer);}
    HfReferenceQuality(const HfReferenceQuality&)=delete;
    HfReferenceQuality& operator=(const HfReferenceQuality&)=delete;
    HfReferenceCheck inspect(const std::vector<unsigned char>& bytes,double rate,double expected_offset) {
        if(bytes.size()<2*size||bytes.size()%2)throw std::runtime_error("Insufficient/odd reference IQ");
        HfReferenceCheck result;size_t rail=0;
        for(auto byte:bytes)rail+=(byte==0||byte==255);
        result.clip_fraction=double(rail)/bytes.size();result.clipped=result.clip_fraction>=.001;
        for(size_t i=0;i<size;++i){buffer[i][0]=(double(bytes[2*i])-127.5)/128*window[i];buffer[i][1]=(double(bytes[2*i+1])-127.5)/128*window[i];}
        fftw_execute(plan);
        const auto low=static_cast<size_t>(std::ceil((expected_offset-10000)*size/rate));
        const auto high=static_cast<size_t>(std::floor((expected_offset+10000)*size/rate));
        if(low<1||high+1>=size/2||low>=high)throw std::runtime_error("Reference search outside positive Nyquist band");
        size_t peak=low;
        for(size_t i=low-1;i<=high+1;++i)power[i]=buffer[i][0]*buffer[i][0]+buffer[i][1]*buffer[i][1];
        // Find the peak after every power bin is initialized.
        for(size_t i=low;i<=high;++i)if(power[i]>power[peak])peak=i;
        std::vector<double> floor;floor.reserve(high-low);
        for(size_t i=low;i<=high;++i)if(std::abs(static_cast<long long>(i)-static_cast<long long>(peak))>10)floor.push_back(power[i]);
        auto middle=floor.begin()+floor.size()/2;std::nth_element(floor.begin(),middle,floor.end());
        const double noise=std::max(*middle,1e-30),amplitude=std::max(power[peak],1e-30);
        result.peak_to_local_median_db=10*std::log10(amplitude/noise);
        double delta=0;
        if(peak>low&&peak<high){const double a=std::log(std::max(power[peak-1],1e-30)),b=std::log(amplitude),c=std::log(std::max(power[peak+1],1e-30));
            const double denominator=a-2*b+c;if(std::abs(denominator)>1e-15)delta=std::clamp(.5*(a-c)/denominator,-.5,.5);}
        result.peak_baseband_hz=(peak+delta)*rate/size;
        result.reference_present=result.peak_to_local_median_db>=15&&!result.clipped;
        return result;
    }
};
