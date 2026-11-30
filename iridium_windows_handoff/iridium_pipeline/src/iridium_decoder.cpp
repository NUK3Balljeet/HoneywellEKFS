// Original file decoder; shared packet mathematics also serves live input.
#include "packet_decoder.hpp"
int verbose=0, use_gardner=1, use_chase=0;
char* save_bursts_dir=nullptr;

int main(int argc,char** argv) {
    try {
        fs::path input,out;string format;double rate=0,center=0,threshold=16,max_seconds=INFINITY;
        for(int i=1;i<argc;++i) {
            string key=argv[i];if(i+1>=argc)throw runtime_error("Missing value for "+key);
            string value=argv[++i];
            if(key=="--input")input=value;else if(key=="--out")out=value;else if(key=="--format")format=value;
            else if(key=="--sample-rate")rate=stod(value);else if(key=="--center")center=stod(value);
            else if(key=="--threshold-db")threshold=stod(value);else if(key=="--max-seconds")max_seconds=stod(value);
            else throw runtime_error("Unknown decoder option "+key);
        }
        if(input.empty()||out.empty()||!isfinite(rate)||rate<100000||rate>50000000||!isfinite(center)||center<=0||!(max_seconds>0))
            throw runtime_error("Require input, output, format, positive center and sample rate 100 kS/s..50 MS/s.");
        iq::Reader reader(input,format);
        if(fs::exists(out))throw runtime_error("Decoder output exists; select a fresh directory.");
        fs::create_directories(out); Decoder decoder(out);
        decoder.sample_rate=rate; decoder.sample_limit=reader.samples;
        if(isfinite(max_seconds))decoder.sample_limit=min(decoder.sample_limit,static_cast<uint64_t>(max_seconds*rate));
        simd_init(SIMD_SCALAR);
        const int decimation=max(1,static_cast<int>(floor(rate/300000.0)));
        const double actual_rate=300000.0;
        burst_config_t config{};config.center_frequency=center;config.sample_rate=rate;config.threshold=static_cast<float>(threshold);
        unique_ptr<burst_detector_t,void(*)(burst_detector_t*)> detector(burst_detector_create(&config),burst_detector_destroy);
        downmix_config_t down_config{};down_config.output_sample_rate=actual_rate;down_config.input_sample_rate=rate;
        decoder.downmix=burst_downmix_create(&down_config);
        vector<complex<double>> block(32768);vector<float> interleaved(block.size()*2);
        uint64_t processed=0;
        while(processed<decoder.sample_limit) {
            size_t count=static_cast<size_t>(min<uint64_t>(block.size(),decoder.sample_limit-processed));
            if(reader.read(block.data(),count)!=count)throw runtime_error("Incomplete IQ read.");
            for(size_t i=0;i<count;++i) {
                // Preserve offset-binary centering used by the tested RF decoder.
                const auto z=block[i]-(format=="u8"?complex<double>(.5/128.0,.5/128.0):complex<double>{});
                interleaved[2*i]=static_cast<float>(z.real());interleaved[2*i+1]=static_cast<float>(z.imag());
            }
            burst_detector_feed_cf32(detector.get(),interleaved.data(),count,Decoder::callback,&decoder);
            processed+=count;
        }
        // Drain detector state using explicit padding, excluded from observations.
        fill(interleaved.begin(),interleaved.end(),0.0f);
        for(uint64_t n=0;n<static_cast<uint64_t>(ceil(rate*.14));n+=block.size())
            burst_detector_feed_cf32(detector.get(),interleaved.data(),block.size(),Decoder::callback,&decoder);
        decoder.finish();
        ofstream metadata(out/"decoder_metadata.json");
        metadata<<setprecision(17)<<"{\"samples_processed\":"<<processed<<",\"sample_rate_hz\":"<<rate
            <<",\"internal_rate_hz\":"<<actual_rate<<",\"integer_decimation\":"<<decimation
            <<",\"detected_bursts\":"<<decoder.bursts<<",\"downmixed_frames\":"<<decoder.frames
            <<",\"ira_frames\":"<<decoder.decoded_ira<<",\"ims_frames\":"<<decoder.decoded_ims
            <<",\"position_classification\":\"WGS84_height_heuristic\"}\n";
        metadata.close();if(!metadata)throw runtime_error("Decoder metadata write failed.");
        cout<<"Decoded "<<decoder.decoded_ira<<" IRA and "<<decoder.decoded_ims<<" IMS frames from "<<processed<<" complex samples.\n";
        return 0;
    } catch(const exception& error) { cerr<<"Decoder error: "<<error.what()<<'\n';return 1; }
}
