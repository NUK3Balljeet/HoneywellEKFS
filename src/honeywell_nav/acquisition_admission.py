"""Explicit external-evidence bridge to Stage 8. Format alone never admits."""
import csv
from dataclasses import asdict
import json
from pathlib import Path
import numpy as np
from .acquisition_logger import digest
from .recorded_sensors import SensorContract,load_csv,adapt,integer

REQUIRED_EVIDENCE=('hardware_identity','units_and_scale','mounting','IMU_calibration','magnetic_calibration',
    'independent_rest','noise_characterization','magnetic_reference','pressure_reference','physical_timing_and_freshness')

def promote_capture(capture,evidence_path,output):
    """Copy real source values plus INDEPENDENT verified timing/identity table.

    This cannot create BNO conversion times from MCU read brackets. Every proof
    is a hash-bound external artifact; the operator remains responsible for its
    physical validity. No calibration numbers, references or priors are invented.
    """
    capture=Path(capture);proof_path=Path(evidence_path);proof=json.loads(proof_path.read_text());base=proof_path.parent
    manifest=json.loads((capture/'manifest.json').read_text())
    if digest(capture/'manifest.json')!=proof['capture_manifest_sha256']:raise ValueError('capture manifest binding mismatch')
    for name,expected in manifest['files'].items():
        if digest(capture/name)!=expected:raise ValueError('capture artifact changed:'+name)
    if manifest['counts']['corrupt_packets']:raise ValueError('corrupt capture requires separately verified segmentation, not automatic promotion')
    references={}
    for key in REQUIRED_EVIDENCE:
        record=proof['evidence'][key]
        if not record.get('verification','').strip():raise ValueError('missing physical verification:'+key)
        path=base/record['path']
        if digest(path)!=record['sha256']:raise ValueError('evidence hash mismatch:'+key)
        references[key]=key+':'+str(path.resolve())+':'+record['sha256']+':'+record['verification']
    calibration_path=base/proof['evidence']['IMU_calibration']['path']
    calibration=json.loads(calibration_path.read_text())
    if not calibration.get('uncertainty_handling','').strip():raise ValueError('shared calibration uncertainty treatment required')
    transforms={}
    for kind in ('accel','gyro'):
        record=calibration[kind];matrix=np.array(record['correction'],float);offset=np.array(record['offset'],float)
        if (matrix.shape!=(3,3) or offset.shape!=(3,) or not np.all(np.isfinite(matrix)) or
            not np.all(np.isfinite(offset)) or np.linalg.det(matrix)<=0 or np.linalg.cond(matrix)>100):
            raise ValueError('invalid independently verified IMU affine calibration')
        transforms[kind]=(matrix,offset)
    boot=str(integer(str(proof['boot'])));metadata=manifest['boot_metadata'][boot]
    if metadata['build']!=proof['firmware_build'] or metadata.get('metadata_end')!='1':raise ValueError('firmware metadata not bound')
    timing=base/proof['timing_csv']
    if digest(timing)!=proof['timing_sha256']:raise ValueError('independent timing table changed')
    with timing.open(newline='') as stream:timing_rows=list(csv.DictReader(stream))
    times={row['seq']:row for row in timing_rows}
    if len(times)!=len(timing_rows) or not times:raise ValueError('unique explicit packet/timing associations required')
    with (capture/'telemetry.csv').open(newline='') as stream:reader=csv.DictReader(stream);columns=reader.fieldnames;rows=list(reader)
    selected=[]
    for row in rows:
        if row['boot']!=boot or row['seq'] not in times:continue
        if (row['bno_ok'],row['mode'],row['unit_sel'],row['axis_map'],row['axis_sign'])!=('1','7','0','36','0') or row['metadata_complete']!='1':
            raise ValueError('unverified/failed BNO read or configuration')
        t=times[row['seq']]
        for key in ('imu_counter','imu_start_us','imu_end_us','mag_counter','mag_us','pressure_counter','pressure_us'):
            row[key]=t[key]
        if not 0<=integer(row['imu_start_us'])<integer(row['imu_end_us'])<=integer(row['bno_end_us']):raise ValueError('physical IMU interval inconsistent with observation bounds')
        if row['mag_counter'] and integer(row['mag_us'])>integer(row['bno_end_us']):raise ValueError('magnetic epoch after read')
        if row['pressure_counter']:
            if row['dps_new']!='1' or not integer(row['p_cmd_us'])<=integer(row['pressure_us'])<=integer(row['p_ready_us']):raise ValueError('pressure conversion lacks commanded ready bounds')
        # Calibration is explicit, hash-bound, and applied exactly once. Offsets
        # are in m/s² for accel, deg/s for gyro, in native sensor axes. Any
        # residual bias/calibration uncertainty belongs in the supplied seed or
        # a shared model, never repeatedly added as independent sensor noise.
        for kind,keys in [('accel',('ax','ay','az')),('gyro',('gx','gy','gz'))]:
            matrix,offset=transforms[kind];corrected=matrix@(np.array([float(row[k]) for k in keys])-offset)
            for key,value in zip(keys,corrected):row[key]=format(value,'.17g')
        selected.append(row)
    if len(selected)!=len(times):raise ValueError('timing table references missing or wrong-boot packets')
    out=Path(output);out.mkdir(parents=True,exist_ok=False);path=out/'verified.csv'
    with path.open('x',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=columns,lineterminator='\n');writer.writeheader();writer.writerows(selected)
    contract=SensorContract(digest(path),manifest['session_uuid']+':'+boot,metadata['firmware']+':'+metadata['build']+'; '+references['hardware_identity'],
        references['physical_timing_and_freshness'],'us','imu_counter','imu_start_us','imu_end_us',
        ('ax','ay','az'),('gx','gy','gz'),'m/s^2','deg/s','raw_specific_force',proof['sensor_to_body'],references['mounting'],
        references['physical_timing_and_freshness'],references['physical_timing_and_freshness'],
        references['IMU_calibration']+'; '+references['units_and_scale'],tuple(tuple(x) for x in proof['status_requirements']),proof['maximum_interval_s'],
        ('mag_counter','mag_us','mx','my','mz','uT',references['magnetic_calibration']+'; '+references['physical_timing_and_freshness']),
        ('pressure_counter','pressure_us','pressure_pa','Pa',references['pressure_reference']+'; '+references['physical_timing_and_freshness']))
    data=adapt(load_csv(path),contract) # Actual unchanged Stage 8 adapter validation.
    if any(e.kind=='imu' and e.acquisition.invalid_reason for e in data.events):raise ValueError('invalid IMU/status in proposed calibrated segment')
    encoded=asdict(contract);encoded['sensor_to_body']=contract.sensor_to_body.tolist()
    (out/'SensorContract.json').write_text(json.dumps(encoded,indent=2))
    (out/'provenance.json').write_text(json.dumps(dict(evidence_file_sha256=digest(proof_path),
        input_csv_sha256=manifest['files']['telemetry.csv'],timing_sha256=proof['timing_sha256'],
        independent_evidence=references,calibration_uncertainty_handling=calibration['uncertainty_handling'],EKF_initialized=False),indent=2))
    return path,contract
