"""Existing 17D ES-EKF orchestration with full Schmidt covariance transport.

Only synthetic_world supplies measurements. Truth is used for reports, never
updates, gating, covariance tuning, state resets, or observability linearization.
"""

from collections import Counter
import re
from time import perf_counter_ns
import warnings
import numpy as np
from scipy.linalg import cho_factor,cho_solve
from scipy.spatial.transform import Rotation
from scipy.stats import chi2

from ..state import NominalState,OscillatorState
from ..ins import ImuSample
from ..process_noise import (ProcessNoise,NoiseDensity,ACCEL_UNIT,GYRO_UNIT,ACCEL_BIAS_UNIT,GYRO_BIAS_UNIT)
from ..oscillator import FrequencyNoise,lift_prediction
from ..covariance import predict_with_covariance,checked_covariance
from ..measurement_update import correct,NisGate
from ..quaternion import rotation_matrix
from ..sensor_measurements.common import Acquisition
from ..sensor_measurements.magnetic import MagneticCalibration,LocalMagneticReference,MagneticChecks,MagnetometerModel
from ..sensor_measurements.barometric import PressureReference,PressureChecks,BarometerModel,BarometerTracker
from ..doppler import SatelliteState,DopplerModel,DopplerTracker,prepare_batch
from ..observability import analyze
from .config import CONFIGURATIONS,profile_values
from .truth import ORIGIN,NED,UP,FIELD_E


def _quadratic(error,covariance):
    scale=np.sqrt(np.diag(covariance));normalized=covariance/scale[:,None]/scale[None,:]
    e=error/scale
    return float(e@cho_solve(cho_factor(normalized,lower=True),e))


def _heading(rotation):
    forward=NED.T@rotation[:,0]
    return float(np.arctan2(forward[1],forward[0]))


def _wrap(angle):return float(np.arctan2(np.sin(angle),np.cos(angle)))


def _record(t,state,p,world,index,diagnostics=False):
    inputs=world['inputs'];rotation=rotation_matrix(state.quaternion_eb)
    error=np.r_[inputs.position[index]-state.position_e,inputs.velocity[index]-state.velocity_e,
        (Rotation.from_matrix(rotation).inv()*Rotation.from_matrix(inputs.rotation[index])).as_rotvec(),
        world['ba'][index]-state.accel_bias_b,world['bg'][index]-state.gyro_bias_b,
        world['y'][index]-state.frequency_offset,world['d'][index]-state.frequency_drift]
    pos=NED.T@error[:3];vel=NED.T@error[3:6];pn=NED.T@p[:3,:3]@NED
    heading=_wrap(_heading(rotation)-_heading(inputs.rotation[index]))
    heading_jac=np.zeros(17);eps=1e-5
    for k in range(3):
        axis=np.eye(3)[k]*eps
        heading_jac[6+k]=_wrap(_heading(rotation@Rotation.from_rotvec(axis).as_matrix())-
            _heading(rotation@Rotation.from_rotvec(-axis).as_matrix()))/(2*eps)
    output={'time_s':float(t),'position_error_m':float(np.linalg.norm(error[:3])),
        'horizontal_error_m':float(np.linalg.norm(pos[:2])),'velocity_error_mps':float(np.linalg.norm(error[3:6])),
        'heading_error_deg':float(np.rad2deg(heading)),
        'position_error_ned_m':pos.tolist(),'position_sigma_ned_m':np.sqrt(np.diag(pn)).tolist(),
        'position_estimate_ned_m':(NED.T@(state.position_e-ORIGIN)).tolist(),
        'position_truth_ned_m':(NED.T@(inputs.position[index]-ORIGIN)).tolist(),
        'horizontal_95_ellipse_major_m':float(np.sqrt(chi2.ppf(.95,2)*np.linalg.eigvalsh(pn[:2,:2])[-1])),
        'horizontal_in_95_ellipse':bool(_quadratic(pos[:2],pn[:2,:2])<=chi2.ppf(.95,2)),
        'heading_sigma_deg':float(np.rad2deg(np.sqrt(heading_jac@p@heading_jac))),
        'clock_offset_error':float(error[15]),'clock_drift_error_per_s':float(error[16]),
        'clock_offset_sigma':float(np.sqrt(p[15,15])),
        'nees_15':_quadratic(error[:15],p[:15,:15]),'nees_17':_quadratic(error,p),
        'velocity_error_ned_mps':vel.tolist()}
    if diagnostics:
        output.update(error_vector=error.tolist(),covariance=p.tolist(),nominal_state=state.as_vector().tolist(),
            vertical_in_95_interval=bool(abs(pos[2])<=1.959963984540054*np.sqrt(pn[2,2])))
    return output


def run(parameters,geometry,world,*,configuration,initial_horizontal_error_m,max_step_s=None,
        diagnostics=False,initial_attitude_error_deg=(2,-1,10),enabled_sensors=None,
        initial_error_vector=None,initial_prior_covariance=None,handoff=None):
    if configuration not in CONFIGURATIONS:raise ValueError('unknown configuration')
    if not np.isfinite(initial_horizontal_error_m) or initial_horizontal_error_m<0:raise ValueError('invalid initial error')
    knobs=profile_values(parameters,world['profile']);inputs=world['inputs'];dt=parameters.dt_s
    max_step_s=dt if max_step_s is None else max_step_s
    sensors={'magnetic','pressure'} if enabled_sensors is None else set(enabled_sensors)
    if not sensors<={'magnetic','pressure'}:raise ValueError('unknown sensor subset')
    initial_rotation=inputs.rotation[0]@Rotation.from_euler('xyz',initial_attitude_error_deg,degrees=True).as_matrix()
    q=Rotation.from_matrix(initial_rotation).as_quat()
    state=OscillatorState.from_navigation(NominalState(inputs.position[0]+NED@np.array([.6,.8,0])*initial_horizontal_error_m,
        inputs.velocity[0]+NED@np.array([.2,-.1,-.1]),np.r_[q[3],q[:3]]),0,0)
    p=np.diag(np.r_[np.ones(3),[parameters.velocity_prior_sigma_mps**2]*3,
        np.deg2rad([5,5,20])**2,[parameters.accel_bias_prior_sigma_mps2**2]*3,
        [parameters.gyro_bias_prior_sigma_radps**2]*3,knobs['clock_sigma']**2,knobs['clock_drift_sigma']**2])
    p[:3,:3]=NED@np.diag([parameters.horizontal_prior_sigma_m**2]*2+[parameters.vertical_prior_sigma_m**2])@NED.T
    if initial_error_vector is not None:
        # Explicit prior-sampling experiment ONLY; no truth correction in time.
        e=np.asarray(initial_error_vector,float)
        if e.shape!=(17,) or not np.all(np.isfinite(e)):raise ValueError('17 finite initial perturbations required')
        rotation=inputs.rotation[0]@Rotation.from_rotvec(e[6:9]).as_matrix();q=Rotation.from_matrix(rotation).as_quat()
        state=OscillatorState(inputs.position[0]+e[:3],inputs.velocity[0]+e[3:6],np.r_[q[3],q[:3]],
            world['ba'][0]+e[9:12],world['bg'][0]+e[12:15],world['y'][0]+e[15],world['d'][0]+e[16])
    if initial_prior_covariance is not None:p=checked_covariance(initial_prior_covariance,17)
    start_index=0;tx_means=np.zeros(len(geometry['norad_ids']))
    if handoff is not None:
        if configuration!='full':raise ValueError('coarse handoff requires full configuration')
        start_index=round(handoff['time_s']/dt)
        if abs(start_index*dt-handoff['time_s'])>1e-8 or not 0<=start_index<len(inputs.times):raise ValueError('handoff epoch mismatch')
        state=handoff['state'];joint=checked_covariance(handoff['joint_covariance'],19+len(tx_means))
        p=joint[:17,:17].copy();tx_means=np.array(handoff['transmitter_means'],float)
    gate=NisGate(confidence=parameters.gate_probability)
    baro=BarometerModel(PressureReference(100000 if handoff is None else handoff['reference_pressure_pa'],
        parameters.reference_sigma_pa**2 if handoff is None else joint[17,17],ORIGIN,UP,250,
        'SYNTHETIC local tangent height, ellipsoid origin250m',100000,'synthetic reference, not stationary data'),PressureChecks(50000,110000))
    tracker=BarometerTracker(baro,p,timestamp_s=start_index*dt,
        bias_mean_m=0 if handoff is None else handoff['barometric_bias_mean_m'],
        bias_variance_m2=parameters.barometric_bias_sigma_m**2 if handoff is None else joint[18,18],
        bias_rw_m_per_sqrt_s=parameters.barometric_bias_rw_m_per_sqrt_s,gate=gate)
    keys=[f'synthetic-tx-{n}' for n in geometry['norad_ids']]
    rf_tracker=DopplerTracker(tracker,keys,np.eye(len(keys))*knobs['transmitter_sigma']**2,gate=gate) if configuration=='full' else None
    if handoff is not None:
        tracker.p=joint[:17,:17].copy();tracker.cross=joint[:17,17:].copy();tracker.nuisance=joint[17:,17:].copy()
    calibration=MagneticCalibration(np.eye(3),[0]*3,np.eye(3),'exact SYNTHETIC identity mounting/calibration')
    reference=LocalMagneticReference(ORIGIN,FIELD_E,np.zeros((3,3)),100000,0,parameters.duration_s,'SYNTHETIC constant field; no horizontal magnetic position information')
    magnetic=MagnetometerModel(reference,calibration,MagneticChecks(20e-6,80e-6,8e-6))
    navigation=ProcessNoise(*[NoiseDensity(v,u) for v,u in zip([
        parameters.accel_density_mps2_per_sqrt_hz,parameters.gyro_density_radps_per_sqrt_hz,
        parameters.accel_bias_rw_mps2_per_sqrt_s,parameters.gyro_bias_rw_radps_per_sqrt_s],
        [ACCEL_UNIT,GYRO_UNIT,ACCEL_BIAS_UNIT,GYRO_BIAS_UNIT])])
    noise=FrequencyNoise(navigation,parameters.oscillator_rw_per_sqrt_s,
        parameters.oscillator_drift_rw_per_s_per_sqrt_s,'1/sqrt(s)','1/s/sqrt(s)')
    histories=[_record(start_index*dt,state,p,world,start_index,diagnostics)];innovations=[];perf={k:[] for k in ['prediction','magnetic','pressure','doppler']}
    seen=frozenset() if handoff is None else frozenset(handoff.get('consumed_observation_ids', ()))
    tracker._seen=seen
    cumulative=np.eye(17+len(tracker.nuisance));hs=[];phis=[];rs=[]
    summary_counts=Counter();failure=None;rf_history=[]
    def obs(h,r):
        hs.append(np.array(h,copy=True));phis.append(cumulative.copy());rs.append(np.array(r,copy=True))
    def result_log(kind,result,t):
        summary_counts[kind+':'+result.reason]+=1
        if result.nis is not None:innovations.append({'time_s':float(t),'sensor':kind,'nis':result.nis,
            'dof':len(result.innovation),'threshold':result.gate_threshold,'accepted':result.accepted,
            'reason':result.reason,'innovation':result.innovation.tolist(),
            'acquisition_ids':None,'postfit_residual_hz':None})
        if result.accepted:cumulative[:17,:]=result.reset@cumulative[:17,:]
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter('always',RuntimeWarning)
        try:
            for i in range(start_index+1,len(inputs.times)):
                t=inputs.times[i]
                tick_start=perf_counter_ns()
                predicted=predict_with_covariance(state,p,ImuSample(world['imu_a'][i-1],world['imu_g'][i-1]),dt,noise,max_step_s=max_step_s)
                tracker.transport_prediction(predicted,dt)
                state,p=predicted.state,predicted.covariance
                cumulative[:17,:]=predicted.phi@cumulative[:17,:]
                perf['prediction'].append((perf_counter_ns()-tick_start)/1e6)
                if configuration!='imu' and 'magnetic' in sensors and i%round(1/(parameters.magnetic_hz*dt))==0:
                    start=perf_counter_ns();acq=Acquisition('synthetic-magnetic','synthetic-world',str(i),float(t),True)
                    m=magnetic.prepare(state,acq,world['mag'][i],np.eye(3)*parameters.magnetic_sigma_t**2,unit='T')
                    prior=lift_prediction(magnetic.predict(state,t))
                    if m.valid:obs(np.hstack((prior.jacobian,np.zeros((3,len(tracker.nuisance))))),m.covariance)
                    result=correct(state,p,m,lambda x:lift_prediction(magnetic.predict(x,t)),state_time_s=t,gate=gate,seen_observation_ids=seen)
                    seen=result.seen_observation_ids
                    tracker.transport_navigation_correction(result,prior.jacobian,m.covariance if m.valid else np.eye(3))
                    result_log('magnetic',result,t);state,p=result.state,result.covariance
                    perf['magnetic'].append((perf_counter_ns()-start)/1e6)
                if configuration!='imu' and 'pressure' in sensors and i%round(1/(parameters.pressure_hz*dt))==0:
                    start=perf_counter_ns();acq=Acquisition('synthetic-pressure','synthetic-world',str(i),float(t),True)
                    m,dp0=baro.prepare(acq,world['pressure'][i],parameters.pressure_sigma_pa**2,unit='Pa')
                    if m.valid:
                        h=np.zeros((1,len(cumulative)));h[:,:15]=baro.predict(state).jacobian;h[0,17:19]=[-dp0,1]
                        obs(h,m.covariance)
                    result=tracker.update(state,p,acq,world['pressure'][i],parameters.pressure_sigma_pa**2,unit='Pa',state_time_s=t)
                    result_log('pressure',result,t);state,p=result.state,result.covariance
                    perf['pressure'].append((perf_counter_ns()-start)/1e6)
                if configuration=='full' and i%round(1/(parameters.doppler_hz*dt))==0:
                    start=perf_counter_ns();k=round(t*parameters.doppler_hz)
                    satellites=tuple(SatelliteState(str(n),str(label)+' SYNTHETIC RF',r,v,
                        parameters.synthetic_carrier_hz,float(txmean),key,float(t),'November archived SGP4; conditional exact orbit truth; hypothetical carrier and perfect synthetic association')
                        for n,label,r,v,key,txmean in zip(geometry['norad_ids'],geometry['constellations'],geometry['position_m'][k],geometry['velocity_mps'][k],keys,tx_means))
                    acquisitions=[Acquisition('SYNTHETIC RF '+str(n),'synthetic-world',str(i),float(t),True) for n in geometry['norad_ids']]
                    values=[float(value) if present else None for value,present in zip(world['rf'][k],world['present'][k])]
                    batch=prepare_batch(satellites,acquisitions,values,np.eye(len(keys))*parameters.doppler_sigma_hz**2,unit='Hz')
                    summary_counts['rf_missing_links']+=sum(x is None for x in values)
                    if batch is not None:
                        model=DopplerModel(batch.satellites,timestamp_s=t,lever_arm_b_m=[0]*3)
                        h=np.zeros((len(batch.satellites),len(cumulative)));h[:,:17]=model.predict(state).jacobian
                        h[:,19:]=model.transmitter_jacobian(keys);obs(h,batch.measurement.covariance)
                        hv=h[:,[3,4,5,15]]*np.array([1,1,1,1e-7])[None,:]
                        singular=np.linalg.svd(hv,compute_uv=False)
                        rf_history.append({'time_s':float(t),'links':len(batch.satellites),
                            'velocity_clock_rank':int(np.sum(singular>singular[0]*1e-7)),
                            'velocity_clock_condition':float(singular[0]/singular[-1]) if len(singular)==4 and singular[-1]>0 else None})
                        result=rf_tracker.update(state,p,batch,model,state_time_s=t)
                        result_log('doppler',result,t);state,p=result.state,result.covariance
                        if result.nis is not None:
                            innovations[-1]['acquisition_ids']=list(batch.acquisition_ids)
                            innovations[-1]['postfit_residual_hz']=(batch.measurement.value-model.predict(state).value).tolist()
                    else:
                        summary_counts['doppler:missing']+=1
                        rf_history.append({'time_s':float(t),'links':0,'velocity_clock_rank':0,'velocity_clock_condition':None})
                    perf['doppler'].append((perf_counter_ns()-start)/1e6)
                if i%round(1/dt)==0 or i==len(inputs.times)-1:
                    histories.append(_record(t,state,p,world,i,diagnostics))
                    if histories[-1]['position_error_m']>1e6:
                        failure='terminated: position error exceeds predeclared 1000 km diagnostic limit';break
        except (ValueError,np.linalg.LinAlgError,FloatingPointError) as exc:
            failure=type(exc).__name__+': '+str(exc)
    warning_counts=Counter(str(w.message).split(' has roundoff-scale')[0] for w in recorded)
    unexpected=[str(w.message) for w in recorded if 'roundoff-scale negative eigenvalue' not in str(w.message)]
    minimum_eigen=min([float(re.search(r'eigenvalue ([^;]+)',str(w.message))[1]) for w in recorded if 'roundoff-scale negative eigenvalue' in str(w.message)],default=0)
    scales=np.r_[np.ones(3)*1000,np.ones(3),np.ones(3)*.1,np.ones(3)*.01,np.ones(3)*1e-4,1e-7,1e-9,10,1,
        np.ones(len(tracker.nuisance)-2)*1e-9]
    observability={}
    if hs:
        report=analyze(hs,phis,rs,scales,relative_tolerance=1e-7)
        observability={'dimension':len(scales),'scaled_singular_values':report.singular_values.tolist(),
            'ranks_by_relative_threshold':{str(tol):int(np.sum(report.singular_values>report.singular_values[0]*tol)) for tol in [1e-5,1e-7,1e-9]},
            'state_scales':scales.tolist(),'rows':len(report.matrix),
            'interpretation':'local acquired-valid measurement history; includes static nuisance columns and reset coordinates, no prior information; gates not used to select rank rows'}
    def sustained(predicate,seconds=30):
        first=None
        for sample in histories:
            if predicate(sample):
                first=sample['time_s'] if first is None else first
                if sample['time_s']-first>=seconds:return first
            else:first=None
        return None
    perf_summary={k:dict(calls=len(v),mean_ms=float(np.mean(v)),p95_ms=float(np.quantile(v,.95)),max_ms=float(max(v))) for k,v in perf.items() if v}
    final=histories[-1]
    summary={'configuration':configuration,'trajectory':inputs.kind,'profile':world['profile'],'seed':world['seed'],
        'initial_horizontal_error_m':initial_horizontal_error_m,'filter_horizontal_prior_sigma_m':parameters.horizontal_prior_sigma_m,
        'duration_completed_s':final['time_s'],'failure':failure,'final_position_error_m':final['position_error_m'],
        'final_horizontal_error_m':final['horizontal_error_m'],'final_velocity_error_mps':final['velocity_error_mps'],
        'final_heading_error_deg':final['heading_error_deg'],'final_nees_15':final['nees_15'],'final_nees_17':final['nees_17'],
        'position_500m_sustained30s_entry_s':sustained(lambda x:x['position_error_m']<500),
        'position_100m_velocity_1mps_sustained30s_entry_s':sustained(lambda x:x['position_error_m']<100 and x['velocity_error_mps']<1),
        'final_horizontal_95_ellipse_major_m':final['horizontal_95_ellipse_major_m'],
        'time_fraction_horizontal_in_95_ellipse':float(np.mean([x['horizontal_in_95_ellipse'] for x in histories])),
        'counts':dict(summary_counts),'timing':perf_summary,'roundoff_warnings':dict(warning_counts),
        'minimum_reported_scaled_negative_eigenvalue':minimum_eigen,'unexpected_warnings':unexpected,
        'observability':observability,'physical_acquisition_latency_measured':False,'all_measurements_synthetic':True}
    return {'summary':summary,'history':histories,'innovations':innovations,'rf_geometry':rf_history}
