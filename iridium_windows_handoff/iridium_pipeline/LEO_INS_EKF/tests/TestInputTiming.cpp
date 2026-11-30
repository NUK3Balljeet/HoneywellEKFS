// Purpose: SYNTHETIC-ONLY asynchronous propagation, forward IMU hold, strict event
// chronology, delayed-data rejection and rollback after fatal timing failures.
#include "TestSupport.h"
#include "BarometerModel.h"
using namespace std;
using namespace leo;
int main() {
    test::Suite suite;
    suite.run("external observation between IMU samples uses preceding IMU",[] {
        const auto s=test::state();NavigationEKF ekf;ekf.initialize(s,test::configuration());
        auto first=test::frame(0);first.imu=test::stationaryImu(s);ekf.step(first);
        auto middle=test::frame(.005);BarometerMeasurement b;b.time_s=.005;b.valid=true;
        b.altitude_m=predictBarometer(s);b.datum=AltitudeDatum::Wgs84Ellipsoidal;middle.barometer=b;ekf.step(middle);
        test::near(ekf.getState().time_s,.005,0,"measurement applied at actual intermediate time");
        test::check(ekf.getDiagnostics().accepted_measurements==1,"intermediate barometer accepted");
        auto last=test::frame(.01);last.imu=test::stationaryImu(s);last.imu->time_s=.01;ekf.step(last);
        test::near(ekf.getState().time_s,.01,0,"next IMU time");
        test::near(ekf.getState().velocity_ecef_m_s.norm(),0,1e-9,"stationary intermediate hold");
    });
    suite.run("new IMU is not used retroactively",[] {
        const auto s=test::state();NavigationEKF ekf;ekf.initialize(s,test::configuration());
        auto f=test::frame(0);f.imu=test::stationaryImu(s);ekf.step(f);
        f=test::frame(.01);f.imu=test::stationaryImu(s);f.imu->time_s=.01;f.imu->specific_force_body_m_s2.x()+=2;ekf.step(f);
        test::near(ekf.getState().velocity_ecef_m_s.norm(),0,1e-9,"new force not applied to old interval");
        ekf.step(test::frame(.02));test::check(ekf.getState().velocity_ecef_m_s.norm()>.019,"new force applies forward");
    });
    suite.run("unsupported delayed data rejected with state rollback",[] {
        const auto s=test::state();NavigationEKF ekf;ekf.initialize(s,test::configuration());
        auto f=test::frame(0);f.imu=test::stationaryImu(s);ekf.step(f);ekf.step(test::frame(.01));
        const auto old=ekf.getState();const auto P=ekf.getCovariance();
        test::throws([&]{ekf.step(test::frame(.005));},"late observation refused");
        test::near(test::difference(ekf.getState(),old).norm(),0,1e-15,"late input state rollback");
        test::near((ekf.getCovariance()-P).norm(),0,0,"late input P rollback");
    });
    suite.run("mismatched sensor/event timestamps refused",[] {
        auto f=test::frame(0);f.imu=test::stationaryImu(test::state());f.imu->time_s=.01;
        test::throws([&]{validateInputFrameTiming(f);},"sensor timestamp mismatch refused");
    });
    suite.run("no prior IMU and over-age IMU both refused",[] {
        const auto s=test::state();auto c=test::configuration();c.maximum_imu_hold_s=.01;
        NavigationEKF ekf;ekf.initialize(s,c);
        test::throws([&]{ekf.step(test::frame(.001));},"future IMU must not be invented");
        auto f=test::frame(0);f.imu=test::stationaryImu(s);ekf.step(f);
        test::throws([&]{ekf.step(test::frame(.02));},"excessive hold refused");
        test::near(ekf.getState().time_s,0,0,"failed gap propagation rolled back");
    });
    suite.run("ordered input handoff handles wait EOF and equal-time events",[] {
        NavigationInput input;NavigationInputFrame out;
        test::check(!input.getNextInputFrame(out)&&!input.finished(),"empty live queue means wait");
        input.pushFrame(test::frame(0));input.pushFrame(test::frame(0));input.pushFrame(test::frame(1));
        test::throws([&]{input.pushFrame(test::frame(.5));},"out-of-order arrival refused");
        input.close();int count=0;while(input.getNextInputFrame(out))++count;
        test::check(count==3&&input.finished(),"closed queue ends after drain");
        test::throws([&]{input.pushFrame(test::frame(2));},"closed input cannot accept events");
    });
    suite.run("unsynchronized UTC disables Doppler only",[] {
        const auto s=test::state();NavigationEKF ekf;ekf.initialize(s,test::configuration());
        auto f=test::dopplerFrame(test::doppler(s));f.time.utc_synchronized=false;f.imu=test::stationaryImu(s);ekf.step(f);
        test::check(ekf.getDiagnostics().rejected_measurements==1,"Doppler UTC rejected");
        ekf.step(test::frame(.01));test::near(ekf.getState().time_s,.01,0,"IMU continues without Doppler");
    });
    suite.run("multiple same-time Doppler observations supported",[] {
        const auto s=test::state();auto o=test::doppler(s);auto f=test::dopplerFrame(o);
        o.satellite_id="SYNTHETIC-SECOND";o.satellite.satellite_id=o.satellite_id;f.doppler.push_back(o);
        NavigationEKF ekf;ekf.initialize(s,test::configuration());ekf.step(f);
        test::check(ekf.getDiagnostics().accepted_measurements==2,"two observations processed");
    });
    return suite.finish();
}
