"""Van Loan discretization and trajectory-aware nominal/covariance prediction."""

from dataclasses import dataclass
import math
import warnings

import numpy as np
from scipy.linalg import expm

from ._validation import positive
from .earth import EarthModel
from .error_dynamics import continuous_matrices
from .ins import predict
from .state import NominalState, error_dimension


def checked_covariance(value, size=15, *, name="covariance", tolerance=1e-10):
    """Validate finite/symmetric/PSD, returning a symmetrized owned copy.

    Validate after diagonal congruence scaling by each row's largest magnitude
    to avoid one high-variance unit masking a negative mode in another block.
    Substantial defects raise; tiny negative modes warn and are NOT clipped.
    Singular/zero PSD matrices are allowed. No jitter or eigenvalue repair.
    """
    tolerance = positive(tolerance, "covariance tolerance")
    a = np.array(value, dtype=float, copy=True)
    if a.shape != (size, size) or not np.all(np.isfinite(a)):
        raise ValueError(f"{name} must be a finite ({size},{size}) matrix")
    scale = np.sqrt(np.max(np.abs(a), axis=1))
    scale[scale == 0] = 1.0
    scaled = a/scale[:, None]/scale[None, :]
    norm = max(1.0, np.linalg.norm(scaled, ord=2))
    defect = np.max(np.abs(scaled-scaled.T))
    if defect > tolerance*norm:
        raise ValueError(f"{name} is substantially asymmetric: scaled defect {defect:g}")
    symmetric = 0.5*a + 0.5*a.T
    eig_min = np.linalg.eigvalsh(0.5*scaled+0.5*scaled.T)[0]
    if eig_min < -tolerance*norm:
        raise ValueError(f"{name} is not PSD: scaled minimum eigenvalue {eig_min:g}")
    if eig_min < 0:
        warnings.warn(f"{name} has roundoff-scale negative eigenvalue {eig_min:g}; not clipped",
                      RuntimeWarning, stacklevel=2)
    return symmetric


def discretize(f, g, qc, dt):
    """Frozen-linearization exact Phi/Qd by a 30x30 Van Loan exponential.

    For general n-state F and n-by-m G this also works at other dimensions.
    Qd = integral_0^dt exp(F*s) G Qc G.T exp(F.T*s) ds.
    """
    dt = positive(dt, "dt")
    f, g = np.asarray(f, dtype=float), np.asarray(g, dtype=float)
    if f.ndim != 2 or f.shape[0] == 0 or f.shape[0] != f.shape[1] or not np.all(np.isfinite(f)):
        raise ValueError("F must be a finite nonempty square matrix")
    n = f.shape[0]
    if g.ndim != 2 or g.shape[0] != n or g.shape[1] == 0 or not np.all(np.isfinite(g)):
        raise ValueError("G must be finite with the same row dimension as F")
    qc = checked_covariance(qc, g.shape[1], name="Qc")
    with np.errstate(over="raise", invalid="raise"):
        diffusion = g @ qc @ g.T
        block = np.zeros((2*n, 2*n))
        block[:n, :n] = f
        block[:n, n:] = diffusion
        block[n:, n:] = -f.T
        e = expm(block*dt)
        phi = e[:n, :n]
        qd = e[:n, n:] @ phi.T
    if not np.all(np.isfinite(phi)):
        raise ValueError("nonfinite transition matrix; reduce interval or inspect dynamics")
    qd = checked_covariance(qd, n, name="Qd")
    return phi.copy(), qd


def propagate_covariance(p, phi, qd):
    """P_next = Phi P Phi.T + Qd; no mutation, clipping or artificial jitter."""
    phi = np.asarray(phi, dtype=float)
    if phi.ndim != 2 or phi.shape[0] == 0 or phi.shape[0] != phi.shape[1] or not np.all(np.isfinite(phi)):
        raise ValueError("Phi must be finite, nonempty and square")
    n = phi.shape[0]
    p = checked_covariance(p, n, name="P")
    qd = checked_covariance(qd, n, name="Qd")
    with np.errstate(over="raise", invalid="raise"):
        result = phi @ p @ phi.T + qd
    return checked_covariance(result, n, name="P_next")


@dataclass(frozen=True)
class Prediction:
    """Nominal endpoint, propagated covariance and aggregate Phi/Qd.

    Aggregate quantities map the beginning of the call to its endpoint.
    They include all substeps, not just the final frozen linearization.
    """

    state: NominalState
    covariance: np.ndarray
    phi: np.ndarray
    qd: np.ndarray


def predict_with_covariance(state, covariance, imu, dt, noise, *, earth=None,
                            max_step_s=0.01, max_interval_s=1.0):
    """Stage 1 RK4 nominal trajectory with midpoint-frozen Van Loan substeps.

    Nominal integration remains fourth order for held inputs. Time-varying
    covariance coefficients are midpoint-frozen, a second-order approximation.
    The timestep/gap policy and equal-step partition match Stage 1.
    """
    dt = positive(dt, "dt")
    max_step_s = positive(max_step_s, "max_step_s")
    max_interval_s = positive(max_interval_s, "max_interval_s")
    if dt > max_interval_s:
        raise ValueError("dt exceeds max_interval_s; validate acquisition epochs")
    n = error_dimension(state)
    p0 = checked_covariance(covariance, n, name="P")
    qc = noise.continuous_covariance()
    earth = EarthModel() if earth is None else earth
    count = math.ceil(dt/max_step_s)
    h = dt/count
    phi_total, q_total = np.eye(n), np.zeros((n, n))
    for _ in range(count):
        midpoint = predict(state, imu, h/2, earth=earth, max_step_s=h/2, max_interval_s=max_interval_s)
        f, g = continuous_matrices(midpoint, imu, earth=earth)
        phi, qd = discretize(f, g, qc, h)
        q_total = propagate_covariance(q_total, phi, qd)
        phi_total = phi @ phi_total
        state = predict(state, imu, h, earth=earth, max_step_s=h, max_interval_s=max_interval_s)
    p = propagate_covariance(p0, phi_total, q_total)
    return Prediction(state, p, phi_total, q_total)
