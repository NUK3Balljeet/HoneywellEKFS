"""Load preserved V5 axes; no resampling, interval selection or Allan fit."""
from pathlib import Path
import csv
import numpy as np
root=Path(__file__).resolve().parents[1]
path=root/'data/HoneywellV5_20261117_085344.csv'
with path.open(newline='') as f:header=next(csv.reader(f))
names=['ax','ay','az','gx','gy','gz']
axes=np.loadtxt(path,delimiter=',',skiprows=1,usecols=[header.index(k) for k in names])
time=np.loadtxt(root/'quality/timing_sidecar.csv',delimiter=',',skiprows=1,usecols=5)
accel_mps2=axes[:,:3]
gyro_rad_s=np.deg2rad(axes[:,3:])
assert len(time)==len(axes)
print('Rows:',len(time),'elapsed seconds:',time[-1])
print('Acceleration m/s^2 shape:',accel_mps2.shape,'angular rate rad/s shape:',gyro_rad_s.shape)
print('Diagnostic loop time only. Review timing/handling before Allan analysis; no sample-rate assumption applied.')
