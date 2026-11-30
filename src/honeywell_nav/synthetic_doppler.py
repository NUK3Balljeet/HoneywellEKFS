"""Seeded synthetic truth: ideal circular orbits, noisy carriers, RF dropouts.

No real Iridium/ORBCOMM frequencies, clock stability or ephemerides are assumed.
The truth carrier computation does not call DopplerModel.predict/linearize.
"""

from dataclasses import dataclass
import numpy as np
from scipy.spatial.transform import Rotation

from .doppler import SatelliteState, SPEED_OF_LIGHT_MPS, prepare_batch
from .earth import EarthModel
from .sensor_measurements.common import Acquisition, finite, evidence
from .state import OscillatorState


@dataclass(frozen=True)
class CircularSatellite:
    satellite_id: str
    constellation: str
    carrier_hz: float
    orbit_radius_m: float
    inclination_rad: float
    raan_rad: float
    phase_rad: float
    transmitter_offset: float
    transmitter_key: str

    def __post_init__(self):
        for name in ("satellite_id", "constellation", "transmitter_key"):
            evidence(getattr(self, name), name)
        for name in ("carrier_hz", "orbit_radius_m", "inclination_rad", "raan_rad", "phase_rad", "transmitter_offset"):
            object.__setattr__(self, name, finite(getattr(self, name), name,
                                                 positive=name in ("carrier_hz", "orbit_radius_m")))

    def at(self, timestamp_s, *, earth=None):
        earth = EarthModel() if earth is None else earth
        t = finite(timestamp_s, "synthetic epoch")
        rate = np.sqrt(earth.mu/self.orbit_radius_m**3)
        phase = self.phase_rad+rate*t
        plane = Rotation.from_rotvec([0, 0, self.raan_rad])*Rotation.from_rotvec([self.inclination_rad, 0, 0])
        ri = plane.apply(self.orbit_radius_m*np.array([np.cos(phase), np.sin(phase), 0]))
        vi = plane.apply(self.orbit_radius_m*rate*np.array([-np.sin(phase), np.cos(phase), 0]))
        rotation = Rotation.from_rotvec(-earth.omega_e*t)
        re = rotation.apply(ri)
        ve = rotation.apply(vi)-np.cross(earth.omega_e, re)
        return SatelliteState(self.satellite_id, self.constellation, re, ve, self.carrier_hz,
                              self.transmitter_offset, self.transmitter_key, t,
                              "synthetic central-gravity circular orbit; exact synthetic association/carrier")


def oscillator_truth_step(state, dt, noise, rng):
    """Independent exact integrated diffusion, using Brownian increment/bridge."""
    dt = finite(dt, "clock truth dt", positive=True)
    a, b, bridge = rng.normal(size=3)
    drift_increment = noise.drift_rw_per_s_per_sqrt_s*np.sqrt(dt)*b
    offset_increment = (noise.offset_rw_per_sqrt_s*np.sqrt(dt)*a
                        + noise.drift_rw_per_s_per_sqrt_s*dt**1.5*(0.5*b+bridge/np.sqrt(12)))
    return OscillatorState.from_navigation(state, state.frequency_offset+state.frequency_drift*dt+offset_increment,
                                           state.frequency_drift+drift_increment)


def simulate_epoch(state, satellites, covariance_hz2, rng, *, timestamp_s, epoch_id,
                   dropout_probability, minimum_elevation_rad, lever_arm_b_m,
                   gyro_measurement_b_radps, transmitter_errors, earth=None):
    """Noisy signed carrier frequency; persistent tx errors supplied per run.

    Missing links are None, including spherical-horizon visibility exclusions.
    covariance_hz2 is independent receiver/estimator noise only. No tx errors are
    redrawn per measurement. Deterministic geometry uses independent SciPy SO(3).
    """
    from .covariance import checked_covariance
    earth = EarthModel() if earth is None else earth
    probability = finite(dropout_probability, "dropout probability", nonnegative=True)
    if probability > 1:
        raise ValueError("dropout probability must be <= 1")
    t = finite(timestamp_s, "synthetic epoch")
    elevation = finite(minimum_elevation_rad, "minimum elevation")
    if not -np.pi/2 <= elevation <= np.pi/2:
        raise ValueError("minimum elevation outside [-pi/2, pi/2]")
    satellites = tuple(satellites)
    covariance = checked_covariance(covariance_hz2, len(satellites))
    noise = rng.multivariate_normal(np.zeros(len(satellites)), covariance, check_valid="raise")
    # Independent quaternion-to-matrix path for truth.
    q = state.quaternion_eb
    rotation = Rotation.from_quat([q[1], q[2], q[3], q[0]])
    lever = np.asarray(lever_arm_b_m, dtype=float)
    offset = rotation.apply(lever)
    ra = state.position_e+offset
    body_rate = np.asarray(gyro_measurement_b_radps)-state.gyro_bias_b-rotation.inv().apply(earth.omega_e)
    va = state.velocity_e+rotation.apply(np.cross(body_rate, lever))
    up = ra/np.linalg.norm(ra)
    values, acquisitions = [], []
    for i, satellite in enumerate(satellites):
        if satellite.transmitter_key not in transmitter_errors:
            raise ValueError("explicit persistent transmitter error required for every key (zero allowed)")
        tx_error = finite(transmitter_errors[satellite.transmitter_key], "true transmitter error")
        line = satellite.position_e_m-ra
        unit = line/np.linalg.norm(line)
        radial_speed = np.dot(unit, satellite.velocity_e_mps-va)
        measured = (-satellite.carrier_hz/SPEED_OF_LIGHT_MPS*radial_speed
                    + satellite.carrier_hz*(satellite.transmitter_offset+tx_error-state.frequency_offset)+noise[i])
        absent = rng.random() < probability or np.dot(unit, up) < np.sin(elevation)
        values.append(None if absent else measured)
        acquisitions.append(Acquisition("synthetic-carrier:"+satellite.satellite_id+":"+str(satellite.carrier_hz),
                                        str(epoch_id), repr(t), t, True))
    return prepare_batch(satellites, acquisitions, values, covariance, unit="Hz")
