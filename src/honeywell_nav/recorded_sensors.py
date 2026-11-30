"""Subset of honeywell_nav.recorded_sensors: only _rotation, used by sensor_calibration."""
import numpy as np


def _rotation(value):
    c=np.array(value,dtype=float,copy=True)
    if (c.shape != (3,3) or not np.all(np.isfinite(c)) or
            not np.allclose(c.T@c,np.eye(3),atol=1e-10,rtol=0) or
            not np.isclose(np.linalg.det(c),1,atol=1e-10,rtol=0)):
        raise ValueError('sensor_to_body must be an explicit proper rotation')
    c.setflags(write=False)
    return c
