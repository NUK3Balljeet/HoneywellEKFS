// Offline SGP4 visibility planning. No capture, receiver tuning or EKF changes.
#include "OrbitCatalog.h"
#include "OrbitFrames.h"
#include "OrbitTime.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include "csv.hpp"
#include <algorithm>
#include <array>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <set>
#include <tuple>
#include <cmath>
using namespace std;using namespace leo;using namespace leo::orbits;namespace fs=std::filesystem;
string local(double t){auto s=formatUtc(t-6*3600);s[10]=' ';return s.substr(0,19)+" CST";}
struct Pass {string id,name;double mask,start,end,peak;};
struct Window {double mask,start,end;size_t maximum;set<string> ids;};
string join(const set<string>& ids){string text;for(const auto& id:ids){if(!text.empty())text+=';';text+=id;}return text;}
int main(int argc,char** argv){try{
    if(argc<8||argc>10)throw runtime_error("plan_satellite_visibility TLE START_UTC END_UTC NEW_OUTPUT LAT LON HEIGHT [MASK_DEG [STEP_S]]");
    const auto catalog=OrbitCatalog::load(argv[1]);double start=parseUtc(argv[2]),end=parseUtc(argv[3]);
    if(end<=start||end-start>7*86400)throw runtime_error("Invalid planning interval");
    const double requested_mask=argc>8?stod(argv[8]):10,step=argc>9?stod(argv[9]):1;
    if(!isfinite(requested_mask)||requested_mask<=0||requested_mask>=90||!isfinite(step)||step<=0||step>60)throw runtime_error("Invalid mask/step");
    fs::path out=argv[4];if(fs::exists(out))throw runtime_error("Use a new output directory");fs::create_directories(out);
    const double lat=stod(argv[5])*earth::Pi/180,lon=stod(argv[6])*earth::Pi/180,height=stod(argv[7]);
    const Vector3 receiver=geodeticToEcef({lat,lon,height}),up(cos(lat)*cos(lon),cos(lat)*sin(lon),sin(lat));
    FrameOptions frames;frames.approximate=true;const array<double,3> masks={0,10,requested_mask>10?requested_mask:20};
    vector<Pass> passes;vector<Window> windows;map<pair<int,string>,Pass> active;map<int,Window> open;
    ofstream counts(out/"visibility_counts.csv");csv::write(counts,{"utc","local_CST","elevation_mask_deg","count","norad_ids"});
    double maxage=0;for(const auto& e:catalog.elements())maxage=max(maxage,abs(start-e.epoch_utc_s)/86400);
    double best_third=-90,best_time=start;vector<pair<double,string>> best_three;size_t maximum_at_requested=0;
    for(double t=start;t<end;t+=step){array<set<string>,3> visible;vector<pair<double,string>> elevations;
        for(const auto& e:catalog.elements()){
            auto state=temeToEcef(catalog.teme(e.norad_id,t),frames);const Vector3 line=(state.position_m-receiver).normalized();
            const double elevation=asin(clamp(up.dot(line),-1.,1.))*180/earth::Pi;
            elevations.emplace_back(elevation,e.norad_id);
            for(int m=0;m<3;++m){auto key=make_pair(m,e.norad_id);
                if(elevation>masks[m]){visible[m].insert(e.norad_id);auto [it,inserted]=active.try_emplace(key,Pass{e.norad_id,e.name,masks[m],t,0,elevation});
                    if(!inserted)it->second.peak=max(it->second.peak,elevation);
                }else if(auto it=active.find(key);it!=active.end()){it->second.end=t;passes.push_back(it->second);active.erase(it);}
            }
        }
        sort(elevations.rbegin(),elevations.rend());
        if(elevations.size()>=3&&elevations[2].first>best_third){best_third=elevations[2].first;best_time=t;best_three.assign(elevations.begin(),elevations.begin()+3);}
        size_t above=0;for(const auto& e:elevations)above+=e.first>requested_mask;maximum_at_requested=max(maximum_at_requested,above);
        for(int m=0;m<3;++m){csv::write(counts,{formatUtc(t),local(t),csv::number(masks[m]),to_string(visible[m].size()),join(visible[m])});
            if(visible[m].size()>=3){auto [it,inserted]=open.try_emplace(m,Window{masks[m],t,0,visible[m].size(),visible[m]});
                if(!inserted){it->second.maximum=max(it->second.maximum,visible[m].size());it->second.ids.insert(visible[m].begin(),visible[m].end());}
            }else if(auto it=open.find(m);it!=open.end()){it->second.end=t;windows.push_back(it->second);open.erase(it);}
        }
    }
    for(auto& [key,p]:active){p.end=end;passes.push_back(p);}for(auto& [key,w]:open){w.end=end;windows.push_back(w);}
    sort(windows.begin(),windows.end(),[](const auto& a,const auto& b){return tie(a.mask,a.start)<tie(b.mask,b.start);});
    ofstream win(out/"three_or_more_windows.csv");csv::write(win,{"elevation_mask_deg","start_utc","end_utc_exclusive","start_CST","end_CST_exclusive","duration_s","maximum_count","norad_union_not_simultaneous_set"});
    for(const auto& w:windows){csv::write(win,{csv::number(w.mask),formatUtc(w.start),formatUtc(w.end),local(w.start),local(w.end),csv::number(w.end-w.start),to_string(w.maximum),join(w.ids)});
        if(argc==8||w.mask==requested_mask)cout<<"mask="<<w.mask<<" deg "<<local(w.start)<<" -> "<<local(w.end)<<" duration="<<w.end-w.start<<"s maximum="<<w.maximum<<'\n';}
    sort(passes.begin(),passes.end(),[](const auto& a,const auto& b){return tie(a.mask,a.start,a.id)<tie(b.mask,b.start,b.id);});
    ofstream passfile(out/"satellite_passes.csv");csv::write(passfile,{"elevation_mask_deg","norad_id","name","start_CST","end_CST_exclusive","duration_s","peak_elevation_deg","start_utc","end_utc_exclusive"});
    vector<Pass> ten;
    for(const auto& p:passes){csv::write(passfile,{csv::number(p.mask),p.id,p.name,local(p.start),local(p.end),csv::number(p.end-p.start),csv::number(p.peak),formatUtc(p.start),formatUtc(p.end)});if(p.mask==requested_mask)ten.push_back(p);}
    struct Triple {double start,end;set<string> ids;};vector<Triple> triples;
    for(size_t a=0;a<ten.size();++a)for(size_t b=a+1;b<ten.size();++b){
        double lo=max(ten[a].start,ten[b].start),hi=min(ten[a].end,ten[b].end);if(hi-lo<30||ten[a].id==ten[b].id)continue;
        for(size_t c=b+1;c<ten.size();++c){double first=max(lo,ten[c].start),last=min(hi,ten[c].end);
            if(last-first>=30&&ten[c].id!=ten[a].id&&ten[c].id!=ten[b].id)triples.push_back({first,last,{ten[a].id,ten[b].id,ten[c].id}});}}
    sort(triples.begin(),triples.end(),[](const auto& a,const auto& b){return a.end-a.start>b.end-b.start;});
    ofstream stable(out/("fixed_triple_overlaps_above_"+csv::number(requested_mask)+"deg.csv"));csv::write(stable,{"start_CST","end_CST_exclusive","duration_s","norad_ids","start_utc","end_utc_exclusive"});
    for(const auto& t:triples)csv::write(stable,{local(t.start),local(t.end),csv::number(t.end-t.start),join(t.ids),formatUtc(t.start),formatUtc(t.end)});
    ofstream notes(out/"planning_assumptions.txt");notes<<setprecision(17)<<"TLE="<<fs::absolute(argv[1]).string()<<"\nobjects="<<catalog.elements().size()<<"\nstart_utc="<<formatUtc(start)<<"\nend_utc_exclusive="<<formatUtc(end)
        <<"\nreceiver_lat_deg="<<argv[5]<<"\nreceiver_lon_deg="<<argv[6]<<"\nreceiver_ellipsoidal_height_m="<<height<<"\nmax_absolute_element_age_days_at_start="<<maxage
        <<"\nstep_s="<<step<<"\nrequested_elevation_mask_deg="<<requested_mask<<"\nlocal_timezone=America/Chicago CST UTC-06:00\nExplicit approximate EOP: UT1=UTC, zero polar motion/LOD.\nMasks are planning choices, not changed radio/calibration gates.\nWindows clipped to requested interval; boundary resolution equals step_s, not certified forecast accuracy.\nGeometric visibility does not guarantee decodable IRA, usable Doppler, calibration or accurate position.\n"
        <<"maximum_count_above_requested_mask="<<maximum_at_requested<<"\nbest_third_highest_elevation_deg="<<best_third<<"\nbest_third_time_CST="<<local(best_time)<<'\n';
    for(const auto& [e,id]:best_three)notes<<"best_three="<<id<<" elevation_deg="<<e<<'\n';
    cout<<"Catalog objects="<<catalog.elements().size()<<" max_element_age_days_at_start="<<maxage<<" fixed triples >=30s="<<triples.size()<<'\n';return 0;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
