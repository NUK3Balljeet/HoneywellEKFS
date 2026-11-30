// Offline qualification audit. Production calibration, tracker and EKF are unchanged.
#include "KnownPositionTransmitterCalibration.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include "csv.hpp"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iomanip>
#include <map>
#include <set>
#include <vector>
#include <algorithm>
using namespace std;using namespace leo;namespace fs=std::filesystem;
struct Point {string candidate,id;double time,utc,carrier,offset;uint64_t first,last;DopplerObservation observation;};
struct Policy {string name;size_t satellites=2,points=30,train=10,hold=10;double span=30,rms=10000,window=120,recent=30,hold_span=5,fraction=.7;};
struct Check {string reason;size_t train=0,hold=0;double mean=0,train_rms=0,hold_rms=0,span=0,age=0,hold_span=0;};
Check check(const deque<Point>& p,double now,const Policy& policy){
    Check c;c.span=p.back().time-p.front().time;c.age=now-p.back().time;
    if(p.size()<policy.points){c.reason="POINT_COUNT";return c;}
    if(c.span<policy.span){c.reason="TOTAL_SPAN";return c;}
    const double boundary=p.front().time+policy.fraction*c.span;
    while(c.train<p.size()&&p[c.train].time<=boundary)++c.train;
    uint64_t last=0;for(size_t i=0;i<c.train;++i)last=max(last,p[i].last);
    size_t start=c.train;while(start<p.size()&&(p[start].time<=p[c.train-1].time+.01||p[start].first<=last))++start;
    c.hold=p.size()-start;
    if(c.train<policy.train){c.reason="TRAIN_COUNT";return c;}
    if(c.hold<policy.hold){c.reason="HOLDOUT_COUNT";return c;}
    c.hold_span=p.back().time-p[start].time;
    if(c.hold_span<policy.hold_span){c.reason="HOLDOUT_SPAN";return c;}
    for(size_t i=0;i<c.train;++i)c.mean+=p[i].offset;
    c.mean/=c.train;
    for(size_t i=0;i<c.train;++i)c.train_rms+=pow(p[i].offset-c.mean,2);
    for(size_t i=start;i<p.size();++i)c.hold_rms+=pow(p[i].offset-c.mean,2);
    c.train_rms=sqrt(c.train_rms/c.train);c.hold_rms=sqrt(c.hold_rms/c.hold);
    if(c.train_rms>policy.rms||c.hold_rms>policy.rms){c.reason="RMS";return c;}
    c.reason=c.age>policy.recent?"STALE":"QUALIFIED";return c;
}
int main(int argc,char** argv){try{
    if(argc!=3)throw runtime_error("audit_calibration_thresholds RECORDING NEW_OUTPUT");
    fs::path input=argv[1],out=argv[2];if(fs::exists(out))throw runtime_error("Output exists");fs::create_directories(out);
    KnownPositionTxPolicy base;base.reference_ecef_m=geodeticToEcef({44.98737*earth::Pi/180,-93.23177*earth::Pi/180,279});
    bool got_e=false,got_d=false;ifstream assumptions(input/"test_assumptions.txt");string line;
    while(getline(assumptions,line)){
        if(!got_e&&line.rfind("epsilon_0=",0)==0){base.epsilon0=stod(line.substr(10));got_e=true;}
        if(!got_d&&line.rfind("epsilon_dot_0=",0)==0){base.drift0=stod(line.substr(14));got_d=true;}}
    if(!got_e||!got_d)throw runtime_error("Missing capture-start oscillator reference");
    KnownPositionTransmitterCalibration reference(base);vector<Point> data;
    map<string,size_t> totals;map<string,double> first,last,first_seed,confirmed_seed;
    for(const auto& r:csv::read((input/"ira_seed_events.csv").string())){
        string id=csv::get(r,"nearest_norad_id");if(id.empty())continue;
        double t=csv::numeric(r,"available_s");if(!first_seed.count(id))first_seed[id]=t;
        if(csv::get(r,"norad_status")=="confirmed"&&!confirmed_seed.count(id))confirmed_seed[id]=t;
    }
    for(const auto& r:csv::read((input/"channel3_doppler_observations.csv").string())){
        Point p;p.candidate=csv::get(r,"candidate_id");p.id=csv::get(r,"norad_id");p.time=csv::numeric(r,"time_s");p.utc=csv::numeric(r,"utc_unix_s");p.carrier=csv::numeric(r,"nominal_frequency_hz");
        p.first=stoull(csv::get(r,"first_sample_index"));p.last=stoull(csv::get(r,"last_sample_index"));
        auto& o=p.observation;o.time_s=p.time;o.utc_unix_s=p.utc;o.satellite_id=p.id;o.nominal_frequency_hz=p.carrier;
        o.measured_doppler_hz=csv::numeric(r,"measured_doppler_hz");o.satellite.position_m={csv::numeric(r,"ecef_x_m"),csv::numeric(r,"ecef_y_m"),csv::numeric(r,"ecef_z_m")};
        o.satellite.velocity_m_s={csv::numeric(r,"ecef_vx_m_s"),csv::numeric(r,"ecef_vy_m_s"),csv::numeric(r,"ecef_vz_m_s")};
        o.satellite.valid=true;o.satellite.frame=CoordinateFrame::Ecef;o.satellite.utc_unix_s=p.utc;
        o.sample_timing=sdrutc::fromRecord(r);p.offset=reference.apparentOffset(o);
        if(!isfinite(p.offset)||(!data.empty()&&p.time<data.back().time))throw runtime_error("Invalid/nonchronological observations");
        if(!first.count(p.id))first[p.id]=p.time;
        last[p.id]=p.time;++totals[p.id];data.push_back(p);
    }
    if(data.empty())throw runtime_error("No observations");
    ofstream track(out/"track_summary.csv");csv::write(track,{"norad_id","first_IRA_seed_available_s","first_confirmed_seed_available_s","first_usable_C3_s","last_usable_C3_s","total_usable_C3"});
    for(const auto& [id,n]:totals)csv::write(track,{id,first_seed.count(id)?csv::number(first_seed[id]):"",confirmed_seed.count(id)?csv::number(confirmed_seed[id]):"",csv::number(first[id]),csv::number(last[id]),to_string(n)});
    vector<Policy> cases;
    for(size_t sats:{2,3}){
        auto add=[&](string name){Policy p;p.name=to_string(sats)+"sat_"+name;p.satellites=sats;return p;};
        cases.push_back(add("recorded_thresholds"));
        for(double v:{10.,25.,50.,100.,2000.}){auto p=add("rms_"+to_string(int(v)));p.rms=v;cases.push_back(p);}
        for(size_t v:{20,40,60}){auto p=add("points_"+to_string(v));p.points=v;cases.push_back(p);}
        for(double v:{10.,20.,60.}){auto p=add("span_"+to_string(int(v)));p.span=v;cases.push_back(p);}
        for(double v:{10.,60.,120.,180.,240.}){auto p=add("recent_"+to_string(int(v)));p.recent=v;cases.push_back(p);}
        for(double v:{60.,180.,240.}){auto p=add("window_"+to_string(int(v)));p.window=v;cases.push_back(p);}
        for(size_t v:{5,15}){auto p=add("holdout_count_"+to_string(v));p.hold=v;cases.push_back(p);}
        for(size_t v:{5,15}){auto p=add("train_count_"+to_string(v));p.train=v;cases.push_back(p);}
        for(double v:{2.,10.}){auto p=add("holdout_span_"+to_string(int(v)));p.hold_span=v;cases.push_back(p);}
        auto p=add("relaxed_counts_span");p.points=20;p.train=5;p.hold=5;p.span=15;p.hold_span=2;cases.push_back(p);
    }
    ofstream scenarios(out/"scenario_summary.csv"),entries(out/"freeze_entries.csv"),timeline(out/"qualification_timeline.csv"),firstqual(out/"first_qualification.csv"),reasons(out/"updated_track_reasons.csv");
    csv::write(scenarios,{"scenario","minimum_satellites","minimum_points","minimum_span_s","minimum_train","minimum_holdout","minimum_holdout_span_s","RMS_limit_hz","window_s","recent_s","froze","freeze_time_s","qualified_at_freeze","max_qualified","requires_custom_split_rules"});
    csv::write(entries,{"scenario","freeze_time_s","norad_id","last_observation_s","age_s","window_points","train_points","holdout_points","train_RMS_hz","holdout_RMS_hz","offset_hz"});
    csv::write(timeline,{"scenario","time_s","norad_id","age_s","window_points","span_s","train_points","holdout_points","holdout_span_s","train_RMS_hz","holdout_RMS_hz","reason"});
    csv::write(firstqual,{"scenario","norad_id","first_qualified_time_s"});csv::write(reasons,{"scenario","norad_id","reason","observations"});
    size_t validated=0;
    for(const auto& p:cases){
        map<string,deque<Point>> windows;set<string> seen,qualified_once;map<pair<string,string>,size_t> counts;
        bool froze=false;double freeze=0;size_t maximum=0,freeze_count=0;
        bool custom=p.train!=10||p.hold!=10||p.hold_span!=5;
        auto production_policy=base;production_policy.minimum_points=p.points;production_policy.minimum_satellites=p.satellites;production_policy.minimum_span_s=p.span;
        production_policy.maximum_holdout_rms_hz=p.rms;production_policy.window_s=p.window;production_policy.recent_s=p.recent;
        KnownPositionTransmitterCalibration production(production_policy);
        for(const auto& point:data){
            if(!seen.insert(point.candidate).second)throw runtime_error("Duplicate candidate");
            auto& w=windows[point.id];w.push_back(point);while(!w.empty()&&(w.size()>4096||point.time-w.front().time>p.window))w.pop_front();
            map<string,Check> checks;size_t qualified=0;
            for(const auto& [id,points]:windows){auto c=check(points,point.time,p);checks[id]=c;
                if(c.reason=="QUALIFIED"){++qualified;if(qualified_once.insert(id).second)csv::write(firstqual,{p.name,id,csv::number(point.time)});}
                if(p.name=="2sat_recorded_thresholds"||p.name=="3sat_rms_100")csv::write(timeline,{p.name,csv::number(point.time),id,csv::number(c.age),to_string(points.size()),csv::number(c.span),to_string(c.train),to_string(c.hold),csv::number(c.hold_span),csv::number(c.train_rms),csv::number(c.hold_rms),c.reason});
            }
            ++counts[{point.id,checks.at(point.id).reason}];maximum=max(maximum,qualified);
            if(!froze&&!custom){
                if(!production.observe(point.observation,point.candidate))throw runtime_error("Production rejected exported observation");
                set<string> a,b;for(const auto& c:production.checks(point.time))if(c.status=="QUALIFIED_EFFECTIVE_OFFSET_FOR_TEST")a.insert(c.norad_id);
                for(const auto& [id,c]:checks)if(c.reason=="QUALIFIED")b.insert(id);
                if(a!=b)throw runtime_error("Production/sensitivity qualification mismatch: "+p.name);
                if(production.tryFreeze(point.time)!=(qualified>=p.satellites))throw runtime_error("Production freeze mismatch");
                ++validated;
            }
            if(!froze&&qualified>=p.satellites){froze=true;freeze=point.time;freeze_count=qualified;
                for(const auto& [id,c]:checks)if(c.reason=="QUALIFIED"){const auto& q=windows.at(id);csv::write(entries,{p.name,csv::number(freeze),id,csv::number(q.back().time),csv::number(c.age),to_string(q.size()),to_string(c.train),to_string(c.hold),csv::number(c.train_rms),csv::number(c.hold_rms),csv::number(c.mean)});}
            }
        }
        csv::write(scenarios,{p.name,to_string(p.satellites),to_string(p.points),csv::number(p.span),to_string(p.train),to_string(p.hold),csv::number(p.hold_span),csv::number(p.rms),csv::number(p.window),csv::number(p.recent),froze?"1":"0",froze?csv::number(freeze):"",to_string(freeze_count),to_string(maximum),custom?"1":"0"});
        for(const auto& [key,n]:counts)csv::write(reasons,{p.name,key.first,key.second,to_string(n)});
        cout<<p.name<<" freeze_s="<<(froze?csv::number(freeze):"NONE")<<" max_qualified="<<maximum<<'\n';
        if(p.name=="2sat_recorded_thresholds"&&(!froze||abs(freeze-606.95564920948618)>1e-9))throw runtime_error("Recorded freeze not reproduced");
    }
    ofstream validation(out/"validation.txt");validation<<"PASS recorded freeze reproduced. PASS "<<validated<<" pre-freeze qualification/freeze comparisons against shared production calibrator.\n"
        <<"All saved causal usable observations are fixed; upstream quality, identity and association gates were not relaxed or rerun.\n"
        <<"Counterfactual observations after the original transition are used only for offline qualification diagnostics.\n"
        <<"Custom split-rule cases are analysis-only; production/defaults/configs and original recordings unchanged. No claim of calibrated physical TX bias or improved navigation accuracy.\n";
    cout<<"PASS production comparisons="<<validated<<" scenarios="<<cases.size()<<" observations="<<data.size()<<'\n';
    return 0;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
