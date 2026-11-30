"""Small-matrix CPU benchmark AFTER the matrix/tests finish. No acquisition I/O."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import platform
import sys
from time import perf_counter,perf_counter_ns
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav.simulation.config import Parameters
from honeywell_nav.simulation.truth import trajectory_inputs,synthetic_world
from honeywell_nav.simulation.experiment import run


def profile_orbits(path):
    """Separate on-demand orbit batch cost; not hidden behind precomputed lookup."""
    from honeywell_nav.orbits.tle import load_tles
    from honeywell_nav.orbits.time_frames import ArchivedTimeFrames,UtcEpoch
    from honeywell_nav.orbits.propagation import OrbitPropagator
    data=ROOT/'tests/data/orbits'
    with np.load(path/'november_geometry.npz',allow_pickle=False) as cache:ids=set(int(n) for n in cache['norad_ids'])
    records=[r for file in ['iridium_next.tle','orbcomm.tle'] for r in load_tles(data/file,source='original archived November benchmark') if r.norad_id in ids]
    frames=ArchivedTimeFrames(data/'finals2000A.all',data/'Leap_Second.dat',allow_predictive_eop=True,provenance='explicit offline compute benchmark')
    service=OrbitPropagator(frames,maximum_tle_age_days=3)
    cold=[];warm=[]
    for i in range(12):
        epoch=frames.shift_utc(UtcEpoch('2026-11-14T12:00:00Z'),float(i))
        start=perf_counter_ns();service.propagate_many(records,epoch);cold.append((perf_counter_ns()-start)/1e6)
        start=perf_counter_ns();service.propagate_many(records,epoch);warm.append((perf_counter_ns()-start)/1e6)
    result={'scope':'5-candidate exact-epoch SI orbit batches; existing validation checks retained; no RF or acquisition',
        'candidate_ids':sorted(ids),'samples':12,'physical_latency_measured':False,
        'cold_epoch_batch_ms':{'mean':float(np.mean(cold)),'p95':float(np.quantile(cold,.95)),'max':float(max(cold))},
        'exact_epoch_cache_hit_batch_ms':{'mean':float(np.mean(warm)),'p95':float(np.quantile(warm,.95)),'max':float(max(warm))},
        'cold_samples_ms':cold,'warm_samples_ms':warm}
    with (path/'orbit_compute_profile.json').open('x',encoding='utf-8') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(result,indent=2))


def main():
    parser=argparse.ArgumentParser();parser.add_argument('directory',type=Path);args=parser.parse_args()
    path=args.directory
    with np.load(path/'november_geometry.npz',allow_pickle=False) as archive:
        geometry={k:archive[k].item() if archive[k].shape==() else archive[k].copy() for k in archive.files}
    keep=geometry['times_s']<=20
    for k in ['times_s','position_m','velocity_mps','position_plus_m','position_minus_m']:geometry[k]=geometry[k][keep]
    p=Parameters(duration_s=20);inputs=trajectory_inputs(p,'stationary',geometry)
    world=synthetic_world(p,inputs,geometry,seed=7007,profile='baseline')
    results=[]
    for config in ['imu','mag_baro','full']:
        for repeat in range(3):
            start=perf_counter();result=run(p,geometry,world,configuration=config,initial_horizontal_error_m=500)
            results.append({'configuration':config,'repeat':repeat,'wall_compute_s':perf_counter()-start,
                'timing':result['summary']['timing'],'failure':result['summary']['failure']})
    with (path/'isolated_compute_profile.json').open('x',encoding='utf-8') as f:
        json.dump({'scope':'synthetic preloaded inputs; no competing matrix/test process; ordinary OS background uncontrolled',
            'physical_latency_measured':False,'SGP4_measured_in_this_profile':False,'processor':platform.processor(),
            'python':platform.python_version(),'synthetic_parameters':asdict(p),'runs':results},f,indent=2,allow_nan=False)
        f.write('\n')
    print(json.dumps(results,indent=2))
    profile_orbits(path)


if __name__=='__main__':main()
