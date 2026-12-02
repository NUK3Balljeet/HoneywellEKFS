"""Condition receiver and orbit states on quantized IRA spacecraft coordinates.

The decoder's 4 km steps and the 50 km identity gate are documented in
docs/EKF_COMPLETE_EQUATIONS_20261120.md, section O3. We model the integer as
round-to-nearest, giving a 4 km wide ECEF cell. The encoding convention and
the payload's reference epoch lack an independent specification in the bundle.
Do not pass coordinates labelled as spot-beam ground positions.
"""
import math

import numpy as np
from scipy.special import ndtr


CELL_M = 4000.0
MATCH_GATE_M = 50_000.0
SQRT_TWO_PI = math.sqrt(2 * math.pi)


def basis_and_rate(position_m, velocity_mps, acceleration_mps2):
    """Satellite local radial, transverse, cross-track basis and derivative in ECEF."""
    p, v, a = (np.asarray(vector, dtype=float)
               for vector in (position_m, velocity_mps, acceleration_mps2))
    radius = np.linalg.norm(p)
    angular = np.cross(p, v)
    angular_norm = np.linalg.norm(angular)
    radial = p / radius
    normal = angular / angular_norm
    transverse = np.cross(normal, radial)
    radial_rate = (v - radial * np.dot(radial, v)) / radius
    angular_rate = np.cross(p, a)
    normal_rate = (angular_rate - normal * np.dot(normal, angular_rate)) / angular_norm
    transverse_rate = np.cross(normal_rate, radial) + np.cross(normal, radial_rate)
    return (np.column_stack((radial, transverse, normal)),
            np.column_stack((radial_rate, transverse_rate, normal_rate)))


def update_cells(x, P, idx, basis, raw_minus_nominal_m, *, epoch_index=None,
                 velocity_mps=None, coordinate_noise_m=0.0):
    """Return the full state and covariance conditioned on one spacecraft packet.

    idx is a length-three slice of orbit error in metres in the local RTC basis.
    raw_minus_nominal_m is decoded_ecef minus nominal_ecef at the estimated
    emission epoch. When epoch_index is supplied, a common payload-epoch offset
    in seconds contributes +velocity_mps * x[epoch_index]. Its prior is a caller
    decision. TODO: independently determine the payload reference epoch.

    Each scalar cell conditions a Gaussian on an interval, retaining its first
    two moments, including correlations with the receiver. Replacing that
    truncated distribution with a Gaussian between cells is approximate. The
    optional independent coordinate noise is an additional caller assumption.
    A packet whose cell is more than five predicted standard deviations away
    on any axis is discarded whole. This fixed statistical outlier gate is
    assessed before any axis update. Supply each physical packet only once.
    """
    residual = np.asarray(raw_minus_nominal_m, dtype=float)
    basis = np.asarray(basis, dtype=float)
    if not np.all(np.isfinite(residual)) or np.linalg.norm(residual) > MATCH_GATE_M:
        return x, P

    # Only the small orbit/epoch block enters H. The full cross-covariance
    # below lets a late orbit observation revise earlier receiver information.
    cols = np.arange(x.size)[idx]
    design = basis
    if epoch_index is not None:
        cols = np.append(cols, epoch_index)
        design = np.column_stack((basis, np.asarray(velocity_mps, dtype=float)))
    noise_var = coordinate_noise_m ** 2
    innovation = residual - design @ x[cols]
    hs = design @ P[np.ix_(cols, cols)]
    var = np.maximum(0., np.sum(hs * design, axis=1) + noise_var)
    if np.any(np.abs(innovation) > CELL_M / 2 + 5. * np.sqrt(var)):
        return x, P

    for measured, h in zip(residual, design):
        ph = P[:, cols] @ h
        variance = float(h @ ph[cols]) + noise_var
        if variance <= 0:
            continue
        sigma = math.sqrt(variance)
        delta = measured - float(h @ x[cols])
        lo, hi = (delta - CELL_M / 2) / sigma, (delta + CELL_M / 2) / sigma
        if lo < -9. and hi > 9.:
            continue    # Omitted tail mass < 3e-19.
        # For a one-sided positive interval, use survival functions (no 1-1).
        mass = ndtr(-lo) - ndtr(-hi) if lo >= 0 else ndtr(hi) - ndtr(lo)
        if mass <= 1e-16:
            continue    # The previous coordinate update exposed a conflict.
        phi_lo = math.exp(-.5 * lo * lo) / SQRT_TWO_PI
        phi_hi = math.exp(-.5 * hi * hi) / SQRT_TWO_PI
        shift = (phi_lo - phi_hi) / mass
        removed = shift ** 2 - (lo * phi_lo - hi * phi_hi) / mass
        removed = min(1.0, max(0.0, removed))
        projected = ph / sigma
        x = x + projected * shift
        P = P - removed * np.outer(projected, projected)
    return x, P
