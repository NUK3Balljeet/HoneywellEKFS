"""Read-only sensor CSV inspection and evidence-gated SI adapters.

Historical schemas are recognized, not certified. A file-bound contract is
required to create navigation inputs. No interpolation, inferred conversion
IDs, reconstructed times, fused quaternions, or calibrated hardware defaults.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import MappingProxyType
import csv
import hashlib
import json
import numpy as np

from .ins import ImuSample
from .covariance import checked_covariance
from .sensor_measurements.common import Acquisition, evidence, finite

LEGACY = tuple(('time_ms,ax,ay,az,linear_x,linear_y,linear_z,gx,gy,gz,mx,my,mz,'
    'heading_deg,roll_deg,pitch_deg,pressure_hpa,temperature_c,relative_alt_m,'
    'cal_sys,cal_gyro,cal_accel,cal_mag').split(','))
V5 = tuple(('seq,t_us,ax,ay,az,gx,gy,gz,mx,my,mz,linx,liny,linz,gravx,gravy,gravz,'
    'qw,qx,qy,qz,heading_deg,roll_deg,pitch_deg,pressure_hpa,temperature_c,relative_alt_m,'
    'baro_new,cal_sys,cal_gyro,cal_accel,cal_mag,sys_status,self_test,sys_error,reference_hpa').split(','))
FACTORS = {'s':1., 'ms':1e-3, 'us':1e-6, 'm/s^2':1., 'rad/s':1.,
           'deg/s':np.pi/180, 'T':1., 'uT':1e-6, 'Pa':1., 'hPa':100.}


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            digest.update(block)
    return digest.hexdigest()


def integer(value):
    """Strict integral telemetry token; never truncate a fractional float."""
    try:
        x = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError('invalid integer token') from exc
    if not x.is_finite() or x != x.to_integral_value():
        raise ValueError('nonfinite or fractional integer token')
    return int(x)


def convert(values, source_unit, target_unit):
    pairs = {('m/s^2','m/s^2'),('deg/s','rad/s'),('rad/s','rad/s'),
             ('uT','T'),('T','T'),('hPa','Pa'),('Pa','Pa'),('s','s'),('ms','s'),('us','s')}
    if (source_unit,target_unit) not in pairs:
        raise ValueError('unsupported or unverified unit conversion')
    return np.asarray(values,dtype=float)*FACTORS[source_unit]/FACTORS[target_unit]


@dataclass(frozen=True)
class Recording:
    path: str
    sha256: str
    header: tuple
    rows: tuple
    malformed_lines: tuple

    @property
    def schema(self):
        if self.header == LEGACY:return 'legacy23'
        if self.header == V5+('host_utc','stationary_candidate','quality_flags'):return 'v5_static39'
        if self.header == ('metric','value','unit','notes'):return 'summary'
        return 'unrecognized'


def load_csv(path):
    path = Path(path).resolve()
    rows=[]; malformed=[]
    with path.open('r',encoding='utf-8-sig',newline='') as stream:
        reader=csv.reader(stream)
        header=tuple(next(reader,()))
        if not header or len(set(header)) != len(header):
            raise ValueError('empty or duplicate CSV header')
        for values in reader:
            if len(values) != len(header):
                malformed.append(reader.line_num)
            rows.append(MappingProxyType(dict(zip(header,values))))
    return Recording(str(path),sha256(path),header,tuple(rows),tuple(malformed))


def historical_blockers(recording):
    """Inventory-specific absence of evidence, not a fabricated configuration."""
    if recording.schema == 'summary':return ['summary_is_not_a_sensor_time_series']
    if not recording.rows:return ['empty_recording']
    if recording.schema not in ('legacy23','v5_static39'):
        return ['unrecognized_schema_requires_explicit_mapping_and_provenance']
    reasons=['exact_firmware_build_not_bound_to_recording','sensor_to_body_mounting_not_verified',
        'IMU_conversion_identity_and_interval_timing_not_verified',
        'magnetic_conversion_identity_and_epoch_not_verified',
        'pressure_conversion_identity_and_epoch_not_verified',
        'IMU_calibration_and_process_noise_not_characterized',
        'independent_rest_evidence_missing','initial_ECEF_position_velocity_prior_missing',
        'magnetic_calibration_and_local_reference_missing',
        'pressure_noise_independent_datum_and_reference_covariance_missing']
    if recording.schema == 'v5_static39':
        reasons+=['V5_producer_firmware_missing','V5_units_and_raw_specific_force_definition_not_verified',
                  'baro_new_semantics_not_verified','fused_quaternion_frame_not_verified']
    for key in ('cal_sys','cal_accel','cal_mag','cal_gyro'):
        if any(integer(row[key]) < 3 for row in recording.rows if key in row):
            reasons.append(key+'_below_3_observed')
    return reasons


def _rotation(value):
    c=np.array(value,dtype=float,copy=True)
    if (c.shape != (3,3) or not np.all(np.isfinite(c)) or
            not np.allclose(c.T@c,np.eye(3),atol=1e-10,rtol=0) or
            not np.isclose(np.linalg.det(c),1,atol=1e-10,rtol=0)):
        raise ValueError('sensor_to_body must be an explicit proper rotation')
    c.setflags(write=False)
    return c


@dataclass(frozen=True)
class SensorContract:
    """External evidence binding actual fields/units/conversions to one file.

    Enabled sensors use common-clock acquisition epochs in integer ticks. IMU
    values are verified constant/averaged over [start,end] to match ImuSample.
    Counter and timing evidence must describe actual hardware semantics. Text
    is an accountable assertion by the caller, not software proof of calibration.
    No real project recording is supplied with this contract in Stage 8.
    """
    dataset_sha256: str
    epoch: str
    firmware_evidence: str
    clock_evidence: str
    time_unit: str
    imu_counter: str
    imu_start: str
    imu_end: str
    accel_fields: tuple
    gyro_fields: tuple
    accel_unit: str
    gyro_unit: str
    accel_definition: str
    sensor_to_body: object
    mounting_evidence: str
    imu_conversion_evidence: str
    interval_evidence: str
    calibration_evidence: str
    status_requirements: tuple
    maximum_interval_s: float
    magnetic: tuple | None = None  # (counter, time, x, y, z, unit, evidence)
    pressure: tuple | None = None  # (counter, time, value, unit, evidence)

    def __post_init__(self):
        if len(self.dataset_sha256)!=64 or any(x not in '0123456789abcdef' for x in self.dataset_sha256):
            raise ValueError('exact dataset SHA256 required')
        for name in ('epoch','firmware_evidence','clock_evidence','mounting_evidence',
                     'imu_conversion_evidence','interval_evidence','calibration_evidence'):
            evidence(getattr(self,name),name)
        if self.time_unit not in ('s','ms','us') or self.accel_unit != 'm/s^2' or self.gyro_unit not in ('deg/s','rad/s'):
            raise ValueError('explicit supported SI/source units required')
        if self.accel_definition != 'raw_specific_force':
            raise ValueError('gravity-subtracted/fused acceleration cannot drive ECEF INS')
        if tuple(self.accel_fields) != ('ax','ay','az') or tuple(self.gyro_fields) != ('gx','gy','gz'):
            raise ValueError('only raw ax/ay/az and gx/gy/gz fields are admitted')
        for name in ('imu_counter','imu_start','imu_end'):
            evidence(getattr(self,name),name)
        if not self.status_requirements:
            raise ValueError('explicit per-row calibrated/health requirements required')
        requirements=tuple((str(key),integer(value)) for key,value in self.status_requirements)
        object.__setattr__(self,'status_requirements',requirements)
        object.__setattr__(self,'accel_fields',tuple(self.accel_fields))
        object.__setattr__(self,'gyro_fields',tuple(self.gyro_fields))
        object.__setattr__(self,'sensor_to_body',_rotation(self.sensor_to_body))
        object.__setattr__(self,'maximum_interval_s',finite(self.maximum_interval_s,'maximum IMU interval',positive=True))
        for name,length in [('magnetic',7),('pressure',5)]:
            spec=getattr(self,name)
            if spec is not None:
                if len(spec)!=length:raise ValueError('invalid optional sensor field mapping')
                spec=tuple(spec);evidence(spec[-1],name+' conversion/timing/calibration evidence')
                if name=='magnetic' and tuple(spec[2:5])!=('mx','my','mz'):
                    raise ValueError('only raw magnetic vector fields are supported')
                if name=='pressure' and spec[2] not in ('pressure_hpa','pressure_pa'):
                    raise ValueError('relative altitude/fused values are unsupported')
                convert(1.,spec[-2],'T' if name=='magnetic' else 'Pa')
                object.__setattr__(self,name,spec)

    @classmethod
    def from_json(cls,path):
        return cls(**json.loads(Path(path).read_text(encoding='utf-8')))


@dataclass(frozen=True)
class SensorEvent:
    kind: str
    acquisition: Acquisition
    value: object  # ImuSample, raw magnetic vector T in SENSOR axes, or pressure Pa
    interval_start_s: float | None
    line: int


@dataclass(frozen=True)
class AdaptedRecording:
    recording: Recording
    contract: SensorContract
    events: tuple
    issues: tuple


class UnverifiedRecording(ValueError):
    def __init__(self,reasons):
        self.reasons=tuple(reasons)
        super().__init__('; '.join(self.reasons))


def adapt(recording,contract=None):
    """Create SI navigation events only under a file-bound verified contract.

    Missing vectors become invalid events; no fill or substituted values. Reset,
    wrap, fractional time, out-of-order unique conversions and conflicting ID
    reuse refuse adaptation. Exact retransmissions are nonfresh events. Separate
    verified reset epochs must be loaded independently. No automatic unwrapping.
    """
    if contract is None:raise UnverifiedRecording(historical_blockers(recording))
    if not isinstance(contract,SensorContract):raise TypeError('SensorContract required')
    if recording.sha256 != contract.dataset_sha256:raise UnverifiedRecording(['dataset_hash_mismatch'])
    if recording.malformed_lines:raise UnverifiedRecording(['malformed_CSV_lines:'+repr(recording.malformed_lines)])
    if not recording.rows:raise UnverifiedRecording(['empty_recording'])
    required={contract.imu_counter,contract.imu_start,contract.imu_end,*contract.accel_fields,*contract.gyro_fields,
              *(key for key,_ in contract.status_requirements)}
    for spec in (contract.magnetic,contract.pressure):
        if spec:required.update(spec[:-2])
    if not required <= set(recording.header):
        raise UnverifiedRecording(['missing_verified_columns:'+','.join(sorted(required-set(recording.header)))])
    factor=FACTORS[contract.time_unit];events=[];issues=[];seen={};last_time={};last_counter={}
    for line,row in enumerate(recording.rows,2):
        status_ok=all(integer(row[k])==v for k,v in contract.status_requirements)
        specs=[('imu',(contract.imu_counter,contract.imu_end))]
        if contract.magnetic:specs.append(('magnetic',contract.magnetic))
        if contract.pressure:specs.append(('pressure',contract.pressure))
        for kind,spec in specs:
            if not row[spec[0]].strip():
                issues.append((line,kind,'missing_conversion_id'));continue
            counter=integer(row[spec[0]]);ticks=integer(row[spec[1]])
            if counter<0 or ticks<0:raise UnverifiedRecording([f'negative_counter_or_time_line:{line}'])
            timestamp=ticks*factor;start=None;value=None;reason='' if status_ok else 'calibration_or_health_failure'
            if kind in last_counter and counter>last_counter[kind]+1:
                issues.append((line,kind,'conversion_counter_gap:'+str(counter-last_counter[kind]-1)))
            if kind=='imu':
                start_ticks=integer(row[contract.imu_start]);start=start_ticks*factor
                if start_ticks<0 or not 0<timestamp-start<=contract.maximum_interval_s:
                    reason='invalid_or_excessive_IMU_interval'
                keys=contract.accel_fields+contract.gyro_fields
            elif kind=='magnetic':keys=spec[2:5]
            else:keys=(spec[2],)
            try:
                raw=np.array([float(row[k]) for k in keys])
            except (ValueError,TypeError):
                raw=np.full(len(keys),np.nan)
            if not np.all(np.isfinite(raw)):reason=reason or 'missing_or_nonfinite_measurement'
            if not reason:
                if kind=='imu':
                    c=contract.sensor_to_body
                    value=ImuSample(c@convert(raw[:3],contract.accel_unit,'m/s^2'),
                                    c@convert(raw[3:],contract.gyro_unit,'rad/s'))
                elif kind=='magnetic':
                    value=convert(raw,spec[-2],'T');value.setflags(write=False)
                else:
                    value=float(convert(raw[0],spec[-2],'Pa'))
                    if value<=0:reason='nonpositive_pressure';value=None
            # Compare original token payload, including time/interval/status.
            payload=(ticks,start,tuple(row[k] for k in keys),status_ok,reason)
            identity=(kind,counter);fresh=identity not in seen
            if not fresh and seen[identity]!=payload:
                raise UnverifiedRecording([f'conflicting_conversion_id_line:{line}:{kind}'])
            if fresh:
                if kind in last_time and (timestamp<=last_time[kind] or counter<=last_counter[kind]):
                    raise UnverifiedRecording([f'nonmonotonic_conversion_line:{line}:{kind}'])
                last_time[kind]=timestamp;last_counter[kind]=counter;seen[identity]=payload
            acquisition=Acquisition('recorded:'+recording.sha256+':'+kind,contract.epoch,str(counter),timestamp,
                fresh,not bool(reason),reason)
            events.append(SensorEvent(kind,acquisition,value,start,line))
            if reason:issues.append((line,kind,reason))
    # Offline chronological scheduling uses acquisition time, never receipt order.
    # Original within-sensor order was checked BEFORE sorting.
    events.sort(key=lambda e:(e.acquisition.timestamp_s,{'imu':0,'magnetic':1,'pressure':2}[e.kind],e.line))
    return AdaptedRecording(recording,contract,tuple(events),tuple(issues))
