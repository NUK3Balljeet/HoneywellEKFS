// Purpose: Verify measured profile fidelity, SI/frame conversion and its guarded
// integration with the existing filter. Navigation poses/observations below are
// SYNTHETIC TEST-ONLY; the three sample covariances come from the supplied CSV.
#include "TestSupport.h"
#include "EKFParameters.example.h"
#include "MagnetometerModel.h"
#include <fstream>
#include <map>
#include <set>
#include <sstream>
using namespace std;
using namespace leo;
namespace {
using Key=pair<string,string>;
struct CsvValue {double value;string units;};
map<Key,CsvValue> readSnapshot(const string& path) {
    ifstream input(path);if(!input)throw runtime_error("Cannot open measured statistics snapshot");
    string line;getline(input,line);if(!line.empty()&&line.back()=='\r')line.pop_back();
    test::check(line=="parameter,component,value,units,note","statistics schema");
    map<Key,CsvValue> values;
    // This fixture is the supplied simple five-column CSV, with empty notes.
    // This is not a new production sensor/CSV acquisition adapter.
    while(getline(input,line)) {
        if(!line.empty()&&line.back()=='\r')line.pop_back();
        if(line.empty())continue;
        stringstream stream(line);string parameter,component,number,units,note;
        getline(stream,parameter,',');getline(stream,component,',');getline(stream,number,',');getline(stream,units,',');getline(stream,note);
        size_t consumed=0;const double value=stod(number,&consumed);
        test::check(consumed==number.size()&&isfinite(value),"finite numeric CSV value");
        test::check(values.emplace(Key{parameter,component},CsvValue{value,units}).second,"duplicate statistic");
    }
    test::check(!input.bad(),"CSV read completed");return values;
}
Matrix3 mounting() {
    Matrix3 C;C<<0,-1,0,1,0,0,0,0,1;return C; // SYNTHETIC known +90-degree mount.
}
MagnetometerMeasurement magnetic(const NavigationState& s) {
    MagnetometerMeasurement m;m.time_s=s.time_s;m.valid=true;m.already_calibrated=true;m.reference_valid=true;
    m.reference_field_ecef={2e-5,-1e-5,4e-5};m.field_body=predictMagneticField(s,m.reference_field_ecef);
    m.reference_covariance_ecef=Matrix3::Identity()*1e-14;return m;
}
}
int main(int argc,char** argv) {
    test::Suite suite;
    if(argc!=2){cerr<<"Expected statistics snapshot path\n";return 1;}
    const auto p=honeywellStaticMeasuredParameters();
    suite.run("all snapshot numbers and units match the compiled measured profile",[&] {
        const auto values=readSnapshot(argv[1]);set<Key> checked;
        auto compare=[&](const string& parameter,const string& component,double actual,const string& units,double scale=1.0) {
            const Key key{parameter,component};const auto& expected=values.at(key);
            test::check(expected.units==units,"units for "+parameter);
            test::near(actual,expected.value*scale,0,"exact snapshot value for "+parameter+component);
            checked.insert(key);
        };
        const array<string,3> axes={"x","y","z"};
        auto compareVector=[&](const StationaryVectorStatistics& statistic,const string& name,const string& unit,
                               const string& covariance_unit,double factor) {
            for(int i=0;i<3;++i) {
                compare(name+"_mean",axes[i],statistic.mean_sensor[i],unit,factor);
                compare(name+"_sigma",axes[i],statistic.sigma_sensor[i],unit,factor);
                for(int j=0;j<3;++j)
                    compare(name+"_covariance",axes[i]+axes[j],statistic.sample_covariance_sensor(i,j),covariance_unit,factor*factor);
            }
        };
        compareVector(p.gyroscope,"gyroscope","rad/s","rad^2/s^2",1);
        compareVector(p.accelerometer,"accelerometer","m/s^2","m^2/s^4",1);
        compareVector(p.magnetometer,"magnetometer","uT","uT^2",1e-6);
        compare("baro_altitude_variance_raw_m2","",p.altitude_variance_raw_m2,"m^2");
        compare("baro_altitude_variance_detrended_m2","",p.altitude_variance_detrended_m2,"m^2");
        compare("baro_altitude_std_raw_m","",p.altitude_std_raw_m,"m");
        compare("baro_altitude_std_detrended_m","",p.altitude_std_detrended_m,"m");
        compare("baro_altitude_trend_m_per_s","",p.altitude_trend_m_s,"m/s");
        compare("baro_pressure_mean_hpa","",p.pressure_mean_pa,"hPa",100);
        compare("baro_pressure_variance_raw_hpa2","",p.pressure_variance_raw_pa2,"hPa^2",10000);
        compare("baro_pressure_variance_detrended_hpa2","",p.pressure_variance_detrended_pa2,"hPa^2",10000);
        compare("baro_pressure_trend_hpa_per_s","",p.pressure_trend_pa_s,"hPa/s",100);
        compare("baro_pressure_trend_hpa_per_min","",p.pressure_trend_pa_min,"hPa/min",100);
        compare("mean_dt_s","",p.mean_dt_s,"s");compare("median_dt_s","",p.median_dt_s,"s");
        compare("std_dt_s","",p.std_dt_s,"s");compare("min_dt_s","",p.min_dt_s,"s");
        compare("max_dt_s","",p.max_dt_s,"s");compare("elapsed_s","",p.elapsed_s,"s");
        compare("N","",static_cast<double>(p.samples),"count");compare("gaps_over_200ms","",static_cast<double>(p.gaps_over_200ms),"count");
        compare("baro_pressure_updates","",static_cast<double>(p.pressure_updates),"count");
        compare("baro_height_updates","",static_cast<double>(p.altitude_updates),"count");
        test::check(checked.size()==values.size(),"every supplied statistic was checked");
    });
    suite.run("measured covariances PSD and sigma squared agrees with diagonal",[&] {
        for(const auto& statistic:{p.gyroscope,p.accelerometer,p.magnetometer}) {
            test::check(NavigationEKF::covarianceValid(statistic.sample_covariance_sensor),"measured PSD");
            // Separately computed supplied sigma/covariance aggregates differ by
            // up to 3.1e-14 relatively. Allow 1e-12 arithmetic consistency; the
            // preceding snapshot test still checks every original number exactly.
            for(int i=0;i<3;++i)test::near(pow(statistic.sigma_sensor[i],2)/statistic.sample_covariance_sensor(i,i),1,1e-12,"sigma variance units");
        }
    });
    suite.run("proper mounting retains all cross-axis covariance",[&] {
        for(const auto& statistic:{p.gyroscope,p.accelerometer,p.magnetometer}) {
            const auto& A=statistic.sample_covariance_sensor;
            Matrix3 expected;
            expected<<A(1,1),-A(1,0),-A(1,2),-A(0,1),A(0,0),A(0,2),-A(2,1),A(2,0),A(2,2);
            const auto result=sensorCovarianceToBody(A,mounting());
            test::near((result-expected).norm(),0,1e-25,"known mounting covariance");
            test::near(result.trace(),A.trace(),A.trace()*1e-14,"trace preserved");
        }
        Matrix3 reflection=Matrix3::Identity();reflection(0,0)=-1;
        test::throws([&]{sensorCovarianceToBody(p.gyroscope.sample_covariance_sensor,reflection);},"reflection rejected");
        test::throws([&]{sensorCovarianceToBody(p.gyroscope.sample_covariance_sensor,2*Matrix3::Identity());},"scale mapping rejected");
        test::throws([&]{sensorCovarianceToBody(-Matrix3::Identity(),mounting());},"negative covariance rejected");
    });
    suite.run("provisional gyro bias removes Earth rate in the capture frame",[&] {
        auto s=test::state();const auto C=rotationMatrix(s.body_to_ecef);
        const auto b=provisionalStationaryGyroBiasBody(p.gyroscope.mean_sensor,mounting(),s.body_to_ecef);
        const Vector3 reported_mean_body=mounting()*p.gyroscope.mean_sensor;
        test::near((reported_mean_body-b-C.transpose()*earth::rotationVector()).norm(),0,1e-19,"Earth rate retained after bias correction");
        test::near((b-reported_mean_body).norm(),earth::RotationRadS,1e-19,"Earth correction magnitude");
        s.gyro_bias_rad_s=b;auto imu=test::stationaryImu(s);imu.angular_velocity_body_rad_s=reported_mean_body;
        const auto next=NavigationEKF::propagateNominal(s,imu,.1,test::configuration());
        test::near(rotationLog(next.body_to_ecef*s.body_to_ecef.conjugate()).norm(),0,1e-14,"stationary orientation with one bias subtraction");
    });
    suite.run("empirical magnetic fallback equals explicit rotated body R",[&] {
        const auto s=test::state();auto a=test::configuration(),b=a;
        a.magnetometer.sensor_measurement_covariance=p.magnetometer.sample_covariance_sensor;
        a.magnetometer.sensor_to_body_rotation=mounting();a.magnetometer.sensor_covariance_applicability_verified=true;
        b.magnetometer.measurement_covariance=sensorCovarianceToBody(p.magnetometer.sample_covariance_sensor,mounting());
        NavigationEKF left,right;left.initialize(s,a);right.initialize(s,b);
        auto f=test::frame(0);f.magnetometer=magnetic(s);f.magnetometer->field_body.x()+=1e-7;
        left.step(f);right.step(f);
        test::check(left.getDiagnostics().accepted_measurements==1,"measured magnetic covariance actually used");
        test::near(test::difference(left.getState(),right.getState()).norm(),0,1e-15,"same state correction");
        test::near((left.getCovariance()-right.getCovariance()).norm(),0,1e-20,"same covariance correction");
    });
    suite.run("unverified empirical covariance or absent mounting cannot enable correction",[&] {
        const auto s=test::state();auto c=test::configuration();
        c.magnetometer.sensor_measurement_covariance=p.magnetometer.sample_covariance_sensor;
        auto f=test::frame(0);f.magnetometer=magnetic(s);
        NavigationEKF filter;filter.initialize(s,c);filter.step(f);
        test::check(filter.getDiagnostics().rejected_measurements==1,"unverified empirical applicability rejected");
        c.magnetometer.sensor_covariance_applicability_verified=true;filter.initialize(s,c);filter.step(f);
        test::check(filter.getDiagnostics().rejected_measurements==1,"missing actual mounting rejected");
        // A validated per-observation R overrides the candidate; it is never added.
        f.magnetometer->measurement_covariance=Matrix3::Identity()*1e-12;filter.step(f);
        test::check(filter.getDiagnostics().accepted_measurements==1,"existing observation override preserved");
    });
    suite.run("soft iron is applied once after sensor-to-body covariance rotation",[&] {
        const auto s=test::state();auto c=test::configuration(),explicit_c=c;
        c.magnetometer.sensor_measurement_covariance=p.magnetometer.sample_covariance_sensor;
        c.magnetometer.sensor_to_body_rotation=mounting();c.magnetometer.sensor_covariance_applicability_verified=true;
        c.magnetometer.hard_iron=Vector3::Zero();c.magnetometer.soft_iron=2*Matrix3::Identity();
        explicit_c=c;explicit_c.magnetometer.sensor_measurement_covariance.reset();
        explicit_c.magnetometer.measurement_covariance=sensorCovarianceToBody(p.magnetometer.sample_covariance_sensor,mounting());
        auto f=test::frame(0);f.magnetometer=magnetic(s);f.magnetometer->already_calibrated=false;
        f.magnetometer->field_body/=2;
        NavigationEKF left,right;left.initialize(s,c);right.initialize(s,explicit_c);left.step(f);right.step(f);
        test::check(left.getDiagnostics().accepted_measurements==1,"raw magnetic covariance accepted with test calibration");
        test::near((left.getCovariance()-right.getCovariance()).norm(),0,1e-20,"no duplicate covariance rotation/calibration");
    });
    suite.run("active V5 calibration leaves unrelated deployment references unconfigured",[] {
        const auto deployment=exampleParameters();const auto& c=deployment.filter;
        test::check(c.noise.accel_psd&&c.noise.gyro_psd&&c.noise.accel_bias_psd&&c.noise.gyro_bias_psd,"explicit user V5 PSDs active");
        test::near(*c.barometer.measurement_variance_m2,honeywell_v5::R_H,0,"user-selected barometer observation R active");
        test::near(*c.noise.barometer_bias_psd,honeywell_v5::Q_H,0,"user-selected barometer diffusion active");
        test::check(!deployment.initial_state,"no invented navigation initialization");
        test::near(*c.maximum_imu_hold_s,.25,0,"user-selected IMU hold policy");
        test::check(!c.magnetometer.supplied_calibration_verified&&!c.magnetometer.sensor_covariance_applicability_verified,"zero calibration flags do not authorize magnetic update");
        test::check(!c.magnetometer.hard_iron&&!c.magnetometer.soft_iron,"no fake calibration");
        test::check(!c.magnetometer.sensor_to_body_rotation,"no guessed mounting rotation");
    });
    suite.run("observed gap sizes still use actual event elapsed time",[&] {
        const auto s=test::state();auto c=test::configuration();NavigationEKF filter;filter.initialize(s,c);
        auto f=test::frame(0);f.imu=test::stationaryImu(s);filter.step(f);
        // Artificial test event times drawn from supplied summary extremes;
        // not a reconstruction of the missing 2443-interval recording sequence.
        filter.step(test::frame(p.min_dt_s));filter.step(test::frame(p.min_dt_s+p.max_dt_s));
        test::near(filter.getState().time_s,p.min_dt_s+p.max_dt_s,0,"actual delta times used");
        test::check(filter.getState().time_s>2*p.median_dt_s,"no fixed nominal 25 Hz assumption");
        test::near(p.mean_dt_s*(p.samples-1),p.elapsed_s,1e-12,"capture duration consistency");
    });
    return suite.finish();
}
