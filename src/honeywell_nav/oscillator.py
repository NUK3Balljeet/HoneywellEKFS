"""Explicit receiver frequency-noise model and legacy observation adapters."""

from dataclasses import dataclass
import numpy as np

from .measurement_update import MeasurementPrediction
from .process_noise import ProcessNoise
from .sensor_measurements.common import finite


@dataclass(frozen=True)
class FrequencyNoise:
    """Independent dy=d dt+sigma_y dW; dd=sigma_d dW. No hardware defaults.

    Amplitudes: offset 1/sqrt(s), drift 1/s/sqrt(s). Qc=amplitude² delta(t-t').
    This is a chosen diffusion model, not an Allan/stability specification.
    """
    navigation: ProcessNoise
    offset_rw_per_sqrt_s: float
    drift_rw_per_s_per_sqrt_s: float
    offset_unit: str
    drift_unit: str

    def __post_init__(self):
        if self.offset_unit != "1/sqrt(s)" or self.drift_unit != "1/s/sqrt(s)":
            raise ValueError("frequency diffusion requires explicit SI units")
        if not isinstance(self.navigation, ProcessNoise):
            raise TypeError("navigation must be ProcessNoise")
        for name in ("offset_rw_per_sqrt_s", "drift_rw_per_s_per_sqrt_s"):
            x = finite(getattr(self, name), name, nonnegative=True)
            with np.errstate(over="ignore", under="ignore"):
                square = np.float64(x)*x
            if not np.isfinite(square) or (x != 0 and square == 0):
                raise ValueError("frequency diffusion squared is not representable")
            object.__setattr__(self, name, x)

    def continuous_covariance(self):
        result = np.zeros((14, 14))
        result[:12, :12] = self.navigation.continuous_covariance()
        result[12, 12] = self.offset_rw_per_sqrt_s**2
        result[13, 13] = self.drift_rw_per_s_per_sqrt_s**2
        return result


def lift_prediction(prediction):
    """Explicitly add zero receiver-clock sensitivity to a legacy 15-column H."""
    if prediction.jacobian.shape[1] != 15:
        raise ValueError("lift_prediction requires a 15-column navigation model")
    return MeasurementPrediction(prediction.value, np.pad(prediction.jacobian, ((0, 0), (0, 2))), prediction.units)


def lift_model(model):
    return lambda state: lift_prediction(model(state))
