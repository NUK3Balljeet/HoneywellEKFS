"""Offline Family 1 calibration and diagnostics."""
import numpy as np


def fractional_frequency(offset_hz, reference_hz):
    """Signed fractional observation offset relative to a declared frequency."""
    if not np.isfinite(reference_hz) or reference_hz <= 0:
        raise ValueError("Positive finite frequency reference required")
    return np.asarray(offset_hz) / reference_hz


def subtract_bias(samples, bias):
    """Remove an additive measurement bias in matching units and axes."""
    return np.asarray(samples) - np.asarray(bias)


def gyro_initialization(bias_radps, covariance, sensor_to_body):
    """Map a verified gyro prior into existing b_g coordinates.

    Apply only to an uncorrected measurement stream with verified transfer.
    The caller owns epoch, configuration, and uncertainty admission.
    """
    rotation = np.asarray(sensor_to_body, float)
    if (rotation.shape != (3, 3) or not np.allclose(rotation.T @ rotation, np.eye(3))
            or not np.isclose(np.linalg.det(rotation), 1)):
        raise ValueError("Sensor-to-body map must be a proper rotation")
    covariance = np.asarray(covariance, float)
    bias = np.asarray(bias_radps, float)
    if (bias.shape != (3,) or not np.isfinite(bias).all() or covariance.shape != (3, 3)
            or not np.isfinite(covariance).all() or not np.allclose(covariance, covariance.T)
            or np.linalg.eigvalsh(covariance).min() < 0):
        raise ValueError("Finite gyro bias and positive semidefinite covariance required")
    return rotation @ bias, rotation @ covariance @ rotation.T


def subtract_delay(observed_s, delay_s):
    """Move a delayed timestamp to its source epoch using a known delay."""
    if not np.isfinite(delay_s) or delay_s < 0:
        raise ValueError("A finite nonnegative measured delay is required")
    return np.asarray(observed_s) - delay_s


def timing_intervals(ticks, sequence):
    """Unwrap plausible V5 micros rollovers and flag ambiguous discontinuities."""
    ticks = np.asarray(ticks, dtype=np.int64)
    sequence = np.asarray(sequence, dtype=np.int64)
    if ticks.ndim != 1 or ticks.shape != sequence.shape or len(ticks) < 2:
        raise ValueError("Aligned tick and sequence vectors required")
    modulus = 2**32
    if np.any((ticks < 0) | (ticks >= modulus)):
        raise ValueError("Ticks must be unsigned 32-bit")
    delta = np.diff(ticks)
    steps = np.diff(sequence)
    rollover = ((ticks[:-1] >= modulus - 1_000_000) & (ticks[1:] < 1_000_000)
                & (steps > 0) & (delta < 0) & (delta + modulus < 1_000_000))
    dt = (delta + rollover * modulus) / 1e6
    return dt, steps, rollover
