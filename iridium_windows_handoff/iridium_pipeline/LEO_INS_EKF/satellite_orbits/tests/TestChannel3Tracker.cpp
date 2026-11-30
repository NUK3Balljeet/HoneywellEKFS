// Artificial tones/IDs are software tests, not measured receiver calibration.
#include "TestSupport.h"
#include "Channel3Tracker.h"
#include <cmath>
using namespace std;
using namespace leo;
using namespace leo::orbits;
namespace {
IraFrequencySeed seed(double t=0,string id="A",double offset=1000) {
    IraFrequencySeed s;s.packet_id=id+to_string(t);s.decoded_id=id;s.time_s=t;s.available_s=t+.15;
    s.frequency_hz=Channel7NominalHz+offset/Channel3To7Ratio;s.header_usable=true;s.spacecraft_position=true;
    s.norad_id="SYNTHETIC";s.norad_status="tentative";return s;
}
Channel3Measurement point(string id,double t,double offset=1000,bool pass=true) {
    Channel3Measurement m;m.candidate_id=id;m.time_s=t;m.available_s=t+.02;m.frequency_hz=Channel3NominalHz+offset;
    m.quality_pass=pass;m.original_channels="3|4";m.original_assignment="AMBIGUOUS";return m;
}
Channel3Decision feed(Channel3Tracker& tracker,const Channel3Measurement& p){return tracker.process({p},p.available_s).front();}
}
int main() {
    test::Suite suite;
    suite.run("nominal carriers and fractional Doppler transfer",[] {
        test::near(Channel3NominalHz,1626104166.6666667,1e-6,"Channel 3 nominal");
        test::near(Channel7NominalHz,1626270833.3333333,1e-6,"Channel 7 nominal");
        test::check(abs(30000-Channel3To7Ratio*30000)>3,"Equal Hz is only an approximation");
    });
    suite.run("unseeded grey measurements do not create an identity",[] {
        Channel3Tracker tracker;auto d=feed(tracker,point("x",1));test::check(!d.accepted&&tracker.tracks().empty(),"No anonymous birth");
    });
    suite.run("requested 5000 Hz gate admits a sparse plausible point rejected by the old gate",[] {
        Channel3Options old;old.base_gate_hz=300;old.maximum_gate_hz=3000;
        Channel3Tracker previous(old),current;
        previous.seed(seed());current.seed(seed());const auto p=point("sparse",9,5000);
        test::check(!feed(previous,p).accepted,"Old 3000 Hz cap rejects the 4000 Hz residual");
        const auto d=feed(current,p);
        test::check(d.accepted,"New gate accepts the same point within the unchanged time/rate limits");
        test::near(d.gate_hz,5000,0,"Effective requested allowance");
        test::near(d.residual_hz,4000,1e-6,"Measurement was not retuned");
    });
    suite.run("no retrospective assignment before IRA decode availability",[] {
        Channel3Tracker tracker;tracker.seed(seed());auto p=point("old",.1);p.available_s=.2;
        auto d=feed(tracker,p);test::check(!d.accepted&&d.status=="before_initial_IRA_available","No backfill from later packet");
        d=feed(tracker,point("new",1));test::check(d.accepted&&d.track_point_index==0,"First later measurement index zero");
    });
    suite.run("quality and old nominal channel ambiguity are different gates",[] {
        Channel3Tracker tracker;tracker.seed(seed());
        auto bad=feed(tracker,point("bad",1,1000,false));test::check(!bad.accepted,"Review quality preserved");
        auto good=point("ambiguous",2);good.original_channels="";good.original_assignment="UNASSIGNED";
        auto d=feed(tracker,good);test::check(d.accepted&&d.track_point_index==0,"Original nominal gate is not required");
    });
    suite.run("point indices increment only on accepted Channel 3 measurements",[] {
        Channel3Tracker tracker;tracker.seed(seed());test::check(feed(tracker,point("a",1)).track_point_index==0,"First point");
        tracker.seed(seed(2));test::check(!feed(tracker,point("far",3,10000)).accepted,"Outlier");
        auto d=feed(tracker,point("b",4));test::check(d.accepted&&d.track_point_index==1,"IRA/rejection did not increment");
    });
    suite.run("seeded Channel 3 can bypass the old 50 kHz nominal hypothesis gate",[] {
        Channel3Tracker tracker;tracker.seed(seed(0,"A",65000));auto p=point("outside old gate",1,65000);
        p.original_channels="";p.original_assignment="UNASSIGNED";
        test::check(feed(tracker,p).accepted,"Association uses IRA-relative prediction, not old nominal label");
    });
    suite.run("a known IRA measurement is never substituted for Channel 3",[] {
        Channel3Tracker tracker;tracker.seed(seed());auto p=point("IRA",1);p.known_ira=true;
        auto d=feed(tracker,p);test::check(!d.accepted&&d.status=="known_IRA_measurement_not_Channel3","Carrier identity excludes IRA");
    });
    suite.run("duplicate candidate and packet replay cannot add evidence",[] {
        Channel3Tracker tracker;const auto s=seed();tracker.seed(s);test::check(!tracker.seed(s).accepted,"Repeated packet");
        auto p=point("x",1);test::check(feed(tracker,p).accepted,"First observation");
        p.available_s=2;test::check(!feed(tracker,p).accepted&&tracker.tracks()[0].channel3_points==1,"Repeated candidate");
    });
    suite.run("three measurements and real time span confirm radio continuity",[] {
        Channel3Tracker tracker;tracker.seed(seed());
        test::check(!feed(tracker,point("a",1)).radio_confirmed,"One point");
        test::check(!feed(tracker,point("b",1.2)).radio_confirmed,"Two points");
        test::check(feed(tracker,point("c",2)).radio_confirmed,"Three spaced points");
    });
    suite.run("crossing or indistinguishable satellite predictions stay unassigned",[] {
        Channel3Tracker tracker;tracker.seed(seed(0,"A",1000));tracker.seed(seed(0,"B",1100));
        auto d=feed(tracker,point("x",1,1050));test::check(!d.accepted&&d.status=="ambiguous_satellite_trajectories","Ambiguity rejected");
        test::check(tracker.tracks()[0].channel3_points==0&&tracker.tracks()[1].channel3_points==0,"No contaminated histories");
    });
    suite.run("one-to-one candidate competition is independent of row order",[] {
        for(bool reverse:{false,true}) {
            Channel3Tracker tracker;tracker.seed(seed());auto a=point("a",1,1000),b=point("b",1,1020);
            const auto d=tracker.process(reverse?vector<Channel3Measurement>{b,a}:vector<Channel3Measurement>{a,b},1.02);
            test::check(!d[0].accepted&&!d[1].accepted,"Two indistinguishable candidates remain unassigned");
        }
    });
    suite.run("separated simultaneous candidates can match separate seeds",[] {
        Channel3Tracker tracker;tracker.seed(seed(0,"A",1000));tracker.seed(seed(0,"B",10000));
        auto d=tracker.process({point("a",1,1000),point("b",1,10000)},1.02);
        test::check(d[0].accepted&&d[1].accepted&&d[0].decoded_id!=d[1].decoded_id,"One-to-one pairing");
    });
    suite.run("large jump cannot retune an existing trajectory",[] {
        Channel3Tracker tracker;tracker.seed(seed());feed(tracker,point("a",1));
        test::check(!feed(tracker,point("jump",2,30000)).accepted,"Jump rejected");
        auto d=feed(tracker,point("b",3));test::check(d.accepted&&d.track_point_index==1,"Prediction unchanged");
    });
    suite.run("frequency-rate gate rejects rather than clamps an impossible slope",[] {
        Channel3Tracker tracker;tracker.seed(seed(0,"A",0));
        auto d=feed(tracker,point("slope",1,700));test::check(!d.accepted&&d.status=="frequency_rate_exceeds_limit","No hidden clamping");
    });
    suite.run("requested 120-second timeout retains sparse measurements in the same episode",[] {
        Channel3Tracker tracker;tracker.seed(seed());feed(tracker,point("a",1));
        auto d=feed(tracker,point("b",61));test::check(d.accepted&&d.track_id==0&&d.track_point_index==1,"60-second gap retained");
        d=feed(tracker,point("c",180));test::check(d.accepted&&d.track_id==0&&d.track_point_index==2,"119-second gap retained without another IRA");
    });
    suite.run("timeout accepts exactly 120 seconds and requires a new IRA beyond the boundary",[] {
        Channel3Tracker tracker;tracker.seed(seed());feed(tracker,point("a",1));
        auto boundary=feed(tracker,point("boundary",121));
        test::check(boundary.accepted&&boundary.track_id==0&&boundary.track_point_index==1,"Exactly 120 seconds remains eligible");
        test::check(!feed(tracker,point("gap",241.001)).accepted,"More than 120 seconds expires the track");
        tracker.seed(seed(242));auto d=feed(tracker,point("new",243));test::check(d.accepted&&d.track_id==1&&d.track_point_index==0,"New seeded episode after expiry");
    });
    suite.run("NORAD confirmation is causal and never rewrites old decisions",[] {
        Channel3Tracker tracker;tracker.seed(seed());auto old=feed(tracker,point("a",1));
        auto s=seed(2);s.norad_status="confirmed";tracker.seed(s);auto current=feed(tracker,point("b",3));
        test::check(old.norad_status=="tentative"&&current.norad_status=="confirmed","No retrospective promotion");
    });
    suite.run("NORAD contradiction quarantines identity instead of relabeling",[] {
        Channel3Tracker tracker;tracker.seed(seed());feed(tracker,point("a",1));
        auto s=seed(2);s.norad_status="conflict";test::check(!tracker.seed(s).accepted,"Conflict seed rejected");
        test::check(!feed(tracker,point("b",3)).accepted,"Conflicted track disabled");
        s=seed(4);s.norad_status="confirmed";test::check(!tracker.seed(s).accepted,"Conflict persists for session");
    });
    suite.run("surface coordinate packet cannot initialize spacecraft identity",[] {
        Channel3Tracker tracker;auto s=seed();s.spacecraft_position=false;
        test::check(!tracker.seed(s).accepted,"No ground-only seed");
    });
    suite.run("history is bounded and out-of-order inputs do not update it",[] {
        Channel3Tracker tracker;tracker.seed(seed());
        for(int i=1;i<=40;++i)feed(tracker,point(to_string(i),i,1000-i));
        test::check(tracker.tracks()[0].history.size()<=12,"Bounded fitting history");
        auto p=point("late",30);p.available_s=41;
        test::check(!feed(tracker,p).accepted&&tracker.tracks()[0].channel3_points==40,"Old reception time rejected");
        test::throws([&]{feed(tracker,point("backward arrival",42));tracker.seed(seed(1));},"Availability order enforced");
    });
    suite.run("navigation record keeps Channel 3 Doppler and leaves uncertainty unconfigured",[] {
        Channel3Tracker tracker;auto s=seed();s.norad_status="confirmed";tracker.seed(s);
        feed(tracker,point("a",1,1100));feed(tracker,point("b",2,1200));auto d=feed(tracker,point("c",3,1300));
        SatelliteState state;state.satellite_id="SYNTHETIC";state.utc_unix_s=1700000003;state.frame=CoordinateFrame::Ecef;state.valid=true;
        state.position_m={7000000,0,0};state.velocity_m_s={0,7000,0};
        auto o=channel3Observation(d,state,1700000003);
        test::near(o.measured_doppler_hz,1300,1e-6,"Own carrier offset, not IRA subtraction");
        test::near(o.nominal_frequency_hz,Channel3NominalHz,0,"Channel 3 model scale");
        test::check(!o.sdr_standard_deviation_hz&&!o.transmitter_offset_hz&&!o.satellite.covariance,"No invented uncertainty");
        auto nav_state=test::state();nav_state.time_s=3;NavigationEKF ekf;ekf.initialize(nav_state,test::configuration());
        o.satellite.tle_epoch_utc_s=1700000000;o.satellite.tle_age_s=3;
        auto frame=test::frame(3);frame.time.utc_unix_s=1700000003;frame.time.utc_uncertainty_s=.0001;frame.time.utc_synchronized=true;
        frame.doppler.push_back(o);ekf.step(frame);
        test::check(ekf.getDiagnostics().accepted_measurements==0&&ekf.getDiagnostics().rejected_measurements==1,"Missing uncertainty still blocks navigation update");
        d.norad_status="tentative";test::throws([&]{channel3Observation(d,state,1700000003);},"Unconfirmed NORAD cannot form navigation candidate");
    });
    return suite.finish();
}
