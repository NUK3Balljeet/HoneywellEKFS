"""Deliberately low-fidelity spherical gravitation plus rotating-Earth terms.

WGS84 constants do not make this an ellipsoidal/high-degree gravity model.
No J2, terrain anomalies, tides, polar motion, or variable Earth rate.
"""

from dataclasses import dataclass

import numpy as np

from ._validation import vector


@dataclass(frozen=True)
class EarthModel:
    """GM [m³/s²], Earth rate [rad/s], numerical radius guard [m].

    Setting GM and/or rate to zero is allowed for analytical synthetic tests.
    The guard is not a sensor or mission specification.
    """

    mu: float = 3.986004418e14
    rotation_rate: float = 7.292115e-5
    minimum_radius_m: float = 1.0e6

    def __post_init__(self):
        for name in ("mu", "rotation_rate", "minimum_radius_m"):
            value = float(getattr(self, name))
            if not np.isfinite(value) or value < 0 or (name == "minimum_radius_m" and value == 0):
                raise ValueError(f"invalid {name}")
            object.__setattr__(self, name, value)

    @property
    def omega_e(self):
        return np.array([0.0, 0.0, self.rotation_rate])

    def effective_gravity(self, position_e):
        """Central gravitation - centrifugal cross product (outward term)."""
        r = vector(position_e, 3, "ECEF position")
        radius = np.linalg.norm(r)
        if not np.isfinite(radius) or radius < self.minimum_radius_m:
            raise ValueError("position lies outside gravity model's numerical domain")
        omega = self.omega_e
        return -self.mu/radius**3*r - np.cross(omega, np.cross(omega, r))
