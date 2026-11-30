"""ECEF, instantaneous first-order carrier Doppler; no SDR, TLE or SGP4.

All f0/tx means, ECEF satellite states, associations and noise are supplied with
provenance. A receiver shares ONE oscillator across carriers only when that
physical clock assumption has been established. See DOPPLER_MODEL.md.
"""

from dataclasses import dataclass
import json

import numpy as np
from scipy.linalg import cho_factor, cho_solve

from ._validation import vector
from .covariance import checked_covariance
from .earth import EarthModel
from .error_dynamics import skew
from .measurement_update import (Correction, InvalidInnovationCovariance, Measurement,
                                  MeasurementPrediction, NisGate, inject_error, reset_jacobian)
from .quaternion import rotation_matrix
from .sensor_measurements.common import Acquisition, evidence, finite
from .state import OscillatorError, OscillatorState

SPEED_OF_LIGHT_MPS = 299792458.0


@dataclass(frozen=True)
class SatelliteState:
    satellite_id: str
    constellation: str
    position_e_m: object
    velocity_e_mps: object
    carrier_hz: float
    transmitter_offset: float
    transmitter_key: str
    timestamp_s: float
    provenance: str

    def __post_init__(self):
        for name in ("satellite_id", "constellation", "transmitter_key", "provenance"):
            evidence(getattr(self, name), name)
        for name in ("position_e_m", "velocity_e_mps"):
            value = vector(getattr(self, name), 3, name)
            value.setflags(write=False)
            object.__setattr__(self, name, value)
        for name in ("carrier_hz", "transmitter_offset", "timestamp_s"):
            object.__setattr__(self, name, finite(getattr(self, name), name, positive=name == "carrier_hz"))


class DopplerModel:
    def __init__(self, satellites, *, timestamp_s, lever_arm_b_m,
                 gyro_measurement_b_radps=None, gyro_covariance_rad2ps2=None,
                 gyro_noise_independent=False, earth=None):
        self.satellites = tuple(satellites)
        if not self.satellites or any(not isinstance(s, SatelliteState) for s in self.satellites):
            raise ValueError("explicit SatelliteState objects required")
        self.time = finite(timestamp_s, "Doppler epoch")
        if any(abs(s.timestamp_s-self.time) > 1e-6 for s in self.satellites):
            raise ValueError("satellite states must share the observation epoch")
        self.lever = vector(lever_arm_b_m, 3, "antenna lever arm [m]")
        self.earth = EarthModel() if earth is None else earth
        if np.any(self.lever != 0) and (gyro_measurement_b_radps is None or gyro_covariance_rad2ps2 is None):
            raise ValueError("nonzero lever arm requires gyro rate and its explicit covariance")
        self.gyro = vector([0, 0, 0] if gyro_measurement_b_radps is None else gyro_measurement_b_radps,
                           3, "inertial body gyro [rad/s]")
        self.gyro_covariance = checked_covariance(np.zeros((3, 3)) if gyro_covariance_rad2ps2 is None
                                                 else gyro_covariance_rad2ps2, 3, name="gyro sample covariance")
        if np.any(self.lever != 0) and np.any(self.gyro_covariance != 0) and gyro_noise_independent is not True:
            raise ValueError("rate noise reused in IMU propagation needs process/measurement cross-covariance; unsupported")

    def geometry(self, state):
        if not isinstance(state, OscillatorState):
            raise TypeError("Doppler requires OscillatorState (17D error)")
        rotation = rotation_matrix(state.quaternion_eb)
        omega = self.earth.omega_e
        w = self.gyro-state.gyro_bias_b
        offset = rotation@self.lever
        antenna_position = state.position_e+offset
        antenna_velocity = state.velocity_e+rotation@np.cross(w, self.lever)-np.cross(omega, offset)
        dr_theta = -rotation@skew(self.lever)
        dv_theta = -rotation@skew(np.cross(w, self.lever))+skew(omega)@rotation@skew(self.lever)
        dv_bg = rotation@skew(self.lever)
        return antenna_position, antenna_velocity, dr_theta, dv_theta, dv_bg

    def linearize(self, state):
        antenna_r, antenna_v, dr_theta, dv_theta, dv_bg = self.geometry(state)
        values, jacobians, gyro_rows = [], [], []
        for satellite in self.satellites:
            d = satellite.position_e_m-antenna_r
            rho = np.linalg.norm(d)
            if not np.isfinite(rho) or rho <= 1.0:
                raise ValueError("degenerate Doppler range (<= 1 m numerical guard)")
            u = d/rho
            relative_v = satellite.velocity_e_mps-antenna_v
            k = satellite.carrier_hz/SPEED_OF_LIGHT_MPS
            position_row = k*(relative_v@(np.eye(3)-np.outer(u, u)))/rho
            velocity_row = k*u
            h = np.zeros(17)
            h[:3], h[3:6] = position_row, velocity_row
            h[6:9] = position_row@dr_theta+velocity_row@dv_theta
            h[12:15] = velocity_row@dv_bg
            h[15] = -satellite.carrier_hz
            values.append(-k*(u@relative_v)+satellite.carrier_hz*(satellite.transmitter_offset-state.frequency_offset))
            jacobians.append(h)
            gyro_rows.append(-velocity_row@dv_bg)
        prediction = MeasurementPrediction(values, jacobians, ("Hz",)*len(values))
        return prediction, np.array(gyro_rows)

    def predict(self, state):
        return self.linearize(state)[0]

    def independent_rate_covariance(self, state):
        _, d = self.linearize(state)
        return checked_covariance(d@self.gyro_covariance@d.T, len(d), name="shared independent rate R")

    def transmitter_jacobian(self, transmitter_keys):
        keys = tuple(transmitter_keys)
        if len(set(keys)) != len(keys):
            raise ValueError("transmitter keys must be unique")
        h = np.zeros((len(self.satellites), len(keys)))
        for i, satellite in enumerate(self.satellites):
            if satellite.transmitter_key not in keys:
                raise ValueError("missing explicit transmitter uncertainty/prior")
            h[i, keys.index(satellite.transmitter_key)] = satellite.carrier_hz
        return h


@dataclass(frozen=True)
class DopplerBatch:
    satellites: tuple
    measurement: Measurement
    acquisition_ids: tuple[str, ...]
    dropped_ids: tuple[str, ...]

    def __post_init__(self):
        if (not self.satellites or not isinstance(self.measurement, Measurement) or not self.measurement.valid
                or len(self.satellites) != len(self.measurement.value)
                or len(self.acquisition_ids) != len(self.satellites)
                or len(set(self.acquisition_ids)) != len(self.acquisition_ids)
                or self.measurement.units != ("Hz",)*len(self.satellites)):
            raise ValueError("invalid Doppler batch dimensions/units/acquisition IDs")
        for satellite in self.satellites:
            if not isinstance(satellite, SatelliteState) or abs(satellite.timestamp_s-self.measurement.timestamp_s) > 1e-6:
                raise ValueError("invalid satellite or batch epoch")
        for key in self.acquisition_ids:
            evidence(key, "carrier acquisition ID")


def prepare_batch(satellites, acquisitions, values_hz, covariance_hz2, *, unit):
    """Drop invalid/missing/nonfresh rows and retain the full R submatrix.

    Acquisition IDs identify individual carrier integrations, including channel.
    No all-dropped update is emitted (return None). No cached data is relabeled.
    """
    if unit != "Hz":
        raise ValueError("Doppler must be signed received-minus-nominal frequency in Hz")
    satellites, acquisitions = tuple(satellites), tuple(acquisitions)
    if not satellites or len(satellites) != len(acquisitions) or len(satellites) != len(values_hz):
        raise ValueError("satellite/acquisition/value dimensions must agree")
    if any(not isinstance(a, Acquisition) for a in acquisitions):
        raise TypeError("explicit Acquisition metadata required")
    ids = tuple(a.observation_id for a in acquisitions)
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate carrier acquisition within batch")
    covariance = checked_covariance(covariance_hz2, len(satellites), name="carrier R [Hz^2]")
    keep, dropped = [], []
    for i, (a, value) in enumerate(zip(acquisitions, values_hz)):
        if a.invalid_reason or value is None or not np.isfinite(float(value)):
            dropped.append(ids[i])
        else:
            keep.append(i)
    if not keep:
        return None
    times = [acquisitions[i].timestamp_s for i in keep]
    if max(times)-min(times) > 1e-6:
        raise ValueError("Doppler batch must be synchronous; no asynchronous replay")
    selected = tuple(satellites[i] for i in keep)
    if any(abs(s.timestamp_s-times[0]) > 1e-6 for s in selected):
        raise ValueError("satellite/measurement epoch mismatch")
    selected_ids = tuple(ids[i] for i in keep)
    key = json.dumps(selected_ids, separators=(",", ":"))
    m = Measurement([values_hz[i] for i in keep], covariance[np.ix_(keep, keep)],
                    ("Hz",)*len(keep), key, times[0])
    return DopplerBatch(selected, m, selected_ids, tuple(dropped))


class DopplerTracker:
    """Vector Schmidt correction sharing the EXISTING barometer nuisance bank.

    Append transmitter offsets once (dimensionless covariance). All old pressure
    reference/bias and navigation cross-covariances survive. Transmitter means
    are supplied by SatelliteState, errors remain constant uncertain nuisances.
    """
    def __init__(self, barometer_tracker, transmitter_keys, transmitter_covariance,
                 *, gate=NisGate(confidence=0.99), max_innovation_condition=1e12):
        if barometer_tracker.dimension != 17:
            raise ValueError("extend the existing tracker to 17D before Doppler fusion")
        if hasattr(barometer_tracker, "_doppler_transmitter_bank"):
            raise ValueError("transmitter bank already attached; retain its history/cross-covariance")
        self.keys = tuple(transmitter_keys)
        if not self.keys or len(set(self.keys)) != len(self.keys):
            raise ValueError("explicit unique transmitter keys required")
        for key in self.keys:
            evidence(key, "transmitter prior key")
        covariance = checked_covariance(transmitter_covariance, len(self.keys), name="transmitter fractional-frequency prior")
        if gate is not None and not isinstance(gate, NisGate):
            raise TypeError("gate must be NisGate or None")
        self.condition_limit = finite(max_innovation_condition, "S condition limit", positive=True)
        if self.condition_limit < 1:
            raise ValueError("S condition limit must be >= 1")
        self.tracker, self.gate = barometer_tracker, gate
        self.offset = self.tracker.add_nuisance(covariance)
        self.tracker._doppler_transmitter_bank = self

    def update(self, state, covariance, batch, model, *, state_time_s):
        tracker = self.tracker
        tracker._check_prior(covariance)
        if not isinstance(state, OscillatorState):
            raise TypeError("OscillatorState required")
        time = finite(state_time_s, "state epoch")
        if abs(time-tracker.time) > tracker.time_tolerance:
            raise ValueError("Schmidt covariance not transported to state epoch")

        def skip(reason, **diagnostics):
            return Correction(state, tracker.p.copy(), OscillatorError(), OscillatorError(), False,
                              reason, tracker._seen, **diagnostics)

        if batch is None:
            return skip("missing")
        if not isinstance(batch, DopplerBatch):
            raise TypeError("batch must be DopplerBatch or None")
        if any(key in tracker._seen for key in batch.acquisition_ids):
            return skip("duplicate")
        consumed = tracker._seen | set(batch.acquisition_ids)
        if abs(batch.measurement.timestamp_s-time) > tracker.time_tolerance:
            tracker._seen = consumed
            return skip("timestamp_mismatch")
        if (len(model.satellites) != len(batch.satellites) or any(a is not b for a, b in zip(model.satellites, batch.satellites))):
            raise ValueError("model must use the exact batch satellite states/order")
        if abs(model.time-time) > tracker.time_tolerance:
            raise ValueError("model not at navigation epoch")
        prediction = model.predict(state)
        hn = np.zeros((len(batch.satellites), len(tracker.nuisance)))
        hn[:, self.offset:self.offset+len(self.keys)] = model.transmitter_jacobian(self.keys)
        full_h = np.hstack((prediction.jacobian, hn))
        r_cov = checked_covariance(batch.measurement.covariance+model.independent_rate_covariance(state),
                                   len(batch.satellites), name="independent Doppler R")
        joint = tracker._joint()
        residual = batch.measurement.value-prediction.value
        s = checked_covariance(full_h@joint@full_h.T+r_cov, len(residual), name="Doppler S")
        if np.any(np.diag(s) <= 0):
            raise InvalidInnovationCovariance("nonpositive Doppler S")
        scale = np.sqrt(np.diag(s))
        normalized = s/scale[:, None]/scale[None, :]
        eig = np.linalg.eigvalsh(normalized)
        if eig[0] <= 0 or eig[-1]/eig[0] > self.condition_limit:
            raise InvalidInnovationCovariance("singular/ill-conditioned Doppler S")
        try:
            factor = cho_factor(normalized, lower=True)
            sr = residual/scale
            nis = float(sr@cho_solve(factor, sr))
            cross_measurement = joint[:17, :]@full_h.T
            gain_nav = cho_solve(factor, (cross_measurement/scale[None, :]).T).T/scale[None, :]
        except np.linalg.LinAlgError as exc:
            raise InvalidInnovationCovariance(str(exc)) from exc
        if not np.isfinite(nis) or nis < 0 or not np.all(np.isfinite(gain_nav)):
            raise InvalidInnovationCovariance("nonfinite Doppler solve")
        limit = None if self.gate is None else self.gate.limit(len(residual))
        diagnostics = dict(innovation=residual, innovation_covariance=s, gain=gain_nav, nis=nis, gate_threshold=limit)
        if limit is not None and nis > limit:
            tracker._seen = consumed
            return skip("nis_rejected", **diagnostics)
        delta = gain_nav@residual
        new_state = inject_error(state, delta)
        gain_full = np.vstack((gain_nav, np.zeros((len(tracker.nuisance), len(residual)))))
        a = np.eye(len(joint))-gain_full@full_h
        joseph = a@joint@a.T+gain_full@r_cov@gain_full.T
        reset = reset_jacobian(delta)
        reset_full = np.eye(len(joint))
        reset_full[:17, :17] = reset
        posterior = checked_covariance(reset_full@joseph@reset_full.T, len(joint), name="Doppler Schmidt posterior")
        tracker.p, tracker.cross, tracker.nuisance = posterior[:17, :17], posterior[:17, 17:], posterior[17:, 17:]
        tracker._seen = consumed
        return Correction(new_state, tracker.p.copy(), OscillatorError(), OscillatorError.from_vector(delta),
                          True, "accepted", consumed, reset=reset, **diagnostics)
