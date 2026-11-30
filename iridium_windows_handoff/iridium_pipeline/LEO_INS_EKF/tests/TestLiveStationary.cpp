// Logical real-time plumbing and real RF fixture checks; not a Pi benchmark.
#include "TestSupport.h"
#include "LiveStationary.h"
#include "LiveIqQueue.h"
#include "packet_stream.hpp"
#include "OrbitTime.h"
#include <chrono>
#include <random>
using namespace std;
using namespace leo;
using namespace leo::orbits;
namespace fs=std::filesystem;
namespace {
fs::path folder(const string& name){auto out=fs::path(LIVE_OUTPUT)/(name+to_string(chrono::steady_clock::now().time_since_epoch().count()));fs::create_directories(out);return out;}
void settings(const fs::path& p,bool fixed_height=false){ofstream out(p);out<<
    "initial_latitude_deg=45.0\ninitial_longitude_deg=-93.24\ninitial_ellipsoidal_height_m=250\n"
    "initial_position_std_m=2000\ndoppler_standard_deviation_hz=100\ndoppler_nis_gate=1000\n"
    "assume_exact_orbits_for_test=true\nassume_zero_transmitter_error_for_test=true\nassume_input_utc_exact_for_test=true\n";
    if(fixed_height)out<<"fixed_ellipsoidal_height_m=250\n";}
FrameOptions approximate(){FrameOptions f;f.approximate=true;return f;}
NavigationState truth(){auto s=test::state();s.position_ecef_m=geodeticToEcef({44.987374*earth::Pi/180,-93.231784*earth::Pi/180,250});return s;}
}
int main(){
    test::Suite suite;
    suite.run("bounded queue preserves indices, drains on close and fails on overflow",[]{
        LiveIqQueue q(2);LiveIqBlock a;a.first=50;a.bytes={1,2};test::check(q.push(a),"first block");
        a.first=51;test::check(q.push(a),"second block");q.close();
        LiveIqBlock out;test::check(q.pop(out)&&out.first==50,"FIFO acquisition index");test::check(q.pop(out)&&out.first==51,"second index");
        test::check(!q.pop(out)&&q.failure().empty(),"clean drain");
        LiveIqQueue limited(1);test::check(limited.push(a),"fill queue");test::check(!limited.push(a)&&!limited.failure().empty(),"never silently drop");
        test::check(!limited.pop(out),"failure does not replay stale queued data as live");
    });
    suite.run("causal decoded identity and Channel 3 feed the existing EKF",[]{
        for(const bool fixed_height:{false,true}) {
        const auto out=folder("identity_");settings(out/"test.ini",fixed_height);
        const fs::path tle=fs::path(LIVE_SOURCE)/"satellite_orbits/tle_data";
        const auto catalog=OrbitCatalog::load(newestElementFile(tle).path);
        LiveStationaryEstimator nav(out/"test.ini",tle,out);
        sdrutc::Model model;model.capture_id="SYNTHETIC";model.segment_id="SYNTHETIC";model.sample_rate=2048000;
        model.anchor_ns=static_cast<int64_t>(llround(catalog.elements().front().epoch_utc_s*1e9));
        model.quality="SYNTHETIC_TEST_ONLY";nav.setModel(model);
        const auto id=catalog.elements().front().norad_id;
        auto sat=[&](double t){return temeToEcef(catalog.teme(id,sdrutc::orbitSeconds(model.anchor_ns)+t),approximate());};
        auto frequency=[&](double t){auto s=sat(t);LiveFrequencyPoint point;
            point.timing=sdrutc::stamp(model,sdrutc::window(static_cast<uint64_t>(t*model.sample_rate),1));
            auto& m=point.measurement;m.candidate_id=csv::number(t);m.time_s=t;m.available_s=t+.1;m.snr_db=20;
            m.frequency_hz=Channel3NominalHz+predictDoppler(truth(),s,Channel3NominalHz,0).frequency_hz;
            m.quality_pass=true;m.quality_flag="PASS_TONE_COHERENCE";return point;};
        nav.frequencies({frequency(0)},.1);test::check(nav.accepted()==0,"no identity means no position");
        test::throws([&]{nav.state();},"initial seed cannot masquerade as an estimate");
        auto ira=[&](double t){const auto s=sat(t);csv::Row row;
            row["time_ms"]=csv::number(t*1000);row["satellite_id"]="TEST-ID";row["position_type"]="spacecraft_position";
            row["header_id_usable"]="1";row["demod_id"]="TEST-"+csv::number(t);row["review_status"]="HEADER_BCH_PARITY_OK";
            row["frequency_hz"]=csv::number(Channel7NominalHz+predictDoppler(truth(),s,Channel7NominalHz,0).frequency_hz);
            row["ecef_x_km"]=csv::number(s.position_m.x()/1000);row["ecef_y_km"]=csv::number(s.position_m.y()/1000);row["ecef_z_km"]=csv::number(s.position_m.z()/1000);
            nav.ira(row,t+.1);
        };
        ira(1);ira(3);
        nav.frequencies({frequency(4)},4.1);nav.frequencies({frequency(5)},5.1);
        test::check(nav.accepted()==0,"three points of causal radio continuity required");
        for(double t=6;t<=20;++t)nav.frequencies({frequency(t)},t+.1);
        test::check(nav.accepted()>0&&nav.state().position_ecef_m.allFinite(),"real navigation core receives Doppler");
        test::near(nav.state().velocity_ecef_m_s.norm(),0,0,"no IMU, receiver remains stationary");
        const auto count=nav.accepted();nav.frequencies({frequency(19)},21);
        test::check(nav.accepted()==count,"no old reception can rewind EKF");nav.flush();
        const auto rows=csv::read((out/"stationary_position_estimates.csv").string());
        test::check(!rows.empty()&&csv::get(rows.back(),"mode")=="EXPERIMENTAL_STATIONARY_ESTIMATE","updates logged");
        if(fixed_height)for(const auto& row:rows)
            test::near(csv::numeric(row,"ellipsoidal_height_m"),250,1e-6,"live adapter constrains actual/logged WGS84 height");
        }
    });
    suite.run("live packet stream decodes original known IQ fixture without file rereads",[]{
        const auto out=folder("radio_");vector<csv::Row> decoded;
        PacketStream packets(out,2400000,1625800000,[&](const auto& row){decoded.push_back(row);});
        const auto input=fs::path(LIVE_SOURCE)/"../tests/fixtures/ira_u8.iq";
        ifstream in(input,ios::binary);test::check(bool(in),"known RF fixture exists");
        vector<unsigned char> block(65536);uint64_t first=0;
        // This clip is only 32 ms, shorter than the detector's 512-frame noise
        // history. Supply explicit SYNTHETIC noise pre-roll, not a forced ID.
        mt19937 random(74);normal_distribution<double> noise(127.4,.7);
        for(int i=0;i<80;++i){for(auto& byte:block)byte=static_cast<unsigned char>(clamp(lround(noise(random)),0L,255L));
            packets.push(first,block.data(),block.size()/2);first+=block.size()/2;}
        while(in.read(reinterpret_cast<char*>(block.data()),block.size())||in.gcount()){
            const auto count=static_cast<size_t>(in.gcount());test::check(count%2==0,"interleaved IQ");
            packets.push(first,block.data(),count/2);first+=count/2;
        }packets.finish();
        test::check(!decoded.empty(),"at least one IRA payload from real RF fixture");
        for(const auto& row:decoded)test::check(csv::get(row,"kind")=="IRA"&&csv::numeric(row,"frequency_hz")>1626000000&&
            csv::get(row,"satellite_id")=="72"&&csv::get(row,"spot_beam_id")=="33"&&csv::get(row,"x_units_4km")=="-406"&&
            csv::get(row,"y_units_4km")=="-1173"&&csv::get(row,"z_units_4km")=="1286","known RF payload preserved");
        test::throws([&]{packets.push(first+1,block.data(),1);},"index discontinuity rejected");
    });
    suite.run("stage timings include completed and failing stages without fabricated navigation",[]{
        const auto out=folder("profile_");settings(out/"test.ini");
        const fs::path tle=fs::path(LIVE_SOURCE)/"satellite_orbits/tle_data";
        LiveRadioPipeline pipeline(2048000,1626250000,out/"test.ini",tle,out,[]{return 1.0;});
        sdrutc::Model model;model.capture_id="SYNTHETIC_PROFILE";model.segment_id="SYNTHETIC_PROFILE";
        model.sample_rate=2048000;model.anchor_ns=1795485594420069143LL;model.quality="SYNTHETIC_TEST_ONLY";pipeline.setModel(model);
        vector<unsigned char> iq(262144,128);pipeline.push(0,iq.data(),iq.size()/2);
        const auto timing=pipeline.lastBlockTiming();
        for(double t:{timing.packet_decode_and_seed_s,timing.frequency_estimation_and_log_s,timing.channel3_orbit_ekf_s})
            test::check(isfinite(t)&&t>=0,"finite nonnegative stage duration");
        test::check(timing.packet_decode_and_seed_s+timing.frequency_estimation_and_log_s>0,"actual wall work measured");
        test::check(pipeline.accepted()==0,"profile cannot invent a Doppler observation");
        test::throws([&]{pipeline.push(1,iq.data(),1);},"discontinuity still rejected");
        const auto failed=pipeline.lastBlockTiming();
        test::check(failed.packet_decode_and_seed_s>=0&&failed.frequency_estimation_and_log_s==0&&failed.channel3_orbit_ekf_s==0,
                    "later stages not claimed after failing packet input");
        pipeline.finish();
    });
    return suite.finish();
}
