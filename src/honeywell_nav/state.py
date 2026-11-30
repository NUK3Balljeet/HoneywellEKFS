"""Nominal and local right-multiplicative navigation error state definitions."""

from dataclasses import dataclass, field

import numpy as np

from ._validation import vector
from .quaternion import normalize


@dataclass(frozen=True)
class NominalState:
    """16 scalars: [r_e(3), v_e(3), q_eb(wxyz,4), b_a(3), b_g(3)].

    Velocity is dr_e/dt in the rotating ECEF frame. Biases are expressed
    in body axes, in m/s² and rad/s. Input quaternion is normalized.
    Owned arrays are read-only; prediction returns a new state.
    """

    position_e: np.ndarray
    velocity_e: np.ndarray
    quaternion_eb: np.ndarray
    accel_bias_b: np.ndarray = field(default_factory=lambda: np.zeros(3))
    gyro_bias_b: np.ndarray = field(default_factory=lambda: np.zeros(3))

    def __post_init__(self):
        for name in ("position_e", "velocity_e", "accel_bias_b", "gyro_bias_b"):
            value = vector(getattr(self, name), 3, name)
            value.setflags(write=False)
            object.__setattr__(self, name, value)
        q = normalize(self.quaternion_eb)
        q.setflags(write=False)
        object.__setattr__(self, "quaternion_eb", q)

    def as_vector(self):
        return np.concatenate((self.position_e, self.velocity_e, self.quaternion_eb,
                               self.accel_bias_b, self.gyro_bias_b))

    @classmethod
    def from_vector(cls, value):
        x = vector(value, 16, "nominal state")
        return cls(x[:3], x[3:6], x[6:10], x[10:13], x[13:16])


@dataclass(frozen=True)
class NavigationError:
    """15 scalars [δr_e, δv_e, δtheta_b, δb_a, δb_g], three each.

    Additive errors are true minus nominal. Attitude is defined by
    q_true = q_nominal ⊗ Exp(δtheta_b). No correction/filter is implemented.
    """

    position_e: np.ndarray = field(default_factory=lambda: np.zeros(3))
    velocity_e: np.ndarray = field(default_factory=lambda: np.zeros(3))
    attitude_b: np.ndarray = field(default_factory=lambda: np.zeros(3))
    accel_bias_b: np.ndarray = field(default_factory=lambda: np.zeros(3))
    gyro_bias_b: np.ndarray = field(default_factory=lambda: np.zeros(3))

    def __post_init__(self):
        for name in ("position_e", "velocity_e", "attitude_b", "accel_bias_b", "gyro_bias_b"):
            value = vector(getattr(self, name), 3, name)
            value.setflags(write=False)
            object.__setattr__(self, name, value)

    def as_vector(self):
        return np.concatenate((self.position_e, self.velocity_e, self.attitude_b,
                               self.accel_bias_b, self.gyro_bias_b))

    @classmethod
    def from_vector(cls, value):
        x = vector(value, 15, "navigation error")
        return cls(*(x[i:i+3] for i in range(0, 15, 3)))


@dataclass(frozen=True)
class OscillatorState(NominalState):
    """18 nominal scalars: existing 16, fractional frequency y, drift dy/dt [1/s]."""

    frequency_offset: float = 0.0
    frequency_drift: float = 0.0

    def __post_init__(self):
        super().__post_init__()
        for name in ("frequency_offset", "frequency_drift"):
            x = float(getattr(self, name))
            if not np.isfinite(x):
                raise ValueError(f"{name} must be finite SI")
            object.__setattr__(self, name, x)

    def as_vector(self):
        return np.r_[super().as_vector(), self.frequency_offset, self.frequency_drift]

    @classmethod
    def from_navigation(cls, state, frequency_offset, frequency_drift):
        return cls(state.position_e, state.velocity_e, state.quaternion_eb,
                   state.accel_bias_b, state.gyro_bias_b, frequency_offset, frequency_drift)

    @classmethod
    def from_vector(cls, value):
        x = vector(value, 18, "oscillator nominal state")
        return cls(x[:3], x[3:6], x[6:10], x[10:13], x[13:16], x[16], x[17])


@dataclass(frozen=True)
class OscillatorError(NavigationError):
    """17D true-minus-nominal error: navigation, delta_y, delta_d [1/s]."""

    frequency_offset: float = 0.0
    frequency_drift: float = 0.0

    def __post_init__(self):
        super().__post_init__()
        for name in ("frequency_offset", "frequency_drift"):
            x = float(getattr(self, name))
            if not np.isfinite(x):
                raise ValueError(f"{name} must be finite")
            object.__setattr__(self, name, x)

    def as_vector(self):
        return np.r_[super().as_vector(), self.frequency_offset, self.frequency_drift]

    @classmethod
    def from_vector(cls, value):
        x = vector(value, 17, "oscillator error")
        return cls(*(x[i:i+3] for i in range(0, 15, 3)), x[15], x[16])


def error_dimension(state):
    return 17 if isinstance(state, OscillatorState) else 15


def error_type(dimension):
    if dimension not in (15, 17):
        raise ValueError("supported navigation error dimensions are 15 and 17")
    return OscillatorError if dimension == 17 else NavigationError
