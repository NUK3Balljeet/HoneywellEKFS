"""Synthetic evaluation adapter. The optimizer receives observations/priors ONLY.

The initial belief is specified separately, exactly as in Stage 7. Height datum
is a scalar plane, not a horizontal truth-position constraint. No trajectory
class, true r/v, clock, bias or error magnitude is passed into CoarseProblem.
"""

import numpy as np
from scipy.spatial.transform import Rotation

from ..coarse_initialization import BatchData,CoarsePrior,CoarseProblem
from ..sensor_measurements.barometric import PressureAltitudeLaw
from ..state import NominalState,OscillatorState
from ..ins import ImuSample
from ..covariance import predict_with_covariance,checked_covariance
from ..oscillator import FrequencyNoise
from ..process_noise import ProcessNoise,NoiseDensity,ACCEL_UNIT,GYRO_UNIT,ACCEL_BIAS_UNIT,GYRO_BIAS_UNIT
from .config import profile_values
from .truth import ORIGIN,NED,UP


def batch_inputs(parameters,geometry,world,position_belief_e,velocity_belief_e,*,training_end_s=30,validation_end_s=35,motion_order=2):
    p=parameters;k=profile_values(p,world['profile']);ticks=np.rint(geometry['times_s']/p.dt_s).astype(int)
    law=PressureAltitudeLaw();height=[];sigma=[];sensitivity=[]
    for pressure in world['pressure'][ticks]:
        h,dp,dp0=law.evaluate(pressure,100000)
        height.append(250+h);sigma.append(abs(dp)*p.pressure_sigma_pa);sensitivity.append(dp0)
    available=world['present'].copy();available[0]=False  # Same first RF epoch as original baseline.
    data=BatchData(geometry['times_s'],geometry['position_m'],geometry['velocity_mps'],world['rf'],available,
        np.full(len(geometry['norad_ids']),p.synthetic_carrier_hz),height,sigma,sensitivity,
        'SYNTHETIC measurements with perfect supplied November associations/carriers; not historical RF')
    prior=CoarsePrior(position_belief_e,velocity_belief_e,NED,UP,float(UP@ORIGIN),250,
        30000,30,p.velocity_prior_sigma_mps,1,.05,k['clock_sigma'],k['clock_drift_sigma'],
        p.reference_sigma_pa,p.barometric_bias_sigma_m,np.eye(len(geometry['norad_ids']))*k['transmitter_sigma']**2,
        p.doppler_sigma_hz,p.oscillator_rw_per_sqrt_s,p.oscillator_drift_rw_per_s_per_sqrt_s,
        p.barometric_bias_rw_m_per_sqrt_s,
        'Fixed 30km horizontal search prior for ALL offsets; original independent 0.5m/s velocity prior; scalar pressure height datum')
    return CoarseProblem(data,prior,training_end_s=training_end_s,validation_end_s=validation_end_s,motion_order=motion_order)


def gyro_pose_at(parameters,world,initial_state,initial_covariance,time_s):
    """Propagate available IMU only; return independent attitude/bias marginal.

    No batch RF/pressure samples are reused. Acceleration affects discarded
    position/velocity only: the attitude/gyro-bias marginal is autonomous.
    """
    p=parameters
    nav=ProcessNoise(*[NoiseDensity(v,u) for v,u in zip([
        p.accel_density_mps2_per_sqrt_hz,p.gyro_density_radps_per_sqrt_hz,
        p.accel_bias_rw_mps2_per_sqrt_s,p.gyro_bias_rw_radps_per_sqrt_s],
        [ACCEL_UNIT,GYRO_UNIT,ACCEL_BIAS_UNIT,GYRO_BIAS_UNIT])])
    noise=FrequencyNoise(nav,p.oscillator_rw_per_sqrt_s,p.oscillator_drift_rw_per_s_per_sqrt_s,'1/sqrt(s)','1/s/sqrt(s)')
    state,cov=initial_state,np.array(initial_covariance,copy=True)
    for i in range(round(time_s/p.dt_s)):
        result=predict_with_covariance(state,cov,ImuSample(world['imu_a'][i],world['imu_g'][i]),p.dt_s,noise,max_step_s=p.dt_s)
        state,cov=result.state,result.covariance
    return state,cov


def make_handoff(solution,pose_state,pose_covariance):
    if not solution['accepted']:raise ValueError('no handoff from an uncertified local candidate')
    mean=solution['mean'];coarse=solution['covariance'];m=len(mean)-10
    q=pose_state.quaternion_eb
    state=OscillatorState(mean[:3],mean[3:6],q,pose_state.accel_bias_b,pose_state.gyro_bias_b,mean[6],mean[7])
    joint=np.zeros((19+m,19+m));indices=[0,1,2,3,4,5,15,16,17,18,*range(19,19+m)]
    joint[np.ix_(indices,indices)]=coarse
    # Independent gyro/IMU-only attitude + bias marginal; no shared batch data.
    inertial=[6,7,8,9,10,11,12,13,14]
    joint[np.ix_(inertial,inertial)]=pose_covariance[np.ix_(inertial,inertial)]
    joint=checked_covariance(joint,len(joint),name='coarse/independent inertial handoff covariance')
    return {'state':state,'joint_covariance':joint,'time_s':solution['time_s'],
        'reference_pressure_pa':100000+mean[8],'barometric_bias_mean_m':mean[9],
        'transmitter_means':mean[10:].copy(),
        'provenance':'MAP posterior with marginalized polynomial/conditioned clock & baro RW; independent gyro-only attitude/bias prior; consumed epochs not replayed'}
