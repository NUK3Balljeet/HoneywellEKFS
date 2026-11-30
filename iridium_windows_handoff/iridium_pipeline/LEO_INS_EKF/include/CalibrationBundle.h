// Purpose: Typed offline calibration result compatible with NavigationConfig.
// Candidate quantities are sensor-frame effective-output fits, NOT automatically
// assigned to the approved EKFConfiguration. Units and quality accompany values.
#pragma once
#include "NavigationConfig.h"
namespace leo {
struct CalibrationQuantity {
    std::optional<double> estimate;
    std::optional<double> lower;
    std::optional<double> upper;
    std::string units;
    std::string model;
    std::string quality;
};
struct AxisCalibration {
    CalibrationQuantity white_psd;
    CalibrationQuantity bias_driving_psd;
    CalibrationQuantity correlation_time;
    CalibrationQuantity stationary_bias_variance;
};
struct CalibrationBundle {
    std::string source_sha256;
    std::string scope;
    std::array<AxisCalibration,3> accelerometer,gyroscope;
    AxisCalibration barometer;
    // Preserves the existing optional configuration contract. Missing/unsupported
    // values remain unconfigured; this object never silently initializes navigation.
    EKFConfiguration approved_configuration;
    bool production_approved=false;
};
}
