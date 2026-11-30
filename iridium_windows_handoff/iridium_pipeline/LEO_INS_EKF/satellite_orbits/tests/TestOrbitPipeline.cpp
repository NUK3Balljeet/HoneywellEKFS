// Published numerical references + deliberately synthetic association fixtures.
// No test position, ID mapping or clock setting is a real navigation result.
#include "TestSupport.h"
#include "OrbitAssociation.h"
#include "OrbitTime.h"
#include <chrono>
#include <fstream>
#include <sstream>
using namespace std;
using namespace leo;
using namespace leo::orbits;
namespace fs=std::filesystem;
namespace {
fs::path fixtureFolder(const string& name) {
    const auto tick=chrono::high_resolution_clock::now().time_since_epoch().count();
    auto p=fs::path(ORBIT_TEST_OUTPUT)/(name+to_string(tick));fs::create_directories(p);return p;
}
void touch(const fs::path& p){ofstream out(p);out<<"fixture";}
const string line1="1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753";
const string line2="2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667";
OrbitCatalog testTle(){istringstream in(line1+"\n"+line2+"\n");return OrbitCatalog::read(in,"published_Vallado_case_5");}
OrbitCatalog actual(){return OrbitCatalog::load(fs::path(ORBIT_SOURCE)/"tle_data/tle11_17_26");}
FrameOptions approximate(){FrameOptions f;f.approximate=true;return f;}
DecodedPosition decoded(const OrbitCatalog& c,double t) {
    DecodedPosition o;o.decoded_id="72";o.utc_s=t;o.header_usable=true;o.position_type="spacecraft_position";
    const auto s=temeToEcef(c.teme("41917",t),approximate());
    o.ecef_m=(s.position_m/4000).array().round().matrix()*4000;return o;
}
string gpHeader(){return "OBJECT_NAME,NORAD_CAT_ID,EPOCH,MEAN_MOTION,ECCENTRICITY,INCLINATION,RA_OF_ASC_NODE,ARG_OF_PERICENTER,MEAN_ANOMALY,BSTAR,MEAN_MOTION_DOT,MEAN_MOTION_DDOT\n";}
}
int main() {
    test::Suite suite;
    suite.run("UTC parsing Gregorian dates fractions leap days and explicit zone",[] {
        test::near(parseUtc("1970-01-01T00:00:00Z"),0,0,"Unix origin");
        test::near(parseUtc("2000-01-01T12:00:00Z"),946728000,0,"J2000 UTC label");
        for(const string value:{"1965-02-03T01:02:03.123456Z","2000-02-29T23:59:59.125000Z","2026-10-31T00:41:00.000000Z"})
            test::check(formatUtc(parseUtc(value))==value,"UTC microsecond round trip");
        test::throws([]{parseUtc("2026-02-29T00:00:00Z");},"invalid leap date");
        test::throws([]{parseUtc("2026-10-30T19:41:00");},"ambiguous local observation time");
        test::throws([]{parseUtc("2026-10-30T19:41:00-05:00");},"require explicitly converted UTC");
        test::near(parseUtc("2026-11-17T12:00:00",true),parseUtc("2026-11-17T12:00:00Z"),0,"OMM implicit UTC");
    });
    suite.run("newest filename calendar date wins independent of modification time",[] {
        const auto p=fixtureFolder("dated_");touch(p/"tle12_31_25");touch(p/"tle1_1_26.csv");touch(p/"tle11_17_26");touch(p/"notes.txt");
        fs::last_write_time(p/"tle12_31_25",fs::file_time_type::clock::now()+chrono::hours(48));
        test::check(newestElementFile(p).path.filename()=="tle11_17_26","calendar order not lexicographic/mtime");
        touch(p/"tle1_1_26.txt");test::check(newestElementFile(p).day==17,"older duplicate dates do not obscure newest file");
        touch(p/"tle11_17_2026.txt");test::throws([&]{newestElementFile(p);},"ambiguous newest date rejected");
        const auto bad=fixtureFolder("invalid_date_");touch(bad/"tle2_30_26");test::throws([&]{newestElementFile(bad);},"invalid filename date");
    });
    suite.run("supplied CelesTrak GP CSV loads all 80 numeric NORAD objects",[] {
        const auto c=actual();test::check(c.elements().size()==80,"actual supplied row count");
        const auto t=parseUtc("2026-11-17T12:00:00Z");
        for(const auto& e:c.elements()) {
            const auto s=c.teme(e.norad_id,t);test::check(s.valid&&s.frame==CoordinateFrame::Teme,"valid SGP4 TEME output");
            test::check(s.position_m.norm()>6500000&&s.position_m.norm()<8000000,"plausible Iridium orbital radius");
            test::check(s.velocity_m_s.norm()>7000&&s.velocity_m_s.norm()<8500,"SI orbital velocity");
            test::check(!s.covariance,"no invented TLE accuracy covariance");
        }
    });
    suite.run("traditional TLE checksums IDs and GP metadata are validated",[] {
        (void)testTle();string bad=line1;bad[68]=bad[68]=='0'?'1':'0';istringstream in(bad+"\n"+line2);
        test::throws([&]{OrbitCatalog::read(in,"bad_checksum");},"checksum rejected");
        istringstream duplicate(line1+"\n"+line2+"\n"+line1+"\n"+line2);
        test::throws([&]{OrbitCatalog::read(duplicate,"duplicate");},"duplicate snapshot NORAD IDs rejected");
        istringstream metadata(gpHeader().substr(0,gpHeader().size()-1)+",REF_FRAME\nTEST,5,2000-06-27T18:50:19.733568,10.82419157,.1859667,34.2682,348.7242,331.7664,19.3264,.000028098,.00000023,0,GCRF\n");
        test::throws([&]{OrbitCatalog::read(metadata,"wrong_frame");},"incompatible element frame rejected");
    });
    suite.run("GP CSV and TLE initialization give equivalent SGP4 states",[] {
        const auto tle=testTle();const auto& e=tle.elements().front();
        istringstream in(gpHeader()+"TEST,5,"+formatUtc(e.epoch_utc_s)+",10.82419157,.1859667,34.2682,348.7242,331.7664,19.3264,.000028098,.00000023,0\n");
        const auto gp=OrbitCatalog::read(in,"equivalent_gp");
        for(double minutes:{-1000.0,0.0,360.0,1440.0}) {
            const auto a=tle.temeMinutes(e,minutes),b=gp.temeMinutes(gp.elements().front(),minutes);
            test::near((a.position_m-b.position_m).norm(),0,.001,"GP/TLE position agreement");
            test::near((a.velocity_m_s-b.velocity_m_s).norm(),0,1e-6,"GP/TLE velocity agreement");
        }
    });
    suite.run("published Vallado SGP4 near deep resonant and long interval vectors",[] {
        ifstream elements(fs::path(ORBIT_SOURCE)/"third_party/sgp4/SGP4-VER.TLE");string a,b;
        vector<optional<OrbitCatalog>> catalogs;vector<string> ids;
        while(getline(elements,a))if(a.rfind("1 ",0)==0) {
            getline(elements,b);ids.push_back(to_string(stoi(a.substr(2,5))));
            try{istringstream in(a+"\n"+b);catalogs.push_back(OrbitCatalog::read(in,"Vallado_verification",false));}
            catch(const exception&){if(ids.back()!="33333"&&ids.back()!="33334")throw;catalogs.push_back(nullopt);}
        }
        ifstream reference(fs::path(ORBIT_SOURCE)/"third_party/sgp4/tcppver.out");
        size_t section=0,points=0,intentional_invalid=0;bool began=false;double max_r=0,max_v=0;
        while(getline(reference,a)) {
            istringstream row(a);string first,second;if(!(row>>first>>second))continue;
            if(second=="xx") {if(began)++section;began=true;test::check(section<ids.size()&&stoi(first)==stoi(ids[section]),"reference case order");continue;}
            if(!began)continue;
            if(!catalogs.at(section)){++intentional_invalid;continue;}
            istringstream values(a);double minutes;Vector3 r,v;if(!(values>>minutes>>r.x()>>r.y()>>r.z()>>v.x()>>v.y()>>v.z()))continue;
            const auto& c=*catalogs[section];const auto state=c.temeMinutes(c.elements().front(),minutes);
            const double dr=(state.position_m-r*1000).norm(),dv=(state.velocity_m_s-v*1000).norm();
            max_r=max(max_r,dr);max_v=max(max_v,dv);
            if(dr>.02||dv>2e-5)throw runtime_error("Published vector mismatch NORAD "+ids[section]+" minutes="+to_string(minutes)+" dr_m="+to_string(dr)+" dv_m_s="+to_string(dv));
            ++points;
        }
        test::check(points>500&&section+1==catalogs.size(),"broad published reference coverage");
        cout<<"Published SGP4 comparisons="<<points<<" max_position_error_m="<<setprecision(12)<<max_r<<" max_velocity_error_m_s="<<max_v
            <<" deliberate_invalid_reference_rows="<<intentional_invalid<<'\n';
    });
    suite.run("Vallado Appendix C TEME to ITRF position AND velocity reference",[] {
        SatelliteState s;s.valid=true;s.frame=CoordinateFrame::Teme;s.satellite_id="REFERENCE";s.utc_unix_s=parseUtc("2004-04-06T07:51:28.386Z");
        s.position_m=1000*Vector3(5094.18016210,6127.64465050,6380.34453270);s.velocity_m_s=1000*Vector3(-4.746131487,.785818041,5.531931288);
        FrameOptions f;constexpr double arc=earth::Pi/(180*3600);f.earth_orientation.ut1_minus_utc_s=-.4399619;
        f.earth_orientation.polar_x_rad=-.140682*arc;f.earth_orientation.polar_y_rad=.333309*arc;f.earth_orientation.length_of_day_excess_s=.0015563;
        const auto out=temeToEcef(s,f);const double dr=(out.position_m-1000*Vector3(-1033.479383,7901.2952740,6380.35659580)).norm();
        const double dv=(out.velocity_m_s-1000*Vector3(-3.225636520,-2.872451450,5.531924446)).norm();
        cout<<"Appendix C ECEF reference error_m="<<dr<<" velocity_error_m_s="<<dv<<'\n';
        test::near(dr,0,.5,"published position reference");test::near(dv,0,.01,"published rotating-frame velocity reference");
    });
    suite.run("rotation preserves norm and transforms full covariance with velocity term",[] {
        const auto c=actual();auto s=c.teme("41917",parseUtc("2026-11-17T12:00:00Z"));s.covariance=SatelliteCovariance::Identity();
        const auto f=approximate();const auto J=temeToEcefJacobian(s.utc_unix_s,f);const auto out=temeToEcef(s,f);
        test::near(out.position_m.norm(),s.position_m.norm(),1e-8,"orthogonal position rotation");
        test::near((out.covariance.value()-J*J.transpose()).norm(),0,1e-14,"complete 6x6 covariance transform");
        test::check(NavigationEKF::covarianceValid(*out.covariance),"transformed covariance PSD");
        const Vector3 rotation_term=-Vector3(0,0,7.29211514670698e-5).cross(out.position_m);
        test::near((out.velocity_m_s-J.topLeftCorner<3,3>()*s.velocity_m_s-rotation_term).norm(),0,1e-10,"exact Earth rotation velocity term, including near-polar geometry");
        test::throws([&]{temeToEcef(s,{});},"missing EOP never silently accepted");
    });
    suite.run("ECEF orbital velocity and Doppler agree with time differenced ranges",[] {
        const auto c=actual();const double t=parseUtc("2026-11-17T12:00:00Z"),dt=.1;const auto f=approximate();
        const auto a=temeToEcef(c.teme("41917",t-dt),f),b=temeToEcef(c.teme("41917",t),f),d=temeToEcef(c.teme("41917",t+dt),f);
        test::near(((d.position_m-a.position_m)/(2*dt)-b.velocity_m_s).norm(),0,.05,"finite-time ECEF velocity");
        auto rx=test::state();rx.fractional_frequency_bias=0;const double nominal=1626270833.3333333;
        const auto p=predictDoppler(rx,b,nominal,0);
        const double rate=((d.position_m-rx.position_ecef_m).norm()-(a.position_m-rx.position_ecef_m).norm())/(2*dt);
        test::near(p.range_rate_m_s,rate,.05,"analytic ECEF range rate");
        test::near(p.frequency_hz,-nominal/earth::SpeedOfLightMps*rate,.3,"Doppler sign and Hz scaling");
    });
    suite.run("existing strict ephemeris interface accepts concrete validated backend",[] {
        auto c=make_shared<OrbitCatalog>(actual());SatelliteEphemeris ephemeris;ephemeris.setBackend(sgp4Backend(c));
        EarthOrientation e;e.ut1_minus_utc_s=0;e.tai_minus_utc_s=37;e.polar_x_rad=0;e.polar_y_rad=0;e.length_of_day_excess_s=0;
        const auto result=ephemeris.getEcefState("41917",parseUtc("2026-11-17T12:00:00Z"),e);
        test::check(result.status==EphemerisStatus::Available&&result.state->frame==CoordinateFrame::Ecef,"concrete backend integrated");
        test::check(!result.state->covariance,"no invented navigation orbit covariance");
        test::check(ephemeris.getEcefState("99999",parseUtc("2026-11-17T12:00:00Z"),e).status==EphemerisStatus::BackendFailure,"missing catalog object fails explicitly");
    });
    suite.run("4 km quantized decoded position matches NORAD independently of decoded ID",[] {
        const auto c=actual();auto o=decoded(c,parseUtc("2026-11-17T12:00:00Z"));MatchOptions gates;gates.minimum_runner_up_margin_m=1000;
        const auto m=matchPosition(o,c,approximate(),gates);
        test::check(m.eligible&&m.nearest_norad=="41917"&&m.decoded_id=="72","broadcast ID never treated as NORAD number");
        test::check(m.distance_m<=sqrt(3)*2000,"rounded coordinate quantization bound");
    });
    suite.run("ground beam header failure stale epoch and distance gates retain review reasons",[] {
        const auto c=actual();auto o=decoded(c,parseUtc("2026-11-17T12:00:00Z"));MatchOptions gates;
        o.position_type="spot_beam_ground_position";test::check(matchPosition(o,c,approximate(),gates).status=="not_spacecraft_position","ground point excluded");
        o.position_type="spacecraft_position";o.header_usable=false;test::check(matchPosition(o,c,approximate(),gates).status=="header_not_usable","bad header excluded");
        o.header_usable=true;o=decoded(c,parseUtc("2026-10-31T00:41:00Z"));gates.maximum_element_age_days=7;
        const auto stale=matchPosition(o,c,approximate(),gates);test::check(!stale.eligible&&stale.status=="element_age_exceeds_limit"&&!stale.nearest_norad.empty(),"stale nearest retained diagnostically");
        gates.maximum_element_age_days=30;gates.maximum_distance_m=.001;
        test::check(matchPosition(o,c,approximate(),gates).status=="nearest_outside_distance_gate","distance not forced into a match");
    });
    suite.run("equal-distance competing orbits are ambiguous",[] {
        const string row="TEST,5,2000-06-27T18:50:19.733568,10.82419157,.1859667,34.2682,348.7242,331.7664,19.3264,.000028098,.00000023,0\n";
        string second=row;second.replace(second.find(",5,"),3,",6,");istringstream in(gpHeader()+row+second);const auto c=OrbitCatalog::read(in,"ambiguous_fixture");
        DecodedPosition o;o.header_usable=true;o.decoded_id="7";o.position_type="spacecraft_position";o.utc_s=c.elements()[0].epoch_utc_s;
        o.ecef_m=temeToEcef(c.teme("5",o.utc_s),approximate()).position_m;
        const auto m=matchPosition(o,c,approximate(),{});test::check(!m.eligible&&m.status=="ambiguous_nearest_candidates","runner-up margin required");
    });
    suite.run("persistent ID evidence needs distinct times and conflicts never silently reassign",[] {
        AssociationTable table;PositionMatch m;m.eligible=true;m.decoded_id="72";m.nearest_norad="41917";m.utc_s=100;
        table.observe(m);table.observe(m);test::check(table.confirmedNorad("72").empty(),"one point and duplicate insufficient");
        m.utc_s=104.32;table.observe(m);test::check(table.confirmedNorad("72")=="41917","repeated evidence confirms mapping");
        PositionMatch rejected=m;rejected.eligible=false;rejected.nearest_norad="41918";table.observe(rejected);
        test::check(table.confirmedNorad("72")=="41917","rejected candidate does not reassign");
        m.utc_s=108.64;m.nearest_norad="41918";table.observe(m);test::check(table.confirmedNorad("72").empty(),"contradiction quarantines mapping");
        m.nearest_norad="41917";m.utc_s=112.96;table.observe(m);test::check(table.entries().at("72").status=="conflict","conflict remains visible");
    });
    suite.run("position-based time alignment recovers an injected common UTC offset",[] {
        const auto c=actual();vector<DecodedPosition> points;const auto frames=approximate();const double origin=parseUtc("2026-11-17T12:00:00Z");
        for(const string id:{"41917","41918"})for(double t:{0.0,4.32,8.64}) {
            DecodedPosition o;o.decoded_id=id=="41917"?"72":"99";o.utc_s=origin+t;o.header_usable=true;o.position_type="spacecraft_position";
            o.ecef_m=temeToEcef(c.teme(id,o.utc_s+8.25),frames).position_m;points.push_back(o);
        }
        ostringstream scan;const auto fit=fitTimeAlignment(points,c,frames,{},20,1,scan);
        test::near(fit.offset_s,8.25,1e-9,"injected time offset recovered");
        test::near(fit.score_m,0,.001,"consistent common geometry");test::check(!fit.at_boundary,"interior time fit");
        ostringstream other;const auto bounded=fitTimeAlignment(points,c,frames,{},3,1,other);
        test::check(bounded.at_boundary,"unresolved offset outside search is flagged");
    });
    suite.run("saved associations reload by session and replay cannot add duplicate evidence",[] {
        const auto folder=fixtureFolder("mapping_");AssociationTable table;PositionMatch m;m.eligible=true;m.decoded_id="72";m.nearest_norad="41917";m.utc_s=100;
        table.observe(m);m.utc_s=104.32;table.observe(m);table.save(folder/"mapping.csv","recording_A");
        auto copy=AssociationTable::load(folder/"mapping.csv","recording_A");test::check(copy.confirmedNorad("72")=="41917","stored NORAD association survives reload");
        m.utc_s=100;copy.observe(m);test::check(copy.entries().at("72").evidence==2,"old evidence not recounted");
        test::throws([&]{AssociationTable::load(folder/"mapping.csv","different_recording");},"no cross-session ID reuse");
    });
    return suite.finish();
}
