"""Hamilton scalar-first quaternions; active body-to-ECEF rotation.

Exp takes a full rotation vector in radians, not a half angle.
Multiplication itself does not normalize (it also supports pure quaternions).
"""

import numpy as np

from ._validation import vector


def multiply(left, right):
    """Hamilton product left ⊗ right; R(product) = R(left) @ R(right)."""
    a = vector(left, 4, "left quaternion")
    b = vector(right, 4, "right quaternion")
    return np.concatenate(([a[0]*b[0] - a[1:] @ b[1:]],
                           a[0]*b[1:] + b[0]*a[1:] + np.cross(a[1:], b[1:])))


def normalize(q):
    """Normalize robustly, preserving sign; reject the zero quaternion."""
    q = vector(q, 4, "quaternion")
    scale = np.max(np.abs(q))
    if scale == 0:
        raise ValueError("zero quaternion has no orientation")
    q /= scale
    return q / np.linalg.norm(q)


def exp(rotation_vector):
    """Quaternion of a rotation vector; continuous and accurate at zero."""
    phi = vector(rotation_vector, 3, "rotation vector")
    theta = np.linalg.norm(phi)
    if not np.isfinite(theta):
        raise ValueError("rotation vector norm must be finite")
    # np.sinc(x) = sin(pi*x)/(pi*x), giving the correct zero limit 1/2.
    return normalize(np.concatenate(([np.cos(theta/2)],
                                     0.5*np.sinc(theta/(2*np.pi))*phi)))


def rotation_matrix(q):
    """Return R_eb: v_e = R_eb @ v_b (not the inverse/passive rotation)."""
    w, x, y, z = normalize(q)
    return np.array([
        [1-2*(y*y+z*z), 2*(x*y-w*z), 2*(x*z+w*y)],
        [2*(x*y+w*z), 1-2*(x*x+z*z), 2*(y*z-w*x)],
        [2*(x*z-w*y), 2*(y*z+w*x), 1-2*(x*x+y*y)],
    ])
