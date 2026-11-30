"""Local right-error ECEF linearization, with optional 17D receiver oscillator.

Order: dr_e, dv_e, dtheta_b, dba_b, dbg_b. See ERROR_DYNAMICS.md.
Noise order: accelerometer, gyroscope, accelerometer bias RW, gyro bias RW.
No measurement update or error injection into the navigation state is provided.
"""

import numpy as np

from ._validation import vector
from .earth import EarthModel
from .quaternion import rotation_matrix
from .state import error_dimension


def skew(value):
    x, y, z = vector(value, 3, "skew vector")
    return np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]])


def gravity_gradient(position_e, earth=None):
    """Derivative of Stage 1's central-plus-centrifugal effective gravity."""
    earth = EarthModel() if earth is None else earth
    r = vector(position_e, 3, "ECEF position")
    # Reuse the nominal model's finite/domain checks, even when mu = 0.
    earth.effective_gravity(r)
    radius = np.linalg.norm(r)
    omega_cross = skew(earth.omega_e)
    return (-earth.mu/radius**3 * (np.eye(3)-3*np.outer(r/radius, r/radius))
            - omega_cross @ omega_cross)


def continuous_matrices(state, imu, *, earth=None):
    """Return F/G: 15x15/15x12, or 17x17/17x14 for OscillatorState.

    Sensor model: measurement = true input + true bias + sensor white noise.
    Hence sensor noise enters true error dynamics with minus signs, whereas
    true bias random walks enter positively. Biases have constant nominal means.
    """
    earth = EarthModel() if earth is None else earth
    r = rotation_matrix(state.quaternion_eb)
    force = imu.specific_force_b-state.accel_bias_b
    inertial_rate = imu.angular_rate_ib_b-state.gyro_bias_b
    n = error_dimension(state)
    f = np.zeros((n, n))
    f[0:3, 3:6] = np.eye(3)
    f[3:6, 0:3] = gravity_gradient(state.position_e, earth)
    f[3:6, 3:6] = -2*skew(earth.omega_e)
    f[3:6, 6:9] = -r @ skew(force)
    f[3:6, 9:12] = -r
    # Earth rotation cancels in R_nom.T @ R_true, the local right error.
    f[6:9, 6:9] = -skew(inertial_rate)
    f[6:9, 12:15] = -np.eye(3)
    g = np.zeros((n, 14 if n == 17 else 12))
    g[3:6, 0:3] = -r
    g[6:9, 3:6] = -np.eye(3)
    g[9:12, 6:9] = np.eye(3)
    g[12:15, 9:12] = np.eye(3)
    if n == 17:
        f[15, 16] = 1.0
        g[15, 12] = 1.0
        g[16, 13] = 1.0
    return f, g
