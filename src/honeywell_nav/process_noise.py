"""Explicitly unit-tagged continuous white-noise amplitudes, no sensor defaults."""

from dataclasses import dataclass

import numpy as np

ACCEL_UNIT = "m/s^2/sqrt(Hz)"
GYRO_UNIT = "rad/s/sqrt(Hz)"
ACCEL_BIAS_UNIT = "m/s^2/sqrt(s)"
GYRO_BIAS_UNIT = "rad/s/sqrt(s)"


@dataclass(frozen=True)
class NoiseDensity:
    """Scalar isotropic or three body-axis amplitudes with an explicit unit.

    Amplitude squared defines E[w(t)w(t').T] = Qc delta(t-t'). It is NOT
    per-sample standard deviation. See documentation for PSD conventions.
    """

    value: object
    unit: str

    def __post_init__(self):
        if self.unit not in (ACCEL_UNIT, GYRO_UNIT, ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT):
            raise ValueError(f"unsupported noise unit: {self.unit!r}; explicit SI required")
        a = np.array(self.value, dtype=float, copy=True)
        if a.shape == ():
            a = np.full(3, float(a))
        if a.shape != (3,) or not np.all(np.isfinite(a)) or np.any(a < 0):
            raise ValueError("noise amplitude must be finite, nonnegative, scalar or (3,)")
        with np.errstate(over="ignore", under="ignore"):
            square = a*a
        if not np.all(np.isfinite(square)) or np.any((a != 0) & (square == 0)):
            raise ValueError("noise amplitude squared is not representable")
        a.setflags(write=False)
        object.__setattr__(self, "value", a)


@dataclass(frozen=True)
class ProcessNoise:
    """Independent sensor noise and independent body-axis bias random walks.

    All four sources are mandatory: use explicit zero densities for absent
    sources. No values are inferred from CSV data or unverified hardware specs.
    """

    accelerometer: NoiseDensity
    gyroscope: NoiseDensity
    accel_bias_rw: NoiseDensity
    gyro_bias_rw: NoiseDensity

    def __post_init__(self):
        for name, unit in (("accelerometer", ACCEL_UNIT), ("gyroscope", GYRO_UNIT),
                           ("accel_bias_rw", ACCEL_BIAS_UNIT), ("gyro_bias_rw", GYRO_BIAS_UNIT)):
            item = getattr(self, name)
            if not isinstance(item, NoiseDensity):
                raise TypeError(f"{name} requires NoiseDensity with unit {unit}")
            if item.unit != unit:
                raise ValueError(f"{name} requires {unit}, got {item.unit}")

    def continuous_covariance(self):
        """12x12 Qc in order [n_a, n_g, w_ba, w_bg], amplitudes squared."""
        amplitudes = np.concatenate([getattr(self, name).value for name in
                                    ("accelerometer", "gyroscope", "accel_bias_rw", "gyro_bias_rw")])
        return np.diag(amplitudes**2)
