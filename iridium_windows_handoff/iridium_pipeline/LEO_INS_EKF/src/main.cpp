// Purpose: Guarded deployment entry point. Requires measured configuration and a
// populated acquisition adapter; deliberately generates no fake navigation data.
// Output to stdout: SI ECEF state, scalar-first quaternion, geodetic/NED display,
// error standard deviations and per-observation diagnostics.
#include "NavigationEKF.h"
#include "NavigationInput.h"
#include "HoneywellV5CsvInput.h"
#include "CoordinateTransforms.h"
#include "QuaternionUtils.h"
#include "EKFParameters.example.h"
#include <cmath>
#include <iomanip>
#include <fstream>
#include <memory>
#include <iostream>
#include <stdexcept>
using namespace std;
using namespace leo;
namespace {
void printSolution(const NavigationEKF& ekf) {
    const auto& s=ekf.getState();
    const auto g=ecefToGeodetic(s.position_ecef_m);
    cout<<setprecision(17)<<"time_s="<<s.time_s
        <<" position_ecef_m="<<s.position_ecef_m.transpose()
        <<" velocity_ecef_m_s="<<s.velocity_ecef_m_s.transpose()
        <<" quaternion_wxyz="<<scalarFirst(s.body_to_ecef).transpose()
        <<" accel_bias_m_s2="<<s.accel_bias_m_s2.transpose()
        <<" gyro_bias_rad_s="<<s.gyro_bias_rad_s.transpose()
        <<" fractional_frequency_bias="<<s.fractional_frequency_bias
        <<" fractional_frequency_drift_s_inv="<<s.fractional_frequency_drift_s_inv
        <<" barometer_bias_m="<<s.barometer_bias_m
        <<" geodetic_lat_rad="<<g.latitude_rad<<" lon_rad="<<g.longitude_rad<<" height_m="<<g.height_m
        <<" velocity_ned_m_s="<<ecefToNed(s.velocity_ecef_m_s,g).transpose()
        <<" error_std="<<ekf.getCovariance().diagonal().cwiseSqrt().transpose()<<'\n';
    for(const auto& d:ekf.getDiagnostics().last_frame)
        cout<<d.type<<' '<<d.identifier<<" accepted="<<d.accepted<<" reason="<<d.reason<<'\n';
}
}
int main(int argc,char** argv) {
    try {
        const auto parameters=exampleParameters();
        printHoneywellV5FirstDraft(cout,parameters.filter);
        printRtlSdrV3Oscillator(cout,parameters.filter);
        const bool csv_mode=argc==3&&string(argv[1])=="--imu-csv";
        const bool audit_mode=argc==3&&string(argv[1])=="--audit-v5-csv";
        if(argc!=1&&!csv_mode&&!audit_mode)throw invalid_argument("Usage: leo_ins_ekf [--imu-csv FILE | --audit-v5-csv FILE]");
        ifstream recording;unique_ptr<HoneywellV5CsvInput> playback;
        if(csv_mode||audit_mode) {
            recording.open(argv[2]);if(!recording)throw invalid_argument("Cannot open V5 recording");
            playback=make_unique<HoneywellV5CsvInput>(recording,HoneywellV5CsvOptions{parameters.recorded_relative_altitude_zero_ellipsoidal_m});
        }
        if(audit_mode) {
            NavigationInputFrame frame;double last=0,min_dt=numeric_limits<double>::infinity(),max_dt=0,sum_dt=0;
            while(playback->getNextInputFrame(frame)) {
                if(playback->rows()>1){double dt=frame.time.monotonic_s-last;min_dt=min(min_dt,dt);max_dt=max(max_dt,dt);sum_dt+=dt;}
                last=frame.time.monotonic_s;
            }
            cout<<setprecision(17)<<"CSV adapter audit ONLY; navigation state was not initialized\n"
                <<"rows="<<playback->rows()<<" elapsed_s="<<last<<" rollovers="<<playback->clock().wraps
                <<" missing_sequence_IDs="<<playback->clock().missing<<" min_dt_s="<<min_dt<<" max_dt_s="<<max_dt
                <<" mean_dt_s="<<(playback->rows()>1?sum_dt/(playback->rows()-1):0)
                <<" barometer_updates="<<playback->barometerUpdates()
                <<" fresh_baro_rows_without_explicit_datum="<<playback->freshBarometerRowsWithoutDatum()<<'\n';
            return 0;
        }
        auto missing=NavigationEKF::missingConfiguration(parameters.filter);
        if(!parameters.initial_state) missing.insert(missing.begin(),"initial navigation state");
        if(!missing.empty()) {
            cerr<<"Navigation is unconfigured; no real filter was run. Required:\n";
            for(const auto& item:missing) cerr<<" - "<<item<<'\n';
            return 2;
        }
        NavigationEKF ekf;
        NavigationInput input; // Connect a calibrated recording/live producer here.
        ekf.initialize(*parameters.initial_state,parameters.filter);
        NavigationInputFrame frame;
        bool received=false;
        while(playback?playback->getNextInputFrame(frame):input.getNextInputFrame(frame)) {ekf.step(frame);printSolution(ekf);received=true;}
        if(playback&&playback->freshBarometerRowsWithoutDatum())
            cerr<<"Skipped "<<playback->freshBarometerRowsWithoutDatum()<<" fresh barometer rows: explicit ellipsoidal datum is not configured.\n";
        if(!received) {cerr<<"No input acquisition/playback adapter connected.\n";return 3;}
        return 0;
    } catch(const exception& error) {cerr<<"Navigation failure: "<<error.what()<<'\n';return 1;}
}
