#include "packet_stream.hpp"
#include "packet_decoder.hpp"
using namespace std;
// Same radio options as the standalone decoder, one definition per program.
int verbose=0,use_gardner=1,use_chase=0;
char* save_bursts_dir=nullptr;
struct PacketStream::Implementation {
    Decoder decoder;
    ofstream cleaner;
    const vector<string> cleaner_columns={"kind","time_ms","frequency_hz","snr_db","satellite_id","spot_beam_id","position_type",
        "x_units_4km","y_units_4km","z_units_4km","ecef_x_km","ecef_y_km","ecef_z_km","geocentric_latitude_deg",
        "geodetic_latitude_deg","longitude_deg","wgs84_model_altitude_km","toolkit_approx_altitude_km","radius_km",
        "nominal_channel7_offset_hz","header_id_usable","review_status"};
    unique_ptr<burst_detector_t,void(*)(burst_detector_t*)> detector;
    uint64_t next=0;
    double rate;
    Implementation(const filesystem::path& out,double fs,double center,function<void(const csv::Row&)> callback,double threshold):
        decoder(out),cleaner(out/"decoded_ira_cleaner_review.csv"),detector(nullptr,burst_detector_destroy),rate(fs) {
        if(!cleaner)throw runtime_error("Cannot create cleaner IRA review");
        csv::write(cleaner,cleaner_columns);
        decoder.sample_rate=fs;
        decoder.on_ira=[this,callback=move(callback)](const csv::Row& row){
            csv::write(cleaner,cleaner_columns,row);if(!cleaner)throw runtime_error("Cleaner IRA write failed");if(callback)callback(row);
        };
        simd_init(SIMD_SCALAR);
        burst_config_t config{};config.center_frequency=center;config.sample_rate=fs;config.threshold=static_cast<float>(threshold);
        detector.reset(burst_detector_create(&config));
        downmix_config_t down{};down.input_sample_rate=fs;down.output_sample_rate=300000;
        decoder.downmix=burst_downmix_create(&down);
        if(!detector||!decoder.downmix)throw runtime_error("Cannot initialize live packet decoder");
    }
};
PacketStream::PacketStream(const filesystem::path& out,double fs,double center,function<void(const csv::Row&)> callback,double threshold):
    p(make_unique<Implementation>(out,fs,center,move(callback),threshold)){}
PacketStream::~PacketStream()=default;
void PacketStream::push(uint64_t first,const unsigned char* iq,size_t count){
    if(first!=p->next||count>numeric_limits<uint64_t>::max()-p->next||(!iq&&count))throw runtime_error("Packet stream sample discontinuity");
    // Keep the original file decoder's 32768-sample feed size. Large USB blocks
    // must not overwrite the detector's retained burst support before emission.
    vector<float> samples(2*min<size_t>(32768,count));
    for(size_t offset=0;offset<count;){
        const size_t take=min<size_t>(32768,count-offset);
        // Preserve the tested decoder's offset-binary centering exactly.
        for(size_t i=0;i<2*take;++i)samples[i]=(static_cast<int>(iq[2*offset+i])-128)/128.0f;
        p->next+=take;p->decoder.sample_limit=p->next;
        burst_detector_feed_cf32(p->detector.get(),samples.data(),take,Decoder::callback,&p->decoder);
        offset+=take;
    }
}
void PacketStream::finish(){
    vector<float> zeros(2*32768,0);
    for(uint64_t n=0;n<static_cast<uint64_t>(ceil(p->rate*.14));n+=32768)
        burst_detector_feed_cf32(p->detector.get(),zeros.data(),32768,Decoder::callback,&p->decoder);
    flush();
}
void PacketStream::flush(){p->decoder.finish();p->cleaner.flush();if(!p->cleaner)throw runtime_error("Cleaner IRA write failed");}
uint64_t PacketStream::iraCount()const{return p->decoder.decoded_ira;}
