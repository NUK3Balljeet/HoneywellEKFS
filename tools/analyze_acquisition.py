"""Timing/readiness/error diagnostics, never a calibrated timestamp estimator."""
import argparse,csv,json
from pathlib import Path
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav.acquisition_logger import digest

def analyze(capture):
    root=Path(capture);manifest=json.loads((root/'manifest.json').read_text())
    for name,expected in manifest['files'].items():
        if digest(root/name)!=expected:raise ValueError('capture hash mismatch')
    with (root/'telemetry.csv').open(newline='') as stream:rows=list(csv.DictReader(stream))
    def stats(values):
        a=np.array(values,float)
        return None if not len(a) else dict(n=len(a),minimum=float(min(a)),median=float(np.median(a)),maximum=float(max(a)),mean=float(np.mean(a)))
    result={}
    for boot in sorted({r['boot'] for r in rows}):
        group=[r for r in rows if r['boot']==boot];t=np.array([int(r['device_us']) for r in group])
        fresh=[r for r in group if r['dps_new']=='1']
        result[boot]=dict(rows=len(group),MCU_poll_intervals_us=stats(np.diff(t)),
            BNO_read_brackets_us=stats([int(r['bno_end_us'])-int(r['bno_start_us']) for r in group]),
            commanded_pressure_bounds_us=stats([int(r['p_ready_us'])-int(r['p_cmd_us']) for r in fresh]),
            temperature_to_pressure_observation_separation_us=stats([int(r['p_ready_us'])-int(r['t_ready_us']) for r in fresh]),
            completed_DPS_conversions=len(fresh),DPS_cached_or_missing=len(group)-len(fresh),
            max_reported_counters={k:max(int(r[k]) for r in group) for k in ('io_errors','read_failures','timeouts','late_polls')},
            BNO_physical_freshness_verified=False,physical_cross_sensor_synchronization_verified=False)
    return dict(boots=result,transport_counts=manifest['counts'],navigation_admitted=False,
        limitation='MCU poll/read/command observations only; no conversion timestamp, noise density, clock drift or physical loss count inferred')

def main():
    p=argparse.ArgumentParser();p.add_argument('capture');p.add_argument('--output',required=True);args=p.parse_args()
    result=analyze(args.capture)
    with Path(args.output).open('x') as f:json.dump(result,f,indent=2)
    print(json.dumps(result,indent=2))

if __name__=='__main__':main()
