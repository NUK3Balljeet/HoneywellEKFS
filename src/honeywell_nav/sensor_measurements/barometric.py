"""DPS310 pressure -> relative local height with persistent nuisance covariance.

No I/O or unverified DPS310 configuration. All pressure inputs are Pa. A Schmidt
tracker retains reference-pressure/bias cross-covariances without enlarging the
public 15D navigation error. See SENSOR_MEASUREMENTS.md before combining updates.
"""

from dataclasses import dataclass

import numpy as np

from .._validation import vector
from ..covariance import checked_covariance
from ..measurement_update import (Correction, InvalidInnovationCovariance, Measurement,
                                  MeasurementPrediction, NisGate, inject_error, reset_jacobian)
from ..state import NavigationError, error_type, error_dimension
from .common import Acquisition, evidence, finite


@dataclass(frozen=True)
class PressureAltitudeLaw:
    """Configurable dry standard-atmosphere approximation, not a sensor spec."""
    scale_m: float = 44330.0
    exponent: float = 0.1903

    def __post_init__(self):
        for name in ("scale_m", "exponent"):
            object.__setattr__(self, name, finite(getattr(self, name), name, positive=True))

    def evaluate(self, pressure_pa, reference_pa):
        p = finite(pressure_pa, "pressure [Pa]", positive=True)
        p0 = finite(reference_pa, "reference pressure [Pa]", positive=True)
        power = np.exp(self.exponent*np.log(p/p0))
        altitude = -self.scale_m*np.expm1(self.exponent*np.log(p/p0))
        dp = -self.scale_m*self.exponent*power/p
        dp0 = self.scale_m*self.exponent*power/p0
        if not np.all(np.isfinite([altitude, dp, dp0])):
            raise ValueError("pressure-altitude law overflow")
        return altitude, dp, dp0

    def pressure(self, relative_height_m, reference_pa):
        p0 = finite(reference_pa, "reference pressure [Pa]", positive=True)
        base = 1-finite(relative_height_m, "relative height")/self.scale_m
        if base <= 0:
            raise ValueError("height outside pressure-law domain")
        return p0*base**(1/self.exponent)


@dataclass(frozen=True)
class PressureReference:
    pressure_pa: float
    variance_pa2: float
    origin_e: object
    up_e: object
    datum_height_m: float
    datum_name: str
    radius_m: float
    provenance: str

    def __post_init__(self):
        evidence(self.datum_name, "height datum")
        evidence(self.provenance, "reference pressure provenance")
        for name in ("pressure_pa", "radius_m"):
            object.__setattr__(self, name, finite(getattr(self, name), name, positive=True))
        object.__setattr__(self, "variance_pa2", finite(self.variance_pa2, "reference variance [Pa^2]", nonnegative=True))
        object.__setattr__(self, "datum_height_m", finite(self.datum_height_m, "datum height"))
        origin, up = vector(self.origin_e, 3, "origin ECEF"), vector(self.up_e, 3, "up ECEF")
        if not np.isclose(np.linalg.norm(up), 1, atol=1e-10, rtol=0):
            raise ValueError("up_e must be an independently defined unit vector")
        for name, value in (("origin_e", origin), ("up_e", up)):
            value.setflags(write=False)
            object.__setattr__(self, name, value)


@dataclass(frozen=True)
class PressureChecks:
    minimum_pa: float
    maximum_pa: float

    def __post_init__(self):
        object.__setattr__(self, "minimum_pa", finite(self.minimum_pa, "pressure lower limit", positive=True))
        object.__setattr__(self, "maximum_pa", finite(self.maximum_pa, "pressure upper limit", positive=True))
        if self.minimum_pa >= self.maximum_pa:
            raise ValueError("invalid configured pressure bounds")


@dataclass(frozen=True)
class BarometerModel:
    reference: PressureReference
    checks: PressureChecks
    law: PressureAltitudeLaw = PressureAltitudeLaw()

    def predict(self, state):
        dr = state.position_e-self.reference.origin_e
        if np.linalg.norm(dr) > self.reference.radius_m:
            raise ValueError("outside_barometric_local_height_domain")
        h = np.zeros((1, 15))
        h[0, :3] = self.reference.up_e
        return MeasurementPrediction(self.reference.datum_height_m+self.reference.up_e@dr, h, "m")

    def prepare(self, acquisition: Acquisition, pressure_pa, variance_pa2, *, unit):
        """Return Measurement and sensitivity to shared true p0 error [m/Pa].

        R includes ONLY independent pressure measurement noise. Use the Schmidt
        tracker for uncertain reference/bias; never inflate R anew for shared p0.
        """
        if unit != "Pa":
            raise ValueError("pressure must be explicitly converted to Pa, not hPa")

        def invalid(reason):
            return (Measurement(None, None, "m", acquisition.observation_id, acquisition.timestamp_s,
                                valid=False, invalid_reason=reason), None)

        if acquisition.invalid_reason:
            return invalid(acquisition.invalid_reason)
        if pressure_pa is None:
            return invalid("missing_pressure")
        try:
            p = float(pressure_pa)
        except (ValueError, TypeError):
            return invalid("invalid_pressure")
        if not np.isfinite(p) or not self.checks.minimum_pa <= p <= self.checks.maximum_pa:
            return invalid("invalid_pressure")
        variance = finite(variance_pa2, "pressure variance [Pa^2]", nonnegative=True)
        height, dp, dp0 = self.law.evaluate(p, self.reference.pressure_pa)
        m = Measurement(self.reference.datum_height_m+height, dp*dp*variance, "m",
                        acquisition.observation_id, acquisition.timestamp_s)
        return m, dp0


class BarometerTracker:
    """Schmidt nuisance states [true reference pressure error (Pa), height bias (m)].

    Navigation may be 15D or 17D; the joint matrix includes pressure/bias and
    any appended transmitter nuisance block. Existing cross terms are retained.
    Nuisance means are held fixed, not estimated. Propagate cross covariance
    through EVERY IMU prediction and independent navigation correction via the
    transport methods. Omitted covariance transport is rejected at next update.
    """

    def __init__(self, model, navigation_covariance, *, timestamp_s,
                 bias_mean_m=0.0, bias_variance_m2=0.0, bias_rw_m_per_sqrt_s=0.0,
                 gate=NisGate(confidence=0.99), time_tolerance_s=1e-6):
        self.model = model
        self.time = finite(timestamp_s, "tracker epoch")
        self.bias_mean_m = finite(bias_mean_m, "external bias mean [m]")
        self.bias_rw = finite(bias_rw_m_per_sqrt_s, "bias RW [m/sqrt(s)]", nonnegative=True)
        with np.errstate(over="ignore"):
            rw_variance_rate = np.float64(self.bias_rw)*np.float64(self.bias_rw)
        if not np.isfinite(rw_variance_rate):
            raise ValueError("bias RW squared overflows")
        self.time_tolerance = finite(time_tolerance_s, "time tolerance", nonnegative=True)
        if gate is not None and not isinstance(gate, NisGate):
            raise TypeError("gate must be NisGate or None")
        self.gate = gate
        n = np.asarray(navigation_covariance).shape[0]
        error_type(n)
        self.dimension = n
        self.p = checked_covariance(navigation_covariance, n)
        self.cross = np.zeros((n, 2))
        self.nuisance = np.diag([model.reference.variance_pa2,
                                finite(bias_variance_m2, "bias variance [m^2]", nonnegative=True)])
        self._seen = frozenset()

    def _joint(self):
        return checked_covariance(np.block([[self.p, self.cross], [self.cross.T, self.nuisance]]),
                                  self.dimension+len(self.nuisance),
                                  name="navigation/nuisance joint covariance")

    def _check_prior(self, covariance):
        p = checked_covariance(covariance, self.dimension)
        if not np.allclose(p, self.p, atol=1e-12, rtol=1e-9):
            raise ValueError("barometer cross covariance not transported with navigation; register every prediction/update")

    def transport_prediction(self, prediction, dt):
        dt = finite(dt, "prediction dt", positive=True)
        expected = prediction.phi@self.p@prediction.phi.T+prediction.qd
        if not np.allclose(expected, prediction.covariance, atol=1e-12, rtol=1e-9):
            raise ValueError("prediction does not start at tracked navigation covariance")
        cross = prediction.phi@self.cross
        nuisance = self.nuisance.copy()
        nuisance[1, 1] += self.bias_rw**2*dt
        n = self.dimension
        joint = checked_covariance(np.block([[prediction.covariance, cross], [cross.T, nuisance]]), n+len(nuisance))
        self.p, self.cross, self.nuisance = joint[:n, :n], joint[:n, n:], joint[n:, n:]
        self.time += dt

    def transport_navigation_correction(self, result, jacobian, measurement_covariance):
        """For independent-noise Stage 3 updates (e.g. magnetic vector).

        Nuisance mean/covariance are held (Schmidt), cross transforms with
        J_reset (I-KH). Call exactly once per external navigation correction.
        """
        if not result.accepted:
            self._check_prior(result.covariance)
            return
        h = np.asarray(jacobian, dtype=float)
        n = self.dimension
        if h.shape != (result.gain.shape[1], n) or not np.all(np.isfinite(h)):
            raise ValueError("correction requires the H used at its PRIOR state")
        # Explicit R avoids cancellation when S and HPH.T nearly coincide.
        r = checked_covariance(measurement_covariance, len(h), name="external correction R")
        if not np.allclose(h@self.p@h.T+r, result.innovation_covariance, atol=1e-20, rtol=1e-9):
            raise ValueError("external correction innovation does not match tracked prior/H/R")
        a = np.eye(n)-result.gain@h
        expected = result.reset@(a@self.p@a.T+result.gain@r@result.gain.T)@result.reset.T
        if not np.allclose(expected, result.covariance, atol=1e-12, rtol=1e-9):
            raise ValueError("correction does not start at tracked navigation covariance")
        cross = result.reset@a@self.cross
        joint = checked_covariance(np.block([[result.covariance, cross], [cross.T, self.nuisance]]), n+len(self.nuisance))
        self.p, self.cross = joint[:n, :n], joint[:n, n:]

    def extend_receiver_clock(self, clock_covariance):
        """Migrate 15 -> 17 navigation dimensions without losing existing C.

        New clock prior is explicitly independent of all existing variables.
        This does not reinitialize pressure reference, bias, history or epoch.
        """
        if self.dimension != 15:
            raise ValueError("receiver clock already present")
        clock = checked_covariance(clock_covariance, 2, name="clock prior")
        p = np.zeros((17, 17))
        p[:15, :15], p[15:, 15:] = self.p, clock
        cross = np.vstack((self.cross, np.zeros((2, len(self.nuisance)))))
        checked_covariance(np.block([[p, cross], [cross.T, self.nuisance]]), 17+len(self.nuisance))
        self.dimension, self.p, self.cross = 17, p, cross
        return p.copy()

    def add_nuisance(self, covariance):
        """Append a persistent nuisance block independent of existing priors."""
        k = np.asarray(covariance).shape[0]
        block = checked_covariance(covariance, k, name="additional nuisance covariance")
        offset = len(self.nuisance)
        sigma = np.zeros((offset+k, offset+k))
        sigma[:offset, :offset], sigma[offset:, offset:] = self.nuisance, block
        cross = np.hstack((self.cross, np.zeros((self.dimension, k))))
        checked_covariance(np.block([[self.p, cross], [cross.T, sigma]]), self.dimension+len(sigma))
        self.cross, self.nuisance = cross, sigma
        return offset

    def update(self, state, covariance, acquisition, pressure_pa, variance_pa2, *, unit, state_time_s):
        self._check_prior(covariance)
        n = self.dimension
        errors = error_type(n)
        if error_dimension(state) != n:
            raise ValueError("state and tracked navigation error dimensions do not match")
        time = finite(state_time_s, "state time")
        if abs(time-self.time) > self.time_tolerance:
            raise ValueError("tracker not transported to navigation epoch")
        measurement, dp0 = self.model.prepare(acquisition, pressure_pa, variance_pa2, unit=unit)
        seen = self._seen

        def skipped(reason, **diagnostics):
            return Correction(state, self.p.copy(), errors(), errors(), False,
                              reason, self._seen, **diagnostics)

        key = measurement.observation_id
        if key in seen:
            return skipped("duplicate")
        consumed = seen | {key}
        if not measurement.valid:
            self._seen = consumed
            return skipped("invalid: "+measurement.invalid_reason)
        if abs(measurement.timestamp_s-time) > self.time_tolerance:
            self._seen = consumed
            return skipped("timestamp_mismatch")
        try:
            prediction = self.model.predict(state)
        except ValueError as exc:
            self._seen = consumed
            return skipped("invalid: "+str(exc))
        h = np.pad(prediction.jacobian, ((0, 0), (0, n-15)))
        # z uses nominal p0; a positive TRUE p0 error reduces computed z.
        nuisance_h = np.zeros((1, len(self.nuisance)))
        nuisance_h[0, :2] = [-dp0, 1.0]
        full_h = np.hstack((h, nuisance_h))
        joint = self._joint()
        r = measurement.value-prediction.value-self.bias_mean_m
        s = full_h@joint@full_h.T+measurement.covariance
        if not np.all(np.isfinite(s)) or s[0, 0] <= 0:
            raise InvalidInnovationCovariance("nonpositive barometric innovation variance")
        # Scalar solve; gain of nuisance states is deliberately zero (Schmidt).
        nav_gain = np.linalg.solve(s, (joint[:n, :]@full_h.T).T).T
        nis = float(r@np.linalg.solve(s, r))
        if not np.isfinite(nis) or not np.all(np.isfinite(nav_gain)):
            raise InvalidInnovationCovariance("nonfinite barometric solve")
        limit = None if self.gate is None else self.gate.limit(1)
        diagnostics = dict(innovation=r, innovation_covariance=s, gain=nav_gain, nis=nis, gate_threshold=limit)
        if limit is not None and nis > limit:
            self._seen = consumed
            return skipped("nis_rejected", **diagnostics)
        delta = nav_gain@r
        new_state = inject_error(state, delta)
        gain = np.vstack((nav_gain, np.zeros((len(self.nuisance), 1))))
        a = np.eye(n+len(self.nuisance))-gain@full_h
        posterior = a@joint@a.T+gain@measurement.covariance@gain.T
        reset = reset_jacobian(delta)
        reset_full = np.eye(n+len(self.nuisance))
        reset_full[:n, :n] = reset
        posterior = checked_covariance(reset_full@posterior@reset_full.T, n+len(self.nuisance), name="barometer Schmidt posterior")
        self.p, self.cross, self.nuisance = posterior[:n, :n], posterior[:n, n:], posterior[n:, n:]
        self._seen = consumed
        return Correction(new_state, self.p.copy(), errors(), errors.from_vector(delta),
                          True, "accepted", consumed, reset=reset, **diagnostics)
