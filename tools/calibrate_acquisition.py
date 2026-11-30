"""Run explicit calibration requests against hash-bound CSV selections.

No automatic interval classification, unit inference, or hardware certification.
See HARDWARE_ACQUISITION.md; every CSV selection needs unit-verification evidence.
"""
import argparse,csv,json
from pathlib import Path
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav import sensor_calibration as calibration
from honeywell_nav.recorded_sensors import convert
from honeywell_nav.acquisition_logger import digest
from honeywell_nav.acquisition_admission import promote_capture

def resolve(value,base):
    if isinstance(value,dict) and 'csv' in value:
        path=base/value['csv']
        if digest(path)!=value['sha256']:raise ValueError('calibration input hash mismatch')
        if not value.get('unit_verification','').strip():raise ValueError('verified source-unit evidence required')
        with path.open(newline='') as stream:rows=list(csv.DictReader(stream))
        selected=[rows[i-2] for i in value['physical_lines'] if 2<=i<=len(rows)+1]
        if len(selected)!=len(value['physical_lines']):raise ValueError('invalid CSV line selection')
        if len({r.get('boot','') for r in selected})>1:raise ValueError('do not merge reset epochs')
        array=np.array([[float(r[k]) for k in value['columns']] for r in selected])
        unit,target=value['unit'],value['target_unit']
        array=array if unit==target and unit in ('C','1') else convert(array,unit,target)
        return array[:,0] if value.get('scalar') else array
    if isinstance(value,dict):return {k:resolve(v,base) for k,v in value.items()}
    if isinstance(value,list):return [resolve(v,base) for v in value]
    return value

def serializable(value):
    if isinstance(value,np.ndarray):return value.tolist()
    if isinstance(value,(np.bool_,np.integer,np.floating)):return value.item()
    if isinstance(value,dict):return {k:serializable(v) for k,v in value.items()}
    if isinstance(value,(tuple,list)):return [serializable(v) for v in value]
    return value

def main():
    p=argparse.ArgumentParser();p.add_argument('request');p.add_argument('--output',required=True);args=p.parse_args();path=Path(args.request)
    request=json.loads(path.read_text());methods={name:getattr(calibration,name) for name in (
        'characterize_gyro','affine_accelerometer','magnetic_ellipsoid','verify_mounting','pressure_characterization','temperature_model','allan_deviation')}
    result=methods[request['procedure']](**resolve(request['inputs'],path.parent));result['request_sha256']=digest(path)
    result['hardware_verification_performed_by_this_tool']=False
    with Path(args.output).open('x') as f:json.dump(serializable(result),f,indent=2,allow_nan=False)

if __name__=='__main__':main()
