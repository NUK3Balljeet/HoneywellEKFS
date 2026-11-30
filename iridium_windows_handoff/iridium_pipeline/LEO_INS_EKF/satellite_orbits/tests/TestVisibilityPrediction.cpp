#include "VisibilityPrediction.h"
#include "OrbitTime.h"
#include "OrbitFrames.h"
#include "CoordinateTransforms.h"
#include "EarthModel.h"
#include "TestSupport.h"
#include "csv.hpp"
#include "small_json.hpp"
#include <chrono>
#include <fstream>
using namespace std;
using namespace leo;
using namespace leo::visibility;
namespace fs=std::filesystem;
fs::path folder(){auto p=fs::path(VISIBILITY_TEST_OUTPUT)/to_string(chrono::high_resolution_clock::now().time_since_epoch().count());fs::create_directories(p);return p;}
void write(const fs::path& p,const string& s){ofstream f(p);f<<s;}
string basic(){return "latitude_deg=44.9\nlongitude_deg=-94.27\nellipsoidal_height_m=382\ntle_directory=tle\noutput_directory=results\n";}
int main(){test::Suite suite;
    suite.run("strict settings, relative paths, BOM, invalid grids and duplicate keys",[]{
        auto p=folder();write(p/"settings.ini",string("\xef\xbb\xbf")+basic());auto c=readSettings(p/"settings.ini");test::near(c.height_m,382,0,"Height");test::check(c.tle_directory==fs::absolute(p/"tle"),"Config-relative TLE directory");
        write(p/"bad.ini",basic()+"latitude_deg=45\n");test::throws([&]{readSettings(p/"bad.ini");},"Duplicate coordinates");
        write(p/"bad.ini",basic()+"invented_setting=1\n");test::throws([&]{readSettings(p/"bad.ini");},"Unknown setting");
        c.latitude_deg=91;test::throws([&]{validate(c);},"Invalid latitude");c.latitude_deg=44;c.sample_step_s=7;test::throws([&]{validate(c);},"Unsupported sample grid");
        c.sample_step_s=5;c.animation_step_s=61;test::throws([&]{validate(c);},"Animation grid mismatch");c.animation_step_s=60;c.masks={0,10,20};test::throws([&]{validate(c);},"Absent ranking mask");
    });
    suite.run("duration-weighted ranking, extra satellite tie, horizon clipping and separation",[]{
        Settings c;vector<Sample> samples(720);for(size_t i=0;i<samples.size();++i){samples[i].visible[2].set(0).set(1).set(2);if(i>=360)samples[i].visible[2].set(3);samples[i].nth_elevation_deg=25;}
        auto ranks=rankWindows(samples,720,c);test::check(ranks.size()==2,"Two disjoint30min windows");test::check(ranks[0].first==360&&ranks[0].end==720,"Prefer four satellite coverage");test::near(ranks[0].qualifying_s,1800,0,"Correct seconds, not sample count");test::near(ranks[0].extra_satellite_s,1800,0,"Extra satellite duration");
        auto clipped=rankWindows(samples,360,c);test::check(clipped.size()==1&&clipped[0].first==0,"First horizon does not see later samples");
        c.separation_minutes=5;test::check(rankWindows(samples,720,c).size()==1,"Enforced additional gap");
        c.separation_minutes=0;for(auto& s:samples){s.visible[2].reset(3);s.nth_elevation_deg=25;}ranks=rankWindows(samples,720,c);test::check(ranks[0].first==0,"Exact tie prefers earlier time");
        for(auto& s:samples)s.visible[2].reset(2);test::check(rankWindows(samples,720,c).empty(),"No fabricated rank when coverage absent");
    });
    suite.run("real SGP4 export, dated TLE selection,72h/24h prefix and exact identity intervals",[]{
        auto p=folder();fs::create_directories(p/"tle");
        string gp="OBJECT_NAME,NORAD_CAT_ID,EPOCH,MEAN_MOTION,ECCENTRICITY,INCLINATION,RA_OF_ASC_NODE,ARG_OF_PERICENTER,MEAN_ANOMALY,BSTAR,MEAN_MOTION_DOT,MEAN_MOTION_DDOT\n";
        gp+="SYNTHETIC A,10001,2026-11-29T00:00:00,14.34,0.0002,86.4,0,10,0,0,0,0\n";
        gp+="SYNTHETIC B,10002,2026-11-29T00:00:00,14.34,0.0002,86.4,0,10,1,0,0,0\n";
        gp+="SYNTHETIC C,10003,2026-11-29T00:00:00,14.34,0.0002,86.4,0,10,2,0,0,0\n";
        gp+="SYNTHETIC D,10004,2026-11-29T00:00:00,14.34,0.0002,86.4,180,40,270,0,0,0\n";
        write(p/"tle/tle11_28_26",gp);write(p/"tle/tle11_29_26",gp);
        write(p/"settings.ini",basic()+"start_utc=2026-11-29T00:00:00Z\nsample_step_s=60\nanimation_step_s=60\nbest_animation_step_s=60\n");
        auto c=readSettings(p/"settings.ini");predict(c,p/"settings.ini",p/"run",orbits::parseUtc("2026-11-29T00:00:00Z"));
        auto metadata=smalljson::read((p/"run/metadata.json").string());test::check(fs::path(metadata.find("selected_tle_original")->text).filename()=="tle11_29_26","Newest filename date selected");
        const auto a=csv::read((p/"run/next_24_hours/data/visibility_timeline.csv").string()),b=csv::read((p/"run/next_3_days/data/visibility_timeline.csv").string());
        test::check(a.size()==1440&&b.size()==4320,"Exact24h and72h sample counts");for(size_t i=0;i<a.size();++i)test::check(a[i]==b[i],"24h data is exact prefix");
        const auto globe24=csv::read((p/"run/next_24_hours/data/globe_states.csv").string()),globe72=csv::read((p/"run/next_3_days/data/globe_states.csv").string());
        test::check(globe24.size()==4*1441&&globe72.size()==4*4321,"Full catalog globe states include display endpoints");
        for(size_t i=0;i<globe24.size();++i)test::check(globe24[i]==globe72[i],"24h globe states are exact72h prefix");
        test::near(csv::numeric(globe24.back(),"elapsed_s"),86400,0,"24h globe endpoint");test::near(csv::numeric(globe72.back(),"elapsed_s"),259200,0,"72h globe endpoint");
        for(const auto& horizon:{"next_24_hours","next_3_days"}){
            const auto& rows=string(horizon)=="next_24_hours"?a:b;auto overlap=csv::read((p/"run"/horizon/"tables/overlap_intervals.csv").string());
            for(const auto& r:overlap){size_t first=static_cast<size_t>((orbits::parseUtc(r.at("start_utc"))-orbits::parseUtc(c.start_utc))/60),last=static_cast<size_t>((orbits::parseUtc(r.at("end_utc_exclusive"))-orbits::parseUtc(c.start_utc))/60);
                test::check(last<=rows.size()&&last>first,"Bounded half-open interval");const string key="norad_ids_above_"+r.at("elevation_mask_deg")+"deg";
                for(size_t i=first;i<last;++i)test::check(rows[i].at(key)==r.at("norad_ids"),"Interval identities are simultaneous, not a union");
            }
            const auto windows=csv::read((p/"run"/horizon/"tables/ranked_windows.csv").string());
            test::check(!windows.empty(),"Clustered synthetic passes exercise best-window exports");
            for(const auto& w:windows){size_t first=static_cast<size_t>((orbits::parseUtc(w.at("start_utc"))-orbits::parseUtc(c.start_utc))/60),last=first+30;double seconds=0;for(size_t i=first;i<last;++i)if(stoi(rows[i].at("count_above_15deg"))>=3)seconds+=60;test::near(stod(w.at("qualifying_s")),seconds,0,"Rank metric independently summed from CSV");
                ostringstream name;name<<"best_window_"<<setw(2)<<setfill('0')<<stoi(w.at("rank"))<<"_globe_states.csv";
                const auto best=csv::read((p/"run"/horizon/"data"/name.str()).string());test::check(!best.empty(),"Best globe has states");test::near(csv::numeric(best.front(),"elapsed_s"),first*60,0,"Best globe first endpoint");test::near(csv::numeric(best.back(),"elapsed_s"),last*60,0,"Best globe last endpoint");
            }
        }
        auto sky=csv::read((p/"run/next_3_days/data/sky_samples.csv").string());test::check(!sky.empty(),"Actual propagated geometry exported");auto cat=orbits::OrbitCatalog::load(p/"tle/tle11_29_26");orbits::FrameOptions f;f.approximate=true;
        const auto& row=sky.front();double lat=c.latitude_deg*earth::Pi/180,lon=c.longitude_deg*earth::Pi/180;auto rx=geodeticToEcef({lat,lon,c.height_m});auto state=orbits::temeToEcef(cat.teme(row.at("norad_id"),orbits::parseUtc(row.at("utc"))),f);auto ned=ecefToNed(state.position_m-rx,{lat,lon,c.height_m});double elevation=atan2(-ned.z(),hypot(ned.x(),ned.y()))*180/earth::Pi;
        test::near(stod(row.at("elevation_deg")),elevation,1e-9,"Independent NED elevation agrees");
        const auto& g=globe72.front();auto expected=orbits::temeToEcef(cat.teme(g.at("norad_id"),orbits::parseUtc(g.at("utc"))),f);
        test::near(csv::numeric(g,"ecef_x_m"),expected.position_m.x(),1e-8,"Globe ECEF x from shared orbit model");
        NavigationState receiver;receiver.position_ecef_m=rx;receiver.velocity_ecef_m_s=Vector3::Zero();receiver.fractional_frequency_bias=0;
        test::near(csv::numeric(g,"geometric_doppler_hz"),predictDoppler(receiver,expected,csv::numeric(g,"nominal_frequency_hz"),0).frequency_hz,1e-9,"Globe Doppler from shared model");
        test::throws([&]{predict(c,p/"settings.ini",p/"run",0);},"Existing run cannot be overwritten");
        write(p/"tle/tle11_29_26.csv",gp);test::throws([&]{predict(c,p/"settings.ini",p/"ambiguous",0);},"Ambiguous newest TLE rejected");
    });
    return suite.finish();
}
