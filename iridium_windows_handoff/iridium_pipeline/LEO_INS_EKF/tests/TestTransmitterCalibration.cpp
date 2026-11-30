// Synthetic independent-calibration/held-out-navigation checks. No hardware claim.
#include "TestSupport.h"
#include "KnownPositionTransmitterCalibration.h"
#include "RtlSdrV3Oscillator.h"
#include "StationarySettings.h"
#include "LiveStationary.h"
#include "OrbitTime.h"
#include <chrono>
#include <sstream>
#include <set>
using namespace std;using namespace leo;using namespace leo::orbits;
namespace fs=std::filesystem;
KnownPositionTxPolicy policy(){KnownPositionTxPolicy p;p.reference_ecef_m=test::state().position_ecef_m;p.epsilon0=7e-7;p.drift0=5e-10;return p;}
DopplerObservation point(double t,int satellite,double offset){
    auto p=policy();auto r=test::state();r.position_ecef_m=p.reference_ecef_m;r.fractional_frequency_bias=p.epsilon0+p.drift0*t;
    auto o=test::doppler(r);o.time_s=t;o.utc_unix_s=1800000000+t;o.satellite_id=to_string(10001+satellite);o.satellite.satellite_id=o.satellite_id;
    o.nominal_frequency_hz=Channel3NominalHz;o.satellite.position_m+=Vector3(1000*satellite,0,0);
    o.measured_doppler_hz=predictDoppler(r,o.satellite,o.nominal_frequency_hz,offset).frequency_hz;return o;
}
void liveFixture(const fs::path& out,bool additions=false,unsigned ira_confirmations=2){
    fs::create_directories(out);ofstream cfg(out/"test.ini");cfg<<setprecision(17)
        <<"initial_latitude_deg=44.9799297\ninitial_longitude_deg=-93.2343712\ninitial_ellipsoidal_height_m=279\nfixed_ellipsoidal_height_m=279\n"
        <<"initial_position_std_m=1000\ndoppler_standard_deviation_hz=100\ndoppler_nis_gate=25\n"
        <<"assume_exact_orbits_for_test=true\nassume_zero_transmitter_error_for_test=false\nassume_input_utc_exact_for_test=true\n"
        <<"oscillator_calibration_file="<<(fs::path(LIVE_SOURCE)/"config/rtl_sdr_hf_provisional_20261125.ini").string()<<'\n'
        <<"transmitter_calibration_first=true\nassume_calibration_position_exact_for_test=true\n"
        <<"calibration_latitude_deg=44.98737\ncalibration_longitude_deg=-93.23177\ncalibration_ellipsoidal_height_m=279\n"
        <<"tx_calibration_min_points=30\ntx_calibration_min_satellites="<<(additions?3:2)<<"\ntx_calibration_min_span_s=30\ntx_calibration_max_residual_hz=1\ntx_calibration_validity_s=600\n"
        <<"tx_calibration_add_satellites="<<(additions?"true":"false")<<"\nira_position_confirmations="<<ira_confirmations<<'\n';cfg.close();
    auto truth=test::state();truth.position_ecef_m=geodeticToEcef({44.98737*earth::Pi/180,-93.23177*earth::Pi/180,279});
    const fs::path tle=fs::path(LIVE_SOURCE)/"satellite_orbits/tle_data";auto catalog=OrbitCatalog::load(newestElementFile(tle).path);
    sdrutc::Model model;model.capture_id="SYNTHETIC_TX_CALIBRATION";model.segment_id="SYNTHETIC_TX_CALIBRATION";model.sample_rate=2024000;
    model.anchor_ns=static_cast<int64_t>(llround(catalog.elements().front().epoch_utc_s*1e9));model.quality="SYNTHETIC_TEST_ONLY";
    FrameOptions frames;frames.approximate=true;
    vector<pair<double,string>> choices;
    for(const auto& e:catalog.elements()){auto sat=temeToEcef(catalog.teme(e.norad_id,sdrutc::orbitSeconds(model.anchor_ns)),frames);choices.emplace_back(predictDoppler(truth,sat,Channel3NominalHz,0).frequency_hz,e.norad_id);}
    sort(choices.begin(),choices.end());test::check(choices.back().first-choices.front().first>15000,"two separated synthetic satellite tracks");
    vector<string> ids={choices.front().second,choices.back().second};const double offsets[]={120,-80,50,180};
    if(additions){ids={choices.front().second};double previous=choices.front().first;
        for(const auto& c:choices)if(c.first-previous>14000){ids.push_back(c.second);previous=c.first;if(ids.size()==4)break;}
        test::check(ids.size()==4,"four separated synthetic tracks for incremental calibration");}
    const int startup=additions?3:2;
    LiveStationaryEstimator nav(out/"test.ini",tle,out);nav.setModel(model);
    auto sat=[&](int i,int64_t utc){return temeToEcef(catalog.teme(ids[i],sdrutc::orbitSeconds(utc)),frames);};
    auto receiver=[&](double t){auto r=truth;r.fractional_frequency_bias=rtl_sdr_v3::InitialEpsilon+rtl_sdr_v3::InitialDriftSInv*t;return r;};
    auto seed=[&](double t,int i,bool usable=true){auto s=sat(i,model.anchor_ns+static_cast<int64_t>(t*1e9));csv::Row row;
        row["time_ms"]=csv::number(t*1000);row["satellite_id"]="TEST-ID-"+to_string(i);row["position_type"]="spacecraft_position";
        row["header_id_usable"]=usable?"1":"0";row["demod_id"]="IRA-"+to_string(i)+"-"+csv::number(t);row["review_status"]=usable?"HEADER_BCH_PARITY_OK":"REVIEW_HEADER_PARITY_OR_END";
        row["frequency_hz"]=csv::number(Channel7NominalHz+predictDoppler(receiver(t),s,Channel7NominalHz,offsets[i]).frequency_hz);
        row["ecef_x_km"]=csv::number(s.position_m.x()/1000);row["ecef_y_km"]=csv::number(s.position_m.y()/1000);row["ecef_z_km"]=csv::number(s.position_m.z()/1000);
        nav.ira(row,t+.1);
    };
    if(ira_confirmations==1){seed(.5,0,false);test::check(nav.status().find("NORAD_confirmed=0")!=string::npos,"one unusable header still cannot confirm identity");}
    for(int i=0;i<startup;++i)seed(1.,i);
    if(ira_confirmations==1)test::check(nav.status().find("NORAD_confirmed="+to_string(startup))!=string::npos,"one eligible IRA packet per satellite confirms identity immediately");
    else {test::check(nav.status().find("NORAD_confirmed=0")!=string::npos,"two-packet policy remains tentative after one IRA");for(int i=0;i<startup;++i)seed(3.,i);}
    bool guard_probed=false;
    for(int t=4;t<=(additions?150:100);++t){vector<LiveFrequencyPoint> points;
        if(additions&&(t==61||(ira_confirmations>1&&t==63)))seed(t,3);
        const int count=additions&&t>=64?4:startup;
        for(int i=0;i<count;++i){LiveFrequencyPoint p;
            if(additions&&t==80&&i==3)continue; // Delivered separately after navigation below.
            double shift=additions?.04*i:0;
            if(additions&&t==81&&i==3)shift=.08; // Same-batch calibration gets first reservation.
            p.timing=sdrutc::stamp(model,sdrutc::window(static_cast<uint64_t>((t+shift)*model.sample_rate),4149));
            auto s=sat(i,p.timing.utc_ns);double time=static_cast<double>(p.timing.relative_s);
            auto& m=p.measurement;m.candidate_id=to_string(i)+"-"+to_string(t);m.time_s=time;m.available_s=t+(additions?.3:.1);m.snr_db=30;
            m.frequency_hz=Channel3NominalHz+predictDoppler(receiver(time),s,Channel3NominalHz,offsets[i]).frequency_hz;
            m.quality_pass=true;m.quality_flag="PASS_TONE_COHERENCE";points.push_back(p);}
        nav.frequencies(points,t+(additions?.3:.1));
        if(additions&&t==80){
            LiveFrequencyPoint p;p.timing=sdrutc::stamp(model,sdrutc::window(static_cast<uint64_t>((t+.081)*model.sample_rate),4149));
            auto s=sat(3,p.timing.utc_ns);double time=static_cast<double>(p.timing.relative_s);auto& m=p.measurement;
            m.candidate_id="3-80";m.time_s=time;m.available_s=t+.4;m.snr_db=30;
            m.frequency_hz=Channel3NominalHz+predictDoppler(receiver(time),s,Channel3NominalHz,offsets[3]).frequency_hz;
            m.quality_pass=true;m.quality_flag="PASS_TONE_COHERENCE";nav.frequencies({p},t+.4);
        }
        if(t<=30)test::check(nav.accepted()==0,"reference calibration cannot produce early position estimates");
        if(!additions&&!guard_probed&&fs::exists(out/"transmitter_calibration.csv")){
            guard_probed=true;test::check(nav.accepted()==0,"freeze itself produces no navigation update");
            LiveFrequencyPoint p;p.timing=sdrutc::stamp(model,sdrutc::window(static_cast<uint64_t>(t*model.sample_rate)+5000,4149));
            auto s=sat(0,p.timing.utc_ns);double time=static_cast<double>(p.timing.relative_s);auto& m=p.measurement;
            m.candidate_id="GUARD-PROBE";m.time_s=time;m.available_s=t+.2;m.snr_db=30;
            m.frequency_hz=Channel3NominalHz+predictDoppler(receiver(time),s,Channel3NominalHz,offsets[0]).frequency_hz;
            m.quality_pass=true;m.quality_flag="PASS_TONE_COHERENCE";nav.frequencies({p},t+.2);
            test::check(nav.accepted()==0,"additional post-calibration guard prevents immediate data reuse");
        }
        if(additions&&t==90){ // Navigation must not consume recently reserved calibration IQ.
            LiveFrequencyPoint p;p.timing=sdrutc::stamp(model,sdrutc::window(static_cast<uint64_t>((t+.125)*model.sample_rate),4149));
            auto s=sat(0,p.timing.utc_ns);double time=static_cast<double>(p.timing.relative_s);auto& m=p.measurement;
            m.candidate_id="ADDITIONAL-NAV-GUARD";m.time_s=time;m.available_s=t+.4;m.snr_db=30;
            m.frequency_hz=Channel3NominalHz+predictDoppler(receiver(time),s,Channel3NominalHz,offsets[0]).frequency_hz;
            m.quality_pass=true;m.quality_flag="PASS_TONE_COHERENCE";nav.frequencies({p},t+.4);
        }
    }
    nav.flush();test::check(nav.accepted()>0,"held-out future observations reach existing EKF after freeze");
    auto evidence=csv::read((out/"transmitter_calibration_observations.csv").string());auto observations=csv::read((out/"channel3_doppler_observations.csv").string());
    auto navigation=csv::read((out/"navigation_doppler_observations.csv").string());auto positions=csv::read((out/"stationary_position_estimates.csv").string());
    if(ira_confirmations==1){bool first=false,second=false,third=false;
        for(const auto& row:csv::read((out/"channel3_measurements.csv").string())){
            const auto id=csv::get(row,"candidate_id");
            if(id=="0-4")first=csv::get(row,"norad_status")=="confirmed"&&csv::get(row,"radio_confirmed")=="0";
            if(id=="0-5")second=csv::get(row,"radio_confirmed")=="0";
            if(id=="0-6")third=csv::get(row,"radio_confirmed")=="1";
        }
        test::check(first&&second&&third,"one IRA identity still requires three Channel 3 continuity points");
    }
    set<string> calibration_ids;for(const auto& e:evidence)calibration_ids.insert(csv::get(e,"candidate_id"));
    uint64_t last=0;for(const auto& o:observations)if(calibration_ids.count(csv::get(o,"candidate_id")))last=max(last,static_cast<uint64_t>(stoull(csv::get(o,"last_sample_index"))));
    for(const auto& o:navigation){test::check(!calibration_ids.count(csv::get(o,"candidate_id")),"calibration IDs never reused for navigation");
        test::check(stoull(csv::get(o,"first_sample_index"))>last,"original IQ intervals do not overlap calibration");
        test::check(sdrutc::fromRecord(o).has_value(),"original precise sample UTC survives export");}
    test::check(!positions.empty()&&csv::numeric(positions.front(),"time_s")>30,"position output starts after calibration");
    bool guarded=false;for(const auto& row:csv::read((out/"channel3_measurements.csv").string()))
        if(csv::get(row,"candidate_id")=="GUARD-PROBE")guarded=csv::get(row,"ekf_status")=="CALIBRATION_SAMPLES_NOT_REUSED_FOR_NAVIGATION";
    if(!additions)test::check(guarded,"near-boundary confirmed measurement reaches and is rejected by the reuse guard");
    auto first=geodeticToEcef({csv::numeric(positions.front(),"latitude_deg")*earth::Pi/180,csv::numeric(positions.front(),"longitude_deg")*earth::Pi/180,279});
    test::check((first-truth.position_ecef_m).norm()>100,"first updated position was not assigned the known calibration site");
    auto checks=csv::read((out/"transmitter_calibration_validation.csv").string());test::check(checks.size()==static_cast<size_t>(startup),"startup calibration checks saved");
    for(const auto& c:checks){auto it=find(ids.begin(),ids.end(),csv::get(c,"norad_id"));test::check(it!=ids.end(),"known frozen satellite");double expected=offsets[it-ids.begin()];test::near(csv::numeric(c,"offset_hz"),expected,1e-5,"known synthetic TX offset recovered");}
    auto frozen=stationary::settings((out/"navigation_settings.ini").string());
    test::check(!stationary::transmitterCalibrationFirst(frozen)&&!frozen.count("calibration_latitude_deg"),"frozen navigation config contains no reference position");
    test::near(stationary::numeric(frozen.at("initial_latitude_deg"),"latitude"),44.9799297,0,"offset initial guess preserved");
    test::check(!frozen.count("tx_calibration_add_satellites"),"replay contains no known-position enrollment policy");
    test::check(!frozen.count("ira_position_confirmations"),"navigation replay uses saved identities rather than confirming them again");
    if(additions){
        const auto added=csv::read((out/"additional_transmitter_calibration_validation.csv").string());
        test::check(added.size()==1&&csv::get(added[0],"norad_id")==ids[3],"exactly one later satellite qualified");
        test::near(csv::numeric(added[0],"offset_hz"),offsets[3],1e-5,"later offset uses known site, independent of EKF position");
        const auto table=csv::read((out/"transmitter_calibration.csv").string());test::check(table.size()==4,"combined replay table includes fourth satellite");
        for(const auto& c:checks){auto it=find_if(table.begin(),table.end(),[&](const auto& r){return csv::get(r,"norad_id")==csv::get(c,"norad_id");});
            test::check(it!=table.end(),"startup correction remains in combined table");test::near(csv::numeric(*it,"offset_hz"),csv::numeric(c,"offset_hz"),0,"startup coefficient never refitted");}
        const auto extra=csv::read((out/"additional_transmitter_calibration_observations.csv").string());
        for(const auto& e:extra)test::check(calibration_ids.insert(csv::get(e,"candidate_id")).second,"unique additional calibration candidate");
        vector<csv::Row> calibration_rows;
        for(const auto& o:observations)if(calibration_ids.count(csv::get(o,"candidate_id")))calibration_rows.push_back(o);
        bool fourth=false,other_during=false;double first_extra=csv::numeric(extra.front(),"time_s"),end_extra=csv::numeric(added[0],"added_time_s");
        const uint64_t guard_samples=static_cast<uint64_t>(ceil(.01*model.sample_rate));
        for(const auto& n:navigation){test::check(!calibration_ids.count(csv::get(n,"candidate_id")),"additional calibration observations never reused");
            if(csv::get(n,"norad_id")==ids[3]){fourth=true;test::check(csv::numeric(n,"time_s")>end_extra,"fourth satellite enters only after its validation");}
            else if(csv::numeric(n,"time_s")>first_extra&&csv::numeric(n,"time_s")<end_extra)other_during=true;
            for(const auto& c:calibration_rows)test::check(stoull(csv::get(n,"first_sample_index"))>stoull(csv::get(c,"last_sample_index"))+guard_samples||
                stoull(csv::get(c,"first_sample_index"))>stoull(csv::get(n,"last_sample_index"))+guard_samples,"all calibration/navigation IQ intervals have bidirectional 10ms separation");
        }
        test::check(fourth&&other_during,"fourth satellite joins while original satellites keep navigating during its calibration");
        bool cal_guard=false,nav_guard=false,priority=false;
        for(const auto& r:csv::read((out/"channel3_measurements.csv").string())){
            if(csv::get(r,"candidate_id")=="3-80")cal_guard=csv::get(r,"ekf_status")=="ADDITIONAL_CALIBRATION_IQ_OVERLAPS_NAVIGATION";
            if(csv::get(r,"candidate_id")=="ADDITIONAL-NAV-GUARD")nav_guard=csv::get(r,"ekf_status")=="CALIBRATION_SAMPLES_NOT_REUSED_FOR_NAVIGATION";
            if(csv::get(r,"candidate_id")=="2-81")priority=csv::get(r,"ekf_status")=="CALIBRATION_SAMPLES_NOT_REUSED_FOR_NAVIGATION";
        }
        test::check(cal_guard&&nav_guard,"both calibration/navigation overlap directions rejected");
        test::check(priority,"same-batch new satellite reserves calibration IQ before overlapping navigation");
        test::check(nav.status().find("calibrated_satellites=4")!=string::npos,"status reports four calibrated satellites");
    }
}
int main(int argc,char** argv){try{
    if(argc==4&&string(argv[1])=="--compare"){
        auto live=csv::read((fs::path(argv[2])/"stationary_position_estimates.csv").string()),replay=csv::read((fs::path(argv[3])/"stationary_position_estimates.csv").string());
        test::check(!live.empty()&&live.size()==replay.size(),"same replay observation count");
        for(size_t i=0;i<live.size();++i)for(const string key:{"time_s","latitude_deg","longitude_deg","ellipsoidal_height_m","epsilon","epsilon_dot_s_inv","sigma_epsilon","sigma_epsilon_dot_s_inv","covariance_epsilon_epsilon_dot_s_inv"}){
            double x=csv::numeric(live[i],key),y=csv::numeric(replay[i],key);test::near(x,y,abs(x)*1e-10+(key=="ellipsoidal_height_m"?1e-7:1e-18),"live/replay "+key);}
        cout<<"PASS frozen-table replay reproduces live calibration-first navigation\n";return 0;
    }
    if(argc!=2)return 2;
    fs::path root=argv[1];fs::create_directories(root);auto out=root/to_string(chrono::steady_clock::now().time_since_epoch().count());fs::create_directories(out);
    test::Suite suite;
    suite.run("receiver/TX common frequency offset is not independently observable",[]{auto o=point(5,0,120);auto r=test::state();r.fractional_frequency_bias=7e-7;double a=predictDoppler(r,o.satellite,o.nominal_frequency_hz,120).frequency_hz;
        r.fractional_frequency_bias+=1e-6;test::near(predictDoppler(r,o.satellite,o.nominal_frequency_hz,120-o.nominal_frequency_hz*1e-6).frequency_hz,a,1e-8,"gauge invariance");});
    suite.run("two qualified tracks freeze only earlier training coefficients",[&]{KnownPositionTransmitterCalibration cal(policy());bool frozen=false;
        for(int t=0;t<90&&!frozen;++t){cal.observe(point(t,0,120),"A"+to_string(t));test::check(!cal.tryFreeze(t),"one calibrated satellite alone cannot start navigation");
            cal.observe(point(t,1,-80),"B"+to_string(t));frozen=cal.tryFreeze(t);}
        test::check(frozen,"two tracks qualified");auto o=point(cal.cutoff()+1,0,120);double raw=o.measured_doppler_hz;string status,source;
        test::check(cal.table().apply(o,status,source),"calibrated satellite accepted");test::near(*o.transmitter_offset_hz,120,1e-8,"positive offset sign");test::near(o.measured_doppler_hz,raw,0,"raw measured frequency unchanged");
        test::throws([&]{cal.observe(o,"later");},"no training on navigation residuals");
        o.utc_unix_s+=1000;test::check(!cal.table().apply(o,status,source),"expired correction excluded");o=point(cal.cutoff()+1,0,120);o.satellite_id="UNKNOWN";test::check(!cal.table().apply(o,status,source),"unknown satellite excluded");
        cal.table().save(out/"table.csv");ostringstream log;auto loaded=TransmitterCalibration::load(out/"table.csv",log);o=point(cal.cutoff()+1,1,-80);test::check(loaded.apply(o,status,source),"saved table loads");test::near(*o.transmitter_offset_hz,-80,1e-8,"negative offset sign");
        o.transmitter_already_corrected=true;test::throws([&]{loaded.apply(o,status,source);},"double correction rejected");
    });
    suite.run("changing residuals cannot be accepted as a constant satellite bias",[]{KnownPositionTransmitterCalibration cal(policy());for(int t=0;t<100;++t){cal.observe(point(t,0,120+20*t),"D"+to_string(t));cal.observe(point(t,1,-80),"S"+to_string(t));test::check(!cal.tryFreeze(t),"bad chronological holdout blocks freeze");}});
    suite.run("stale calibration tracks cannot qualify alongside a later satellite",[]{KnownPositionTransmitterCalibration cal(policy());for(int t=0;t<60;++t)cal.observe(point(t,0,120),"A"+to_string(t));for(int t=100;t<180;++t){cal.observe(point(t,1,-80),"B"+to_string(t));test::check(!cal.tryFreeze(t),"both tracks must be recent");}});
    suite.run("three required at startup, unfinished fourth survives without refitting startup coefficients",[&]{auto p=policy();p.minimum_satellites=3;KnownPositionTransmitterCalibration cal(p);bool frozen=false;
        for(int t=0;t<90&&!frozen;++t){for(int i=0;i<2;++i)cal.observe(point(t,i,120-200*i),to_string(i)+"-"+to_string(t));
            test::check(!cal.tryFreeze(t),"two qualified tracks cannot satisfy three-satellite startup");
            if(t>=20)cal.observe(point(t,3,180),"D"+to_string(t));
            cal.observe(point(t,2,50),"C"+to_string(t));frozen=cal.tryFreeze(t);}
        test::check(frozen&&cal.table().size()==3,"three startup tracks frozen");auto pending=cal.pendingAdditional();
        test::check(pending.checks(cal.cutoff()).size()==1,"only unfinished fourth retained");
        bool qualified=false;for(int t=static_cast<int>(cal.cutoff())+1;t<100;++t){pending.observe(point(t,3,180),"D"+to_string(t));
            for(const auto& c:pending.checks(t))if(c.status=="QUALIFIED_EFFECTIVE_OFFSET_FOR_TEST"){qualified=true;test::near(c.offset_hz,180,1e-8,"fourth fit");}}
        test::check(qualified&&cal.table().size()==3,"pending calibration leaves original frozen coefficients intact");
        auto table=cal.table();table.save(out/"growing.csv");ifstream original(out/"growing.csv",ios::binary);string prefix((istreambuf_iterator<char>(original)),{});original.close();
        TransmitterCalibrationEntry e;e.norad_id="10004";e.nominal_hz=Channel3NominalHz;e.offset_hz=180;e.from_utc_s=1800000100;e.until_utc_s=e.from_utc_s+600;e.calibration_id="SYNTHETIC_LATER_KNOWN_SITE";
        table.addFixedForTest(e,out/"growing.csv");ifstream grown(out/"growing.csv",ios::binary);string text((istreambuf_iterator<char>(grown)),{});
        test::check(table.size()==4&&text.rfind(prefix,0)==0,"table adds fourth entry without rewriting original bytes");
        test::throws([&]{table.addFixedForTest(e,out/"growing.csv");},"cannot replace existing correction");
        auto o=point(99,3,180);string status,source;test::check(!table.apply(o,status,source),"later correction cannot apply before its qualification time");
        o=point(101,3,180);test::check(table.apply(o,status,source),"qualified later satellite has a usable correction");
    });
    suite.run("live calibration is separate from offset-seeded navigation and exports replay evidence",[&]{liveFixture(out/"live");});
    suite.run("single eligible IRA confirms identity for three-satellite startup and later fourth",[&]{liveFixture(out/"adding",true,1);});
    int result=suite.finish();if(!result){ofstream last(root/"last_output.txt");last<<(out/"adding").string()<<'\n';cout<<"Synthetic live output="<<(out/"adding").string()<<'\n';}return result;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
