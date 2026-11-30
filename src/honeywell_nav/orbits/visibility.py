"""Geometric, unrefracted ellipsoid-site elevation in the common ITRS/ECEF frame."""

from dataclasses import dataclass
import numpy as np
from astropy import units as u
from astropy.coordinates import EarthLocation

from .._validation import vector
from ..frames import ned_to_ecef
from ..sensor_measurements.common import finite


@dataclass(frozen=True)
class Visibility:
    range_m: float
    range_rate_mps: float
    azimuth_rad: float
    elevation_rad: float
    visible: bool
    minimum_elevation_rad: float


def elevation(prediction, receiver_e_m, *, minimum_elevation_rad, receiver_velocity_e_mps=(0, 0, 0)):
    receiver = vector(receiver_e_m, 3, "receiver ECEF [m]")
    velocity = vector(receiver_velocity_e_mps, 3, "receiver ECEF velocity [m/s]")
    mask = finite(minimum_elevation_rad, "minimum elevation [rad]", nonnegative=True)
    if mask > np.pi/2 or np.linalg.norm(receiver) < 1e6:
        raise ValueError("invalid surface-site position or elevation mask")
    location = EarthLocation.from_geocentric(*receiver, unit=u.m)
    local = ned_to_ecef(location.lat.to_value(u.rad), location.lon.to_value(u.rad)).T
    line = prediction.position_e_m-receiver
    distance = np.linalg.norm(line)
    if distance <= 1:
        raise ValueError("degenerate satellite range")
    north, east, down = local@line
    altitude = float(np.arctan2(-down, np.hypot(north, east)))
    azimuth = float(np.arctan2(east, north) % (2*np.pi))
    rate = float(line@(prediction.velocity_e_mps-velocity)/distance)
    return Visibility(float(distance), rate, azimuth, altitude, altitude >= mask, mask)
