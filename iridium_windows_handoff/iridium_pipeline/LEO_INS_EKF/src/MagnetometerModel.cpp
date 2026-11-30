// Purpose: Explicit hard/soft-iron correction and body-field prediction.
// No magnetic reference or calibration is guessed. Input/output field units match.
#include "MagnetometerModel.h"
#include "QuaternionUtils.h"
#include <stdexcept>
using namespace std;
namespace leo {
Vector3 calibratedMagneticField(const MagnetometerMeasurement& m,const MagnetometerConfiguration& c) {
    if(!m.field_body.allFinite()) throw invalid_argument("Non-finite magnetic measurement");
    if(m.already_calibrated) {
        if(!c.supplied_calibration_verified) throw invalid_argument("Supplied magnetometer calibration not verified");
        return m.field_body;
    }
    if(!c.hard_iron || !c.soft_iron) throw invalid_argument("Missing hard/soft-iron calibration");
    if(!c.hard_iron->allFinite() || !c.soft_iron->allFinite() || abs(c.soft_iron->determinant())<1e-15)
        throw invalid_argument("Invalid magnetometer calibration");
    return (*c.soft_iron)*(m.field_body-*c.hard_iron);
}
Vector3 predictMagneticField(const NavigationState& s,const Vector3& reference) {
    if(!reference.allFinite() || reference.norm()==0) throw invalid_argument("Missing/invalid magnetic reference");
    return rotationMatrix(s.body_to_ecef).transpose()*reference;
}
}
