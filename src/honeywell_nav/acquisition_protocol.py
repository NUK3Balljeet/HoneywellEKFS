"""HWA1 checked ASCII protocol. Poll identity is never conversion identity."""
import binascii
from dataclasses import dataclass
from decimal import Decimal,InvalidOperation

DATA_FIELDS=tuple(('bno_start_us,bno_end_us,bno_ok,ax_count,ay_count,az_count,mx_count,my_count,mz_count,'
    'gx_count,gy_count,gz_count,bno_temp_raw,calibration,self_test,int_status,clock_status,'
    'sys_status,sys_error,unit_sel,reserved_3c,mode,power_mode,sys_trigger,temp_source,axis_map,axis_sign,'
    'bno_freshness,dps_enabled,dps_state,dps_status,dps_new,dps_id,raw_temperature,raw_pressure,'
    'temperature_c,pressure_pa,t_cmd_us,t_ready_us,p_cmd_us,p_ready_us,io_errors,read_failures,timeouts,late_polls').split(','))
FLOAT_FIELDS={'temperature_c','pressure_pa'}
OPTIONAL=set(DATA_FIELDS[3:12])|set(DATA_FIELDS[12:27])|{'raw_temperature','raw_pressure','temperature_c','pressure_pa'}

def uint(token,bits=64):
    if not token.isascii() or not token.isdigit():raise ValueError('unsigned decimal integer required')
    value=int(token)
    if value>=2**bits:raise ValueError('integer overflow')
    return value

def signed(token):
    body=token[1:] if token.startswith('-') else token
    uint(body,32);value=int(token)
    if not -(2**31)<=value<2**31:raise ValueError('signed overflow')
    return value

@dataclass(frozen=True)
class Packet:
    kind:str
    boot:int
    sequence:int
    device_us:int
    tokens:tuple
    payload:bytes

    @property
    def fields(self):return dict(zip(DATA_FIELDS,self.tokens)) if self.kind=='D' else {self.tokens[0]:self.tokens[1]}

def frame(kind,boot,sequence,device_us,tokens):
    """Encoder used by tests/simulations; firmware implements the same CRC."""
    body=','.join(map(str,['HWA1',kind,boot,sequence,device_us,*tokens])).encode('ascii')
    return body+b'*'+f'{binascii.crc_hqx(body,0xFFFF):04X}'.encode()+b'\n'

def parse(raw):
    if len(raw)>2048 or not raw.endswith(b'\n'):raise ValueError('incomplete or oversized frame')
    body,sep,checksum=raw.rstrip(b'\r\n').rpartition(b'*')
    if not sep or len(checksum)!=4:raise ValueError('missing CRC16')
    try:expected=int(checksum,16)
    except ValueError as exc:raise ValueError('invalid CRC16') from exc
    if binascii.crc_hqx(body,0xFFFF)!=expected:raise ValueError('CRC mismatch')
    try:parts=body.decode('ascii').split(',')
    except UnicodeDecodeError as exc:raise ValueError('non-ASCII packet') from exc
    if len(parts)<7 or parts[0]!='HWA1' or parts[1] not in ('M','D'):raise ValueError('unknown protocol or type')
    kind=parts[1];boot=uint(parts[2],32);seq=uint(parts[3],32);ticks=uint(parts[4]);tokens=tuple(parts[5:])
    if kind=='M':
        if len(tokens)!=2 or not tokens[0] or not tokens[1] or any('*' in x for x in tokens):raise ValueError('invalid metadata')
    else:
        if len(tokens)!=len(DATA_FIELDS):raise ValueError('missing/extra sensor fields')
        for key,token in zip(DATA_FIELDS,tokens):
            if token=='NA':
                if key not in OPTIONAL:raise ValueError('missing required status/timing')
                continue
            if key in FLOAT_FIELDS:
                try:value=Decimal(token)
                except InvalidOperation as exc:raise ValueError('invalid sensor number') from exc
                if not value.is_finite():raise ValueError('nonfinite sensor number')
            else:signed(token) if key.endswith('_count') or key in ('bno_freshness','raw_temperature','raw_pressure') else uint(token)
        f=dict(zip(DATA_FIELDS,tokens))
        for key in ('bno_ok','dps_enabled','dps_new'):
            if f[key] not in ('0','1'):raise ValueError('invalid validity bit')
        if f['bno_freshness']!='-1':raise ValueError('this firmware profile has NO verified BNO freshness')
        if not int(f['bno_start_us'])<=int(f['bno_end_us'])<=ticks:raise ValueError('invalid MCU observation brackets')
        if f['bno_ok']=='1':
            if any(f[k]=='NA' for k in DATA_FIELDS[3:27]):raise ValueError('missing BNO fields on successful read')
            if any(not -32768<=int(f[k])<=32767 for k in DATA_FIELDS[3:12]):raise ValueError('BNO count overflow')
        if f['dps_new']=='1':
            if f['dps_enabled']!='1' or int(f['dps_id'])==0:raise ValueError('invalid DPS completion')
            if any(f[k]=='NA' for k in ('raw_temperature','raw_pressure','temperature_c','pressure_pa')):raise ValueError('missing DPS values')
            bounds=[int(f[k]) for k in ('t_cmd_us','t_ready_us','p_cmd_us','p_ready_us')]
            if not bounds[0]<=bounds[1]<=bounds[2]<=bounds[3]<=ticks or bounds[0]==bounds[1] or bounds[2]==bounds[3]:
                raise ValueError('invalid commanded conversion bounds')
            if not int(f['dps_status'])&0x10 or int(f['dps_state'])!=0:raise ValueError('pressure ready evidence absent')
            if Decimal(f['pressure_pa'])<=0:raise ValueError('nonpositive pressure')
    return Packet(kind,boot,seq,ticks,tokens,body)

class SequenceTracker:
    """Host epochs distinguish boot journal changes and ambiguous reused IDs."""
    def __init__(self):self.last=None;self.segment=-1;self.seen={};self.retired=set()
    def check(self,p):
        flags=[]
        if self.last is None or p.boot!=self.last.boot:
            if self.last:self.retired.add(self.last.boot);flags.append('boot_change')
            if p.boot in self.retired:raise ValueError('retired boot identity reused')
            self.segment+=1;self.seen={}
            if p.sequence!=0:flags.append('capture_started_mid_boot')
        elif p.sequence in self.seen:
            if self.seen[p.sequence]==p.payload:return self.segment,['repeated_message'],False
            # A restarted boot journal is not silently accepted as a new epoch.
            raise ValueError('conflicting_sequence_or_reused_boot_identity')
        if self.last and p.boot==self.last.boot:
            if p.sequence<=self.last.sequence or p.device_us<self.last.device_us:raise ValueError('nonmonotonic_sequence_or_reset')
            if p.sequence>self.last.sequence+1:flags.append('sequence_gap:'+str(p.sequence-self.last.sequence-1))
            if p.device_us>>32 != self.last.device_us>>32:flags.append('micros_rollover_extended_by_firmware')
        self.last=p;self.seen[p.sequence]=p.payload
        # Bound retention; old messages remain out-of-order errors, never fresh.
        if len(self.seen)>512:del self.seen[next(iter(self.seen))]
        return self.segment,flags,True

def decode_dps_coefficients(raw):
    """Independent host check of factory coefficient packing, not calibration."""
    if len(raw)!=18 or any(not 0<=int(x)<=255 for x in raw):raise ValueError('18 coefficient bytes required')
    p=list(map(int,raw))
    def sign(x,n):return x-(1<<n) if x&(1<<(n-1)) else x
    coeff=[sign(p[0]*16+(p[1]>>4),12),sign((p[1]&15)*256+p[2],12),
        sign(p[3]*4096+p[4]*16+(p[5]>>4),20),sign((p[5]&15)*65536+p[6]*256+p[7],20)]
    return tuple(coeff+[sign(p[i]*256+p[i+1],16) for i in range(8,18,2)])

def compensate_dps(raw_temperature,raw_pressure,coefficients):
    """DPS OS=8 polynomial in double precision; wire retains original counts."""
    if len(coefficients)!=9:raise ValueError('nine DPS coefficients required')
    for x in (raw_temperature,raw_pressure):
        if not -(1<<23)<=x<(1<<23):raise ValueError('24-bit signed raw value required')
    c0,c1,c00,c10,c01,c11,c20,c21,c30=coefficients
    t=raw_temperature/7864320.;p=raw_pressure/7864320.
    return c0/2+c1*t,c00+p*(c10+p*(c20+p*c30))+t*(c01+p*(c11+p*c21))
