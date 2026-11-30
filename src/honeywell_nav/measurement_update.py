"""Sensor-independent ES-EKF correction, injection, and local error reset.

Read MEASUREMENT_UPDATE.md for the units, timing, independence, and duplicate
tracking contracts. Stage 1/2 APIs are unchanged; import this module explicitly.
"""

from dataclasses import dataclass
from typing import Callable

import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.stats import chi2

from ._validation import vector
from .covariance import checked_covariance
from .error_dynamics import skew
from .quaternion import exp, multiply
from .state import NavigationError, NominalState, OscillatorState, error_dimension, error_type


def _values(value, name):
    a = np.array(value, dtype=float, copy=True)
    if a.ndim == 0:
        a = a.reshape(1)
    if a.ndim != 1 or a.size == 0 or not np.all(np.isfinite(a)):
        raise ValueError(f"{name} must be a finite scalar or nonempty vector")
    a.setflags(write=False)
    return a


def _units(value):
    result = (value,) if isinstance(value, str) else tuple(value)
    if not result or any(not isinstance(u, str) or not u.strip() or u != u.strip() for u in result):
        raise ValueError("one nonempty explicit unit label is required per component")
    return result


@dataclass(frozen=True)
class Measurement:
    """Observation at a known state epoch; unique ID identifies ONE acquisition.

    Units are exact, per-component labels; engine performs no unit conversion.
    R_ij units are units[i]*units[j]. Invalid observations may carry None values
    and covariance, but require an invalid_reason. IDs must be unique across
    all sources/epochs, e.g. 'source:boot_epoch:sequence', not just sensor name.
    """

    value: object
    covariance: object
    units: tuple[str, ...] | str
    observation_id: str
    timestamp_s: float
    valid: bool = True
    invalid_reason: str = ""

    def __post_init__(self):
        if not isinstance(self.observation_id, str) or not self.observation_id.strip():
            raise ValueError("observation_id must be nonempty")
        if not isinstance(self.valid, bool):
            raise TypeError("valid must be a bool")
        t = float(self.timestamp_s)
        if not np.isfinite(t):
            raise ValueError("timestamp_s must be finite")
        units = _units(self.units)
        object.__setattr__(self, "timestamp_s", t)
        object.__setattr__(self, "units", units)
        if not self.valid:
            if not isinstance(self.invalid_reason, str) or not self.invalid_reason.strip():
                raise ValueError("invalid measurements require an invalid_reason")
            # Invalid payload is not interpreted or retained as mutable data.
            object.__setattr__(self, "value", None)
            object.__setattr__(self, "covariance", None)
            return
        if self.invalid_reason:
            raise ValueError("valid measurements cannot have an invalid_reason")
        z = _values(self.value, "measurement value")
        if len(units) != len(z):
            raise ValueError("measurement units must match value dimension")
        raw_cov = np.asarray(self.covariance, dtype=float)
        if raw_cov.ndim == 0 and len(z) == 1:
            raw_cov = raw_cov.reshape(1, 1)
        covariance = checked_covariance(raw_cov, len(z), name="R")
        covariance.setflags(write=False)
        object.__setattr__(self, "value", z)
        object.__setattr__(self, "covariance", covariance)


@dataclass(frozen=True)
class MeasurementPrediction:
    """h(x), H=dh(x boxplus dx)/d dx at dx=0, and h's unit labels.

    H columns follow [dr_e,dv_e,dtheta_b,dba_b,dbg_b,(dy,dd)], not nominal scalars.
    The optional last two columns are required for OscillatorState corrections.
    The caller's model is evaluated at the current state on each update.
    """

    value: object
    jacobian: object
    units: tuple[str, ...] | str

    def __post_init__(self):
        h = _values(self.value, "predicted measurement")
        units = _units(self.units)
        jacobian = np.array(self.jacobian, dtype=float, copy=True)
        if jacobian.ndim == 1 and len(h) == 1:
            jacobian = jacobian.reshape(1, -1)
        if (len(units) != len(h) or jacobian.ndim != 2 or jacobian.shape[0] != len(h)
                or jacobian.shape[1] not in (15, 17) or not np.all(np.isfinite(jacobian))):
            raise ValueError("prediction requires matching units and finite m-by-15/17 H")
        jacobian.setflags(write=False)
        object.__setattr__(self, "value", h)
        object.__setattr__(self, "units", units)
        object.__setattr__(self, "jacobian", jacobian)


@dataclass(frozen=True)
class NisGate:
    """Specify exactly one: chi-square confidence or direct nonnegative NIS limit.

    confidence is in (0,1). A direct threshold must already correspond to the
    measurement dimension; it is not a probability or a per-component limit.
    """

    confidence: float | None = None
    threshold: float | None = None

    def __post_init__(self):
        if (self.confidence is None) == (self.threshold is None):
            raise ValueError("specify exactly one of confidence or threshold")
        if self.confidence is not None:
            p = float(self.confidence)
            if not np.isfinite(p) or not 0 < p < 1:
                raise ValueError("gate confidence must lie in (0,1)")
            object.__setattr__(self, "confidence", p)
        if self.threshold is not None:
            t = float(self.threshold)
            if not np.isfinite(t) or t < 0:
                raise ValueError("gate threshold must be finite and nonnegative")
            object.__setattr__(self, "threshold", t)

    def limit(self, dimension):
        if not isinstance(dimension, int) or dimension < 1:
            raise ValueError("gate dimension must be a positive integer")
        return self.threshold if self.threshold is not None else float(chi2.ppf(self.confidence, dimension))


def right_jacobian(rotation_vector):
    """Exact SO(3) J_r(a) = derivative Log(Exp(-a) Exp(a+epsilon)) at 0."""
    a = vector(rotation_vector, 3, "attitude correction")
    angle = np.linalg.norm(a)
    if not np.isfinite(angle):
        raise ValueError("attitude correction norm must be finite")
    k = skew(a)
    if angle < 1e-3:
        t2 = angle*angle
        c1 = 0.5-t2/24+t2*t2/720
        c2 = 1/6-t2/120+t2*t2/5040
    else:
        c1 = 2*np.sin(angle/2)**2/angle**2
        c2 = (angle-np.sin(angle))/angle**3
    return np.eye(3)-c1*k+c2*(k@k)


def reset_jacobian(correction):
    """15/17-dimensional old-centered to new-local error reset Jacobian."""
    n = np.asarray(correction).size
    error_type(n)
    d = vector(correction, n, "correction")
    result = np.eye(n)
    result[6:9, 6:9] = right_jacobian(d[6:9])
    return result


def inject_error(state, correction):
    """Additive r/v/bias injection, q_new=q_old ⊗ Exp(dtheta); no covariance."""
    if not isinstance(state, NominalState):
        raise TypeError("state must be NominalState")
    d = vector(correction, error_dimension(state), "correction")
    # A finite reset derivative is not justification for leaving the local
    # principal attitude chart. No arbitrary covariance shrinkage is applied.
    if np.linalg.norm(d[6:9]) >= np.pi:
        raise ValueError("attitude correction must remain inside the local (< pi) chart")
    navigation = NominalState(state.position_e+d[:3], state.velocity_e+d[3:6],
                        multiply(state.quaternion_eb, exp(d[6:9])),
                        state.accel_bias_b+d[9:12], state.gyro_bias_b+d[12:15])
    if isinstance(state, OscillatorState):
        return OscillatorState.from_navigation(navigation, state.frequency_offset+d[15], state.frequency_drift+d[16])
    return navigation


class InvalidInnovationCovariance(ValueError):
    """S is singular, nonpositive, nonfinite or numerically ill-conditioned."""


@dataclass(frozen=True)
class Correction:
    state: NominalState
    covariance: np.ndarray
    error_mean: NavigationError
    injected_error: NavigationError
    accepted: bool
    reason: str
    seen_observation_ids: frozenset[str]
    innovation: np.ndarray | None = None
    innovation_covariance: np.ndarray | None = None
    gain: np.ndarray | None = None
    nis: float | None = None
    gate_threshold: float | None = None
    reset: np.ndarray | None = None


_DEFAULT_GATE = NisGate(confidence=0.99)


def correct(state: NominalState, covariance, measurement: Measurement | None,
            model: Callable[[NominalState], MeasurementPrediction], *, state_time_s,
            gate: NisGate | None = _DEFAULT_GATE, seen_observation_ids=frozenset(),
            time_tolerance_s=1e-6, max_innovation_condition=1e12):
    """Atomic synchronous measurement correction under zero prior error mean.

    Persist result.seen_observation_ids on EVERY returned result to prevent reuse.
    Missing/invalid/duplicate/time-mismatched/gated observations are no-ops on
    state and P. Structural/model/numerical errors raise without mutation.
    gate=None explicitly disables statistical gating. A single vector is gated
    jointly and never partially processed. Inputs are not modified.
    """
    if not isinstance(state, NominalState):
        raise TypeError("state must be NominalState")
    n = error_dimension(state)
    errors = error_type(n)
    p = checked_covariance(covariance, n, name="P")
    time = float(state_time_s)
    time_tol, condition_limit = float(time_tolerance_s), float(max_innovation_condition)
    if not np.isfinite(time) or not np.isfinite(time_tol) or time_tol < 0:
        raise ValueError("state time must be finite; time tolerance finite and nonnegative")
    if not np.isfinite(condition_limit) or condition_limit < 1:
        raise ValueError("max_innovation_condition must be finite and >= 1")
    if gate is not None and not isinstance(gate, NisGate):
        raise TypeError("gate must be NisGate or None")
    if not isinstance(seen_observation_ids, (set, frozenset)) or any(
            not isinstance(key, str) or not key for key in seen_observation_ids):
        raise TypeError("seen_observation_ids must be a set/frozenset of nonempty strings")
    seen = frozenset(seen_observation_ids)

    def skipped(reason, ids, **diagnostics):
        return Correction(state, p.copy(), errors(), errors(),
                          False, reason, ids, **diagnostics)

    if measurement is None:
        return skipped("missing", seen)
    if not isinstance(measurement, Measurement):
        raise TypeError("measurement must be Measurement or None")
    if measurement.observation_id in seen:
        return skipped("duplicate", seen)
    consumed = seen | {measurement.observation_id}
    if not measurement.valid:
        return skipped("invalid: "+measurement.invalid_reason, consumed)
    if abs(measurement.timestamp_s-time) > time_tol:
        return skipped("timestamp_mismatch", consumed)
    prediction = model(state)
    if not isinstance(prediction, MeasurementPrediction):
        raise TypeError("model must return MeasurementPrediction")
    if measurement.units != prediction.units or len(measurement.value) != len(prediction.value):
        raise ValueError("measurement and prediction dimensions/units must match exactly")

    h, r_cov = prediction.jacobian, measurement.covariance
    if h.shape[1] != n:
        raise ValueError("H width does not match state error dimension; explicitly lift legacy models")
    with np.errstate(over="raise", invalid="raise"):
        residual = measurement.value-prediction.value
        ph = p @ h.T
        raw_s = h @ ph+r_cov
    try:
        s = checked_covariance(raw_s, len(residual), name="S")
        diagonal = np.diag(s)
        if np.any(diagonal <= 0):
            raise InvalidInnovationCovariance("S must have strictly positive diagonal")
        scale = np.sqrt(diagonal)
        scaled_s = s/scale[:, None]/scale[None, :]
        eig = np.linalg.eigvalsh(scaled_s)
        if eig[0] <= 0 or eig[-1]/eig[0] > condition_limit:
            raise InvalidInnovationCovariance("S is singular or exceeds scaled condition limit")
        factor = cho_factor(scaled_s, lower=True, check_finite=True)
        scaled_residual = residual/scale
        nis = float(scaled_residual @ cho_solve(factor, scaled_residual))
        scaled_gain = cho_solve(factor, (ph/scale[None, :]).T).T
        gain = scaled_gain/scale[None, :]
    except (ValueError, np.linalg.LinAlgError) as exc:
        if isinstance(exc, InvalidInnovationCovariance):
            raise
        raise InvalidInnovationCovariance(str(exc)) from exc
    if not np.isfinite(nis) or nis < 0 or not np.all(np.isfinite(gain)):
        raise InvalidInnovationCovariance("nonfinite or negative solve result")
    threshold = None if gate is None else gate.limit(len(residual))
    diagnostics = dict(innovation=residual.copy(), innovation_covariance=s,
                       gain=gain, nis=nis, gate_threshold=threshold)
    if threshold is not None and nis > threshold:
        return skipped("nis_rejected", consumed, **diagnostics)

    with np.errstate(over="raise", invalid="raise"):
        correction = gain @ residual
        a = np.eye(n)-gain @ h
        joseph = a @ p @ a.T+gain @ r_cov @ gain.T
    joseph = checked_covariance(joseph, n, name="Joseph covariance")
    new_state = inject_error(state, correction)
    reset = reset_jacobian(correction)
    with np.errstate(over="raise", invalid="raise"):
        p_new = reset @ joseph @ reset.T
    p_new = checked_covariance(p_new, n, name="reset covariance")
    return Correction(new_state, p_new, errors(),
                      errors.from_vector(correction), True, "accepted",
                      consumed, reset=reset, **diagnostics)


class CorrectionEngine:
    """Synchronous wrapper retaining duplicate history, not state/covariance.

    One instance belongs to one navigation event stream. Keep returning the
    result's state/P to subsequent calls. IDs of accepted and skipped events
    are retained; structural exceptions do not commit history. Not thread-safe.
    """

    def __init__(self, *, gate=_DEFAULT_GATE, time_tolerance_s=1e-6,
                 max_innovation_condition=1e12):
        self.gate = gate
        self.time_tolerance_s = time_tolerance_s
        self.max_innovation_condition = max_innovation_condition
        self._seen = frozenset()

    @property
    def seen_observation_ids(self):
        return self._seen

    def update(self, state, covariance, measurement, model, *, state_time_s):
        result = correct(state, covariance, measurement, model, state_time_s=state_time_s,
                         gate=self.gate, seen_observation_ids=self._seen,
                         time_tolerance_s=self.time_tolerance_s,
                         max_innovation_condition=self.max_innovation_condition)
        self._seen = result.seen_observation_ids
        return result
