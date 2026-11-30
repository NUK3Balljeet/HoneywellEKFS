#include "VisibilityPrediction.h"
#include "OrbitFrames.h"
#include "OrbitTime.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include "DopplerModel.h"
#include "csv.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
using namespace std;
namespace fs=std::filesystem;
namespace leo::visibility {
namespace {
constexpr double GlobeNominalFrequencyHz=1626270833.3333333333;
const vector<string> GlobeHeader={"elapsed_s","utc","norad_id","ecef_x_m","ecef_y_m","ecef_z_m","elevation_deg","range_m","geometric_doppler_hz","nominal_frequency_hz"};
void writeGlobeState(ostream& out,double elapsed,double utc,const string& id,const SatelliteState& state,
                     const NavigationState& receiver,double elevation,double range){
    const auto prediction=predictDoppler(receiver,state,GlobeNominalFrequencyHz,0);
    csv::write(out,{csv::number(elapsed),orbits::formatUtc(utc),id,csv::number(state.position_m.x()),csv::number(state.position_m.y()),csv::number(state.position_m.z()),csv::number(elevation),csv::number(range),csv::number(prediction.frequency_hz),csv::number(GlobeNominalFrequencyHz)});
}
string trim(string s){auto a=s.find_first_not_of(" \t\r\n");return a==string::npos?"":s.substr(a,s.find_last_not_of(" \t\r\n")-a+1);}
double number(const string& s){size_t end=0;double n=stod(s,&end);if(end!=s.size()||!isfinite(n))throw invalid_argument("Invalid number: "+s);return n;}
int integer(const string& s){double n=number(s);if(n!=floor(n)||abs(n)>10000000)throw invalid_argument("Invalid integer: "+s);return static_cast<int>(n);}
string json(const string& s){string out="\"";for(unsigned char c:s){if(c=='\\'||c=='\"'){out+='\\';out+=char(c);}else if(c=='\n')out+="\\n";else if(c=='\r')out+="\\r";else if(c=='\t')out+="\\t";else if(c<32)throw invalid_argument("Control character in settings/path");else out+=char(c);}return out+'\"';}
size_t maskIndex(const Settings& c){auto it=find(c.masks.begin(),c.masks.end(),double(c.ranking_mask_deg));if(it==c.masks.end())throw invalid_argument("Ranking elevation must be present in elevation_masks_deg");return size_t(it-c.masks.begin());}
string ids(const SatelliteSet& s,const vector<orbits::OrbitElement>& elements,bool names=false){string out;for(size_t i=0;i<elements.size();++i)if(s[i]){if(!out.empty())out+=';';out+=names?elements[i].name:elements[i].norad_id;}return out;}
string tag(double mask){return csv::number(mask)+"deg";}
vector<RankedWindow> windowOutputs(const fs::path& out,const vector<Sample>& samples,size_t count,const Settings& c,
                   double start,const vector<orbits::OrbitElement>& elements){
    fs::create_directories(out/"tables");const auto ranked=rankWindows(samples,count,c);
    ofstream table(out/"tables/ranked_windows.csv"),intervals(out/"tables/ranked_window_intervals.csv"),overlaps(out/"tables/overlap_intervals.csv");
    vector<string> header={"rank","start_utc","end_utc_exclusive","duration_s","ranking_mask_deg","qualifying_s","extra_satellite_s","geometry_score"};
    for(double mask:c.masks)for(const string prefix:{"qualifying_seconds_above_","coverage_percent_above_","unique_satellites_above_","maximum_count_above_"})header.push_back(prefix+tag(mask));
    csv::write(table,header);
    csv::write(intervals,{"rank","elevation_mask_deg","start_utc","end_utc_exclusive","duration_s","count","norad_ids","satellite_names"});
    csv::write(overlaps,{"elevation_mask_deg","start_utc","end_utc_exclusive","duration_s","count","norad_ids","satellite_names"});
    auto writeIntervals=[&](ostream& stream,size_t first,size_t last,size_t mask,const string& rank){
        size_t i=first;while(i<last){auto s=samples[i].visible[mask];size_t end=i+1;while(end<last&&samples[end].visible[mask]==s)++end;
            if(s.count()>=size_t(c.minimum_satellites)){vector<string> row;if(!rank.empty())row.push_back(rank);
                const vector<string> rest={csv::number(c.masks[mask]),orbits::formatUtc(start+i*c.sample_step_s),orbits::formatUtc(start+end*c.sample_step_s),to_string((end-i)*c.sample_step_s),to_string(s.count()),ids(s,elements),ids(s,elements,true)};
                row.insert(row.end(),rest.begin(),rest.end());csv::write(stream,row);}i=end;
        }
    };
    for(size_t m=0;m<c.masks.size();++m)writeIntervals(overlaps,0,count,m,"");
    for(size_t r=0;r<ranked.size();++r){const auto& w=ranked[r];const double duration=(w.end-w.first)*c.sample_step_s;
        vector<string> row={to_string(r+1),orbits::formatUtc(start+w.first*c.sample_step_s),orbits::formatUtc(start+w.end*c.sample_step_s),csv::number(duration),to_string(c.ranking_mask_deg),csv::number(w.qualifying_s),csv::number(w.extra_satellite_s),csv::number(w.geometry_score)};
        for(size_t m=0;m<c.masks.size();++m){SatelliteSet all;size_t maximum=0,qualifying=0;
            for(size_t i=w.first;i<w.end;++i){const auto& s=samples[i].visible[m];all|=s;maximum=max(maximum,s.count());if(s.count()>=size_t(c.minimum_satellites))qualifying+=c.sample_step_s;}
            row.insert(row.end(),{to_string(qualifying),csv::number(100*qualifying/duration),to_string(all.count()),to_string(maximum)});
            writeIntervals(intervals,w.first,w.end,m,to_string(r+1));}
        csv::write(table,row);
    }
    cout<<out.filename().string()<<": "<<ranked.size()<<" ranked recording windows\n";
    return ranked;
}
}
Settings readSettings(const fs::path& file){
    ifstream in(file);if(!in)throw invalid_argument("Cannot read settings: "+file.string());
    map<string,string> values;string line;
    bool first_line=true;
    while(getline(in,line)){if(first_line&&line.compare(0,3,"\xef\xbb\xbf")==0)line.erase(0,3);first_line=false;line=trim(line);if(line.empty()||line[0]=='#')continue;auto split=line.find('=');if(split==string::npos)throw invalid_argument("Expected key=value: "+line);
        if(!values.emplace(trim(line.substr(0,split)),trim(line.substr(split+1))).second)throw invalid_argument("Duplicate setting");}
    const set<string> allowed={"latitude_deg","longitude_deg","ellipsoidal_height_m","display_timezone","tle_directory","output_directory","start_utc","sample_step_s","elevation_masks_deg","minimum_satellites","ranking_elevation_deg","capture_window_minutes","candidate_step_s","best_windows","separation_minutes","animation_step_s","best_animation_step_s","animation_fps"};
    for(const auto& p:values)if(!allowed.count(p.first))throw invalid_argument("Unknown setting: "+p.first);
    for(const string key:{"latitude_deg","longitude_deg","ellipsoidal_height_m","tle_directory","output_directory"})if(!values.count(key))throw invalid_argument("Missing setting: "+key);
    Settings c;c.latitude_deg=number(values.at("latitude_deg"));c.longitude_deg=number(values.at("longitude_deg"));c.height_m=number(values.at("ellipsoidal_height_m"));
    auto path=[&](const string& key){fs::path p=values.at(key);if(p.empty())throw invalid_argument("Empty "+key);return fs::absolute(p.is_absolute()?p:file.parent_path()/p).lexically_normal();};
    c.tle_directory=path("tle_directory");c.output_directory=path("output_directory");
    if(values.count("display_timezone"))c.timezone=values.at("display_timezone");
    if(values.count("start_utc"))c.start_utc=values.at("start_utc");
    for(const auto& p:vector<pair<string,int*>>{{"sample_step_s",&c.sample_step_s},{"minimum_satellites",&c.minimum_satellites},{"ranking_elevation_deg",&c.ranking_mask_deg},{"capture_window_minutes",&c.window_minutes},{"candidate_step_s",&c.candidate_step_s},{"best_windows",&c.best_windows},{"separation_minutes",&c.separation_minutes},{"animation_step_s",&c.animation_step_s},{"best_animation_step_s",&c.best_animation_step_s},{"animation_fps",&c.animation_fps}})if(values.count(p.first))*p.second=integer(values.at(p.first));
    if(values.count("elevation_masks_deg")){c.masks.clear();for(const auto& s:csv::split(values.at("elevation_masks_deg")))c.masks.push_back(number(trim(s)));}
    validate(c);return c;
}
void validate(const Settings& c){
    if(!isfinite(c.latitude_deg)||abs(c.latitude_deg)>90||!isfinite(c.longitude_deg)||abs(c.longitude_deg)>180||!isfinite(c.height_m)||c.height_m< -1000||c.height_m>100000)throw invalid_argument("Invalid coordinates/ellipsoidal height");
    if(c.timezone.empty()||c.start_utc.empty())throw invalid_argument("Missing timezone/start UTC");
    if(c.start_utc!="now")orbits::parseUtc(c.start_utc);
    if(c.masks.empty()||c.masks.size()>MaximumMasks)throw invalid_argument("Use 1..8 elevation masks");
    set<double> distinct;
    for(double m:c.masks)if(!isfinite(m)||m<0||m>=90||!distinct.insert(m).second)throw invalid_argument("Invalid/duplicate elevation mask");
    if(!distinct.count(0)||!distinct.count(10))throw invalid_argument("Include 0 and 10 degree masks for comparison tables");
    (void)maskIndex(c);
    if(c.sample_step_s<1||c.sample_step_s>60||60%c.sample_step_s!=0)throw invalid_argument("sample_step_s must divide60 and be1..60");
    if(c.minimum_satellites<2||c.minimum_satellites>16||c.window_minutes<5||c.window_minutes>180||c.best_windows<1||c.best_windows>12||c.separation_minutes<0||c.separation_minutes>1440)throw invalid_argument("Invalid ranking settings");
    if(c.candidate_step_s<c.sample_step_s||c.candidate_step_s>3600||c.candidate_step_s%c.sample_step_s!=0)throw invalid_argument("Candidate step must be a sample-step multiple, <=3600s");
    if(c.animation_step_s<c.sample_step_s||c.animation_step_s>600||c.animation_step_s%c.sample_step_s!=0||c.best_animation_step_s<c.sample_step_s||c.best_animation_step_s>600||c.best_animation_step_s%c.sample_step_s!=0||c.animation_fps<1||c.animation_fps>60)throw invalid_argument("Invalid animation step/fps");
}
vector<RankedWindow> rankWindows(const vector<Sample>& samples,size_t count,const Settings& c){
    if(count>samples.size())throw invalid_argument("Horizon exceeds available samples");
    const size_t mask=maskIndex(c),width=c.window_minutes*60/c.sample_step_s,stride=c.candidate_step_s/c.sample_step_s;
    if(count<width)return {};
    vector<double> qualified(count+1),extra(count+1),quality(count+1);
    for(size_t i=0;i<count;++i){const size_t n=samples[i].visible[mask].count();qualified[i+1]=qualified[i]+(n>=size_t(c.minimum_satellites)?c.sample_step_s:0);extra[i+1]=extra[i]+(n>size_t(c.minimum_satellites)?c.sample_step_s:0);quality[i+1]=quality[i]+(n>=size_t(c.minimum_satellites)?max(0.,samples[i].nth_elevation_deg-c.ranking_mask_deg)*c.sample_step_s:0);}
    vector<RankedWindow> candidates;for(size_t i=0;i+width<=count;i+=stride)if(qualified[i+width]>qualified[i])candidates.push_back({i,i+width,qualified[i+width]-qualified[i],extra[i+width]-extra[i],quality[i+width]-quality[i]});
    sort(candidates.begin(),candidates.end(),[](const auto& a,const auto& b){if(a.qualifying_s!=b.qualifying_s)return a.qualifying_s>b.qualifying_s;if(a.extra_satellite_s!=b.extra_satellite_s)return a.extra_satellite_s>b.extra_satellite_s;if(a.geometry_score!=b.geometry_score)return a.geometry_score>b.geometry_score;return a.first<b.first;});
    vector<RankedWindow> selected;const size_t gap=c.separation_minutes*60/c.sample_step_s;
    for(const auto& w:candidates){bool separate=true;for(const auto& s:selected)if(!(w.end+gap<=s.first||s.end+gap<=w.first)){separate=false;break;}if(separate){selected.push_back(w);if(selected.size()==size_t(c.best_windows))break;}}
    return selected;
}
void predict(const Settings& c,const fs::path& settings_file,const fs::path& out,double run_utc){
    validate(c);const auto selected=orbits::newestElementFile(c.tle_directory);const double start=c.start_utc=="now"?floor(run_utc):orbits::parseUtc(c.start_utc);
    if(fs::exists(out))throw invalid_argument("Output already exists; use a new run directory");
    fs::create_directories(out/"inputs");fs::copy_file(settings_file,out/"inputs/settings_used.ini");
    const auto snapshot=out/"inputs"/selected.path.filename();fs::copy_file(selected.path,snapshot);
    const auto catalog=orbits::OrbitCatalog::load(snapshot);const auto& elements=catalog.elements();
    if(elements.size()>MaximumSatellites||elements.size()<size_t(c.minimum_satellites))throw invalid_argument("Catalog must contain minimum_satellites..256 objects");
    ofstream cats(out/"inputs/catalog.csv");csv::write(cats,{"norad_id","name","element_epoch_utc"});double age0=0,age1=0;
    for(const auto& e:elements){csv::write(cats,{e.norad_id,e.name,orbits::formatUtc(e.epoch_utc_s)});age0=max(age0,abs(start-e.epoch_utc_s)/86400);age1=max(age1,abs(start+72*3600-e.epoch_utc_s)/86400);}
    ofstream metadata(out/"metadata.json");metadata<<setprecision(17)<<"{\n\"schema_version\":1,\n\"run_utc\":"<<json(orbits::formatUtc(run_utc))<<",\n\"start_utc\":"<<json(orbits::formatUtc(start))<<",\n\"latitude_deg\":"<<c.latitude_deg<<",\n\"longitude_deg\":"<<c.longitude_deg<<",\n\"ellipsoidal_height_m\":"<<c.height_m<<",\n\"display_timezone\":"<<json(c.timezone)<<",\n\"selected_tle_original\":"<<json(selected.path.string())<<",\n\"tle_snapshot\":"<<json(fs::relative(snapshot,out).generic_string())<<",\n\"catalog_objects\":"<<elements.size()<<",\n\"max_element_age_days_start\":"<<age0<<",\n\"max_element_age_days_end_72h\":"<<age1<<",\n\"sample_step_s\":"<<c.sample_step_s<<",\n\"minimum_satellites\":"<<c.minimum_satellites<<",\n\"ranking_elevation_deg\":"<<c.ranking_mask_deg<<",\n\"capture_window_minutes\":"<<c.window_minutes<<",\n\"candidate_step_s\":"<<c.candidate_step_s<<",\n\"separation_minutes\":"<<c.separation_minutes<<",\n\"animation_step_s\":"<<c.animation_step_s<<",\n\"best_animation_step_s\":"<<c.best_animation_step_s<<",\n\"animation_fps\":"<<c.animation_fps<<",\n\"elevation_masks_deg\":[";
    for(size_t m=0;m<c.masks.size();++m){if(m)metadata<<',';metadata<<c.masks[m];}metadata<<"],\n\"earth_orientation\":\"APPROXIMATE_UT1_EQUALS_UTC_ZERO_POLAR_MOTION_LOD\",\n\"visibility_is_not_reception\":true\n}\n";metadata.close();
    const size_t count=72*3600/c.sample_step_s,count24=24*3600/c.sample_step_s;vector<Sample> samples(count);
    const array<string,2> periods={"next_24_hours","next_3_days"};array<ofstream,2> traces,skies,globes;
    vector<string> header={"sample_index","utc","elapsed_s","interval_s","minimum_satellites_th_elevation_deg"};for(double m:c.masks){header.push_back("count_above_"+tag(m));header.push_back("norad_ids_above_"+tag(m));}
    for(size_t h=0;h<2;++h){fs::create_directories(out/periods[h]/"data");traces[h].open(out/periods[h]/"data/visibility_timeline.csv");skies[h].open(out/periods[h]/"data/sky_samples.csv");csv::write(traces[h],header);csv::write(skies[h],{"sample_index","utc","elapsed_s","norad_id","azimuth_deg","elevation_deg","sky_east","sky_north","range_km"});}
    const double lat=c.latitude_deg*earth::Pi/180,lon=c.longitude_deg*earth::Pi/180;const Vector3 receiver=geodeticToEcef({lat,lon,c.height_m}),up(cos(lat)*cos(lon),cos(lat)*sin(lon),sin(lat)),east(-sin(lon),cos(lon),0),north(-sin(lat)*cos(lon),-sin(lat)*sin(lon),cos(lat));
    NavigationState reference;reference.position_ecef_m=receiver;reference.velocity_ecef_m_s=Vector3::Zero();reference.fractional_frequency_bias=0;
    ofstream globe_manifest(out/"globe_manifest.json");
    globe_manifest<<setprecision(17)<<"{\"schema_version\":1,\"receiver_ecef_m\":["<<receiver.x()<<','<<receiver.y()<<','<<receiver.z()<<"],\"nominal_frequency_hz\":"<<GlobeNominalFrequencyHz<<",\"overview_step_s\":"<<c.animation_step_s<<",\"best_window_step_s\":"<<c.best_animation_step_s<<",\"overview_scope\":\"full_catalog\",\"best_window_scope\":\"satellites_above_horizon_at_any_scientific_sample_in_window\",\"endpoints_included_for_display_interpolation\":true}\n";
    globe_manifest.close();
    for(size_t h=0;h<2;++h){globes[h].open(out/periods[h]/"data/globe_states.csv");csv::write(globes[h],GlobeHeader);}
    orbits::FrameOptions frame;frame.approximate=true;
    cout<<"Selected TLE "<<selected.path.filename().string()<<"; "<<elements.size()<<" objects; computing72h at"<<c.sample_step_s<<"s steps\n"<<flush;
    for(size_t i=0;i<count;++i){const double t=start+i*c.sample_step_s;const string utc=orbits::formatUtc(t);vector<double> elevations;elevations.reserve(elements.size());
        for(size_t s=0;s<elements.size();++s){auto sat=orbits::temeToEcef(catalog.teme(elements[s].norad_id,t),frame);Vector3 difference=sat.position_m-receiver;const double range=difference.norm();if(!isfinite(range)||range<=1)throw runtime_error("Invalid predicted satellite range");const Vector3 unit=difference/range;
            double elevation=asin(clamp(up.dot(unit),-1.,1.))*180/earth::Pi,azimuth=atan2(east.dot(unit),north.dot(unit));if(azimuth<0)azimuth+=2*earth::Pi;elevations.push_back(elevation);
            for(size_t m=0;m<c.masks.size();++m)if(elevation>c.masks[m])samples[i].visible[m].set(s);
            if((i*c.sample_step_s)%c.animation_step_s==0||i==count24){
                writeGlobeState(globes[1],i*c.sample_step_s,t,elements[s].norad_id,sat,reference,elevation,range);
                if(i<=count24)writeGlobeState(globes[0],i*c.sample_step_s,t,elements[s].norad_id,sat,reference,elevation,range);
            }
            if(elevation>0){double rho=(90-elevation)/90;const vector<string> row={to_string(i),utc,to_string(i*c.sample_step_s),elements[s].norad_id,csv::number(azimuth*180/earth::Pi),csv::number(elevation),csv::number(rho*sin(azimuth)),csv::number(rho*cos(azimuth)),csv::number(range/1000)};csv::write(skies[1],row);if(i<count24)csv::write(skies[0],row);}
        }
        nth_element(elevations.begin(),elevations.begin()+c.minimum_satellites-1,elevations.end(),greater<double>());samples[i].nth_elevation_deg=elevations[c.minimum_satellites-1];
        vector<string> row={to_string(i),utc,to_string(i*c.sample_step_s),to_string(c.sample_step_s),csv::number(samples[i].nth_elevation_deg)};
        for(size_t m=0;m<c.masks.size();++m){row.push_back(to_string(samples[i].visible[m].count()));row.push_back(ids(samples[i].visible[m],elements));}csv::write(traces[1],row);if(i<count24)csv::write(traces[0],row);
        if(i%(6*3600/c.sample_step_s)==0)cout<<"Computed "<<i*c.sample_step_s/3600<<" of72 hours\n"<<flush;
    }
    const double end_time=start+72*3600;
    for(const auto& e:elements){auto state=orbits::temeToEcef(catalog.teme(e.norad_id,end_time),frame);const Vector3 delta=state.position_m-receiver;const double range=delta.norm();const double elevation=asin(clamp(up.dot(delta/range),-1.,1.))*180/earth::Pi;
        writeGlobeState(globes[1],72*3600,end_time,e.norad_id,state,reference,elevation,range);}
    const size_t zero_mask=size_t(find(c.masks.begin(),c.masks.end(),0.)-c.masks.begin());
    for(size_t h=0;h<2;++h){
        traces[h].close();skies[h].close();globes[h].close();
        const auto ranked=windowOutputs(out/periods[h],samples,h==0?count24:count,c,start,elements);
        for(size_t r=0;r<ranked.size();++r){
            const auto& w=ranked[r];SatelliteSet included;for(size_t i=w.first;i<w.end;++i)included|=samples[i].visible[zero_mask];
            ostringstream name;name<<"best_window_"<<setw(2)<<setfill('0')<<r+1<<"_globe_states.csv";
            ofstream states(out/periods[h]/"data"/name.str());csv::write(states,GlobeHeader);
            auto emit=[&](size_t i){const double utc=start+i*c.sample_step_s;
                for(size_t s=0;s<elements.size();++s)if(included[s]){auto sat=orbits::temeToEcef(catalog.teme(elements[s].norad_id,utc),frame);const Vector3 delta=sat.position_m-receiver;const double range=delta.norm();const double el=asin(clamp(up.dot(delta/range),-1.,1.))*180/earth::Pi;
                    writeGlobeState(states,i*c.sample_step_s,utc,elements[s].norad_id,sat,reference,el,range);}};
            for(size_t i=w.first;i<w.end;i+=c.best_animation_step_s/c.sample_step_s)emit(i);
            emit(w.end);
        }
    }
    cout<<"C++ prediction complete. Geometry is not reception, identification or calibration.\n";
}
}
