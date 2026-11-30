"""Analytic multirotor truth and independently generated synthetic observations.

Truth never calls production INS prediction or sensor/Doppler prediction. Orbit
states come from archived SGP4; RF range rates use independent position differences.
"""

from dataclasses import dataclass
import numpy as np
from scipy.spatial.transform import Rotation

from ..frames import geodetic_to_ecef,ned_to_ecef
from .config import profile_values

LAT,LON=np.deg2rad(45),np.deg2rad(-93)
ORIGIN=geodetic_to_ecef(LAT,LON,250)
NED=ned_to_ecef(LAT,LON)
UP=-NED[:,2]
FIELD_E=NED@np.array([20.,2.,45.])*1e-6  # Synthetic constant field, NOT WMM.
OMEGA=np.array([0.,0.,7.292115e-5])
MU=3.986004418e14


def trajectory(times,kind):
    t=np.atleast_1d(np.asarray(times,dtype=float))
    if kind=='stationary':
        local=np.zeros((len(t),3));v=local.copy();a=local.copy();yaw=np.zeros(len(t))
    elif kind=='moving':
        local=np.column_stack((150*np.sin(t/45),100*(1-np.cos(t/55)),-5*np.sin(t/30)))
        v=np.column_stack((150/45*np.cos(t/45),100/55*np.sin(t/55),-5/30*np.cos(t/30)))
        a=np.column_stack((-150/45**2*np.sin(t/45),100/55**2*np.cos(t/55),5/30**2*np.sin(t/30)))
        yaw=.008*t+.3*np.sin(t/40)
    else:raise ValueError('unknown trajectory')
    r=ORIGIN+local@NED.T;v=v@NED.T;a=a@NED.T
    gravity=-MU*r/np.linalg.norm(r,axis=1)[:,None]**3-np.cross(OMEGA,np.cross(OMEGA,r))
    force=a-gravity+2*np.cross(OMEGA,v)
    z=-force/np.linalg.norm(force,axis=1)[:,None]
    heading=np.column_stack((np.cos(yaw),np.sin(yaw),np.zeros(len(t))))@NED.T
    y=np.cross(z,heading);y/=np.linalg.norm(y,axis=1)[:,None]
    x=np.cross(y,z);rotation=np.stack((x,y,z),axis=2)
    return r,v,a,rotation,force


def ideal_imu(times,kind):
    r,v,a,rotation,force=trajectory(times,kind)
    eps=.001
    minus=trajectory(np.asarray(times)-eps,kind)[3]
    plus=trajectory(np.asarray(times)+eps,kind)[3]
    relative=Rotation.from_matrix(np.swapaxes(minus,1,2)@plus).as_rotvec()/(2*eps)
    gyro=relative+np.einsum('nji,j->ni',rotation,OMEGA)
    accel=np.einsum('nji,nj->ni',rotation,force)
    return accel,gyro


@dataclass(frozen=True)
class TrajectoryInputs:
    kind: str
    times: np.ndarray
    position: np.ndarray
    velocity: np.ndarray
    rotation: np.ndarray
    accel_averaged: np.ndarray
    gyro_averaged: np.ndarray
    rf_range_rates: np.ndarray
    rf_visible: np.ndarray


def trajectory_inputs(parameters,kind,geometry):
    count=round(parameters.duration_s/parameters.dt_s)
    times=np.arange(count+1)*parameters.dt_s
    position,velocity,_,rotation,_=trajectory(times,kind)
    aggregate=round(parameters.raw_imu_hz*parameters.dt_s)
    raw_times=(np.arange(count*aggregate)+.5)/parameters.raw_imu_hz
    accel,gyro=ideal_imu(raw_times,kind)
    accel=accel.reshape(count,aggregate,3).mean(axis=1)
    gyro=gyro.reshape(count,aggregate,3).mean(axis=1)
    rf_times=geometry['times_s'];epsilon=geometry['range_difference_step_s']
    rates=[];visible=[]
    for k,t in enumerate(rf_times):
        r0=trajectory([t],kind)[0][0]
        rp=trajectory([t+epsilon],kind)[0][0];rm=trajectory([t-epsilon],kind)[0][0]
        plus=np.linalg.norm(geometry['position_plus_m'][k]-rp,axis=1)
        minus=np.linalg.norm(geometry['position_minus_m'][k]-rm,axis=1)
        rates.append((plus-minus)/(2*epsilon))
        line=geometry['position_m'][k]-r0;line/=np.linalg.norm(line,axis=1)[:,None]
        visible.append(line@UP>=np.sin(np.deg2rad(parameters.minimum_elevation_deg)))
    return TrajectoryInputs(kind,times,position,velocity,rotation,accel,gyro,np.array(rates),np.array(visible))


def synthetic_world(parameters,inputs,geometry,*,seed,profile):
    """Common random numbers for ALL configurations/offsets in one world.

    Separate RNG substreams prevent dropout selection from changing IMU noise.
    White sensor noise uses density/sqrt(dt) for averaged samples. Persistent
    nuisance draws are made ONCE; bias/clock diffusion is generated separately.
    """
    knobs=profile_values(parameters,profile)
    streams=[np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(5)]
    ri,rc,rm,rb,rf=streams
    dt=parameters.dt_s;n=len(inputs.times);m=len(geometry['norad_ids'])
    factor=knobs['imu_truth_multiplier']
    ba=np.empty((n,3));bg=ba.copy()
    ba[0]=ri.normal(0,.015*factor,3);bg[0]=ri.normal(0,.00015*factor,3)
    ba[1:]=ba[0]+np.cumsum(ri.normal(size=(n-1,3))*parameters.accel_bias_rw_mps2_per_sqrt_s*factor*np.sqrt(dt),axis=0)
    bg[1:]=bg[0]+np.cumsum(ri.normal(size=(n-1,3))*parameters.gyro_bias_rw_radps_per_sqrt_s*factor*np.sqrt(dt),axis=0)
    imu_a=inputs.accel_averaged+(ba[:-1]+ba[1:])/2+ri.normal(size=(n-1,3))*parameters.accel_density_mps2_per_sqrt_hz*factor/np.sqrt(dt)
    imu_g=inputs.gyro_averaged+(bg[:-1]+bg[1:])/2+ri.normal(size=(n-1,3))*parameters.gyro_density_radps_per_sqrt_hz*factor/np.sqrt(dt)
    y=np.empty(n);d=np.empty(n)
    y[0]=rc.normal(0,knobs['clock_sigma']);d[0]=rc.normal(0,knobs['clock_drift_sigma'])
    for i in range(1,n):
        a,b,bridge=rc.normal(size=3)
        y[i]=y[i-1]+d[i-1]*dt+parameters.oscillator_rw_per_sqrt_s*np.sqrt(dt)*a+parameters.oscillator_drift_rw_per_s_per_sqrt_s*dt**1.5*(.5*b+bridge/np.sqrt(12))
        d[i]=d[i-1]+parameters.oscillator_drift_rw_per_s_per_sqrt_s*np.sqrt(dt)*b
    mag=np.einsum('nji,j->ni',inputs.rotation,FIELD_E)+rm.normal(size=(n,3))*parameters.magnetic_sigma_t
    if profile=='magnetic_interference':
        mag[(inputs.times>=80)&(inputs.times<120)]+=np.array([35,-20,20])*1e-6
    true_reference=100000+rb.normal(0,parameters.reference_sigma_pa)
    baro_bias=np.r_[rb.normal(0,parameters.barometric_bias_sigma_m),np.zeros(n-1)]
    baro_bias[1:]=baro_bias[0]+np.cumsum(rb.normal(size=n-1))*parameters.barometric_bias_rw_m_per_sqrt_s*np.sqrt(dt)
    height=(inputs.position-ORIGIN)@UP+baro_bias
    pressure=true_reference*(1-height/44330)**(1/.1903)+rb.normal(size=n)*parameters.pressure_sigma_pa
    tx=rf.normal(0,knobs['transmitter_sigma'],m)
    rf_ticks=np.rint(geometry['times_s']/dt).astype(int)
    frequencies=-parameters.synthetic_carrier_hz/299792458*inputs.rf_range_rates+parameters.synthetic_carrier_hz*(tx[None,:]-y[rf_ticks,None])
    frequencies+=rf.normal(size=frequencies.shape)*parameters.doppler_sigma_hz
    present=inputs.rf_visible.copy()
    if profile=='dropout':
        present&=rf.random(present.shape)>=.3
        present[(geometry['times_s']>=60)&(geometry['times_s']<120)]=False
    if profile=='poor_geometry':
        allowed=np.zeros(m,dtype=bool);allowed[geometry['poor_pair_indices']]=True;present&=allowed
    return dict(seed=seed,profile=profile,knobs=knobs,inputs=inputs,imu_a=imu_a,imu_g=imu_g,
        ba=ba,bg=bg,y=y,d=d,mag=mag,pressure=pressure,tx=tx,rf=frequencies,present=present,
        true_reference_pa=true_reference,baro_bias=baro_bias,
        label='ALL sensor/RF values synthetic; November SGP4 geometry conditional truth')
