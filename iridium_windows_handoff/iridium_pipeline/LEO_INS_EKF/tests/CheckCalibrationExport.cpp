// Compile with the generated result folder on the include search path.
// This checks the real exported object against the existing configuration API.
#include "HoneywellV5Calibration.h"
#include <cmath>
#include <iostream>
#include <stdexcept>
using namespace std;
int main() {
    const auto bundle=leo::honeywellV5Calibration();
    if(bundle.production_approved||bundle.approved_configuration.noise.accel_psd||
       bundle.approved_configuration.noise.gyro_psd||bundle.approved_configuration.initial_covariance)
        throw runtime_error("Exploratory result incorrectly configured navigation");
    auto check=[](const leo::AxisCalibration& a) {
        for(const auto* q:{&a.white_psd,&a.bias_driving_psd,&a.correlation_time,&a.stationary_bias_variance}) {
            if(q->estimate&&(!isfinite(*q->estimate)||*q->estimate<0))throw runtime_error("Invalid exported quantity");
            if(q->lower&&q->upper&&*q->lower>*q->upper)throw runtime_error("Reversed interval");
        }
        if(a.bias_driving_psd.estimate&&a.correlation_time.estimate&&a.stationary_bias_variance.estimate) {
            const double expected=2 * (*a.stationary_bias_variance.estimate) / *a.correlation_time.estimate;
            if(abs(expected / *a.bias_driving_psd.estimate-1)>1e-10)throw runtime_error("Inconsistent GM export");
        }
    };
    for(const auto& a:bundle.accelerometer)check(a);
    for(const auto& g:bundle.gyroscope)check(g);
    check(bundle.barometer);
    if(bundle.source_sha256.size()!=64)throw runtime_error("Missing source identity");
    cout<<"Real calibration export compiles; quantities consistent; production configuration remains unconfigured\n";
}
