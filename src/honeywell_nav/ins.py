"""Nominal ECEF inertial prediction only: no covariance or measurement updates."""

from dataclasses import dataclass
import math

import numpy as np

from ._validation import positive, vector
from .earth import EarthModel
from .quaternion import multiply, normalize, rotation_matrix
from .state import NominalState, OscillatorState


@dataclass(frozen=True)
class ImuSample:
    """Constant-over-interval body specific force and inertial angular rate.

    specific_force_b: m/s² (includes support force; NOT gravity-subtracted
    BNO linear acceleration). angular_rate_ib_b: rad/s, body relative to
    inertial space, expressed in body axes. Biases are included in readings.
    No hardware units, mounting transform or timestamp conversion is implied.
    """

    specific_force_b: np.ndarray
    angular_rate_ib_b: np.ndarray

    def __post_init__(self):
        for name in ("specific_force_b", "angular_rate_ib_b"):
            value = vector(getattr(self, name), 3, name)
            value.setflags(write=False)
            object.__setattr__(self, name, value)


def predict(state, imu, dt, *, earth=None, max_step_s=0.01, max_interval_s=1.0):
    """Propagate a new NominalState with RK4 and bounded internal steps.

    dt must be finite/positive and <= max_interval_s. This explicit gap guard
    rejects long stale intervals rather than silently extrapolating. Raising
    it is a caller decision, not a missing-sample recovery mechanism. Inputs
    are held fixed for the WHOLE interval even across internal substeps.
    Biases are deterministic constants in Stage 1.
    """
    dt = positive(dt, "dt")
    max_step_s = positive(max_step_s, "max_step_s")
    max_interval_s = positive(max_interval_s, "max_interval_s")
    if dt > max_interval_s:
        raise ValueError("dt exceeds max_interval_s; split/validate acquisition epochs")
    if not isinstance(state, NominalState) or not isinstance(imu, ImuSample):
        raise TypeError("predict requires NominalState and ImuSample")
    earth = EarthModel() if earth is None else earth
    omega = earth.omega_e
    f_b = imu.specific_force_b - state.accel_bias_b
    rate_ib_b = imu.angular_rate_ib_b - state.gyro_bias_b

    def derivative(y):
        r, v, q = y[:3], y[3:6], y[6:10]
        rotation = rotation_matrix(q)
        acceleration = rotation @ f_b + earth.effective_gravity(r) - 2*np.cross(omega, v)
        # Equivalent to q⊗(0, rate_ib_b - R.T@omega)/2 for a unit q.
        # This form avoids an extra quaternion-dependent inverse rotation.
        qdot = 0.5*(multiply(q, np.r_[0.0, rate_ib_b]) - multiply(np.r_[0.0, omega], q))
        return np.concatenate((v, acceleration, qdot))

    y = state.as_vector()[:10]
    count = math.ceil(dt/max_step_s)
    h = dt/count
    for _ in range(count):
        k1 = derivative(y)
        k2 = derivative(y + 0.5*h*k1)
        k3 = derivative(y + 0.5*h*k2)
        k4 = derivative(y + h*k3)
        y += h/6*(k1 + 2*k2 + 2*k3 + k4)
        # Normalize after each accepted step; RK stage rotations normalize
        # their q for force transformation without altering the RK state.
        y[6:10] = normalize(y[6:10])
    navigation = NominalState(y[:3], y[3:6], y[6:10], state.accel_bias_b, state.gyro_bias_b)
    if isinstance(state, OscillatorState):
        return OscillatorState.from_navigation(navigation,
                    state.frequency_offset+state.frequency_drift*dt, state.frequency_drift)
    return navigation
