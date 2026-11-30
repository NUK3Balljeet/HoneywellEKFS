"""Paired exact-orbit benchmark; run without competing experiment processes."""
import cProfile
import io
import json
from pathlib import Path
import platform
import pstats
import sys
from time import perf_counter
import numpy as np

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav.orbits.tle import load_tles
from honeywell_nav.orbits.time_frames import ArchivedTimeFrames,UtcEpoch
from honeywell_nav.orbits.propagation import OrbitPropagator


def main():
    out=ROOT/'docs/stage71_v1';data=ROOT/'tests/data/orbits'
    ids={40086,42959,42963,43571,56729}
    records=[r for name in ['iridium_next.tle','orbcomm.tle'] for r in load_tles(data/name,source='archived November benchmark') if r.norad_id in ids]
    frames=ArchivedTimeFrames(data/'finals2000A.all',data/'Leap_Second.dat',allow_predictive_eop=True,provenance='explicit archived predictive-EOP benchmark')
    epochs=[frames.shift_utc(UtcEpoch('2026-11-14T12:00:00Z'),float(i)) for i in range(21)]
    services={key:OrbitPropagator(frames,maximum_tle_age_days=3,cache_size=0) for key in ['original','shared']}
    timings={key:[] for key in services};discrepancy=[0.,0.]
    for i,epoch in enumerate(epochs):
        values={}
        # Alternating order avoids always charging one implementation cold startup.
        for key in (['original','shared'] if i%2==0 else ['shared','original']):
            service=services[key];call=service.propagate_many if key=='original' else service.propagate_many_shared
            start=perf_counter();values[key]=call(records,epoch);elapsed=1000*(perf_counter()-start)
            if i:timings[key].append(elapsed)  # First pair is an explicit warmup.
        for a,b in zip(values['original'],values['shared']):
            discrepancy[0]=max(discrepancy[0],float(np.max(abs(a.position_e_m-b.position_e_m))))
            discrepancy[1]=max(discrepancy[1],float(np.max(abs(a.velocity_e_mps-b.velocity_e_mps))))
    cache={}
    for key in services:
        service=OrbitPropagator(frames,maximum_tle_age_days=3)
        call=service.propagate_many if key=='original' else service.propagate_many_shared
        call(records,epochs[0]);samples=[]
        for _ in range(20):
            start=perf_counter();call(records,epochs[0]);samples.append(1000*(perf_counter()-start))
        cache[key]=samples
        profiler=cProfile.Profile();profiler.enable()
        for epoch in epochs[:5]:
            (services[key].propagate_many if key=='original' else services[key].propagate_many_shared)(records,epoch)
        profiler.disable();stream=io.StringIO();pstats.Stats(profiler,stream=stream).sort_stats('cumulative').print_stats(35)
        (out/f'orbit_profile_{key}.txt').write_text(stream.getvalue(),encoding='utf-8')
    # Exploratory Hermite check only: sampled discrepancies are NOT guaranteed bounds.
    interpolation=[];service=services['shared'];start=epochs[0]
    a=service.propagate_many_shared(records,start)
    for step in [1.,5.,10.]:
        b=service.propagate_many_shared(records,frames.shift_utc(start,step));max_r=0.;max_v=0.
        for s in [.25,.5,.75]:
            truth=service.propagate_many_shared(records,frames.shift_utc(start,step*s))
            for x,y,z in zip(a,b,truth):
                r=(2*s**3-3*s*s+1)*x.position_e_m+(s**3-2*s*s+s)*step*x.velocity_e_mps+(-2*s**3+3*s*s)*y.position_e_m+(s**3-s*s)*step*y.velocity_e_mps
                v=(6*s*s-6*s)/step*x.position_e_m+(3*s*s-4*s+1)*x.velocity_e_mps+(-6*s*s+6*s)/step*y.position_e_m+(3*s*s-2*s)*y.velocity_e_mps
                max_r=max(max_r,float(np.linalg.norm(r-z.position_e_m)));max_v=max(max_v,float(np.linalg.norm(v-z.velocity_e_mps)))
        interpolation.append({'interval_s':step,'sampled_max_position_m':max_r,'sampled_max_velocity_mps':max_v,'guaranteed_bound':False,'enabled_in_filter':False})
    def stats(a):return {'mean':float(np.mean(a)),'p95':float(np.quantile(a,.95)),'max':float(max(a)),'samples':a}
    result={'scope':'five satellites, exact requested UTC, archived EOP/leaps, no competing experiment jobs; ordinary OS background uncontrolled',
        'python':platform.python_version(),'processor':platform.processor(),'physical_latency_measured':False,
        'new_epoch_ms':{k:stats(v) for k,v in timings.items()},'cache_hit_ms':{k:stats(v) for k,v in cache.items()},
        'maximum_scalar_shared_component_discrepancy_m_mps':discrepancy,'interpolation_exploratory':interpolation}
    with (out/'orbit_performance.json').open('x',encoding='utf-8') as f:json.dump(result,f,indent=2,allow_nan=False)
    print(json.dumps({k:v for k,v in result.items() if k not in ['new_epoch_ms','cache_hit_ms']},indent=2))
    for name,values in [('new',timings),('cache',cache)]:print(name,{k:stats(v)['mean'] for k,v in values.items()})


if __name__=='__main__':main()
