// Read-only analysis: causal reception snapshots vs shared SGP4 geometry.
#include "OrbitCatalog.h"
#include "OrbitFrames.h"
#include "OrbitTime.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include "csv.hpp"
#include "small_json.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <regex>
#include <set>
using namespace std;using namespace leo;using namespace leo::orbits;namespace fs=std::filesystem;
double number(const csv::Row& r,const string& k){return csv::numeric(r,k);}
struct Reception {double time;string id,kind;double snr;};
struct Angles {double elevation,azimuth;};
string local(double t){auto s=formatUtc(t-21600);s[10]=' ';return s.substr(0,19)+" CST";}
double median(vector<double> v){if(v.empty())return NAN;sort(v.begin(),v.end());size_t i=v.size()/2;return v.size()%2?v[i]:(v[i-1]+v[i])/2;}
int main(int argc,char** argv){try{
    if(argc!=4)throw runtime_error("analyze_reception_geometry REVIEW RECORDING DRIVER_TUNER_SOURCE");
    fs::path out=argv[1],input=out/"inputs",recording=argv[2];if(fs::exists(out/"geometry.csv"))throw runtime_error("Use a new review");
    const auto model=smalljson::read((input/"capture.utc_model.json").string());
    const long double anchor=stold(model.find("sample_zero_utc_estimate_ns")->text)/1e9L;
    const double rate=stod(model.find("nominal_sample_rate_sps")->text);
    const auto live=csv::read((input/"live_status.csv").string());double cutoff=number(live.back(),"received_time_s"),utc_cutoff=static_cast<double>(anchor+cutoff);
    map<string,string> assumptions;ifstream settings(input/"test_assumptions.txt");string line;while(getline(settings,line)){auto at=line.find('=');if(at!=string::npos&&!assumptions.count(line.substr(0,at)))assumptions[line.substr(0,at)]=line.substr(at+1);}
    const double lat=stod(assumptions.at("calibration_latitude_deg"))*earth::Pi/180,lon=stod(assumptions.at("calibration_longitude_deg"))*earth::Pi/180,height=stod(assumptions.at("calibration_ellipsoidal_height_m"));
    const Vector3 rx=geodeticToEcef({lat,lon,height});const auto rotation=ecefToNedRotation(lat,lon);
    const auto catalog=OrbitCatalog::load(input/"tle11_29_26");FrameOptions frame;frame.approximate=true;
    auto angles=[&](const string& id,double utc){const auto state=temeToEcef(catalog.teme(id,utc),frame);Vector3 ned=rotation*(state.position_m-rx);double az=atan2(ned.y(),ned.x())*180/earth::Pi;if(az<0)az+=360;return Angles{atan2(-ned.z(),hypot(ned.x(),ned.y()))*180/earth::Pi,az};};
    const auto packets=csv::read((input/"decoded_ira_review.csv").string()),decisions=csv::read((input/"channel3_measurements.csv").string());
    map<string,csv::Row> by_packet,by_candidate;for(const auto& r:packets)by_packet[csv::get(r,"demod_id")]=r;for(const auto& r:decisions)by_candidate[csv::get(r,"candidate_id")]=r;
    auto seeds=csv::read((input/"ira_seed_events.csv").string());stable_sort(seeds.begin(),seeds.end(),[](const auto& a,const auto& b){return number(a,"available_s")<number(b,"available_s");});
    vector<Reception> events;map<string,string> identity;map<string,double> confirmed;
    for(const auto& r:seeds){if(number(r,"available_s")>cutoff)continue;const string decoded=csv::get(r,"decoded_satellite_id");const bool self=csv::get(r,"position_match_status")=="eligible_position_match"&&csv::get(r,"norad_status")=="confirmed";
        if(self){identity[decoded]=csv::get(r,"nearest_norad_id");if(!confirmed.count(identity[decoded]))confirmed[identity[decoded]]=number(r,"available_s");}
        if(csv::get(r,"norad_status")=="conflict")identity.erase(decoded);
        if(!identity.count(decoded)||(!self&&number(r,"time_s")<confirmed.at(identity.at(decoded))))continue;
        const auto packet=by_packet.find(csv::get(r,"demod_id"));double snr=packet==by_packet.end()?NAN:number(packet->second,"snr_db");
        events.push_back({number(r,"time_s"),identity.at(decoded),"IRA",snr});
    }
    for(const auto& r:csv::read((input/"channel3_doppler_observations.csv").string())){const auto match=by_candidate.find(csv::get(r,"candidate_id"));if(match==by_candidate.end()||number(match->second,"available_s")>cutoff)continue;events.push_back({number(r,"time_s"),csv::get(r,"norad_id"),"C3",NAN});}
    ofstream received(out/"reception_angles.csv");
    csv::write(received,{"time_s","local_CST","norad_id","kind","elevation_deg","azimuth_deg"});
    for(const auto& r:events){const double utc=static_cast<double>(anchor+r.time);const auto a=angles(r.id,utc);csv::write(received,{csv::number(r.time),local(utc),r.id,r.kind,csv::number(a.elevation),csv::number(a.azimuth)});}
    ofstream elements(out/"orbital_elements.csv");
    csv::write(elements,{"norad_id","name","inclination_deg","raan_epoch_deg","mean_period_minutes"});
    for(const auto& e:catalog.elements())csv::write(elements,{e.norad_id,e.name,csv::number(e.initialized.inclo*180/earth::Pi),csv::number(e.initialized.nodeo*180/earth::Pi),csv::number(2*earth::Pi/e.initialized.no_kozai)});
    ofstream table(out/"geometry.csv"),all(out/"record_satellites.csv");
    csv::write(table,{"window","window_start_CST","window_end_CST","window_status","norad_id","name","inclination_deg","raan_epoch_deg","mid_elevation_deg","mid_azimuth_deg","start_azimuth_deg","end_azimuth_deg","minimum_elevation_deg","peak_elevation_deg","confirmed_IRA_in_observed_window","usable_C3_in_observed_window","median_IRA_snr_db","ever_received_C3_by_snapshot"});
    csv::write(all,{"norad_id","name","inclination_deg","raan_epoch_deg","confirmed_IRA_packets","usable_C3_points","first_C3_CST","last_C3_CST"});
    set<string> relevant;size_t window_index=0;
    for(const auto& w:csv::read((input/"predicted_windows.csv").string())){if(csv::get(w,"elevation_mask_deg")!="15")continue;++window_index;
        const double first=parseUtc(csv::get(w,"start_utc")),end=parseUtc(csv::get(w,"end_utc_exclusive")),mid=(first+end)/2;string list=csv::get(w,"norad_union_not_simultaneous_set");replace(list.begin(),list.end(),';',',');const string status=utc_cutoff<=first?"not_yet_observed":utc_cutoff<end?"partial_window":"complete_window";
        for(const auto& id:csv::split(list)){relevant.insert(id);const auto& e=catalog.find(id);const auto center=angles(id,mid),a=angles(id,first),b=angles(id,end);double low=90,high=-90;for(double t=first;t<end;t+=1){double el=angles(id,t).elevation;low=min(low,el);high=max(high,el);}
            size_t ira=0,c3=0,ever_c3=0;vector<double> snr;
            for(const auto& r:events)if(r.id==id){if(r.kind=="C3")++ever_c3;double t=static_cast<double>(anchor+r.time);if(t>=first&&t<min(end,utc_cutoff)){if(r.kind=="C3")++c3;else{++ira;if(isfinite(r.snr))snr.push_back(r.snr);}}}
            csv::write(table,{to_string(window_index),csv::get(w,"start_CST"),csv::get(w,"end_CST_exclusive"),status,id,e.name,csv::number(e.initialized.inclo*180/earth::Pi),csv::number(e.initialized.nodeo*180/earth::Pi),csv::number(center.elevation),csv::number(center.azimuth),csv::number(a.azimuth),csv::number(b.azimuth),csv::number(low),csv::number(high),to_string(ira),to_string(c3),csv::number(median(snr)),to_string(ever_c3)});
            cout<<"Window"<<window_index<<' '<<id<<" inclination="<<e.initialized.inclo*180/earth::Pi<<" mid_el="<<center.elevation<<" mid_az="<<center.azimuth<<" IRA="<<ira<<" C3="<<c3<<' '<<status<<'\n';
        }
    }
    for(const auto& e:catalog.elements()){size_t ira=0,c3=0;double first=INFINITY,last=-INFINITY;for(const auto& r:events)if(r.id==e.norad_id){if(r.kind=="IRA")++ira;else{++c3;first=min(first,r.time);last=max(last,r.time);}}
        if(ira||c3||relevant.count(e.norad_id))csv::write(all,{e.norad_id,e.name,csv::number(e.initialized.inclo*180/earth::Pi),csv::number(e.initialized.nodeo*180/earth::Pi),to_string(ira),to_string(c3),isfinite(first)?local(static_cast<double>(anchor+first)):"",isfinite(last)?local(static_cast<double>(anchor+last)):""});}
    // Sample nonoverlapping half-second IQ snippets at each recorded minute.
    ifstream iq(recording/"capture.cu8",ios::binary);if(!iq)throw runtime_error("Cannot read raw IQ while acquisition continues");
    const uint64_t available=min<uint64_t>(fs::file_size(recording/"capture.cu8")/2,static_cast<uint64_t>(floor(cutoff*rate)));
    ofstream raw(out/"sampled_iq.csv");csv::write(raw,{"start_s","complex_samples","minimum_byte","maximum_byte","rail_bytes","near_rail_bytes","rail_percent","AC_rms_LSB_per_component"});
    const uint64_t chunk=static_cast<uint64_t>(rate/2);vector<unsigned char> bytes(chunk*2);uint64_t total_n=0,total_rails=0,total_near=0;long double total1=0,total2=0,total_sq=0;
    for(double t=0;t+0.5<=cutoff;t+=60){uint64_t first=static_cast<uint64_t>(t*rate);if(first+chunk>available)break;iq.seekg(static_cast<streamoff>(first*2));iq.read(reinterpret_cast<char*>(bytes.data()),static_cast<streamsize>(bytes.size()));if(static_cast<size_t>(iq.gcount())!=bytes.size())throw runtime_error("Short IQ read");
        uint64_t rails=0,near=0;unsigned low=255,high=0;long double s1=0,s2=0,sq=0;
        for(size_t k=0;k<bytes.size();++k){unsigned v=bytes[k];low=min(low,v);high=max(high,v);rails+=(v==0||v==255);near+=(v<=2||v>=253);double x=double(v)-127.5;if(k%2)s2+=x;else s1+=x;sq+=x*x;}
        double rms=sqrt(max(0.L,sq/(2*chunk)-(pow(s1/chunk,2)+pow(s2/chunk,2))/2));csv::write(raw,{csv::number(t),to_string(chunk),to_string(low),to_string(high),to_string(rails),to_string(near),csv::number(100.*rails/(2*chunk)),csv::number(rms)});
        total_n+=chunk;total_rails+=rails;total_near+=near;total1+=s1;total2+=s2;total_sq+=sq;
    }
    ifstream driver(argv[3]);string text((istreambuf_iterator<char>(driver)),{});
    auto steps=[&](const string& name){size_t a=text.find(name+"[]"),b=text.find('{',a),end=text.find('}',b);if(a==string::npos||end==string::npos)throw runtime_error("Driver gain arrays missing");string s=text.substr(b+1,end-b-1);regex rx("-?[0-9]+");vector<int> v;for(sregex_iterator it(s.begin(),s.end(),rx),stop;it!=stop;++it)v.push_back(stoi(it->str()));return v;};
    const auto lna=steps("r82xx_lna_gain_steps"),mixer=steps("r82xx_mixer_gain_steps");ofstream gains(out/"gain_quantization.csv");csv::write(gains,{"requested_db","nominal_LNA_mixer_sum_db","LNA_index","mixer_index"});
    for(int requested:{400,421,425,434}){int total=0,l=0,m=0;for(int i=0;i<15;++i){if(total>=requested)break;total+=lna.at(++l);if(total>=requested)break;total+=mixer.at(++m);}csv::write(gains,{csv::number(requested/10.),csv::number(total/10.),to_string(l),to_string(m)});}
    ofstream summary(out/"summary.txt");summary<<"Snapshot cutoff="<<local(utc_cutoff)<<" relative_s="<<csv::number(cutoff)<<"\nLocation="<<lat*180/earth::Pi<<','<<lon*180/earth::Pi<<" height="<<height<<"m\nIQ sampled_complex_samples="<<total_n<<" rail_bytes="<<total_rails<<" near_rail_bytes="<<total_near<<" of_total_bytes="<<total_n*2<<"\n";
    if(total_n)summary<<"Sampled AC RMS LSB/component="<<sqrt(max(0.L,total_sq/(2*total_n)-(pow(total1/total_n,2)+pow(total2/total_n,2))/2))<<"\n";
    summary<<"Sampling covers half-second snippets at minute intervals only; no measured antenna pattern, calibrated gain or analog-overload bound. Geometry is not transmission or reception. Inclination and RAAN are orbital elements at their TLE epoch. Midpoint azimuth/elevation are predictions at one representative instant. Future windows have no reception classification.\n";
    cout<<"Saved geometry and sampled IQ diagnostics; no hardware or configuration changes.\n";return 0;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
