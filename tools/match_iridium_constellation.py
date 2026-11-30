"""Stage9.6 historical-constellation matching against on-air SV coordinates.

No receiver coordinates or Doppler frequencies enter matching. Nearest-midpoint
epoch selection explicitly permits future TLEs for this offline experiment only.
"""
import argparse
from collections import defaultdict
from datetime import datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
for name in ('src','.audit_dependencies','tools'):sys.path.insert(0,str(ROOT/name))
import numpy as np
from scipy.interpolate import CubicSpline
from scipy.optimize import minimize_scalar
from honeywell_nav.orbits.tle import TleRecord
from honeywell_nav.orbits.time_frames import ArchivedTimeFrames,UtcEpoch
from honeywell_nav.orbits.propagation import OrbitPropagator
from audit_multisatellite_archive import save,table


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def parse_history(path):
    lines=[(i+1,s) for i,s in enumerate(Path(path).read_text(encoding='ascii').splitlines()) if s.strip()]
    records=[];i=0;locations=defaultdict(list)
    while i<len(lines):
        line_no,line=lines[i];name='NORAD '+line[2:7] if line.startswith('1 ') else line
        if not line.startswith('1 '):i+=1
        if i+1>=len(lines):raise ValueError('incomplete historical element record')
        r=TleRecord.parse(name,lines[i][1],lines[i+1][1],source='User-attested direct Space-Track payload-only GP_HISTORY export, October29-Nov1 2026')
        records.append(r);locations[r.sha256].append(line_no);i+=2
    unique={r.sha256:r for r in records};grouped=defaultdict(list)
    for r in unique.values():grouped[r.norad_id].append(r)
    for group in grouped.values():group.sort(key=lambda r:(r.epoch_utc.isot,r.sha256))
    return records,grouped,locations


def epoch(session,seconds):
    start=datetime(2026,10,30,23,59,tzinfo=timezone.utc) if session=='five_minute' else datetime(2026,10,31,0,41,tzinfo=timezone.utc)
    return UtcEpoch((start+timedelta(seconds=float(seconds))).isoformat(timespec='microseconds').replace('+00:00','Z'))


def closest_sets(group,midpoint):
    target=datetime.fromisoformat(midpoint.isot.replace('Z','+00:00'))
    distance=[abs((datetime.fromisoformat(r.epoch_utc.isot.replace('Z','+00:00'))-target).total_seconds()) for r in group]
    minimum=min(distance)
    return [r for r,d in zip(group,distance) if abs(d-minimum)<1e-5]


def plane_separation(a,b):
    def normal(r):
        inc,raan=np.deg2rad([float(r.line2[8:16]),float(r.line2[17:25])])
        return np.array([np.sin(inc)*np.sin(raan),-np.sin(inc)*np.cos(raan),np.cos(inc)])
    return float(np.degrees(np.arccos(np.clip(abs(normal(a)@normal(b)),-1,1))))


def rank_track(times,positions,ids,position_spline):
    rankings=[]
    for index,norad in enumerate(ids):
        def score(shift):
            delta=position_spline(times+shift)[:,index,:]-positions
            return float(np.mean(np.sum(delta*delta,axis=1)))
        grid=np.arange(-60,60.01,2);k=int(np.argmin([score(s) for s in grid]))
        opt=minimize_scalar(score,bounds=(max(-60,grid[k]-2),min(60,grid[k]+2)),method='bounded')
        delta=position_spline(times+opt.x)[:,index,:]-positions;distance=np.linalg.norm(delta,axis=1)/1000
        rankings.append(dict(norad_id=int(norad),fitted_shift_s=float(opt.x),position_RMS_km=float(np.sqrt(np.mean(distance**2))),
            max_position_error_km=float(max(distance)),at_shift_bound=bool(abs(opt.x)>59.99)))
    return sorted(rankings,key=lambda r:r['position_RMS_km'])


def run(args):
    out=args.output;out.mkdir(parents=True,exist_ok=False)
    raw,groups,locations=parse_history(args.tle)
    catalog=[]
    for norad,rr in sorted(groups.items()):
        epochs=defaultdict(list)
        for r in rr:epochs[r.epoch_utc.isot].append(r)
        for r in rr:catalog.append(dict(norad_id=norad,name=r.name,epoch_UTC=r.epoch_utc.isot,sha256=r.sha256,
            original_occurrences=len(locations[r.sha256]),same_epoch_variant_count=len(epochs[r.epoch_utc.isot])))
    table(out/'catalog.csv',catalog)
    frames=ArchivedTimeFrames(ROOT/'tests/data/orbits/finals2000A.all',ROOT/'tests/data/orbits/Leap_Second.dat',allow_predictive_eop=True,
        provenance='Offline orbit-derived matching, explicit nearest/future TLE and predictive EOP policy')
    service=OrbitPropagator(frames,maximum_tle_age_days=3,allow_future_tle=True,cache_size=256)
    coords=[json.loads(s) for s in (ROOT/'docs/stage96_identity_release/coordinate_records.jsonl').read_text().splitlines()]
    associations={};allranks=[];residuals=[];selection=[]
    save(out/'policy.json',dict(time_search_s=[-60,60],grid_step_s=2,closest_epoch_reference='provisional recording window midpoint',
        allow_future_TLE=True,production_policy_changed=False,ranking_uses_receiver_position=False,ranking_uses_RF=False,
        identical_duplicates='deduplicated by exact element SHA; originals preserved',same_epoch_conflicts='retained, deterministic SHA representative; winning-track variants checked',
        uniqueness_screen=dict(best_RMS_km_max=10,second_RMS_km_min=20,min_best_second_ratio=5,same_plane_normal_separation_deg_max=3),
        interpretation='Orbit-derived associations conditional on packet position semantics, finite supplied catalog, timing envelope and TLE accuracy; not production RF admission'))
    for session,duration in [('five_minute',300),('ten_minute',600)]:
        print('Preparing constellation geometry',session,flush=True)
        selected=[];variants={};errors=[]
        for norad,group in sorted(groups.items()):
            choices=closest_sets(group,epoch(session,duration/2));choices.sort(key=lambda r:r.sha256)
            r=choices[0];variants[norad]=choices
            try:service.propagate(r,epoch(session,duration/2))
            except ValueError as exc:errors.append(dict(norad_id=norad,error=str(exc)));continue
            selected.append(r)
            selection.append(dict(session=session,norad_id=norad,selected_epoch=r.epoch_utc.isot,selected_sha256=r.sha256,
                closest_epoch_tie_count=len(choices),closest_epoch_variant_sha256=[c.sha256 for c in choices],
                signed_TLE_age_at_midpoint_days=frames.elapsed_tai_seconds(r.epoch_utc,epoch(session,duration/2))/86400))
        grid=np.arange(-62,duration+62.01,2);position=[];velocity=[]
        for i,t in enumerate(grid):
            states=service.propagate_many_shared(selected,epoch(session,t))
            position.append([s.position_e_m for s in states]);velocity.append([s.velocity_e_mps for s in states])
            if i%75==0:print(session,'geometry',i,'/',len(grid),flush=True)
        position=np.array(position);velocity=np.array(velocity);ids=np.array([r.norad_id for r in selected])
        np.savez_compressed(out/(session+'_geometry.npz'),times_s=grid,norad_ids=ids,position_m=position,velocity_mps=velocity,
            tle_sha256=np.array([r.sha256 for r in selected]),source_sha256=digest(args.tle))
        ps=CubicSpline(grid,position,extrapolate=False);vs=CubicSpline(grid,velocity,extrapolate=False)
        sv=[r for r in coords if r['session']==session and r['raw_header_BCH_and_parity_valid'] and r['diagnostic_position_type']=='spacecraft_candidate']
        session_matches={}
        for sid in sorted({r['internal_id'] for r in sv}):
            rr=sorted([r for r in sv if r['internal_id']==sid],key=lambda r:r['relative_s'])
            t=np.array([r['relative_s'] for r in rr]);decoded=np.array([[r['ecef_'+a+'_km']*1000 for a in 'xyz'] for r in rr])
            rank=rank_track(t,decoded,ids,ps);best,second=rank[:2]
            best_record=selected[list(ids).index(best['norad_id'])]
            for number,r in enumerate(rank,1):
                rec=selected[list(ids).index(r['norad_id'])];r.update(session=session,internal_id=sid,rank=number,spacecraft_points=len(rr),
                    plane_normal_separation_from_best_deg=plane_separation(best_record,rec),tle_sha256=rec.sha256,tle_epoch_UTC=rec.epoch_utc.isot)
            allranks.extend(rank)
            near=next((r for r in rank[1:] if r['plane_normal_separation_from_best_deg']<3),None)
            lag=best['fitted_shift_s'];exact=np.array([service.propagate(best_record,epoch(session,x+lag)).position_e_m for x in t])
            exactv=np.array([service.propagate(best_record,epoch(session,x+lag)).velocity_e_mps for x in t])
            dist=np.linalg.norm(exact-decoded,axis=1)/1000
            alternatives=[]
            for variant in variants[best['norad_id']]:
                pv=np.array([service.propagate(variant,epoch(session,x+lag)).position_e_m for x in t])
                alternatives.append(dict(tle_sha256=variant.sha256,position_RMS_km=float(np.sqrt(np.mean(np.sum((pv-decoded)**2,axis=1)))/1000),
                    difference_from_representative_max_km=float(max(np.linalg.norm(pv-exact,axis=1)))/1000))
            # Decoded positions carry no velocity field: differences are interval
            # average velocity diagnostics, compared to exact predicted chords.
            valid=np.diff(t)>1
            dv=(np.diff(decoded,axis=0)-np.diff(exact,axis=0))/np.diff(t)[:,None]/1000 if len(t)>1 else np.empty((0,3))
            err=np.linalg.norm(dv[valid],axis=1) if len(t)>1 else np.array([])
            unique=bool(best['position_RMS_km']<10 and second['position_RMS_km']>20 and second['position_RMS_km']/max(best['position_RMS_km'],1e-9)>5 and
                        (near is None or near['position_RMS_km']>20) and max(a['position_RMS_km'] for a in alternatives)<10)
            match=dict(best_norad_id=best['norad_id'],fitted_shift_s=lag,position_RMS_km=float(np.sqrt(np.mean(dist**2))),max_position_error_km=float(max(dist)),
                second_best_norad_id=second['norad_id'],second_best_RMS_km=second['position_RMS_km'],
                best_second_margin_km=second['position_RMS_km']-best['position_RMS_km'],
                best_second_ratio=second['position_RMS_km']/max(best['position_RMS_km'],1e-9),
                nearest_same_plane_alternative=near,spacecraft_points=len(t),unique_within_supplied_catalog_and_time_envelope=unique,
                interval_velocity_difference_RMS_km_per_s=None if not len(err) else float(np.sqrt(np.mean(err**2))),
                interval_velocity_difference_max_km_per_s=None if not len(err) else float(max(err)),
                velocity_interpretation='Differences of 4km-quantized position chords, NOT independently decoded instantaneous velocity',
                selected_epoch_variants=alternatives,orbit_interpolation_max_m=float(max(np.linalg.norm(exact-ps(t+lag)[:,list(ids).index(best['norad_id'])],axis=1))))
            session_matches[str(sid)]=match
            for r,pp,vv,d in zip(rr,exact,exactv,dist):residuals.append(dict(session=session,internal_id=sid,norad_id=best['norad_id'],
                observation_id=r['observation_id'],relative_s=r['relative_s'],shift_s=lag,position_error_km=float(d),
                predicted_x_km=float(pp[0]/1000),predicted_y_km=float(pp[1]/1000),predicted_z_km=float(pp[2]/1000),
                predicted_vx_kmps=float(vv[0]/1000),predicted_vy_kmps=float(vv[1]/1000),predicted_vz_kmps=float(vv[2]/1000)))
            print(session,sid,'->',best['norad_id'],'RMS km',match['position_RMS_km'],'second',second['norad_id'],second['position_RMS_km'],'unique',unique,flush=True)
        # Joint shift uses independent SV headers only, one clock per session.
        usable={sid:m for sid,m in session_matches.items() if m['unique_within_supplied_catalog_and_time_envelope']}
        def joint_score(lag):
            differences=[]
            for sid,m in usable.items():
                rr=[r for r in sv if str(r['internal_id'])==sid];t=np.array([r['relative_s'] for r in rr]);p=np.array([[r['ecef_'+a+'_km']*1000 for a in 'xyz'] for r in rr])
                differences.extend(np.sum((ps(t+lag)[:,list(ids).index(m['best_norad_id'])]-p)**2,axis=1))
            return float(np.mean(differences))
        common=None
        if usable:
            scan=np.arange(-60,60.01,1);k=int(np.argmin([joint_score(s) for s in scan]));opt=minimize_scalar(joint_score,bounds=(max(-60,scan[k]-1),min(60,scan[k]+1)),method='bounded')
            common=dict(shift_s=float(opt.x),SV_position_RMS_km=float(np.sqrt(joint_score(opt.x))/1000),independent_absolute_UTC=False,source='decoded spacecraft positions only; receiver-free')
        associations[session]=dict(tracks=session_matches,common_coordinate_timing=common,propagation_rejections=errors)
    table(out/'selected_elements.csv',selection);table(out/'candidate_rankings.csv',allranks);table(out/'matched_state_residuals.csv',residuals)
    save(out/'associations.json',associations)
    save(out/'summary.json',dict(source_path=str(args.tle.resolve()),source_sha256=digest(args.tle),records=len(raw),distinct_element_pairs=sum(len(x) for x in groups.values()),
        NORAD_count=len(groups),associations=associations,production_admitted=0,script_sha256=digest(Path(__file__))))
    print('Constellation matching complete',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--tle',type=Path,default=ROOT/'iridium_constellation_oct29_31_2026.tle')
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if not a.tle.exists():a.tle=Path('C:/Users/vardh/Downloads/iridium_constellation_oct29_31_2026.txt')
    run(a)
