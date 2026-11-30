// Standalone C++ orbit catalog, decoded-position association and forward Doppler.
// No decoded ID is assumed to equal a NORAD catalog number or object name.
#include "OrbitAssociation.h"
#include "OrbitTime.h"
#include "CoordinateTransforms.h"
#include "DopplerModel.h"
#include "EarthModel.h"
#include "csv.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
using namespace std;
namespace fs=std::filesystem;
using namespace leo;
using namespace leo::orbits;
namespace {
string n(double x){return isfinite(x)?csv::number(x):"";}
string get(const map<string,string>& a,const string& key,const string& fallback="") {auto i=a.find(key);return i==a.end()?fallback:i->second;}
double numeric(const map<string,string>& a,const string& key,double fallback) {
    if(!a.count(key))return fallback;
    size_t used=0;double x=stod(a.at(key),&used);
    if(used!=a.at(key).size()||!isfinite(x))throw invalid_argument("Invalid numeric option "+key);
    return x;
}
vector<string> stateHeader(){return {"utc","utc_unix_s","norad_id","object_name","element_epoch_utc","element_age_days","source_file",
    "ecef_x_m","ecef_y_m","ecef_z_m","ecef_vx_m_s","ecef_vy_m_s","ecef_vz_m_s","earth_orientation_status","orbit_covariance_available"};}
vector<string> stateFields(const SatelliteState& s,const OrbitElement& e,bool approximate) {
    return {formatUtc(s.utc_unix_s),n(s.utc_unix_s),e.norad_id,e.name,formatUtc(e.epoch_utc_s),n(abs(s.utc_unix_s-e.epoch_utc_s)/86400),e.source,
        n(s.position_m.x()),n(s.position_m.y()),n(s.position_m.z()),n(s.velocity_m_s.x()),n(s.velocity_m_s.y()),n(s.velocity_m_s.z()),
        approximate?"APPROXIMATE_UT1_EQUALS_UTC_ZERO_POLAR_LOD":"SUPPLIED_EOP_GMST82","0"};
}
struct Packet {csv::Row row;DecodedPosition observation;double time_s=0,frequency=Unset;};
double fitTimeOffset(const vector<Packet>& packets,const OrbitCatalog& catalog,const FrameOptions& frames,
                     const MatchOptions& gates,double bound,double step,ostream& scan) {
    vector<DecodedPosition> observations;for(const auto& p:packets)observations.push_back(p.observation);
    const auto fit=fitTimeAlignment(observations,catalog,frames,gates,bound,step,scan);
    cout<<"PROVISIONAL position-fitted common time offset="<<fit.offset_s<<" s; equal-ID median-distance score="<<fit.score_m<<" m\n";
    if(fit.at_boundary)cout<<"REVIEW: time fit reaches search boundary; offset is not resolved within the supplied range.\n";
    return fit.offset_s;
}
vector<Packet> packets(const fs::path& input,double start) {
    vector<Packet> result;for(auto row:csv::read(input.string())) {
        Packet p;p.row=move(row);p.time_s=csv::numeric(p.row,"time_ms")/1000;
        if(!isfinite(p.time_s)||p.time_s<0)throw invalid_argument("Invalid recording-relative packet time");
        auto& o=p.observation;o.utc_s=start+p.time_s;o.decoded_id=csv::get(p.row,"satellite_id");o.position_type=csv::get(p.row,"position_type");
        o.review_status=csv::get(p.row,"review_status");o.header_usable=csv::get(p.row,"header_id_usable")=="1";
        o.ecef_m=Vector3(csv::numeric(p.row,"ecef_x_km"),csv::numeric(p.row,"ecef_y_km"),csv::numeric(p.row,"ecef_z_km"))*1000;
        p.frequency=csv::numeric(p.row,"frequency_hz");if(!isfinite(p.frequency)||p.frequency<=0)throw invalid_argument("Invalid decoded RF frequency");
        result.push_back(move(p));
    }
    stable_sort(result.begin(),result.end(),[](const auto& a,const auto& b){return a.observation.utc_s<b.observation.utc_s;});return result;
}
NavigationState receiver(double lat,double lon,double height) {
    if(abs(lat)>90||abs(lon)>180)throw invalid_argument("Invalid receiver latitude/longitude");
    NavigationState s;s.position_ecef_m=geodeticToEcef({lat*earth::Pi/180,lon*earth::Pi/180,height});
    s.velocity_ecef_m_s=Vector3::Zero();s.fractional_frequency_bias=0;return s;
}
}
int main(int argc,char** argv) {
    try {
        map<string,string> args;set<string> flags={"approx-eop","help"};
        const set<string> known={"tle-dir","tle-file","output","utc-start","utc-uncertainty-s","time-offset-s","decoded-csv","duration-s","step-s",
            "norad","mapping-in","decoded-id","session","receiver-lat-deg","receiver-lon-deg","receiver-height-m","nominal-hz","fit-time-offset-bound-s","alignment-step-s",
            "dut1-s","xp-arcsec","yp-arcsec","lod-s","max-distance-km","min-margin-km","max-age-days","confirmations","frequency-csv","approx-eop","help"};
        for(int i=1;i<argc;++i) {
            string key=argv[i];if(key.rfind("--",0)!=0||!known.count(key.substr(2)))throw invalid_argument("Unknown orbit option: "+key);
            key=key.substr(2);if(args.count(key))throw invalid_argument("Duplicate option: "+key);
            if(flags.count(key))args[key]="1";else {if(++i>=argc)throw invalid_argument("Missing value for --"+key);args[key]=argv[i];}
        }
        if(args.count("help")) {
            cout<<"orbit_pipeline --utc-start ISO_UTC_Z --output NEW_FOLDER [--tle-dir FOLDER | --tle-file FILE]\n"
                <<"  --approx-eop OR --dut1-s S --xp-arcsec X --yp-arcsec Y --lod-s S\n"
                <<"  [--decoded-csv decoded_ira_review.csv --utc-uncertainty-s BOUND]\n"
                <<"  [--receiver-lat-deg LAT --receiver-lon-deg LON --receiver-height-m ELLIPSOIDAL_M]\n"
                <<"  [--duration-s 600 --step-s 1 --nominal-hz HZ --norad NUMBER]\n"
                <<"  [--frequency-csv ira_channel7_measurements.csv --fit-time-offset-bound-s 60]\n"
                <<"  [--mapping-in saved.csv --decoded-id ID --session SESSION]\n"
                <<"Newest filename date selects the snapshot; each element's own epoch determines its age.\n";return 0;
        }
        if(!args.count("utc-start")||!args.count("output"))throw invalid_argument("--utc-start and --output are required; see --help");
        double start=parseUtc(args.at("utc-start"))+numeric(args,"time-offset-s",0);
        double utc_uncertainty=numeric(args,"utc-uncertainty-s",Unset);if(isfinite(utc_uncertainty)&&utc_uncertainty<0)throw invalid_argument("Negative UTC uncertainty bound");
        FrameOptions frames;frames.approximate=args.count("approx-eop");constexpr double Arcsec=earth::Pi/(180*3600);
        if(args.count("dut1-s"))frames.earth_orientation.ut1_minus_utc_s=numeric(args,"dut1-s",0);
        if(args.count("xp-arcsec"))frames.earth_orientation.polar_x_rad=numeric(args,"xp-arcsec",0)*Arcsec;
        if(args.count("yp-arcsec"))frames.earth_orientation.polar_y_rad=numeric(args,"yp-arcsec",0)*Arcsec;
        if(args.count("lod-s"))frames.earth_orientation.length_of_day_excess_s=numeric(args,"lod-s",0);
        (void)temeToEcefJacobian(start,frames); // Validate before writing outputs.
        const fs::path output=fs::absolute(args.at("output"));
        if(fs::exists(output)&&(!fs::is_directory(output)||!fs::is_empty(output)))throw invalid_argument("Output folder must be new or empty; no result overwrite");
        const fs::path source=args.count("tle-file")?fs::absolute(args.at("tle-file")):newestElementFile(get(args,"tle-dir",ORBIT_TLE_DIRECTORY)).path;
        const auto catalog=OrbitCatalog::load(source);
        MatchOptions gates;gates.maximum_distance_m=numeric(args,"max-distance-km",50)*1000;gates.minimum_runner_up_margin_m=numeric(args,"min-margin-km",20)*1000;
        gates.maximum_element_age_days=numeric(args,"max-age-days",30);
        const double confirmations=numeric(args,"confirmations",2);if(confirmations<1||confirmations>1000||floor(confirmations)!=confirmations)throw invalid_argument("Invalid confirmations");
        gates.confirmations_required=static_cast<unsigned>(confirmations);AssociationTable associations(gates);
        vector<Packet> observations;if(args.count("decoded-csv"))observations=packets(args.at("decoded-csv"),start);
        double duration=numeric(args,"duration-s",observations.empty()?600:observations.back().time_s),step=numeric(args,"step-s",1);
        if(duration<0||duration>86400||step<=0||duration/step>100000)throw invalid_argument("Invalid/excessive trajectory duration or sample count");
        optional<NavigationState> rx;
        const int rx_fields=args.count("receiver-lat-deg")+args.count("receiver-lon-deg")+args.count("receiver-height-m");
        if(rx_fields!=0&&rx_fields!=3)throw invalid_argument("Receiver latitude, longitude AND ellipsoidal height are required together");
        if(rx_fields==3)rx=receiver(numeric(args,"receiver-lat-deg",0),numeric(args,"receiver-lon-deg",0),numeric(args,"receiver-height-m",0));
        // Current input packets are IRA; use the established nominal channel 7.
        const double nominal=numeric(args,"nominal-hz",1626000000.0+13*(500000.0/24.0));
        if(nominal<=0)throw invalid_argument("Invalid nominal carrier");
        fs::create_directories(output);
        double fitted_offset=0;
        if(args.count("fit-time-offset-bound-s")) {
            if(args.count("mapping-in")||args.count("time-offset-s"))throw invalid_argument("Time fitting cannot be combined with saved mapping/manual offset");
            ofstream scan(output/"time_alignment_scan.csv");
            fitted_offset=fitTimeOffset(observations,catalog,frames,gates,numeric(args,"fit-time-offset-bound-s",0),numeric(args,"alignment-step-s",.5),scan);
            start+=fitted_offset;for(auto& p:observations)p.observation.utc_s+=fitted_offset;
        }
        const string session=get(args,"session",formatUtc(start));
        if(args.count("mapping-in"))associations=AssociationTable::load(args.at("mapping-in"),session,gates);
        ofstream selection(output/"element_catalog.csv");csv::write(selection,{"norad_id","object_name","epoch_utc","age_at_start_days","source_file","propagator","gravity_constants"});
        double max_age=0;for(const auto& e:catalog.elements()){const double age=abs(start-e.epoch_utc_s)/86400;max_age=max(max_age,age);
            csv::write(selection,{e.norad_id,e.name,formatUtc(e.epoch_utc_s),n(age),e.source,"Vallado_SGP4_improved","WGS72"});}
        cout<<"Selected orbital snapshot: "<<source<<"; satellites="<<catalog.elements().size()<<"; maximum element age="<<max_age<<" days\n";
        if(max_age>7)cout<<"REVIEW: selected elements are over seven days from observation time; orbit errors are uncalibrated.\n";
        if(frames.approximate)cout<<"REVIEW: explicit approximate Earth orientation (UT1=UTC, zero polar motion/LOD).\n";
        if(!isfinite(utc_uncertainty)||utc_uncertainty>0.01)cout<<"REVIEW: observation UTC precision is unverified or coarse; all associations/Doppler remain provisional.\n";
        ofstream matches(output/"position_matches.csv");csv::write(matches,{"packet_row","time_s","utc","decoded_satellite_id","position_type","header_id_usable","review_status",
            "nearest_norad_id","nearest_object_name","distance_m","runner_up_norad_id","runner_up_distance_m","element_age_days","status","eligible","propagation_failures"});
        size_t eligible=0;map<string,size_t> reasons;
        for(size_t i=0;i<observations.size();++i) {
            const auto& p=observations[i];const auto m=matchPosition(p.observation,catalog,frames,gates);++reasons[m.status];eligible+=m.eligible;
            associations.observe(m);
            csv::write(matches,{to_string(i),n(p.time_s),formatUtc(m.utc_s),m.decoded_id,p.observation.position_type,p.observation.header_usable?"1":"0",p.observation.review_status,
                m.nearest_norad,m.nearest_name,n(m.distance_m),m.runner_up_norad,n(m.runner_up_distance_m),n(m.element_age_days),m.status,m.eligible?"1":"0",to_string(m.propagation_failures)});
        }
        associations.save(output/"id_associations.csv",session);
        set<string> ids;map<string,string> orbit_association_status;
        if(args.count("norad")){(void)catalog.find(args.at("norad"));ids.insert(args.at("norad"));}
        else if(args.count("decoded-id")) {
            const auto id=associations.confirmedNorad(args.at("decoded-id"));if(id.empty())throw invalid_argument("Decoded ID has no confirmed saved association");
            ids.insert(id);orbit_association_status[id]="confirmed";
        } else if(args.count("decoded-csv")||args.count("mapping-in")) {
            for(const auto& [id,e]:associations.entries())if(e.status!="conflict"){ids.insert(e.norad_id);orbit_association_status[e.norad_id]=e.status;}
        } else for(const auto& e:catalog.elements())ids.insert(e.norad_id);
        ofstream trajectories(output/"satellite_trajectories.csv");auto header=stateHeader();
        for(const string s:{"recording_time_s","nominal_frequency_hz","range_m","range_rate_m_s","geometric_doppler_hz","predicted_received_rf_hz","elevation_deg","above_horizon","association_status","navigation_ready"})header.push_back(s);
        csv::write(trajectories,header);size_t trajectory_rows=0;
        for(const auto& id:ids)for(size_t j=0;j<=static_cast<size_t>(floor(duration/step));++j) {
            const double elapsed=j*step;const auto state=temeToEcef(catalog.teme(id,start+elapsed),frames);const auto& element=catalog.find(id);
            auto fields=stateFields(state,element,frames.approximate);fields.push_back(n(elapsed));fields.push_back(n(nominal));
            if(rx) {
                const auto d=predictDoppler(*rx,state,nominal,0);const auto geo=ecefToGeodetic(rx->position_ecef_m);
                const Vector3 up(cos(geo.latitude_rad)*cos(geo.longitude_rad),cos(geo.latitude_rad)*sin(geo.longitude_rad),sin(geo.latitude_rad));
                const double elevation=asin(clamp(up.dot(d.line_of_sight),-1.0,1.0))*180/earth::Pi;
                for(double v:{d.range_m,d.range_rate_m_s,d.frequency_hz,nominal+d.frequency_hz,elevation})fields.push_back(n(v));
                fields.push_back(elevation>0?"1":"0");
            } else for(int k=0;k<6;++k)fields.push_back("");
            fields.push_back(orbit_association_status.count(id)?orbit_association_status.at(id):"catalog_object_not_ID_verified");
            fields.push_back("0");csv::write(trajectories,fields);++trajectory_rows;
        }
        ofstream joined(output/"associated_decoded_observations.csv");csv::write(joined,{"time_s","utc","decoded_satellite_id","position_type","review_status","norad_id","association_status",
            "measured_rf_frequency_hz","nominal_frequency_hz","measured_offset_hz","predicted_geometric_doppler_hz","measured_minus_predicted_hz","ecef_x_m","ecef_y_m","ecef_z_m","ecef_vx_m_s","ecef_vy_m_s","ecef_vz_m_s","navigation_ready"});
        for(const auto& p:observations) {
            const auto id=p.observation.header_usable?associations.confirmedNorad(p.observation.decoded_id):"";
            vector<string> fields={n(p.time_s),formatUtc(p.observation.utc_s),p.observation.decoded_id,p.observation.position_type,p.observation.review_status,id,
                id.empty()?"unassociated":"retrospective_session_position_consensus",n(p.frequency),n(nominal),n(p.frequency-nominal)};
            if(!id.empty()) {
                const auto s=temeToEcef(catalog.teme(id,p.observation.utc_s),frames);
                const double doppler=rx?predictDoppler(*rx,s,nominal,0).frequency_hz:Unset;
                fields.push_back(n(doppler));fields.push_back(rx?n(p.frequency-nominal-doppler):"");
                for(double x:{s.position_m.x(),s.position_m.y(),s.position_m.z(),s.velocity_m_s.x(),s.velocity_m_s.y(),s.velocity_m_s.z()})fields.push_back(n(x));
            } else for(int i=0;i<8;++i)fields.push_back("");
            fields.push_back("0");csv::write(joined,fields);
        }
        ofstream precise(output/"associated_frequency_measurements.csv");csv::write(precise,{"candidate_id","time_s","utc","decoded_satellite_id","norad_id","status","quality_category",
            "measured_phase_rf_hz","nominal_frequency_hz","measured_offset_hz","predicted_geometric_doppler_hz","measured_minus_predicted_hz","navigation_ready"});
        if(args.count("frequency-csv"))for(const auto& row:csv::read(args.at("frequency-csv"))) {
            const double t=csv::numeric(row,"time_s"),frequency=csv::numeric(row,"phase_frequency_hz");
            if(!isfinite(t)||t<0||!isfinite(frequency)||frequency<=0)throw invalid_argument("Invalid precise frequency row");
            const auto decoded_id=csv::get(row,"decoded_satellite_id");string id,status="no_verified_decoded_packet_match";
            double carrier=Unset,predicted=Unset;
            const string carrier_text=csv::get(row,"nominal_frequency_hz");
            if(!carrier_text.empty()){carrier=csv::numeric(row,"nominal_frequency_hz");if(!isfinite(carrier)||carrier<=0)throw invalid_argument("Invalid precise nominal carrier");}
            if(csv::get(row,"quality_category")=="PASS"&&csv::get(row,"decode_match_status")=="UNIQUE_TIME_FREQUENCY_MATCH"&&!decoded_id.empty()) {
                id=associations.confirmedNorad(decoded_id);status=id.empty()?"decoded_ID_not_confirmed_to_NORAD":"position_consensus_ID_unique_packet_match";
                if(!id.empty()&&rx&&isfinite(carrier))predicted=predictDoppler(*rx,temeToEcef(catalog.teme(id,start+t),frames),carrier,0).frequency_hz;
            }
            csv::write(precise,{csv::get(row,"candidate_id"),n(t),formatUtc(start+t),decoded_id,id,status,csv::get(row,"quality_category"),n(frequency),n(carrier),
                n(frequency-carrier),n(predicted),n(frequency-carrier-predicted),"0"});
        }
        ofstream manifest(output/"run_manifest.csv");csv::write(manifest,{"key","value"});
        for(const auto& [key,value]:args)csv::write(manifest,{key,value});
        for(const auto& pair:vector<pair<string,string>>{{"selected_element_file",source.string()},{"effective_start_utc",formatUtc(start)},{"session",session},
            {"max_element_age_days",n(max_age)},{"utc_uncertainty_bound_s",n(utc_uncertainty)},{"fitted_time_offset_s",n(fitted_offset)},
            {"time_alignment_status",args.count("fit-time-offset-bound-s")?"position_fitted_not_independent_UTC":"user_supplied_nominal_start"},{"navigation_ready","false"},
            {"orbit_covariance","not_modeled"},{"receiver_position_status",rx?"supplied_for_forward_prediction_not_estimated":"not_supplied"},
            {"radio_model","first_order_geometric_no_TX_or_receiver_clock_correction_no_light_time"}})csv::write(manifest,{pair.first,pair.second});
        size_t confirmed=0,conflicts=0;for(const auto& [id,e]:associations.entries()){confirmed+=e.status=="confirmed";conflicts+=e.status=="conflict";}
        cout<<"Decoded rows="<<observations.size()<<"; eligible spacecraft matches="<<eligible<<"; confirmed IDs="<<confirmed<<"; conflicting IDs="<<conflicts
            <<"; trajectory rows="<<trajectory_rows<<'\n';
        for(const auto& [reason,count]:reasons)cout<<"  "<<reason<<": "<<count<<'\n';
        for(auto* f:{&selection,&matches,&trajectories,&joined,&precise,&manifest}){f->flush();if(!*f)throw runtime_error("Orbit output write failed");}
        cout<<"Outputs: "<<output<<"\nThese are orbit/association/forward-Doppler results, not a solved receiver position.\n";return 0;
    }catch(const exception& e){cerr<<"Orbit pipeline failed: "<<e.what()<<'\n';return 1;}
}
