// Known-answer IQ, FFT/phase, real-packet, rate and parity regression tests.
#include "iq_reader.hpp"
#include "csv.hpp"
#include "tone_estimator.hpp"
#include "message_decoder.hpp"
#include "radio/burst_downmix.h"
#include "radio/qpsk_demod.h"
#include "radio/simd_kernels.h"
#include <filesystem>
#include <iostream>
using namespace std;
int verbose=0,use_gardner=1,use_chase=0;
char* save_bursts_dir=nullptr;
void check(bool condition,const string& message) { if(!condition)throw runtime_error(message); }
void near(double actual,double expected,double tolerance,const string& message) {
    check(abs(actual-expected)<=tolerance,message+": "+to_string(actual)+" expected "+to_string(expected));
}
int main(int argc,char** argv) {
    try {
        check(argc==2,"Pass tests/fixtures/ira_u8.iq");
        auto fixture=filesystem::absolute(argv[1]);
        auto directory=fixture.parent_path();
        auto quoted=csv::split("one,\"two,three\",\"four\"\"five\",");
        check(quoted.size()==4&&quoted[1]=="two,three"&&quoted[2]=="four\"five"&&quoted[3].empty(),"CSV quoted fields");
        for(const string format:{"u8","s8","s16le","f32le"}) {
            auto path=directory/("test_"+format+".iq");ofstream output(path,ios::binary);
            vector<unsigned char> bytes;vector<double> expected;
            if(format=="u8"){bytes={0,255,128,127};expected={-127.5/128,127.5/128,.5/128,-.5/128};}
            if(format=="s8"){bytes={128,127,0,255};expected={-1,127.0/128,0,-1.0/128};}
            if(format=="s16le"){bytes={0,0,255,127,0,128,255,255};expected={0,32767.0/32768,-1,-1.0/32768};}
            if(format=="f32le") {
                for(float value:{-.5f,.5f,1.f,-1.f}){uint32_t bits;memcpy(&bits,&value,4);for(int k=0;k<4;++k)bytes.push_back((bits>>(8*k))&255);}
                expected={-.5,.5,1,-1};
            }
            output.write(reinterpret_cast<char*>(bytes.data()),bytes.size());output.close();
            vector<complex<double>> values(2);{iq::Reader reader(path,format);check(reader.read(values.data(),2)==2,"IQ pair count");}
            near(values[0].real(),expected[0],1e-12,"IQ I0");near(values[0].imag(),expected[1],1e-12,"IQ Q0");
            near(values[1].real(),expected[2],1e-12,"IQ I1");near(values[1].imag(),expected[3],1e-12,"IQ Q1");
            filesystem::remove(path);
        }
        for(double rate:{1000000.0,2000000.0,2400000.0,2560000.0}) {
            precise::Config config;config.sample_rate=rate;config.decimation=max<size_t>(1,llround(rate/100000));
            config.narrow_taps=static_cast<size_t>(llround(769*rate/2400000))|1;
            config.wide_taps=static_cast<size_t>(llround(257*rate/2400000))|1;
            precise::ToneEstimator estimator(config);
            vector<complex<double>> tone(static_cast<size_t>(rate*.012));
            double truth=rate*.1+187.25,coarse=rate*.1;
            for(size_t n=0;n<tone.size();++n)tone[n]=polar(.3,2*precise::PI*truth*n/rate+.41);
            auto result=estimator.estimate(tone,0,llround(rate*.004),llround(rate*.00606),coarse);
            check(result.phase_valid&&result.fft_valid,"Known tone estimates finite");
            near(result.phase_offset_hz,truth,.01,"Known phase frequency");
            near(result.fft_offset_hz,truth,1.0,"Known FFT interpolation");
        }
        iq::Reader real(fixture,"u8");vector<complex<double>> samples(real.samples);
        check(real.read(samples.data(),samples.size())==samples.size(),"Real fixture size");
        simd_init(SIMD_SCALAR);
        for(double rate:{1000000.0,2000000.0,2400000.0,2560000.0,2500001.0}) {
            // Channelize the real packet before resampling; interpolation now
            // acts on its narrow modulation bandwidth, not a 473-kHz carrier.
            vector<complex<double>> base(samples.size());
            for(size_t n=0;n<base.size();++n)base[n]=(samples[n]-complex<double>(.5/128,.5/128))*polar(1.0,-2*precise::PI*472641.1066771*n/2400000);
            vector<Complex> converted(static_cast<size_t>((base.size()-1)*rate/2400000));
            double target_offset=rate*.1;
            for(size_t n=0;n<converted.size();++n) {
                double position=n*2400000/rate;size_t i=static_cast<size_t>(position);double fraction=position-i;
                auto value=(base[i]*(1-fraction)+base[i+1]*fraction)*polar(1.0,2*precise::PI*target_offset*n/rate);
                converted[n]=Complex(static_cast<float>(value.real()),static_cast<float>(value.imag()));
            }
            int fft=1<<static_cast<int>(round(log2(rate/1000)));
            burst_data_t burst{};burst.center_frequency=1626200000;burst.sample_rate=rate;burst.fft_size=fft;
            burst.info.center_bin=fft/2+static_cast<int>(llround(target_offset*fft/rate));burst.num_samples=converted.size();burst.samples=converted.data();
            downmix_config_t dc{};dc.input_sample_rate=rate;dc.output_sample_rate=300000;
            auto* mixer=burst_downmix_create(&dc);downmix_frame_t* frame=nullptr;
            check(burst_downmix_process(mixer,&burst,&frame)==1,"Real packet downmix at "+to_string(rate));
            demod_frame_t* demod=nullptr;check(qpsk_demod(frame,&demod)==1,"Real packet demod at "+to_string(rate));
            Burst packet;for(int i=0;i<demod->n_bits;++i)packet.bits+=char('0'+demod->bits[i]);reverseSymbolBits(packet.bits);
            IraFrame decoded;check(decodeIra(packet,decoded),"Real IRA header at "+to_string(rate));
            check(decoded.sat==72&&decoded.beam==33&&decoded.x==-406&&decoded.y==-1173&&decoded.z==1286,"Real IRA fields at "+to_string(rate));
            cout<<"Real IRA known-answer passed at "<<setprecision(17)<<rate<<" samples/s; internal "<<dc.output_sample_rate<<"\n";
            if(rate==2400000) {
                near(decoded.altitudeGeodeticKm,782.29059485566,1e-6,"WGS84 height");
                auto flip=[](Burst& b,int bit){int p=24+2*(47-3*(bit/2))+(bit%2==0?1:0);b.bits[p]=b.bits[p]=='0'?'1':'0';};
                for(int errors:{1,2}) {
                    auto bad=packet;for(int i=0;i<errors;++i)flip(bad,i);IraFrame repaired;
                    check(decodeIra(bad,repaired)&&repaired.sat==72&&repaired.x==-406,"BCH repair");
                }
                auto bad=packet;flip(bad,0);flip(bad,31);IraFrame flagged;
                check(decodeIra(bad,flagged)&&flagged.headerParityFailures>0,"Bad parity explicitly flagged");
            }
            free(demod->bits);free(demod->llr);free(demod);free(frame->samples);free(frame);burst_downmix_destroy(mixer);
        }
        cout<<"PASS: IQ formats, CSV quoting, known FFT/phase tones, real IRA fields across five rates, WGS84 and BCH/parity.\n";
        return 0;
    } catch(const exception& error){cerr<<"TEST FAILED: "<<error.what()<<'\n';return 1;}
}
