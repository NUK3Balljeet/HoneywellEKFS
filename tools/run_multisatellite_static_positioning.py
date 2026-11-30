"""Blind static RF positioning with orbit-derived, catalog-discriminated tracks.

Reuses Stage9.5 Fit/StaticCoarseModel and existing covariance/observability code.
Separate captures, UTC and common clock drift; persistent per-satellite frequency
intercepts preserve unknown TX offsets. No calibrated position covariance exists.
"""
import argparse
import csv
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
for name in ('src','.audit_dependencies','tools'):sys.path.insert(0,str(ROOT/name))
import numpy as np
from scipy.interpolate import CubicSpline
from scipy.linalg import solve_triangular
from scipy.optimize import minimize_scalar
from honeywell_nav.frames import geodetic_to_ecef,ned_to_ecef,WGS84_A
from honeywell_nav.orbits.time_frames import ArchivedTimeFrames
from honeywell_nav.orbits.propagation import OrbitPropagator
from honeywell_nav.observability import analyze
from run_real_static_positioning import Fit,StaticCoarseModel,global_seeds,parameters,choose,exact_check
from match_iridium_constellation import parse_history,epoch,digest
from assess_multisatellite_recovery import strict
from audit_multisatellite_archive import save,table


class MultiPass:
    def __init__(self,match_directory,session,source_rows,tle):
        self.session=session;self.internal_ids=np.array([r['internal_satellite_id'] for r in source_rows])
        associations=json.loads((match_directory/'associations.json').read_text())[session]['tracks']
        if any(not associations[str(sid)]['unique_within_supplied_catalog_and_time_envelope'] for sid in set(self.internal_ids)):
            raise ValueError('unresolved catalog association: no blind RF fit allowed')
        self.norad_for_id={sid:associations[str(sid)]['best_norad_id'] for sid in set(self.internal_ids)}
        self.norads=np.array([self.norad_for_id[sid] for sid in self.internal_ids])
        with np.load(match_directory/(session+'_geometry.npz'),allow_pickle=False) as a:
            if a['source_sha256'].item()!=digest(tle):raise ValueError('geometry/source TLE hash mismatch')
            self.grid=a['times_s'];ids=a['norad_ids'];self.pos={};self.vel={}
            for sid,norad in self.norad_for_id.items():
                k=list(ids).index(norad);self.pos[sid]=CubicSpline(self.grid,a['position_m'][:,k],extrapolate=False)
                self.vel[sid]=CubicSpline(self.grid,a['velocity_mps'][:,k],extrapolate=False)
        _,groups,_=parse_history(tle);lookup={r.sha256:r for g in groups.values() for r in g}
        with (match_directory/'selected_elements.csv').open(newline='') as f:selection=list(csv.DictReader(f))
        self.records={int(r['norad_id']):lookup[r['selected_sha256']] for r in selection if r['session']==session}
        self.frames=ArchivedTimeFrames(ROOT/'tests/data/orbits/finals2000A.all',ROOT/'tests/data/orbits/Leap_Second.dat',
            allow_predictive_eop=True,provenance='Conditional offline multi-satellite positioning, explicit nearest/future-TLE policy')
        self.service=OrbitPropagator(self.frames,maximum_tle_age_days=3,allow_future_tle=True)

    def _interpolate(self,x,collection,nu=0):
        if len(x)!=len(self.internal_ids):raise ValueError('fixed observation order must be preserved')
        output=np.zeros((len(x),3))
        for sid in self.pos:
            mask=self.internal_ids==sid;output[mask]=collection[sid](np.array(x)[mask],nu)
        return output
    def position(self,x,nu=0):return self._interpolate(x,self.pos,nu)
    def velocity(self,x,nu=0):return self._interpolate(x,self.vel,nu)

    def predict(self,t,params,exact=False):
        lat,lon,h,lag=params;receiver=geodetic_to_ecef(*np.deg2rad([lat,lon]),h*1000)
        if exact:
            states=[self.service.propagate(self.records[int(norad)],epoch(self.session,s+lag)) for norad,s in zip(self.norads,t)]
            r=np.array([s.position_e_m for s in states]);v=np.array([s.velocity_e_mps for s in states])
        else:r=self.position(t+lag);v=self.velocity(t+lag)
        values,hmat=StaticCoarseModel(t,r,v).static(receiver)
        return values,hmat[:,:3],r,v,receiver


class MultiFit(Fit):
    def __init__(self,model,t,y,train,*,drift=True,shared_offset=False,fixed=None):
        super().__init__(model,t,y,train,drift=drift,fixed=fixed)
        self.ids=sorted(set(model.internal_ids));self.shared_offset=shared_offset
        columns=[np.ones(len(t))] if shared_offset else [(model.internal_ids==sid).astype(float) for sid in self.ids]
        if drift:columns.append(self.t-self.center)
        self.design=np.column_stack(columns);self.design_fit=self.design
        if np.linalg.matrix_rank(self.design[self.train])<self.design.shape[1]:
            raise ValueError('training segment lacks independent data for every satellite offset/drift')
        self.whitened_design=solve_triangular(self.chol,self.design[self.train],lower=True)

    def coefficients(self,prediction):
        residual=solve_triangular(self.chol,(self.y-prediction)[self.train],lower=True)
        return np.linalg.lstsq(self.whitened_design,residual,rcond=None)[0]

    def linear_fit(self,prediction):
        coef=self.coefficients(prediction)
        return prediction+self.design@coef,float(coef[0]),float(coef[-1]) if self.drift else 0.

    def solve(self,initial):
        row=super().solve(initial);coef=self.coefficients(self.model.predict(self.t,parameters(row))[0])
        row['satellite_intercepts_hz']={str(sid):float(coef[0] if self.shared_offset else coef[i]) for i,sid in enumerate(self.ids)}
        row['offset_gauge']='b_sid=f0*(transmitter_sid-receiver_constant); receiver and TX constants not separately identifiable'
        return row


def search(fit,seeds):
    rows=[]
    for i,s in enumerate(seeds):
        row=fit.solve(s);row['start_index']=i;rows.append(row)
        if (i+1)%36==0:print(fit.model.session,'multistart',i+1,'/',len(seeds),flush=True)
    return rows


def choose_record(rows):
    valid=[r for r in rows if r['success'] and r['minimum_train_elevation_deg']>=0]
    pool=valid or [r for r in rows if r['success']]
    if not pool:pool=rows
    result=dict(min(pool,key=lambda r:r['train_rms_hz']))
    result['physical_visibility_satisfied']=bool(valid)
    result['navigation_admitted']=False
    return result


def training_beam_seeds(coords,session,training_end,timing):
    """Signal-derived starts, never a reference-location prior or constraint."""
    rr=[r for r in coords if r['session']==session and r['raw_header_BCH_and_parity_valid']
        and r['diagnostic_position_type']=='spot_beam_ground_candidate' and r['relative_s']<=training_end]
    if not rr:return [],None
    center=np.median([[r['geodetic_latitude_deg'],r['longitude_deg']] for r in rr],axis=0)
    seeds=[np.array([np.clip(center[0]+a,-89.998,89.998),(center[1]+b+180)%360-180,0,lag])
           for a in [-4,-2,0,2,4] for b in [-4,-2,0,2,4] for lag in [0,timing['shift_s']]]
    return seeds,dict(source='Median decoded ground-beam coordinates through RF training endpoint only',
        center_lat_deg=float(center[0]),center_lon_deg=float(center[1]),ground_headers=len(rr),count=len(seeds),
        receiver_reference_used=False,position_constraint=False)


def geometry_report(model,t,p,train):
    _,hr,_,_,_=model.predict(t,p,exact=True);eps=.02
    ht=(model.predict(t,p+[0,0,0,eps],exact=True)[0]-model.predict(t,p-[0,0,0,eps],exact=True)[0])/(2*eps)
    ids=sorted(set(model.internal_ids));tau=t-np.mean(t[train])
    tx=np.column_stack([(model.internal_ids==sid).astype(float) for sid in ids])
    merged=np.column_stack((hr,ht,tx,tau));scale=np.r_[[1000]*3,1,[10]*len(ids),.1]
    report=analyze([merged[train]],[np.eye(len(scale))],[np.eye(sum(train))],scale,relative_tolerance=1e-7)
    def position_svd(mask):
        nuisance=np.column_stack((ht[mask],tx[mask],tau[mask]));hp=hr[mask]
        projected=hp-nuisance@np.linalg.lstsq(nuisance,hp,rcond=None)[0]
        return np.linalg.svd(projected*1000,compute_uv=False).tolist()
    expanded=np.column_stack((hr,ht,-np.ones(len(t)),tx,tau))
    es=np.r_[[1000]*3,1,10,[10]*len(ids),.1]
    full=np.linalg.svd(expanded[train]*es,compute_uv=False)
    return dict(columns=['x_m','y_m','z_m','UTC_s',*['b_'+str(sid)+'_Hz' for sid in ids],'common_drift_Hz_per_s'],
        scales=scale.tolist(),scaled_singular_values=report.singular_values.tolist(),rank_at_1e7=report.rank,dimension=len(scale),
        ranks_by_relative_threshold={str(q):int(sum(report.singular_values>report.singular_values[0]*q)) for q in [1e-5,1e-7,1e-9]},
        position_nuisance_projected_Hz_per_km=position_svd(train),
        individual_satellite_position_Hz_per_km={str(sid):position_svd(train&(model.internal_ids==sid)) for sid in ids},
        expanded_receiver_and_TX_singular_values=full.tolist(),calibrated_position_covariance=None,
        interpretation='Numerical unit-Hz weighting and explicit scales; no calibrated accuracy confidence region. Expanded RX/TX constants have an exact gauge null.')


def coordinate_training_lag(model,t,train,coords):
    end=max(t[train]);rr=[r for r in coords if r['session']==model.session and r['raw_header_BCH_and_parity_valid'] and r['diagnostic_position_type']=='spacecraft_candidate'
                        and r['internal_id'] in model.norad_for_id and r['relative_s']<=end]
    def score(lag):
        differences=[]
        for r in rr:
            pp=model.pos[r['internal_id']](r['relative_s']+lag)
            differences.append(np.sum((pp-np.array([r['ecef_'+a+'_km']*1000 for a in 'xyz']))**2))
        return float(np.mean(differences))
    grid=np.arange(-60,60.01,1);k=int(np.argmin([score(s) for s in grid]));opt=minimize_scalar(score,bounds=(max(-60,grid[k]-1),min(60,grid[k]+1)),method='bounded')
    return dict(shift_s=float(opt.x),spacecraft_headers=len(rr),latest_header_s=max(r['relative_s'] for r in rr),
        training_frequency_end_s=float(end),SV_position_RMS_km=float(np.sqrt(score(opt.x))/1000),
        independent_absolute_UTC=False,source='SV headers through RF training endpoint only; no held-out RF/receiver truth used')


def evaluate_after_freeze(blind):
    """The first read of receiver reference coordinates occurs only here."""
    docs=json.loads((ROOT/'docs/stage96/archive_audit/documents.json').read_text())
    item=next(x for x in docs if x['source'].endswith('5 and 10 minute recording info.docx'))
    text=(ROOT/'docs/stage96/archive_audit'/item['text_file']).read_text()
    coordinates=re.findall(r'Coordinates:\s*([-\d.]+),\s*([-\d.]+)',text)
    if len(coordinates)!=2:raise ValueError('two distinct documented receiver references required')
    result={}
    for session,(lat,lon) in zip(['five_minute','ten_minute'],coordinates):
        target=geodetic_to_ecef(*np.deg2rad([float(lat),float(lon)]),0);scores=[]
        for row in [blind[session]['primary'],blind[session]['constant_frequency'],*blind[session]['sensitivity']]:
            estimate=geodetic_to_ecef(*np.deg2rad([row['latitude_deg'],row['longitude_deg']]),0)
            angle=np.arctan2(np.linalg.norm(np.cross(estimate/np.linalg.norm(estimate),target/np.linalg.norm(target))),estimate@target/(np.linalg.norm(estimate)*np.linalg.norm(target)))
            scores.append(dict(scenario=row.get('scenario','primary'),latitude_deg=row['latitude_deg'],longitude_deg=row['longitude_deg'],
                nominal_reference_surface_distance_m=float(WGS84_A*angle),altitude_error_m=None))
        result[session]=dict(reference_lat_deg=float(lat),reference_lon_deg=float(lon),reference_height_m=None,
            reference_horizontal_uncertainty_m=None,comparison_method='Approximate WGS84-radius surface arc, not certified truth accuracy',scores=scores)
    return result


def run(args):
    out=args.output;out.mkdir(parents=True,exist_ok=False)
    sources={'five_minute':ROOT/'docs/independent_iridium/assessment_v3/frequency_observations.jsonl',
             'ten_minute':ROOT/'docs/stage96/ten_minute_recovery/frequency_observations.jsonl'}
    coords=[json.loads(s) for s in (ROOT/'docs/stage96_identity_release/coordinate_records.jsonl').read_text().splitlines()]
    seeds=list(global_seeds(args.globe_seeds));blind={};display={}
    save(out/'policy.json',dict(blind=True,receiver_reference_read='after both blind session outputs are frozen',
        chronological_train_fraction='first floor(2N/3) observations; last remainder held out',
        offsets='persistent unconstrained per-satellite combined TX/RX intercepts, shared receiver drift',
        UTC='one unknown +/-60s shift per session, no primary SV timing constraint',altitude_envelope_m=[-1000,10000],
        independent_height_evidence=None,globe_points=args.globe_seeds,lag_initializations=[-50,0,50],
        supplemental_initializations='5x5 grid +/-4deg around training-only decoded beam-ground median; lags 0 and training-SV fit. No beam constraint or receiver reference.',
        satellite_associations='orbit-derived unique within supplied catalog and timing search',sessions_linked=False,
        calibrated_measurement_covariance=None,production_admitted=0))
    for session,path in sources.items():
        folder=out/session;folder.mkdir()
        rows=sorted([json.loads(s) for s in path.read_text().splitlines() if strict(json.loads(s))],key=lambda r:r['relative_time_hypothesis_s'])
        t=np.array([r['relative_time_hypothesis_s'] for r in rows]);y=np.array([r['received_rf_hypothesis_hz']-(1626000000+6.5e6/24) for r in rows]);train=np.arange(len(t))<2*len(t)//3
        model=MultiPass(args.matches,session,rows,args.tle);fit=MultiFit(model,t,y,train)
        timing=coordinate_training_lag(model,t,train,coords)
        extra,beam_seed_info=training_beam_seeds(coords,session,max(t[train]),timing)
        session_seeds=seeds+extra
        print('Blind RF fit',session,len(rows),'rows, satellites',model.norad_for_id,flush=True)
        trials=search(fit,session_seeds);table(folder/'multistart.csv',trials);best=choose_record(trials);best['scenario']='primary_free_offsets_drift_UTC';exact_check(fit,best)
        nodrift=MultiFit(model,t,y,train,drift=False);nn=search(nodrift,session_seeds);table(folder/'constant_frequency_multistart.csv',nn)
        nb=choose_record(nn);nb['scenario']='drift_fixed_zero';exact_check(nodrift,nb)
        successful=sorted([r for r in trials if r['success'] and r['minimum_train_elevation_deg']>=0],key=lambda r:r['train_rms_hz'])
        profile_seeds=[parameters(r) for r in successful[:4]]+[parameters(best),parameters(nb)];sensitivity=[]
        for shift in [timing['shift_s']+d for d in [-1,-.1,0,.1,1]]:
            f=MultiFit(model,t,y,train,fixed={3:shift});rr=choose_record(search(f,profile_seeds));rr['scenario']='fixed_training_SV_timing_'+str(shift);exact_check(f,rr);sensitivity.append(rr)
        for h in [-1,0,1,3,10]:
            f=MultiFit(model,t,y,train,fixed={2:h});rr=choose_record(search(f,profile_seeds));rr['scenario']='hypothetical_fixed_height_'+str(h*1000);exact_check(f,rr);sensitivity.append(rr)
        f=MultiFit(model,t,y,train,shared_offset=True);rr=choose_record(search(f,profile_seeds));rr['scenario']='assume_equal_TX_offsets';exact_check(f,rr);sensitivity.append(rr)
        table(folder/'sensitivity.csv',sensitivity)
        geometry=geometry_report(model,t,parameters(best),train);save(folder/'observability.json',geometry)
        distinct=[]
        for candidate in successful:
            pos=geodetic_to_ecef(*np.deg2rad(parameters(candidate)[:2]),candidate['altitude_m'])
            if all(np.linalg.norm(pos-geodetic_to_ecef(*np.deg2rad(parameters(d)[:2]),d['altitude_m']))>1000 for d in distinct):distinct.append(candidate)
        exact=model.predict(t,parameters(best),exact=True)[0];total,_,_=fit.linear_fit(exact)
        table(folder/'observations.csv',[dict(observation_id=r['observation_id'],internal_id=int(sid),norad_id=int(norad),relative_s=float(tt),split='train' if tr else 'heldout',
            observed_received_minus_nominal_hz=float(v),predicted_hz=float(p),residual_hz=float(v-p),navigation_admissible=False)
            for r,sid,norad,tt,tr,v,p in zip(rows,model.internal_ids,model.norads,t,train,y,total)])
        blind[session]=dict(primary=best,constant_frequency=nb,sensitivity=sensitivity,observability=geometry,
            distinct_candidates_separated_1km=distinct,coordinate_training_timing=timing,
            signal_derived_initializations=beam_seed_info,globe_start_count=len(seeds),supplemental_start_count=len(extra),
            training_count=int(sum(train)),heldout_count=int(sum(~train)),source_frequency_sha256=digest(path),
            calibrated_position_covariance=None,production_admitted=0)
        display[session]=(t,y,total,train,rows)
        print(session,'primary',best['latitude_deg'],best['longitude_deg'],best['altitude_m'],'RMS',best['train_rms_hz'],best['heldout_rms_hz'],flush=True)
    save(out/'blind_results.json',blind);frozen=digest(out/'blind_results.json')
    evaluation=evaluate_after_freeze(blind);save(out/'evaluation.json',evaluation)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,2,figsize=(13,8),layout='constrained')
    for a,(session,(t,y,p,train,rows)) in zip(axes,display.items()):
        ids=np.array([r['internal_satellite_id'] for r in rows])
        for sid in sorted(set(ids)):
            mask=ids==sid;a[0].scatter(t[mask],y[mask],s=16,label='ID '+str(sid));a[0].plot(t[mask],p[mask],lw=1)
        for mask,label in [(train,'training'),(~train,'chronological heldout')]:a[1].scatter(t[mask],(y-p)[mask],s=16,label=label)
        a[0].set(title=session+' blind conditional fit',ylabel='Received minus nominal (Hz)',xlabel='Session-relative seconds');a[0].legend()
        a[1].set(ylabel='Residual Hz',xlabel='Session-relative seconds');a[1].legend()
    fig.savefig(out/'multisatellite_RF_fits.png',dpi=150);plt.close(fig)
    if digest(out/'blind_results.json')!=frozen:raise RuntimeError('blind results changed after reference evaluation')
    summary=dict(status='OFFLINE_EXPERIMENT_COMPLETED',assessment='CONDITIONAL_NUMERICAL_RESULTS_NOT_CALIBRATED_NAVIGATION_ACCURACY',
        sessions={s:dict(primary=blind[s]['primary'],reference_comparison=evaluation[s]['scores'][0],observability=blind[s]['observability']) for s in blind},
        reference_used_only_after_freeze=True,frozen_blind_sha256=frozen,production_admitted=0,sessions_linked=False,
        constellation_source_sha256=digest(args.tle),script_sha256=digest(Path(__file__)))
    save(out/'summary.json',summary);print(json.dumps({s:evaluation[s]['scores'][0] for s in evaluation},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--matches',type=Path,default=ROOT/'docs/stage96_constellation')
    p.add_argument('--tle',type=Path,default=Path('C:/Users/vardh/Downloads/iridium_constellation_oct29_31_2026.txt'))
    p.add_argument('--output',type=Path,required=True);p.add_argument('--globe-seeds',type=int,default=48);run(p.parse_args())
