"""Shared exact-epoch November geometry, archived inputs only; no RF frequencies."""

import hashlib
import json
from pathlib import Path
import numpy as np

from ..orbits.tle import load_tles
from ..orbits.propagation import OrbitPropagator
from ..orbits.time_frames import ArchivedTimeFrames,UtcEpoch
from ..orbits.visibility import elevation
from .truth import ORIGIN


def prepare_geometry(parameters,data_directory):
    data=Path(data_directory)
    manifest=json.loads((data/'archive_manifest.json').read_text())
    for name in ['iridium_next.tle','orbcomm.tle','finals2000A.all','Leap_Second.dat']:
        if hashlib.sha256((data/name).read_bytes()).hexdigest()!=manifest[name]['sha256']:
            raise ValueError('archived input hash mismatch: '+name)
    frames=ArchivedTimeFrames(data/'finals2000A.all',data/'Leap_Second.dat',
        allow_predictive_eop=True,provenance='explicit archived November Stage 6 fixtures; predictive EOP allowed')
    records=[];labels={}
    for file,label in [('iridium_next.tle','Iridium'),('orbcomm.tle','ORBCOMM')]:
        current=load_tles(data/file,source=manifest[file]['url']+'; archived hash '+manifest[file]['sha256'])
        records.extend(current);labels.update({r.norad_id:label for r in current})
    epoch=UtcEpoch('2026-11-14T12:00:00Z')
    service=OrbitPropagator(frames,maximum_tle_age_days=3)
    pool=set()
    sample_times=sorted(set([0.,parameters.duration_s,*np.arange(0,parameters.duration_s,30.).tolist()]))
    mask=np.deg2rad(parameters.minimum_elevation_deg)
    for time in sample_times:
        for record in records:
            p=service.propagate(record,frames.shift_utc(epoch,float(time)))
            if elevation(p,ORIGIN,minimum_elevation_rad=mask).visible:pool.add(record.norad_id)
    chosen=sorted([r for r in records if r.norad_id in pool],key=lambda r:r.norad_id)
    times=np.arange(round(parameters.duration_s*parameters.doppler_hz)+1)/parameters.doppler_hz
    position=[];velocity=[];plus=[];minus=[]
    epsilon=.03
    for time in times:
        center=frames.shift_utc(epoch,float(time))
        states=service.propagate_many(chosen,center)
        position.append([p.position_e_m for p in states]);velocity.append([p.velocity_e_mps for p in states])
        plus.append([p.position_e_m for p in service.propagate_many(chosen,frames.shift_utc(center,epsilon))])
        minus.append([p.position_e_m for p in service.propagate_many(chosen,frames.shift_utc(center,-epsilon))])
    initial=service.propagate_many(chosen,epoch)
    eligible=[i for i,p in enumerate(initial) if labels[p.norad_id]=='Iridium' and elevation(p,ORIGIN,minimum_elevation_rad=mask).visible]
    pairs=[]
    for i in eligible:
        for j in eligible:
            if j<=i:continue
            a=initial[i].position_e_m-ORIGIN;b=initial[j].position_e_m-ORIGIN
            pairs.append((float(a@b/(np.linalg.norm(a)*np.linalg.norm(b))),i,j))
    if not pairs:raise ValueError('benchmark needs two visible Iridium candidates')
    _,i,j=max(pairs)
    return {'epoch_utc':epoch.isot,'times_s':times,'norad_ids':np.array([r.norad_id for r in chosen]),
            'constellations':np.array([labels[r.norad_id] for r in chosen]),
            'tle_sha256':np.array([r.sha256 for r in chosen]),'position_m':np.array(position),
            'velocity_mps':np.array(velocity),'position_plus_m':np.array(plus),'position_minus_m':np.array(minus),
            'range_difference_step_s':epsilon,'poor_pair_indices':np.array([i,j]),
            'eop_sha256':frames.eop_sha256,'leap_sha256':frames.leap_sha256,
            'predictive_eop':initial[0].eop_diagnostics['predictive_eop'],
            'scope':'November candidate geometry; PERFECT SYNTHETIC association; not October data'}
