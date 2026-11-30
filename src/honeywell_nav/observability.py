"""Scaled/whitened finite-horizon LOCAL linearized observability diagnostics."""

from dataclasses import dataclass
import numpy as np

from .covariance import checked_covariance


@dataclass(frozen=True)
class ObservabilityReport:
    matrix: np.ndarray
    singular_values: np.ndarray
    rank: int
    nullspace: np.ndarray
    relative_tolerance: float


def analyze(jacobians, initial_to_epoch_transitions, covariances, state_scales,
            *, relative_tolerance=1e-8):
    """Stack R_k^-1/2 H_k Phi(k,0) diag(scales). Priors are NOT counted.

    Units/magnitudes are chosen by explicit positive state scales. The rank
    threshold is diagnostic, not a proof of practical or nonlinear observability.
    Can include persistent transmitter columns with identity nuisance dynamics.
    """
    hs, transitions, rs = list(jacobians), list(initial_to_epoch_transitions), list(covariances)
    scales = np.asarray(state_scales, dtype=float)
    if scales.ndim != 1 or len(scales) == 0 or not np.all(np.isfinite(scales)) or np.any(scales <= 0):
        raise ValueError("explicit finite positive state scales required")
    tol = float(relative_tolerance)
    if not np.isfinite(tol) or not 0 < tol < 1 or not hs or not len(hs) == len(transitions) == len(rs):
        raise ValueError("invalid history/tolerance")
    n, blocks = len(scales), []
    for h, phi, r in zip(hs, transitions, rs):
        h, phi = np.asarray(h, float), np.asarray(phi, float)
        if h.ndim != 2 or h.shape[1] != n or phi.shape != (n, n) or not np.all(np.isfinite(h)) or not np.all(np.isfinite(phi)):
            raise ValueError("H/Phi dimensions and finiteness must match scales")
        r = checked_covariance(r, len(h), name="observability R")
        chol = np.linalg.cholesky(r)
        blocks.append(np.linalg.solve(chol, h@phi)*scales[None, :])
    matrix = np.vstack(blocks)
    # Retain the complete right nullspace without allocating a huge square U
    # for long histories with far more observations than state components.
    _, values, vt = np.linalg.svd(matrix, full_matrices=matrix.shape[0] < matrix.shape[1])
    threshold = tol*values[0] if values[0] != 0 else 0
    rank = int(np.sum(values > threshold))
    return ObservabilityReport(matrix, values, rank, vt[rank:].T, tol)
