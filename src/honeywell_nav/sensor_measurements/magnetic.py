"""BNO055 vector adapter: Tesla, calibrated sensor axes -> body, local field map.

No internally fused heading, quaternion or gravity output is accepted here.
Calibration and reference field are explicit inputs, not fitted from project CSVs.
"""

from dataclasses import dataclass

import numpy as np

from .._validation import vector
from ..covariance import checked_covariance
from ..error_dynamics import skew
from ..frames import geodetic_to_ecef, ned_to_ecef
from ..measurement_update import Measurement, MeasurementPrediction
from ..quaternion import rotation_matrix
from .common import Acquisition, evidence, finite


def matrix(value, name):
    x = np.array(value, dtype=float, copy=True)
    if x.shape != (3, 3) or not np.all(np.isfinite(x)):
        raise ValueError(f"{name} must be finite (3,3)")
    return x


@dataclass(frozen=True)
class MagneticCalibration:
    sensor_to_body: object
    hard_iron_t: object
    soft_iron: object
    verification: str

    def __post_init__(self):
        evidence(self.verification, "mounting and calibration verification")
        c = matrix(self.sensor_to_body, "sensor_to_body")
        if not np.allclose(c.T@c, np.eye(3), atol=1e-10, rtol=0) or not np.isclose(np.linalg.det(c), 1, atol=1e-10):
            raise ValueError("sensor_to_body must be a proper rotation, not a reflection or scale")
        s = matrix(self.soft_iron, "soft_iron")
        if np.linalg.det(s) <= 0 or np.linalg.cond(s) > 1e6:
            raise ValueError("soft_iron correction must be nonsingular, orientation-preserving and conditioned")
        hard = vector(self.hard_iron_t, 3, "hard iron [T]")
        for name, value in (("sensor_to_body", c), ("soft_iron", s), ("hard_iron_t", hard)):
            value.setflags(write=False)
            object.__setattr__(self, name, value)

    def calibrate(self, field_sensor_t, covariance_sensor_t2):
        transform = self.sensor_to_body@self.soft_iron
        z = transform@(vector(field_sensor_t, 3, "magnetic sensor vector [T]")-self.hard_iron_t)
        raw_r = checked_covariance(covariance_sensor_t2, 3, name="magnetic R_sensor [T^2]")
        return z, checked_covariance(transform@raw_r@transform.T, 3, name="magnetic R_body [T^2]")


@dataclass(frozen=True)
class LocalMagneticReference:
    """Externally supplied ECEF field and spatial derivative, locally affine.

    It is NOT an embedded global WMM implementation. Field and derivative must
    share one Earth-fixed frame, epoch and Tesla units. Domain/time limits are
    mandatory. Uncertainty of the fixed reference is not independent white noise.
    """

    position_e: object
    field_e_t: object
    gradient_t_per_m: object
    radius_m: float
    valid_from_s: float
    valid_to_s: float
    provenance: str

    def __post_init__(self):
        evidence(self.provenance, "field reference provenance")
        for name in ("position_e", "field_e_t"):
            value = vector(getattr(self, name), 3, name)
            value.setflags(write=False)
            object.__setattr__(self, name, value)
        grad = matrix(self.gradient_t_per_m, "field gradient [T/m]")
        grad.setflags(write=False)
        object.__setattr__(self, "gradient_t_per_m", grad)
        object.__setattr__(self, "radius_m", finite(self.radius_m, "reference radius", positive=True))
        for name in ("valid_from_s", "valid_to_s"):
            object.__setattr__(self, name, finite(getattr(self, name), name))
        if self.valid_to_s < self.valid_from_s or np.linalg.norm(self.field_e_t) == 0:
            raise ValueError("invalid magnetic reference field or time interval")

    @classmethod
    def from_ned(cls, latitude_rad, longitude_rad, ellipsoid_height_m, field_ned_t, **kwargs):
        """NED true-geodetic north/east/down, not compass magnetic north; Tesla."""
        return cls(geodetic_to_ecef(latitude_rad, longitude_rad, ellipsoid_height_m),
                   ned_to_ecef(latitude_rad, longitude_rad)@vector(field_ned_t, 3, "NED field [T]"),
                   **kwargs)

    def evaluate(self, position_e, timestamp_s):
        t = finite(timestamp_s, "field epoch")
        dr = vector(position_e, 3, "ECEF position")-self.position_e
        if not self.valid_from_s <= t <= self.valid_to_s:
            raise ValueError("magnetic_reference_expired")
        if np.linalg.norm(dr) > self.radius_m:
            raise ValueError("outside_magnetic_reference_domain")
        field = self.field_e_t+self.gradient_t_per_m@dr
        if np.linalg.norm(field) == 0:
            raise ValueError("zero_reference_field")
        return field, self.gradient_t_per_m.copy()


@dataclass(frozen=True)
class MagneticChecks:
    minimum_norm_t: float
    maximum_norm_t: float
    maximum_norm_error_t: float

    def __post_init__(self):
        for name in ("minimum_norm_t", "maximum_norm_t", "maximum_norm_error_t"):
            object.__setattr__(self, name, finite(getattr(self, name), name, nonnegative=True))
        if self.minimum_norm_t >= self.maximum_norm_t:
            raise ValueError("invalid configured magnetic magnitude interval")


@dataclass(frozen=True)
class MagnetometerModel:
    reference: LocalMagneticReference
    calibration: MagneticCalibration
    checks: MagneticChecks

    def predict(self, state, timestamp_s):
        field, gradient = self.reference.evaluate(state.position_e, timestamp_s)
        rotation = rotation_matrix(state.quaternion_eb)
        body = rotation.T@field
        h = np.zeros((3, 15))
        h[:, :3] = rotation.T@gradient
        h[:, 6:9] = skew(body)  # Exp(-dtheta) b = b + [b]x dtheta
        return MeasurementPrediction(body, h, ("T",)*3)

    def prepare(self, state, acquisition: Acquisition, field_sensor_t, covariance_sensor_t2,
                *, unit, interference_detected=False):
        """Create a calibrated vector Measurement; Stage 3 handles NIS and IDs."""
        if unit != "T":
            raise ValueError("magnetic input must be explicitly converted to T (not uT/nT)")
        if not isinstance(interference_detected, bool):
            raise TypeError("interference_detected must be bool")

        def invalid(reason):
            return Measurement(None, None, ("T",)*3, acquisition.observation_id,
                               acquisition.timestamp_s, valid=False, invalid_reason=reason)

        if acquisition.invalid_reason:
            return invalid(acquisition.invalid_reason)
        if field_sensor_t is None:
            return invalid("missing_magnetic_vector")
        if interference_detected:
            return invalid("external_magnetic_interference")
        raw = np.asarray(field_sensor_t, dtype=float)
        if raw.shape != (3,):
            raise ValueError("magnetic vector requires exactly three sensor components")
        if not np.all(np.isfinite(raw)):
            return invalid("nonfinite_magnetic_vector")
        z, covariance = self.calibration.calibrate(raw, covariance_sensor_t2)
        try:
            expected = self.predict(state, acquisition.timestamp_s).value
        except ValueError as exc:
            return invalid(str(exc))
        magnitude = np.linalg.norm(z)
        if not self.checks.minimum_norm_t <= magnitude <= self.checks.maximum_norm_t:
            return invalid("magnetic_magnitude_out_of_bounds")
        if abs(magnitude-np.linalg.norm(expected)) > self.checks.maximum_norm_error_t:
            return invalid("magnetic_magnitude_interference")
        return Measurement(z, covariance, ("T",)*3, acquisition.observation_id, acquisition.timestamp_s)
