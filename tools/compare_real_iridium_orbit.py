"""Offline conditional RF/SGP4 comparison; never creates EKF measurements."""
import argparse
import csv
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import numpy as np
from scipy.interpolate import CubicSpline
from scipy.optimize import minimize_scalar
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from honeywell_nav.frames import geodetic_to_ecef, ned_to_ecef
from honeywell_nav.orbits.tle import load_tles, select_tle
from honeywell_nav.orbits.time_frames import ArchivedTimeFrames, UtcEpoch
from honeywell_nav.orbits.propagation import OrbitPropagator

F0 = 1626000000 + 6.5*1000000/24
START = datetime(2026, 10, 30, 23, 59, tzinfo=timezone.utc)
SOURCE = 'Space-Track GP_HISTORY; direct download reported by user; retrieval UTC unspecified; exact prior-team set unknown'

def epoch(seconds):
    return UtcEpoch((START+timedelta(seconds=float(seconds))).isoformat(timespec='microseconds').replace('+00:00','Z'))

def signed_doppler(r, v, receiver):
    line = np.asarray(r)-receiver
    return -F0/299792458 * np.sum(line*np.asarray(v), axis=-1)/np.linalg.norm(line, axis=-1)

def fit_offset(measured, predicted, train):
    offset = float(np.mean((measured-predicted)[train]))
    residual = measured-predicted-offset
    return dict(offset_hz=offset, train_rms_hz=float(np.sqrt(np.mean(residual[train]**2))),
                heldout_rms_hz=float(np.sqrt(np.mean(residual[~train]**2))))

def table(path, rows):
    with path.open('x', newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)

def run(tle_path, out):
    out.mkdir(parents=True, exist_ok=False)
    raw_hash=hashlib.sha256(tle_path.read_bytes()).hexdigest()
    records=load_tles(tle_path, source=SOURCE)
    if len(records)!=10 or any(r.norad_id!=43931 or not '2026-10-29'<=r.epoch_utc.isot[:10]<='2026-10-31' for r in records):
        raise ValueError('Expected ten October29-31 NORAD43931 records')
    data=ROOT/'tests/data/orbits'
    frames=ArchivedTimeFrames(data/'finals2000A.all',data/'Leap_Second.dat',allow_predictive_eop=True,
                              provenance='Existing archived IERS snapshot; predictive EOP explicitly allowed for diagnostic only')
    service=OrbitPropagator(frames, maximum_tle_age_days=3)
    selected=select_tle(records,43931,epoch(0),frames)
    rows=[json.loads(s) for s in (ROOT/'docs/independent_iridium/assessment_v3/frequency_observations.jsonl').read_text().splitlines()]
    def subset(identity, strict=True):
        return sorted([r for r in rows if r['protocol_identity_validated'] and r['internal_satellite_id']==identity
                       and r['valid_frequency_consistency'] and (r['autocorrelation_crosscheck_pass'] or not strict)],key=lambda r:r['relative_time_hypothesis_s'])
    obs=subset(67); t=np.array([r['relative_time_hypothesis_s'] for r in obs]); y=np.array([r['received_rf_hypothesis_hz']-F0 for r in obs])
    train=np.arange(len(t))%2==0 # fixed chronological alternating split, before fitting
    lat,lon=np.deg2rad([44.987777,-93.234399]);receiver=geodetic_to_ecef(lat,lon,0)
    def predict(record,times,site=receiver):
        states=[service.propagate(record,epoch(s)) for s in times]
        return signed_doppler(np.array([s.position_e_m for s in states]),np.array([s.velocity_e_mps for s in states]),site),states
    # Grid interpolation only accelerates timing exploration; fitted result repropagated exactly.
    grid=np.arange(-60,360.001,1.)
    curve,_=predict(selected,grid);spline=CubicSpline(grid,curve)
    def score(lag):return fit_offset(y,spline(t+lag),train)['train_rms_hz']**2
    lag_grid=np.arange(-60,60.001,1.)
    scores=[score(s) for s in lag_grid]; k=int(np.argmin(scores))
    lo,hi=max(-60,lag_grid[k]-1),min(60,lag_grid[k]+1)
    opt=minimize_scalar(score,bounds=(lo,hi),method='bounded')
    lag=float(opt.x);p0,states0=predict(selected,t);p,states=predict(selected,t+lag)
    fixed=fit_offset(y,p0,train);fitted=fit_offset(y,p,train)
    residual=y-p-fitted['offset_hz']
    chronological=np.arange(len(t)) < (2*len(t)//3)
    def block_score(s):return fit_offset(y,spline(t+s),chronological)['train_rms_hz']**2
    bk=int(np.argmin([block_score(s) for s in lag_grid]))
    block_opt=minimize_scalar(block_score,bounds=(max(-60,lag_grid[bk]-1),min(60,lag_grid[bk]+1)),method='bounded')
    block_p,_=predict(selected,t+block_opt.x)
    block_fit=fit_offset(y,block_p,chronological)
    table(out/'observations.csv',[dict(observation_id=r['observation_id'],relative_s=float(s),provisional_utc=epoch(s).isot,
        split='train' if tr else 'heldout',observed_received_minus_channel7_hz=float(m),predicted_zero_lag_hz=float(a),
        predicted_fitted_lag_hz=float(b),residual_hz=float(e),navigation_admissible=False)
        for r,s,tr,m,a,b,e in zip(obs,t,train,y,p0,p,residual)])
    timing=[dict(lag_s=float(s),**fit_offset(y,spline(t+s),train)) for s in lag_grid]
    table(out/'timing_profile.csv',timing)
    table(out/'oscillator_sensitivity.csv',[dict(offset_change_hz=delta,
        train_rms_hz=float(np.sqrt(np.mean((residual[train]-delta)**2))),
        heldout_rms_hz=float(np.sqrt(np.mean((residual[~train]-delta)**2)))) for delta in [-100,-10,-1,0,1,10,100]])
    table(out/'prediction_states.csv',[dict(relative_s=float(s),prediction_utc=epoch(s+lag).isot,
        x_m=float(state.position_e_m[0]),y_m=float(state.position_e_m[1]),z_m=float(state.position_e_m[2]),
        vx_mps=float(state.velocity_e_mps[0]),vy_mps=float(state.velocity_e_mps[1]),vz_mps=float(state.velocity_e_mps[2]),
        predicted_doppler_hz=float(d),tle_age_days=state.tle_age_days) for s,state,d in zip(t,states,p)])
    neighbors=[]
    for record in sorted(records,key=lambda r:r.epoch_utc.isot):
        if record.epoch_utc.isot<=epoch(-60).isot:
            pn,_=predict(record,t+lag)
            neighbors.append(dict(epoch_utc=record.epoch_utc.isot,element_sha256=record.sha256,
                prediction_difference_rms_hz=float(np.sqrt(np.mean((pn-p)**2))),**fit_offset(y,pn,train)))
    table(out/'neighbor_tles.csv',neighbors)
    rr=np.array([s.position_e_m for s in states]);vv=np.array([s.velocity_e_mps for s in states])
    local=ned_to_ecef(lat,lon);locations=[]
    for label,axis,dist in [('north',0,100),('east',1,100),('up',2,-100),('height300m',2,-300)]:
        for sign in ([-1,1] if label!='height300m' else [1]):
            pp=signed_doppler(rr,vv,receiver+sign*dist*local[:,axis])
            locations.append(dict(case=label,displacement_m=float(sign*abs(dist)),prediction_difference_rms_hz=float(np.sqrt(np.mean((pp-p)**2))),**fit_offset(y,pp,train)))
    table(out/'receiver_sensitivity.csv',locations)
    alternate=[]
    for identity in [67,71]:
        for strict in [True,False]:
            sample=subset(identity,strict);tt=np.array([r['relative_time_hypothesis_s'] for r in sample]);yy=np.array([r['received_rf_hypothesis_hz']-F0 for r in sample])
            pp,_=predict(selected,tt+lag);delta=yy-pp
            alternate.append(dict(protocol_id=identity,strict_crosschecks=strict,n=len(sample),
                offset_hz=float(np.mean(delta)),demeaned_all_point_rms_hz=float(np.std(delta)),
                comment='Alternative association diagnostic; not independently identified NORAD'))
    table(out/'identity_selection_sensitivity.csv',alternate)
    # Conditional iid local linearization only; not a calibrated confidence interval.
    derivative=spline(t+lag,1); design=np.column_stack([np.ones(len(t)),derivative])
    covariance=np.linalg.inv(design[train].T@design[train])*np.sum(residual[train]**2)/(sum(train)-2)
    summary=dict(schema='honeywell.real-orbit-comparison/1',tle_path=str(tle_path.resolve()),tle_raw_sha256=raw_hash,
        source_provenance=SOURCE,utc_anchor_verified=False,identity_verified=False,navigation_admissible=False,
        capture_start_hypothesis=epoch(0).isot,nominal_carrier_hz=F0,receiver_lat_deg=44.987777,receiver_lon_deg=-93.234399,
        receiver_ellipsoid_height_hypothesis_m=0,receiver_location_uncertainty_m=None,receiver_height_uncertainty_m=None,
        selected_tle_epoch=selected.epoch_utc.isot,selected_tle_sha256=selected.sha256,selected_line1=selected.line1,selected_line2=selected.line2,
        tle_age_start_days=service.propagate(selected,epoch(0)).tle_age_days,maximum_tle_age_days=3,
        eop_diagnostics=dict(states0[0].eop_diagnostics),count=len(t),train_count=int(sum(train)),heldout_count=int(sum(~train)),
        zero_lag= fixed,fitted_lag_s=lag,lag_convention='prediction evaluated at provisional observation UTC plus lag',
        fitted=fitted,unfitted_rms_hz=float(np.sqrt(np.mean((y-p0)**2))),
        fitted_start_hypothesis=epoch(lag).isot,
        all_point_rms_using_training_fit_hz=float(np.sqrt(np.mean(residual**2))),
        chronological_holdout=dict(train_count=int(sum(chronological)),heldout_count=int(sum(~chronological)),
            train_last_relative_s=float(t[chronological][-1]),heldout_first_relative_s=float(t[~chronological][0]),
            fitted_lag_s=float(block_opt.x),**block_fit),
        narrow_timing_comparisons=[dict(lag_s=float(s),**fit_offset(y,spline(t+s),train)) for s in [-.1,0,.1,1,10,30,42,43,60]],
        conditional_iid_linearized_offset_se_hz=float(np.sqrt(covariance[0,0])),conditional_iid_linearized_lag_se_s=float(np.sqrt(covariance[1,1])),
        frequency_time_parameter_correlation=float(covariance[0,1]/np.sqrt(covariance[0,0]*covariance[1,1])),
        interpolation_exact_prediction_max_difference_hz=float(np.max(np.abs(p-spline(t+lag)))),
        lag_search_bounds_s=[-60,60],total_frequency_uncertainty_hz=None,
        observed_span_hz=[float(min(y)),float(max(y))],predicted_span_hz=[float(min(p0)),float(max(p0))],
        inputs_sha256={str(q.relative_to(ROOT)):hashlib.sha256(q.read_bytes()).hexdigest() for q in [ROOT/'docs/independent_iridium/assessment_v3/frequency_observations.jsonl',Path(__file__)]})
    (out/'summary.json').write_text(json.dumps(summary,indent=2))
    table(out/'tle_inventory.csv',[dict(epoch_utc=r.epoch_utc.isot,element_sha256=r.sha256,selected=r.sha256==selected.sha256) for r in records])
    fig,ax=plt.subplots(2,1,figsize=(11,8),sharex=True)
    ax[0].plot(grid,curve,label='SGP4, provisional UTC; no correction',color='gray')
    ax[0].plot(t,p+fitted['offset_hz'],label='Training-fitted offset and time shift')
    for mask,label in [(train,'Training RF'),(~train,'Held-out RF')]:ax[0].scatter(t[mask],y[mask],label=label,s=20)
    ax[0].set(ylabel='Received minus nominal [Hz]',title='Protocol ID 67 vs candidate NORAD 43931; UTC and identity unverified');ax[0].legend()
    for mask,label in [(train,'Training'),(~train,'Held out')]:ax[1].scatter(t[mask],residual[mask],label=label)
    ax[1].axhline(0,color='gray');ax[1].set(xlabel='Seconds from provisional 23:59 UTC',ylabel='Post-fit residual [Hz]');ax[1].legend()
    ax[0].set_xlim(0,300)
    for a in ax:a.grid(alpha=.25)
    fig.tight_layout();fig.savefig(out/'comparison.png',dpi=160);plt.close(fig)
    fig,ax=plt.subplots(figsize=(9,4));ax.plot(lag_grid,[r['train_rms_hz'] for r in timing],label='Training');ax.plot(lag_grid,[r['heldout_rms_hz'] for r in timing],label='Held out (not optimized)');ax.set(xlabel='Prediction time shift [s]',ylabel='Offset-fitted RMS [Hz]',title='Timing sensitivity; common offset refitted on training only');ax.legend();ax.grid();fig.tight_layout();fig.savefig(out/'timing_profile.png',dpi=160);plt.close(fig)
    if hashlib.sha256(tle_path.read_bytes()).hexdigest()!=raw_hash:raise RuntimeError('Original changed')
    print(json.dumps(summary,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tle',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();run(args.tle,args.output)
