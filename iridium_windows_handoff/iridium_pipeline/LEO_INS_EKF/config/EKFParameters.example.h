// Purpose: Active user-selected V5 first-draft inertial/barometer calibration.
// Oscillator priors are explicit provisional assumptions; navigation/reference
// inputs that have not been supplied remain unconfigured.
#pragma once
#include "NavigationConfig.h"
#include "BarometerModel.h"
#include "MeasuredSensorParameters.h"
#include "HoneywellV5FirstDraft.h"
#include "RtlSdrV3Oscillator.h"

namespace leo {
struct DeploymentParameters {
    // TODO: MEASUREMENT REQUIRED
    // Description: ECEF position/velocity, body-to-ECEF quaternion and initial
    // barometer bias. V5 IMU biases and provisional zero oscillator estimates
    // are injected by active configuration at initialize().
    // Units: m, m/s, rad, 1, 1/s, m.
    // Source of data: surveyed/aligned initial conditions and calibrated sensors.
    // Intended estimation procedure: independent initial alignment/calibration;
    // unknown velocity or bias is not automatically assigned a value of zero.
    std::optional<NavigationState> initial_state;
    EKFConfiguration filter;
    PressureCalibration pressure;
    MeasuredSensorParameters measured_sensors = honeywellStaticMeasuredParameters();
    // Optional explicit ellipsoidal height corresponding to relative_alt_m=0
    // in a V5 CSV. Never infer it from its pressure-derived abs_alt_m column.
    std::optional<double> recorded_relative_altitude_zero_ellipsoidal_m;
};

inline DeploymentParameters exampleParameters() {
    DeploymentParameters p;
    //============================================================
    // 1. IMU CONTINUOUS-TIME UNCERTAINTY AND BIAS MODELS
    //============================================================
    // Exact user-supplied V5 IMU PSDs, nonzero GM mean, per-axis tau, initial
    // IMU biases and barometer Q/R are applied at the end of this function.
    // User-selected first-draft gap policy: permit the last IMU measurement to
    // be held forward for at most 0.25 seconds. This is not a storage duration.
    p.filter.maximum_imu_hold_s=0.25;

    //============================================================
    // 2. SDR OSCILLATOR, DOPPLER, SATELLITE AND TIME UNCERTAINTY
    //============================================================
    // User-selected provisional oscillator priors/PSDs are applied below from
    // RtlSdrV3Oscillator.h. Replace with characterized values when available;
    // they are not manufacturer specifications or independently measured data.
    // TODO: MEASUREMENT REQUIRED
    // Description: validated Doppler NIS gate and UTC uncertainty restriction.
    // Units: dimensionless NIS (1 DOF), seconds. Source: timed RF validation data.
    // Intended estimation procedure: innovation/clock-budget analysis; no time
    // bias is in this 18-state filter. TLE age bound is an operational restriction.
    p.filter.doppler.nis_gate=std::nullopt;
    p.filter.doppler.maximum_utc_uncertainty_s=std::nullopt;
    p.filter.doppler.maximum_tle_age_s=std::nullopt;
    // Per-observation unknowns stay empty in DopplerObservation/SatelliteState:
    // TODO: MEASUREMENT REQUIRED
    // Description: SDR sigma, TX offset and residual variance, satellite 6x6
    // covariance OR validated orbit-variance model, other independent variance.
    // Units: Hz, Hz^2; satellite [m,m/s] covariance including cross terms.
    // Source: reference RF tests, transmitter characterization, independent orbit
    // truth vs TLE/SGP4, association evidence and synchronized time measurements.
    // Intended estimation procedure: characterize dependencies first; supply
    // independent components OR a validated total variance, never add both.

    //============================================================
    // 3. MAGNETOMETER AND BAROMETER
    //============================================================
    // TODO: MEASUREMENT REQUIRED
    // Description: hard/soft-iron calibration, covariance, field norm and NIS gates.
    // Units: tesla, dimensionless matrix, tesla^2 covariance, tesla, 3-DOF NIS.
    // Source: calibrated magnetic sweeps and validated Earth-field reference.
    // Intended estimation procedure: fit distortion and residual covariance;
    // quantify reference uncertainty or provide a validated total covariance.
    p.filter.magnetometer.hard_iron=std::nullopt;
    p.filter.magnetometer.soft_iron=std::nullopt;
    p.filter.magnetometer.measurement_covariance=std::nullopt;
    // Measured sample covariance is known in SENSOR axes, in tesla^2. It is a
    // candidate measurement covariance, NOT calibration/reference uncertainty.
    // The calibration flags were zero; this assignment does not authorize use.
    p.filter.magnetometer.sensor_measurement_covariance=p.measured_sensors.magnetometer.sample_covariance_sensor;
    // TODO: MEASUREMENT REQUIRED
    // Description: actual mounting rotation and covariance applicability to the
    // operating calibration/filtering mode, tesla units and update independence.
    // Units: dimensionless rotation. Source: verified sensor-axis mapping and
    // timestamped calibrated magnetic data. Intended estimation procedure:
    // verify right-handed mapping; validate residual covariance/correlation.
    p.filter.magnetometer.sensor_to_body_rotation=std::nullopt;
    p.filter.magnetometer.sensor_covariance_applicability_verified=false;
    p.filter.magnetometer.maximum_field_norm_error=std::nullopt;
    p.filter.magnetometer.nis_gate=std::nullopt;
    // Supplied calibrated samples require an explicit external verification flag.
    p.filter.magnetometer.supplied_calibration_verified=false;
    // TODO: MEASUREMENT REQUIRED
    // Description: independent barometric datum and optional pressure model.
    // Q_H and R_H come from the active V5 profile below, without re-estimation.
    // Units: pressure Pa, temperature K, lapse K/m, gas J/(kg K),
    // gravity m/s^2 and ellipsoidal reference height m.
    // Source: reference-height/pressure/weather measurements, sensor noise logs.
    // Intended procedure: supply datum conversion independently of Q_H/R_H.
    // Pressure conversion is optional when datum-consistent altitude is supplied.
    // Historical short-record statistics remain diagnostic; they do not replace
    // the current explicitly selected V5 R_H and Q_H.
    p.filter.barometer.nis_gate=std::nullopt;
    p.pressure.reference_pressure_pa=std::nullopt;
    p.pressure.reference_temperature_k=std::nullopt;
    p.pressure.temperature_lapse_k_per_m=std::nullopt;
    p.pressure.specific_gas_constant_j_kg_k=std::nullopt;
    p.pressure.gravity_m_s2=std::nullopt;
    p.pressure.reference_ellipsoidal_height_m=std::nullopt;

    //============================================================
    // 4. INITIAL ERROR COVARIANCE
    //============================================================
    // TODO: MEASUREMENT REQUIRED
    // Description: all 18 initial standard deviations or a complete covariance.
    // Units: [m(3),m/s(3),rad(3),m/s^2(3),rad/s(3),1,1/s,m].
    // Source: survey/alignment, calibration and initial-solution uncertainty.
    // Intended estimation procedure: propagate known initialization errors and
    // correlations. Unknown correlations need investigation, not guessed precision.
    for(auto& sigma:p.filter.initial_error_std) sigma=std::nullopt;
    p.filter.initial_covariance=std::nullopt;
    // This is the application startup path, not an unused candidate export.
    // Overrides the old unconfigured IMU/barometer placeholders above only.
    applyHoneywellV5FirstDraft(p.filter);
    applyRtlSdrV3Oscillator(p.filter);
    return p;
}
}
