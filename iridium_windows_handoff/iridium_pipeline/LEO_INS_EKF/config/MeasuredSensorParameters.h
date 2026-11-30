// Purpose: Measured BNO055/DPS310 stationary SAMPLE statistics, not process PSDs.
// Source: config/Honeywell_Static_EKF_Statistics.csv (unaltered supplied snapshot).
// Sensor axes are retained. Magnetic values are converted from uT/uT^2 to T/T^2.
// Calibration/correlation context below comes from the accompanying user report;
// it cannot be independently verified from an aggregate statistics CSV.
#pragma once
#include "NavigationTypes.h"
#include <cstddef>

namespace leo {
struct StationaryVectorStatistics {
    Vector3 mean_sensor;
    Vector3 sigma_sensor;
    Matrix3 sample_covariance_sensor; // N-1 normalization; NOT continuous PSD.
};
struct MeasuredSensorParameters {
    StationaryVectorStatistics gyroscope;     // rad/s and (rad/s)^2
    StationaryVectorStatistics accelerometer; // m/s^2 and (m/s^2)^2, includes gravity response
    StationaryVectorStatistics magnetometer;  // T and T^2, NOT a heading covariance
    double altitude_variance_raw_m2;
    double altitude_variance_detrended_m2;
    double altitude_std_raw_m;
    double altitude_std_detrended_m;
    double altitude_trend_m_s;
    double pressure_mean_pa;
    double pressure_variance_raw_pa2;
    double pressure_variance_detrended_pa2;
    double pressure_trend_pa_s;
    double pressure_trend_pa_min;
    double mean_dt_s,median_dt_s,std_dt_s,min_dt_s,max_dt_s,elapsed_s;
    std::size_t samples,gaps_over_200ms,pressure_updates,altitude_updates;
    // Context supplied separately, not inferred from the covariance numbers.
    double approximate_altitude_residual_lag_one_correlation;
    int system_calibration_flag,accelerometer_calibration_flag,magnetometer_calibration_flag;
    std::size_t fully_calibrated_gyro_samples;
};

inline MeasuredSensorParameters honeywellStaticMeasuredParameters() {
    MeasuredSensorParameters p;
    //============================================================
    // 1. SENSOR-FRAME SAMPLE MEANS AND FULL CROSS-AXIS COVARIANCES
    //============================================================
    // The gyro mean still contains Earth rotation and is only a provisional
    // zero-rate reference. Accelerometer/magnetic means are NOT bias estimates.
    p.gyroscope.mean_sensor={-0.00014328981768112195,-6.5699791809934028e-06,8.028943036077038e-05};
    p.gyroscope.sigma_sensor={0.001308240688410857,0.001796986178620239,0.0015850439527611692};
    p.gyroscope.sample_covariance_sensor <<
        1.7114936988137647e-06,2.3425340063079501e-07,-4.959125551209507e-07,
        2.3425340063079501e-07,3.2291593261521678e-06,-5.7761220648591549e-07,
        -4.959125551209507e-07,-5.7761220648591549e-07,2.5123643321846935e-06;
    p.accelerometer.mean_sensor={-0.029828150572831856,-0.70440671031099245,9.6199795417349119};
    p.accelerometer.sigma_sensor={0.010908915175545122,0.011956390432994728,0.013762189581980387};
    p.accelerometer.sample_covariance_sensor <<
        0.00011900443030724039,5.0555948958680217e-06,-1.4700808549494538e-06,
        5.0555948958680217e-06,0.00014295527218620579,-2.8327202274040625e-06,
        -1.4700808549494538e-06,-2.8327202274040625e-06,0.00018939786209036782;
    p.magnetometer.mean_sensor=1e-6*Vector3(-26.805163666120905,-5.7406939443535565,-82.548685761046372);
    p.magnetometer.sigma_sensor=1e-6*Vector3(0.51795619737988652,0.46180438658998368,0.63264439997949362);
    p.magnetometer.sample_covariance_sensor <<
        0.26827862240423722,-0.0024080579524115523,-0.0015361568990663013,
        -0.0024080579524115523,0.21326329147375211,-0.002295365964280214,
        -0.0015361568990663013,-0.002295365964280214,0.40023893682541195;
    p.magnetometer.sample_covariance_sensor*=1e-12; // (1 uT)^2 = 1e-12 T^2.

    //============================================================
    // 2. RELATIVE ALTITUDE / PRESSURE: DIAGNOSTICS, NOT WHITE R
    //============================================================
    p.altitude_variance_raw_m2=0.038691690120160958;
    p.altitude_variance_detrended_m2=0.013017413091703066;
    p.altitude_std_raw_m=0.19670203384856233;
    p.altitude_std_detrended_m=0.11409387841467686;
    p.altitude_trend_m_s=-0.0048278473023772089;
    p.pressure_mean_pa=100*987.85921486387042;
    p.pressure_variance_raw_pa2=10000*0.00053152522809252754;
    p.pressure_variance_detrended_pa2=10000*0.00017746933349001013;
    p.pressure_trend_pa_s=100*0.00055894605961501415;
    p.pressure_trend_pa_min=100*0.033536763576900851;
    p.approximate_altitude_residual_lag_one_correlation=0.886;

    //============================================================
    // 3. OBSERVED TIMING / CALIBRATION: DO NOT REPLACE EVENT TIMES
    //============================================================
    p.mean_dt_s=0.047647253376995491;p.median_dt_s=0.040000000000000001;
    p.std_dt_s=0.037414060422605457;p.min_dt_s=0.039992;p.max_dt_s=0.232904;
    p.elapsed_s=116.40224000000001;p.samples=2444;p.gaps_over_200ms=98;
    p.pressure_updates=1359;p.altitude_updates=1340;
    p.system_calibration_flag=0;p.accelerometer_calibration_flag=0;p.magnetometer_calibration_flag=0;
    p.fully_calibrated_gyro_samples=2439;
    return p;
}
} // namespace leo
