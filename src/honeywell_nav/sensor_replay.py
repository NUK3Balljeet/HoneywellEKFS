"""Evidence-gated offline ES-EKF replay. No RF or satellite dependencies.

Chronological event processing permits corrections within a verified held IMU
interval. Gaps stop the replay; they are never filled with a last sample or zero.
"""
from dataclasses import dataclass
import numpy as np
from .attitude_initialization import StaticWindow
from .covariance import checked_covariance, predict_with_covariance
from .measurement_update import correct, NisGate
from .oscillator import lift_prediction
from .recorded_sensors import UnverifiedRecording
from .sensor_measurements.common import evidence, finite
from .sensor_measurements.barometric import BarometerTracker
from .state import OscillatorState


@dataclass(frozen=True)
class ReplaySeed:
    state: OscillatorState
    joint_covariance: object
    time_s: float
    provenance: str
    consumed_ids: frozenset
    reference_pressure_pa: float | None = None
    barometric_bias_m: float | None = None

    def __post_init__(self):
        if not isinstance(self.state,OscillatorState):raise TypeError('17-state navigation required')
        evidence(self.provenance,'independent initialization provenance')
        object.__setattr__(self,'time_s',finite(self.time_s,'seed epoch'))
        n=len(self.joint_covariance)
        if n not in (17,19):raise ValueError('full 17D or navigation/barometer 19D joint covariance required')
        cov=checked_covariance(self.joint_covariance,n);cov.setflags(write=False)
        object.__setattr__(self,'joint_covariance',cov)
        ids=frozenset(self.consumed_ids)
        for key in ids:evidence(key,'consumed observation ID')
        object.__setattr__(self,'consumed_ids',ids)
        if n==19:
            finite(self.reference_pressure_pa,'reference pressure',positive=True)
            finite(self.barometric_bias_m,'barometric bias')


def initialize_static(data, *, prior_state, prior_joint_covariance, initializer, window_start_s,
                      window_end_s, imu_window_covariance, magnetic_model, magnetic_covariance_t2,
                      independent_rest_evidence, prior_observation_ids=frozenset(),
                      reference_pressure_pa=None, barometric_bias_m=None):
    """Use Stage 7.2 only after verified adaptation. No sample noise fitting.

    The supplied prior is independent of selected observations, at the END
    epoch. Covariance includes every sample and temporal correlation. Magnetic
    endpoint must be an actual fresh recorded conversion, not a held value.
    """
    evidence(independent_rest_evidence,'independent physical rest evidence')
    imu=[e for e in data.events if e.kind=='imu' and window_start_s<=e.acquisition.timestamp_s<=window_end_s
         and e.acquisition.observation_id not in prior_observation_ids and e.acquisition.fresh]
    if len(imu)<3 or any(e.acquisition.invalid_reason or e.value is None for e in imu):
        raise UnverifiedRecording(['insufficient_valid_static_IMU_conversions'])
    if abs(imu[-1].acquisition.timestamp_s-window_end_s)>1e-9:
        raise UnverifiedRecording(['initialization_endpoint_not_a_recorded_IMU_epoch'])
    for a,b in zip(imu,imu[1:]):
        if abs(b.interval_start_s-a.acquisition.timestamp_s)>1e-9:
            raise UnverifiedRecording(['static_window_IMU_gap_or_overlap'])
    mag=[e for e in data.events if e.kind=='magnetic' and e.acquisition.fresh and
         abs(e.acquisition.timestamp_s-window_end_s)<1e-9 and e.acquisition.observation_id not in prior_observation_ids]
    if len(mag)!=1 or mag[0].acquisition.invalid_reason or mag[0].value is None:
        raise UnverifiedRecording(['fresh_synchronous_initialization_magnetic_vector_missing'])
    w=StaticWindow([e.acquisition.timestamp_s for e in imu],
        [e.value.specific_force_b for e in imu],[e.value.angular_rate_ib_b for e in imu],
        imu_window_covariance,tuple(e.acquisition.observation_id for e in imu),
        data.contract.firmware_evidence+'; '+data.contract.calibration_evidence,independent_rest_evidence)
    m=magnetic_model.prepare(prior_state,mag[0].acquisition,mag[0].value,magnetic_covariance_t2,unit='T')
    result=initializer.initialize(prior_state,prior_joint_covariance,w,magnetic_model,m,
                                  prior_observation_ids=prior_observation_ids)
    if not result['accepted']:return result,None
    d=result['joint_mean_correction']
    seed=ReplaySeed(result['state'],result['joint_covariance'],window_end_s,
        'Stage 7.2 from verified recorded vectors; '+data.contract.calibration_evidence,
        result['consumed_observation_ids']|frozenset(prior_observation_ids),
        reference_pressure_pa if len(d)==17 else reference_pressure_pa+d[17],
        barometric_bias_m if len(d)==17 else barometric_bias_m+d[18])
    return result,seed


def replay(data, seed, *, process_noise, noise_evidence, max_step_s, magnetic_model=None,
           magnetic_covariance_t2=None, barometer_model=None, pressure_variance_pa2=None,
           barometric_bias_rw_m_per_sqrt_s=None, gate_probability=.99):
    """Run validated records from an external or Stage-7.2 seed.

    A current interval is held exactly as justified by the contract. Only
    within-interval substeps are split for asynchronous corrections. Unknown
    delays, missing IMU intervals, resets or unmodeled timing are unsupported.
    No historical recording is given a fabricated seed/noise configuration.
    """
    evidence(noise_evidence,'calibrated process/measurement noise provenance')
    if not isinstance(seed,ReplaySeed):raise TypeError('ReplaySeed required')
    max_step_s=finite(max_step_s,'integration substep',positive=True)
    gate=NisGate(confidence=gate_probability)
    if magnetic_model is not None:
        if data.contract.magnetic is None:raise ValueError('no verified magnetic channel')
        magnetic_covariance_t2=checked_covariance(magnetic_covariance_t2,3)
    if barometer_model is not None:
        if data.contract.pressure is None or len(seed.joint_covariance)!=19:
            raise ValueError('verified pressure and complete reference/bias joint covariance required')
        finite(pressure_variance_pa2,'independent pressure variance',nonnegative=True)
        finite(barometric_bias_rw_m_per_sqrt_s,'barometric bias RW',nonnegative=True)
        if barometer_model.reference.pressure_pa!=seed.reference_pressure_pa:
            raise ValueError('pressure reference mean differs from initialization posterior')
    elif len(seed.joint_covariance)!=17:
        raise ValueError('cannot discard nuisance correlations without a barometer tracker')
    state=seed.state;p=seed.joint_covariance[:17,:17].copy();time=seed.time_s
    tracker=None
    if barometer_model is not None:
        tracker=BarometerTracker(barometer_model,p,timestamp_s=time,bias_mean_m=seed.barometric_bias_m,
            bias_variance_m2=seed.joint_covariance[18,18],bias_rw_m_per_sqrt_s=barometric_bias_rw_m_per_sqrt_s,gate=gate)
        tracker.cross=seed.joint_covariance[:17,17:].copy();tracker.nuisance=seed.joint_covariance[17:,17:].copy()
        tracker._seen=seed.consumed_ids
    seen=seed.consumed_ids;history=[];innovations=[];skipped=[];failure=None;current=None
    def record():
        history.append(dict(time_s=float(time),state=state.as_vector().tolist(),covariance=p.tolist(),
            joint_covariance=(p if tracker is None else tracker._joint()).tolist()))
    record()
    # Validate the interval stream before stepping, so an overlapping future
    # sample cannot be hidden by chronological sorting of correction events.
    intervals=[]
    for event in data.events:
        if event.kind!='imu' or not event.acquisition.fresh or event.acquisition.timestamp_s<=time:continue
        intervals.append(event)
    corrections=[e for e in data.events if e.kind!='imu' and e.acquisition.timestamp_s>time]
    index=0
    if not intervals:
        failure='no_post_initialization_IMU_coverage'
    try:
        for current in intervals:
            acq=current.acquisition
            if acq.observation_id in seen:
                raise UnverifiedRecording(['initialization_IMU_overlap'])
            if current.value is None or acq.invalid_reason:
                raise UnverifiedRecording(['invalid_IMU_line:'+str(current.line)+':'+str(acq.invalid_reason)])
            if abs(current.interval_start_s-time)>1e-9:
                raise UnverifiedRecording(['missing_or_overlapping_IMU_interval_line:'+str(current.line)])
            endpoint=acq.timestamp_s
            while index<len(corrections) and corrections[index].acquisition.timestamp_s<=endpoint:
                event=corrections[index];index+=1;target=event.acquisition.timestamp_s
                if target<time-1e-9:raise UnverifiedRecording(['out_of_order_measurement'])
                if target>time:
                    pred=predict_with_covariance(state,p,current.value,target-time,process_noise,
                        max_step_s=max_step_s,max_interval_s=data.contract.maximum_interval_s)
                    if tracker:tracker.transport_prediction(pred,target-time)
                    state,p,time=pred.state,pred.covariance,target
                if event.acquisition.observation_id in seen or not event.acquisition.fresh:
                    skipped.append(dict(line=event.line,kind=event.kind,reason='duplicate_or_cached'));continue
                if event.kind=='magnetic' and magnetic_model is not None:
                    m=magnetic_model.prepare(state,event.acquisition,event.value,magnetic_covariance_t2,unit='T')
                    prior=lift_prediction(magnetic_model.predict(state,time)) if m.valid else None
                    result=correct(state,p,m,lambda x:lift_prediction(magnetic_model.predict(x,time)),
                        state_time_s=time,gate=gate,seen_observation_ids=seen)
                    if tracker:tracker.transport_navigation_correction(result,
                        None if prior is None else prior.jacobian,m.covariance)
                    seen=result.seen_observation_ids
                elif event.kind=='pressure' and barometer_model is not None:
                    result=tracker.update(state,p,event.acquisition,event.value,pressure_variance_pa2,unit='Pa',state_time_s=time)
                    seen=seen|result.seen_observation_ids
                else:
                    skipped.append(dict(line=event.line,kind=event.kind,reason='channel_disabled'))
                    continue
                innovations.append(dict(time_s=float(time),sensor=event.kind,accepted=result.accepted,
                    reason=result.reason,nis=result.nis,innovation=None if result.innovation is None else result.innovation.tolist(),
                    innovation_covariance=None if result.innovation_covariance is None else result.innovation_covariance.tolist()))
                state,p=result.state,result.covariance
            if endpoint>time:
                pred=predict_with_covariance(state,p,current.value,endpoint-time,process_noise,
                    max_step_s=max_step_s,max_interval_s=data.contract.maximum_interval_s)
                if tracker:tracker.transport_prediction(pred,endpoint-time)
                state,p,time=pred.state,pred.covariance,endpoint
            seen=seen|{acq.observation_id}
            record()
        if index<len(corrections):
            skipped.extend(dict(line=e.line,kind=e.kind,reason='no_IMU_coverage') for e in corrections[index:])
    except (ValueError,np.linalg.LinAlgError,FloatingPointError) as exc:
        failure=type(exc).__name__+': '+str(exc)
        if history[-1]['time_s']!=time:record()
    return dict(status='completed' if failure is None else 'stopped',failure=failure,
        dataset_sha256=data.recording.sha256,initialization_provenance=seed.provenance,
        noise_evidence=noise_evidence,history=history,innovations=innovations,skipped=skipped,
        adapter_issues=[list(issue) for issue in data.issues],
        final_time_s=float(time),consumed_observation_ids=sorted(seen),
        absolute_horizontal_accuracy_validated=False,RF_used=False)
