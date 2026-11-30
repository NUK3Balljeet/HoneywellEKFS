"""WGS84 geodetic initialization and local NED display/reference frames.

Latitude/longitude are geodetic radians; altitude is ellipsoid height (m).
ECEF: x at equator/Greenwich, y at equator/90 E, z toward north pole.
"""

import numpy as np

WGS84_A = 6378137.0
WGS84_F = 1 / 298.257223563


def _angles(latitude, longitude):
    latitude, longitude = float(latitude), float(longitude)
    if not np.isfinite(latitude) or not np.isfinite(longitude):
        raise ValueError("latitude and longitude must be finite radians")
    if not -np.pi/2 <= latitude <= np.pi/2:
        raise ValueError("geodetic latitude must lie in [-pi/2, pi/2]")
    return latitude, longitude


def geodetic_to_ecef(latitude, longitude, height_m=0.0):
    latitude, longitude = _angles(latitude, longitude)
    height_m = float(height_m)
    if not np.isfinite(height_m):
        raise ValueError("height must be finite")
    e2 = WGS84_F*(2-WGS84_F)
    s, c = np.sin(latitude), np.cos(latitude)
    n = WGS84_A / np.sqrt(1-e2*s*s)
    return np.array([(n+height_m)*c*np.cos(longitude),
                     (n+height_m)*c*np.sin(longitude),
                     (n*(1-e2)+height_m)*s])


def ned_to_ecef(latitude, longitude):
    """Columns are geodetic north/east/down unit vectors expressed in ECEF."""
    latitude, longitude = _angles(latitude, longitude)
    s, c = np.sin(latitude), np.cos(latitude)
    sl, cl = np.sin(longitude), np.cos(longitude)
    return np.array([[-s*cl, -sl, -c*cl],
                     [-s*sl, cl, -c*sl],
                     [c, 0.0, -s]])
