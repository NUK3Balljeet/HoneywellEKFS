"""Reproducible OFFLINE Stage 6 diagnostics; no recorded RF correction/fit.

Inputs are explicitly archived November elements/EOP plus documented October
time/identity hypotheses. Missing historical TLEs remain blocked; no fallback.
"""

from dataclasses import asdict
from pathlib import Path
from collections import Counter
import hashlib
import json
import sys

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav.frames import geodetic_to_ecef
from honeywell_nav.orbits.tle import load_tles
from honeywell_nav.orbits.propagation import OrbitPropagator
from honeywell_nav.orbits.time_frames import ArchivedTimeFrames,UtcEpoch
from honeywell_nav.orbits.visibility import elevation
from honeywell_nav.orbits.validation import (CandidateHypothesis,assess_candidate,
    compare_element_sets,range_rate_timing_sensitivity)
from honeywell_nav.recorded_iridium.provenance import file_fingerprint,load_snapshot

DATA=ROOT/'tests/data/orbits'
OUT=ROOT/'docs/satellite_propagation_validation'


def save(name,data):
    with (OUT/name).open('x',encoding='utf-8',newline='\n') as stream:
        json.dump(data,stream,indent=2,sort_keys=True,allow_nan=False);stream.write('\n')


def main():
    frames=ArchivedTimeFrames(DATA/'finals2000A.all',DATA/'Leap_Second.dat',
        allow_predictive_eop=True,provenance='archived IERS package snapshot; predictions explicitly allowed')
    source='CelesTrak November snapshot, manifest tests/data/orbits/archive_manifest.json'
    old=load_tles(DATA/'iridium_next.tle',source=source)
    orbcomm=load_tles(DATA/'orbcomm.tle',source=source)
    retrieval=json.loads((OUT/'additional_retrievals.json').read_text())
    meta=next(x for x in retrieval if x['key']=='additional_iridium_snapshot')
    assert hashlib.sha256((OUT/meta['path']).read_bytes()).hexdigest()==meta['sha256']
    new=load_tles(OUT/meta['path'],source=meta['url']+'; retrieved '+meta['attempted_utc']+'; '+meta['sha256'])
    service=OrbitPropagator(frames,maximum_tle_age_days=3,cache_size=256)
    by_id={r.norad_id:r for r in old};new_by_id={r.norad_id:r for r in new}
    site=geodetic_to_ecef(np.deg2rad(44.987777),np.deg2rad(-93.234399),250)
    site_note='coordinates from five-minute notes; h=250m ellipsoid is ONLY a validation assumption, not surveyed antenna datum'

    # Compare historical hypotheses only at element-selection level. No request
    # opts into future elements; no October trajectory can result from November.
    times=[('5min_CDT_minute_start','2026-10-30T23:59:00Z'),
           ('5min_CDT_minute_end_bound','2026-10-30T23:59:59.999Z'),
           ('5min_wrong_CST_diagnostic','2026-10-31T00:59:00Z'),
           ('10min_CDT_minute_start','2026-10-31T00:41:00Z'),
           ('10min_CDT_minute_end_bound','2026-10-31T00:41:59.999Z'),
           ('10min_analyst_anchor_UNVERIFIED','2026-10-31T00:41:06.203Z'),
           ('10min_wrong_CST_diagnostic','2026-10-31T01:41:00Z')]
    candidates=[42807,42809,42961,43927,43931]
    hypotheses=[CandidateHypothesis(label,norad,UtcEpoch(time),
        'unverified capture-note/timezone or analyst hypothesis; not an observation epoch')
        for label,time in times for norad in candidates]
    for label,time,ids in [('overhead_18h00','2026-10-30T23:00:00Z',[43927]),
                           ('overhead_18h30','2026-10-30T23:30:00Z',[42807]),
                           ('overhead_18h59m30','2026-10-30T23:59:30Z',[42809,43931]),
                           ('overhead_19h00m25','2026-10-31T00:00:25Z',[42809,43931,42961])]:
        hypotheses.extend(CandidateHypothesis(label,n,UtcEpoch(time),
            'archived overhead PDF claim, assuming CDT; prediction not confirmed RF identity') for n in ids)
    historical=[assess_candidate(old,h,service) for h in hypotheses]
    if any(x['prediction'] is not None for x in historical):
        raise AssertionError('historical substitute unexpectedly propagated')
    save('historical_hypotheses.json',{'status_counts':dict(Counter(x['status'] for x in historical)),
        'hypotheses':historical,'internal_Iridium_IDs_separate':{'5min':[67,71],'10min':[65,72,99]},
        'internal_to_NORAD_mapping':None,'historical_TLEs_retrieved':False,
        'historical_trajectories_generated':0,'historical_fits_performed':0})

    # Independently labelled November benchmark, not the October recording site/time reconstruction.
    benchmark=UtcEpoch('2026-11-14T12:00:00Z')
    reference_site=geodetic_to_ecef(np.deg2rad(45),np.deg2rad(-93),250)
    visibility={}
    for label,records in [('Iridium_NEXT',old),('ORBCOMM',orbcomm)]:
        visible=[]
        for record in records:
            prediction=service.propagate(record,benchmark)
            result=elevation(prediction,reference_site,minimum_elevation_rad=np.deg2rad(5))
            if result.visible:visible.append(dict(norad_id=record.norad_id,name=record.name,**asdict(result)))
        visibility[label]={'total':len(records),'visible':visible}
    save('november_visibility_benchmark.json',{'epoch_utc':benchmark.isot,
        'site_geodetic_degrees_m':[45,-93,250],'mask_degrees':5,
        'meaning':'nonhistorical offline component benchmark, NOT October reception evidence',
        'constellations':visibility})

    common=frames.shift_utc(max(new,key=lambda r:r.epoch_utc.isot).epoch_utc,3600)
    comparisons=[compare_element_sets(service,by_id[n],new_by_id[n],common,site)
        for n in sorted(by_id.keys()&new_by_id.keys()) if by_id[n].sha256!=new_by_id[n].sha256]
    save('november_element_disagreement.json',{'common_epoch_utc':common.isot,
        'epoch_selection':'one hour after newest additional element epoch; explicit validation benchmark',
        'site_note':site_note,'comparisons':comparisons,
        'meaning':'same-epoch TLE consistency, NOT accuracy, not October reconstruction'})
    predictions=service.propagate_many(new,common)
    visible=sorted([(elevation(p,site,minimum_elevation_rad=0).elevation_rad,p.norad_id)
        for p in predictions],reverse=True)
    selected=visible[0][1]  # Explicitly choose high-elevation NONHISTORICAL test geometry.
    record=new_by_id[selected]
    sensitivity=range_rate_timing_sensitivity(service,record,common,site,step_s=.1)
    sweep=[]
    for dt in [-60,-6.203,-1,-.1,0,.1,1,6.203,60]:
        prediction=service.propagate(record,frames.shift_utc(common,dt))
        geometry=elevation(prediction,site,minimum_elevation_rad=0)
        sweep.append({'time_offset_s':dt,'range_rate_mps':geometry.range_rate_mps,
            'elevation_deg':float(np.rad2deg(geometry.elevation_rad))})
    save('november_timing_sensitivity.json',{'sensitivity':sensitivity,'sweep':sweep,
        'site_note':site_note,'RF_carrier_hz':None,'RF_measurements_used':0,
        'meaning':'November geometry example ONLY; not a sensitivity estimate for the missing October pass'})

    fig,axes=plt.subplots(1,2,figsize=(11,4.5),layout='constrained')
    axes[0].scatter([r['first_signed_age_days'] for r in comparisons],
        [r['position_disagreement_m'] for r in comparisons],s=15)
    axes[0].set(xlabel='Older TLE signed age at common epoch [days]',ylabel='Same-epoch position disagreement [m]',
        title='November two-snapshot consistency\nNot an orbit accuracy bound')
    axes[1].plot([r['time_offset_s'] for r in sweep],[r['range_rate_mps'] for r in sweep],'o-')
    axes[1].set(xlabel='Time offset from stated November benchmark [s]',ylabel='Geometric range rate [m/s]',
        title=f'November high-elevation candidate {selected}\nNo RF carrier or historical fit')
    for ax in axes:ax.grid(alpha=.2)
    fig.savefig(OUT/'november_validation_sensitivity.png',dpi=170);plt.close(fig)
    save('frame_epoch_diagnostics.json',{'benchmark':service.propagate(record,common).eop_diagnostics.copy(),
        'common_utc':common.isot,'leap_expiry_utc':str(frames._leaps.expires),
        'historical_EOP_coverage_only':{time:frames.transform([7000000,0,0],[0,7500,0],UtcEpoch(time))[2]
            for time in ['2026-10-30T23:59:00Z','2026-10-31T00:41:06.203Z']},
        'historical_EOP_probe_meaning':'generic frame vector only, NOT a satellite trajectory'})
    # Compare originals with the immutable Stage 5.5 snapshot after all work.
    manifest=load_snapshot(next((ROOT/'docs/real_iridium_v2').glob('manifest-*.json')))
    preservation={key:file_fingerprint(ROOT/value['path']) for key,value in manifest['files'].items()}
    assert preservation==manifest['files']
    save('raw_source_preservation.json',{'all_match_Stage55_manifest':True,'sources':preservation})
    print(json.dumps({'historical_requests':len(historical),'historical_status':dict(Counter(x['status'] for x in historical)),
        'cross_epoch_comparisons':len(comparisons),'common_epoch_utc':common.isot,
        'median_position_disagreement_m':float(np.median([r['position_disagreement_m'] for r in comparisons])),
        'maximum_position_disagreement_m':max(r['position_disagreement_m'] for r in comparisons),
        'timing_sensitivity':sensitivity,'source_hash_preservation':'PASS'},indent=2))


if __name__=='__main__':main()
