"""Lossless HWA1 recorder: raw bytes first, receipts separate, no admission."""
import csv
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import time
import uuid
from .acquisition_protocol import DATA_FIELDS,parse,SequenceTracker

DERIVED=('ax','ay','az','gx','gy','gz','mx','my','mz','bno_temperature_c',
    'cal_sys','cal_gyro','cal_accel','cal_mag','imu_counter','imu_start_us','imu_end_us',
    'mag_counter','mag_us','pressure_counter','pressure_us')
COLUMNS=('session_uuid','boot','segment','seq','device_us','host_received_utc','host_monotonic_ns',
         'raw_end_offset','flags','metadata_complete')+DATA_FIELDS+DERIVED

def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

class Recorder:
    """consume accepts real receipt stamps or explicit simulation stamps.

    Receipt stamp of a packet is the chunk completing its newline, not sensing
    time. Every byte, including corrupt/partial/oversized frames, is retained.
    """
    def __init__(self,output,*,asset_description,session_uuid=None):
        if not asset_description.strip():raise ValueError('physical asset description or UNVERIFIED required')
        self.output=Path(output);self.output.mkdir(parents=True,exist_ok=False)
        self.session=session_uuid or str(uuid.uuid4());self.asset=asset_description
        self.raw=(self.output/'telemetry.bin').open('xb');self.receipts=(self.output/'receipts.jsonl').open('x')
        self.events=(self.output/'events.jsonl').open('x');self.csvfile=(self.output/'telemetry.csv').open('x',newline='')
        self.writer=csv.DictWriter(self.csvfile,fieldnames=COLUMNS,lineterminator='\n');self.writer.writeheader()
        self.tracker=SequenceTracker();self.buffer=bytearray();self.offset=0;self.oversized=False
        self.metadata={};self.counts=dict(bytes=0,accepted_packets=0,data_rows=0,corrupt_packets=0,repeated_packets=0)
        self.closed=False

    def consume(self,chunk,*,host_utc=None,host_monotonic_ns=None):
        if self.closed:raise ValueError('recorder closed')
        if not isinstance(chunk,bytes):raise TypeError('raw bytes required')
        host_utc=host_utc or datetime.now(timezone.utc).isoformat()
        host_monotonic_ns=time.monotonic_ns() if host_monotonic_ns is None else host_monotonic_ns
        start=self.offset;self.raw.write(chunk);self.raw.flush();self.offset+=len(chunk);self.counts['bytes']+=len(chunk)
        self.receipts.write(json.dumps(dict(offset=start,length=len(chunk),host_received_utc=host_utc,
            host_monotonic_ns=host_monotonic_ns),sort_keys=True)+'\n')
        self.receipts.flush()
        for index,byte in enumerate(chunk):
            if not self.oversized:self.buffer.append(byte)
            if len(self.buffer)>2048:self.oversized=True;self.buffer.clear()
            if byte!=10:continue
            end=start+index+1
            try:
                if self.oversized:raise ValueError('oversized frame retained in raw')
                p=parse(bytes(self.buffer));segment,flags,accept=self.tracker.check(p)
                if not accept:self.counts['repeated_packets']+=1
                else:
                    self.counts['accepted_packets']+=1
                    context=self.metadata.setdefault(str(p.boot),{})
                    if p.kind=='M':
                        key,value=p.tokens
                        if key in context and context[key]!=value:raise ValueError('metadata changed within boot')
                        context[key]=value
                    else:
                        f=p.fields;complete=all(k in context for k in ('firmware','build','board_profile','time_semantics','bno_freshness','metadata_end'))
                        if not complete:flags.append('missing_boot_metadata')
                        if f['bno_ok']=='0':flags.append('BNO_read_failed')
                        if f['dps_enabled']=='0':flags.append('DPS_disabled_or_failed')
                        if f['dps_new']=='0':flags.append('DPS_cached_or_not_available')
                        flags.append('BNO_freshness_unknown');derived={k:'' for k in DERIVED}
                        if f['bno_ok']=='1':
                            for name in ('ax','ay','az'):derived[name]=format(int(f[name+'_count'])/100,'.17g')
                            for name in ('gx','gy','gz','mx','my','mz'):derived[name]=format(int(f[name+'_count'])/16,'.17g')
                            temp=int(f['bno_temp_raw']);derived['bno_temperature_c']=str(temp if temp<128 else temp-256)
                            c=int(f['calibration'])
                            for name,shift in [('cal_sys',6),('cal_gyro',4),('cal_accel',2),('cal_mag',0)]:derived[name]=str((c>>shift)&3)
                            if c!=255:flags.append('calibration_not_all_3_not_a_validity_certificate_in_AMG')
                            if (f['unit_sel'],f['mode'],f['axis_map'],f['axis_sign'])!=('0','7','36','0'):
                                flags.append('configuration_readback_mismatch')
                                for name in ('ax','ay','az','gx','gy','gz','mx','my','mz','bno_temperature_c'):derived[name]=''
                        self.writer.writerow(dict(session_uuid=self.session,boot=p.boot,segment=segment,seq=p.sequence,device_us=p.device_us,
                            host_received_utc=host_utc,host_monotonic_ns=host_monotonic_ns,raw_end_offset=end,
                            flags=';'.join(flags),metadata_complete=int(complete),**f,**derived))
                        self.counts['data_rows']+=1
                self.events.write(json.dumps(dict(raw_end_offset=end,boot=p.boot,seq=p.sequence,flags=flags,accepted=accept),sort_keys=True)+'\n')
            except ValueError as exc:
                self.counts['corrupt_packets']+=1
                self.events.write(json.dumps(dict(raw_end_offset=end,error=str(exc)),sort_keys=True)+'\n')
            self.buffer.clear();self.oversized=False

    def close(self):
        if self.closed:return
        if self.buffer or self.oversized:
            self.events.write(json.dumps(dict(raw_end_offset=self.offset,error='incomplete_tail_retained'))+'\n')
        for stream in (self.raw,self.receipts,self.events,self.csvfile):stream.close()
        manifest=dict(protocol='HWA1',session_uuid=self.session,operator_asset_description=self.asset,
            boot_metadata=self.metadata,counts=self.counts,physical_verification_performed=False,
            navigation_admitted=False,missing_evidence=['physical identity/mounting/calibration verification',
                'BNO per-sensor conversion freshness','physical acquisition epoch/interval and cross-sensor timing',
                'independent rest and noise/prior/reference evidence'],
            files={p.name:digest(p) for p in self.output.iterdir() if p.is_file()})
        (self.output/'manifest.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
        self.closed=True

    def __enter__(self):return self
    def __exit__(self,*args):self.close()

def reexport(capture,output):
    """Recreate exactly the original CSV using saved bytes AND receipt stamps."""
    capture=Path(capture);manifest=json.loads((capture/'manifest.json').read_text())
    for name,expected in manifest['files'].items():
        if digest(capture/name)!=expected:raise ValueError('capture hash mismatch:'+name)
    raw_path=capture/'telemetry.bin';offset=0
    with Recorder(output,asset_description=manifest['operator_asset_description'],session_uuid=manifest['session_uuid']) as recorder:
        with raw_path.open('rb') as raw,(capture/'receipts.jsonl').open() as receipts:
            for line in receipts:
                receipt=json.loads(line)
                if receipt['offset']!=offset:raise ValueError('receipt byte offsets not contiguous')
                size=receipt['length'];chunk=raw.read(size)
                if len(chunk)!=size:raise ValueError('receipt extends beyond raw file')
                recorder.consume(chunk,host_utc=receipt['host_received_utc'],host_monotonic_ns=receipt['host_monotonic_ns']);offset+=size
        if offset!=raw_path.stat().st_size:raise ValueError('missing raw receipt coverage')
