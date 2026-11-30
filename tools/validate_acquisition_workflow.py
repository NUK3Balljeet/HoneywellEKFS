"""Persist synthetic protocol/failure/reexport/calibration workflow evidence."""
import argparse,json
from pathlib import Path
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT/'tests'));sys.path.insert(0,str(ROOT/'tools'))
from test_hardware_acquisition import data_packet,metadata
from honeywell_nav.acquisition_logger import Recorder,reexport,digest
from honeywell_nav.acquisition_protocol import DATA_FIELDS
from honeywell_nav.sensor_calibration import magnetic_ellipsoid,affine_accelerometer
from analyze_acquisition import analyze
from calibrate_acquisition import serializable

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',default='docs/stage81_workflow');a=p.parse_args();out=Path(a.output);out.mkdir(parents=True,exist_ok=False)
    raw=metadata();seq=6
    for i in range(100):
        tick=50000*(i+1)
        packet=data_packet(seq=seq,tick=tick,dps_id=i//2+1,dps_new=int(i%2==0));seq+=1
        if i==20:continue # known missing transport message
        if i==40:raw+=packet.replace(b'980',b'981') # intentionally CRC-invalid bytes
        raw+=packet
        if i==60:raw+=packet # exact retransmission, not another CSV sample
    raw+=b'incomplete_tail'
    with Recorder(out/'capture',asset_description='SYNTHETIC simulated responses; no hardware',session_uuid='SYNTHETIC_STAGE81') as recorder:
        for index in range(0,len(raw),137):
            recorder.consume(raw[index:index+137],host_utc='2026-11-15T00:00:00+00:00',host_monotonic_ns=index+1)
    reexport(out/'capture',out/'reexport')
    diagnostics=analyze(out/'capture')
    rng=np.random.default_rng(8110);force=np.vstack((np.eye(3),-np.eye(3)))*9.8
    distortion=np.diag([1.02,.99,1.01]);bias=np.array([.1,-.05,.02])
    hold=rng.normal(size=(20,3));hold*=9.8/np.linalg.norm(hold,axis=1)[:,None]
    accel=affine_accelerometer(force@distortion.T+bias,force,sigma_mps2=.01,provenance='SYNTHETIC known reference forces',holdout_measured_mps2=hold@distortion.T+bias,holdout_known_mps2=hold)
    field=rng.normal(size=(200,3));field*=50e-6/np.linalg.norm(field,axis=1)[:,None]
    soft_distortion=np.array([[1.2,.05,0],[.05,.9,.02],[0,.02,1.1]]);hard=np.array([8,-4,3])*1e-6
    z=field@soft_distortion.T+hard
    mag=magnetic_ellipsoid(z[:150],field_norm_t=50e-6,sigma_t=.1e-6,holdout_sensor_t=z[150:],provenance='SYNTHETIC independent field norm and orientations')
    summary=dict(scenario_kind='synthetic_serial_and_sensor_responses',raw_bytes_preserved=(out/'capture/telemetry.bin').read_bytes()==raw,
        CSV_reexport_byte_identical=digest(out/'capture/telemetry.csv')==digest(out/'reexport/telemetry.csv'),
        diagnostics=diagnostics,accelerometer=serializable(accel),magnetometer=serializable(mag),
        physical_device_connected=False,firmware_uploaded=False,navigation_admitted=False)
    (out/'protocol_fields.json').write_text(json.dumps(dict(version='HWA1',D_fields=['HWA1','D','boot','seq','device_us',*DATA_FIELDS],
        M_fields=['HWA1','M','boot','seq','device_us','key','value'],crc='CRC16-CCITT-FALSE init FFFF poly1021 over ASCII before star'),indent=2))
    with (out/'summary.json').open('x') as stream:json.dump(summary,stream,indent=2,allow_nan=False)
    if not summary['raw_bytes_preserved'] or not summary['CSV_reexport_byte_identical']:raise RuntimeError('workflow validation failed')
    print('Synthetic workflow verified:',summary['raw_bytes_preserved'],summary['CSV_reexport_byte_identical'],diagnostics['transport_counts'])

if __name__=='__main__':main()
