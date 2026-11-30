"""Explicit HWA2 adapter/recorder. Observation bounds are never conversion epochs.

No changes to HWA1, SensorContract, calibration promotion, or ES-EKF.
"""
import binascii
import csv
import hashlib
from dataclasses import dataclass
from datetime import datetime,timezone
import json
from pathlib import Path
import time
import uuid
from .acquisition_protocol import uint,signed,SequenceTracker
from .acquisition_logger import digest

FIELDS=tuple(('poll_id,bno_start_us,acc_read_us,mag_offset_us,mag_read_us,gyro_offset_us,gyro_read_us,bno_mask,'
 'ax_count,ay_count,az_count,mx_count,my_count,mz_count,gx_count,gy_count,gz_count,'
 'health_us,health_ok,bno_temp_raw,calibration,self_test,clock_status,sys_status,sys_error,unit_sel,mode,power_mode,sys_trigger,temp_source,axis_map,axis_sign,'
 'dps_enabled,dps_state,dps_status,dps_new,dps_id,raw_temperature,raw_pressure,temperature_c,pressure_pa,'
 't_cmd_us,t_ready_us,p_cmd_us,p_ready_us,io_errors,read_failures,timeouts,missed_polls,tx_drops,tx_overflows,health_deferrals').split(','))
HEALTH=FIELDS[19:32];COUNTS=FIELDS[8:17];FLOATS={'temperature_c','pressure_pa'}
OPTIONAL=set(HEALTH)|set(COUNTS)|{'raw_temperature','raw_pressure'}|FLOATS
PHYSICAL=('imu_counter','imu_start_us','imu_end_us','mag_counter','mag_us','pressure_counter','pressure_us')


def startup_complete(metadata):
    required={'firmware','build','boot_identity','time_semantics','bno_freshness','units','poll_us','health_us','wire_timeout_us','baud','reset_flags','acc_cfg','mag_cfg','gyro_cfg0','gyro_cfg1','requested_bno_mode','dps_id','dps_temp_source','dps_os','bno_init_ok','dps_init_ok','metadata_end'}
    if metadata.get('bno_init_ok')=='1':required.update('bno_id_'+str(i) for i in range(7));required.update('bno_offset_'+str(i) for i in range(22))
    if metadata.get('dps_init_ok')=='1':required.update('dps_coef_'+str(i) for i in range(18))
    return required<=metadata.keys() and metadata.get('metadata_end')=='1'


@dataclass(frozen=True)
class Packet2:
    kind:str
    boot:int
    sequence:int
    device_us:int
    tokens:tuple
    payload:bytes
    @property
    def fields(self):return dict(zip(FIELDS,self.tokens)) if self.kind=='D' else {self.tokens[0]:self.tokens[1]}


def frame(kind,boot,sequence,device_us,tokens):
    body=','.join(map(str,['HWA2',kind,boot,sequence,device_us,*tokens])).encode('ascii')
    return body+b'*'+f'{binascii.crc_hqx(body,0xFFFF):04X}'.encode()+b'\n'


def parse(raw):
    if len(raw)>512 or not raw.endswith(b'\n'):raise ValueError('HWA2 incomplete/oversized frame')
    body,sep,crc=raw.rstrip(b'\r\n').rpartition(b'*')
    if not sep or len(crc)!=4 or int(crc,16)!=binascii.crc_hqx(body,0xFFFF):raise ValueError('HWA2 CRC failure')
    parts=body.decode('ascii').split(',')
    if len(parts)<7 or parts[0]!='HWA2' or parts[1] not in ('M','D'):raise ValueError('HWA2 version/type mismatch')
    p=Packet2(parts[1],uint(parts[2],32),uint(parts[3],32),uint(parts[4]),tuple(parts[5:]),body)
    if p.kind=='M':
        if len(p.tokens)!=2 or not all(p.tokens):raise ValueError('Invalid HWA2 metadata')
        return p
    if len(p.tokens)!=len(FIELDS):raise ValueError('HWA2 field count')
    f=p.fields
    for k,v in f.items():
        if v=='NA':
            if k not in OPTIONAL:raise ValueError('Missing required observation/status')
        elif k in FLOATS:
            from decimal import Decimal
            if not Decimal(v).is_finite():raise ValueError('Nonfinite sensor value')
        elif k in COUNTS or k in ('raw_temperature','raw_pressure'):signed(v)
        else:uint(v)
    if any(f[k] not in ('0','1') for k in ['health_ok','dps_enabled','dps_new']):raise ValueError('Invalid status bit')
    mask=int(f['bno_mask'])
    if not 0<=mask<=7:raise ValueError('Invalid BNO mask')
    for group in range(3):
        for k in COUNTS[group*3:group*3+3]:
            if mask&(1<<group):
                if f[k]=='NA' or not -32768<=int(f[k])<=32767:raise ValueError('Missing/invalid successful vector')
            elif f[k]!='NA':raise ValueError('Failed vector must not carry stale counts')
    begin=int(f['bno_start_us']);a=int(f['acc_read_us']);m=int(f['mag_offset_us']);md=int(f['mag_read_us']);g=int(f['gyro_offset_us']);gd=int(f['gyro_read_us'])
    if not begin<=begin+a<=begin+m<=begin+m+md<=begin+g<=begin+g+gd<=p.device_us:raise ValueError('Invalid sequential read-observation brackets')
    if int(f['health_us'])>p.device_us:raise ValueError('Health timestamp after packet')
    if f['health_ok']=='1' and any(f[k]=='NA' for k in HEALTH):raise ValueError('Missing valid health fields')
    if f['health_ok']=='1' and any(not 0<=int(f[k])<=255 for k in HEALTH):raise ValueError('Health register byte overflow')
    if f['health_ok']=='0' and any(f[k]!='NA' for k in HEALTH):raise ValueError('Invalid health must be NA')
    if f['dps_new']=='1':
        if f['dps_enabled']!='1' or int(f['dps_id'])==0 or any(f[k]=='NA' for k in ['raw_temperature','raw_pressure',*FLOATS]):raise ValueError('Invalid new DPS pair')
        times=[int(f[k]) for k in ['t_cmd_us','t_ready_us','p_cmd_us','p_ready_us']]
        if not 0<times[0]<times[1]<=times[2]<times[3]<=p.device_us:raise ValueError('DPS command/ready bounds invalid')
        if int(f['dps_state'])!=0 or not int(f['dps_status'])&0x10 or float(f['pressure_pa'])<=0:raise ValueError('DPS completion evidence missing')
    return p


class PressureTracker:
    def __init__(self):self.last=None
    def check(self,f):
        ident=int(f['dps_id']);flags=[];candidate=False
        values=tuple(f[k] for k in ['raw_temperature','raw_pressure','temperature_c','pressure_pa','t_cmd_us','t_ready_us','p_cmd_us','p_ready_us'])
        if self.last:
            previous,old=self.last
            if ident<previous:raise ValueError('DPS counter reset/conflict')
            if ident==previous and values!=old:raise ValueError('Cached DPS values/bounds changed')
            if ident==previous and f['dps_new']=='1':raise ValueError('Repeated DPS completion')
            if ident>previous+1:flags.append('DPS_pair_gap:'+str(ident-previous-1))
        if ident and (self.last is None or ident>self.last[0]):
            if f['dps_new']=='1':candidate=True
            else:flags.append('unobserved_DPS_completion')
        self.last=(ident,values)
        return flags,candidate


class Recorder2:
    """Synchronous raw-first logger: no GUI queue, no admission or SI calibration."""
    def __init__(self,output,asset='UNVERIFIED',session=None):
        self.output=Path(output);self.output.mkdir(parents=True,exist_ok=False)
        self.session=session or str(uuid.uuid4());self.asset=asset;self.buffer=bytearray();self.oversized=False;self.offset=0
        self.raw=(self.output/'telemetry.bin').open('wb');self.receipts=(self.output/'receipts.jsonl').open('w',encoding='utf-8');self.events=(self.output/'events.jsonl').open('w',encoding='utf-8')
        self.csvfile=(self.output/'telemetry.csv').open('w',newline='',encoding='utf-8')
        self.writer=csv.DictWriter(self.csvfile,fieldnames=('session_uuid','boot','segment','seq','device_us','host_received_utc','host_monotonic_ns','raw_end_offset','metadata_complete','pressure_candidate_new','flags')+FIELDS+PHYSICAL)
        self.writer.writeheader();self.sequence=SequenceTracker();self.pressure=PressureTracker();self.metadata={};self.counts=dict(bytes=0,data_rows=0,corrupt_or_semantic_errors=0,repeated_messages=0,host_exceptions=0)
        self.closed=False;self.epoch_fault=False;self.previous_vectors={}
    def consume(self,chunk,host_utc=None,host_monotonic_ns=None):
        host_utc=host_utc or datetime.now(timezone.utc).isoformat();host_monotonic_ns=time.monotonic_ns() if host_monotonic_ns is None else host_monotonic_ns
        start=self.offset;self.raw.write(chunk);self.raw.flush();self.offset+=len(chunk);self.counts['bytes']+=len(chunk)
        self.receipts.write(json.dumps(dict(offset=start,length=len(chunk),host_received_utc=host_utc,host_monotonic_ns=host_monotonic_ns))+'\n');self.receipts.flush()
        for i,byte in enumerate(chunk):
            if len(self.buffer)<512:self.buffer.append(byte)
            else:self.oversized=True
            if byte!=10:continue
            end=start+i+1
            try:
                if self.oversized:raise ValueError('oversized retained raw frame')
                p=parse(bytes(self.buffer))
                if self.epoch_fault:raise ValueError('epoch_locked_after_reset_or_identity_conflict')
                try:segment,flags,accept=self.sequence.check(p)
                except ValueError:
                    self.epoch_fault=True;raise
                if not accept:self.counts['repeated_messages']+=1
                elif p.kind=='M':self.metadata.update(p.fields)
                else:
                    f=p.fields
                    try:extra,candidate=self.pressure.check(f)
                    except ValueError:
                        self.epoch_fault=True;raise
                    flags+=extra
                    flags+=['BNO_conversion_freshness_unknown','physical_epochs_missing','nonpersistent_boot_identity']
                    complete=startup_complete(self.metadata)
                    if not complete:flags.append('startup_metadata_incomplete')
                    if self.metadata.get('bno_init_ok')=='0' or self.metadata.get('dps_init_ok')=='0':flags.append('sensor_initialization_failed')
                    if f['bno_mask']!='7':flags.append('BNO_read_dropout')
                    for group,label in enumerate(['accel','mag','gyro']):
                        key='numerically_repeated_'+label+'_vectors'
                        self.counts.setdefault(key,0)
                        values=tuple(f[k] for k in COUNTS[group*3:group*3+3]) if int(f['bno_mask'])&(1<<group) else None
                        if values is not None and self.previous_vectors.get(label)==values:
                            self.counts[key]+=1;flags.append(label+'_vector_numerically_repeated_freshness_UNKNOWN')
                        self.previous_vectors[label]=values
                    if f['health_ok']!='1' or p.device_us-int(f['health_us'])>2000000:flags.append('health_invalid_or_stale')
                    if f['health_ok']=='1' and (f['mode'],f['unit_sel'],f['axis_map'],f['axis_sign'])!=('7','0','36','0'):flags.append('configuration_mismatch')
                    if f['health_ok']=='1' and (f['self_test']!='15' or f['sys_error']!='0'):flags.append('health_fault')
                    if f['health_ok']=='1' and f['mode']=='7' and f['sys_status']!='6':flags.append('unexpected_AMG_system_status')
                    if not candidate:flags.append('no_new_pressure_candidate')
                    self.writer.writerow(dict(session_uuid=self.session,boot=p.boot,segment=segment,seq=p.sequence,device_us=p.device_us,host_received_utc=host_utc,host_monotonic_ns=host_monotonic_ns,raw_end_offset=end,metadata_complete=int(complete),pressure_candidate_new=int(candidate),flags=';'.join(flags),**f,**dict.fromkeys(PHYSICAL,'')))
                    self.counts['data_rows']+=1
                self.events.write(json.dumps(dict(raw_end_offset=end,seq=p.sequence,flags=flags,accepted=accept))+'\n')
            except (ValueError,UnicodeError,ArithmeticError) as exc:
                self.counts['corrupt_or_semantic_errors']+=1;self.events.write(json.dumps(dict(raw_end_offset=end,error=str(exc)))+'\n')
            self.buffer.clear();self.oversized=False
    def close(self):
        if self.closed:return
        if self.buffer or self.oversized:self.events.write(json.dumps(dict(error='incomplete_tail_retained',raw_end_offset=self.offset))+'\n')
        for f in [self.raw,self.receipts,self.events,self.csvfile]:f.close()
        manifest=dict(protocol='HWA2',logger_version='8.6.0-draft',logger_source_sha256=digest(Path(__file__)),field_schema_sha256=hashlib.sha256(','.join(FIELDS).encode()).hexdigest(),session_uuid=self.session,operator_asset_description=self.asset,metadata=self.metadata,counts=self.counts,epoch_locked=self.epoch_fault,navigation_admitted=False,physical_verification_performed=False,boot_identity='nonpersistent; reset/reuse latches epoch refusal until a new explicitly established capture',queue='no host application queue; OS/USB overruns still require sequence/raw evidence',files={p.name:digest(p) for p in self.output.iterdir() if p.is_file()})
        (self.output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');self.closed=True
    def report_host_exception(self,message):
        self.counts['host_exceptions']+=1
        self.events.write(json.dumps(dict(raw_end_offset=self.offset,host_exception=True,error=message))+'\n')
    def __enter__(self):return self
    def __exit__(self,kind,value,trace):
        if kind is not None:self.report_host_exception(kind.__name__+': '+str(value))
        self.close()


def reexport(capture,output):
    capture=Path(capture);m=json.loads((capture/'manifest.json').read_text())
    if m['protocol']!='HWA2':raise ValueError('Explicit HWA2 capture required')
    if m.get('logger_source_sha256')!=digest(Path(__file__)):raise ValueError('Restore exact versioned HWA2 logger before reproducible re-export')
    for name,expected in m['files'].items():
        if digest(capture/name)!=expected:raise ValueError('Capture hash changed')
    with Recorder2(output,m['operator_asset_description'],m['session_uuid']) as r:
        with (capture/'telemetry.bin').open('rb') as raw,(capture/'receipts.jsonl').open() as receipts:
            offset=0
            for line in receipts:
                receipt=json.loads(line)
                if receipt['offset']!=offset:raise ValueError('Receipt offset mismatch')
                data=raw.read(receipt['length']);offset+=len(data)
                if len(data)!=receipt['length']:raise ValueError('Truncated raw capture')
                r.consume(data,receipt['host_received_utc'],receipt['host_monotonic_ns'])
            if raw.read():raise ValueError('Raw bytes without receipt')
        with (capture/'events.jsonl').open() as events:
            for line in events:
                event=json.loads(line)
                if event.get('host_exception'):
                    if event['raw_end_offset']!=r.offset:raise ValueError('Unexpected nonterminal host exception')
                    r.report_host_exception(event['error'])
