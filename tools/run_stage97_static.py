"""Stage9.7 blind clock-model/constraint tests with frozen chronological splits.

M0/M1 reuse immutable Stage9.6 global fits and replay their exact predictions.
M2 receives the same 194 globe/signal-derived starts. New constraints/calibration
scenarios are diagnostics, not independent timing/height/frequency measurements.
"""
import argparse
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from stage97_common import *
from run_real_static_positioning import global_seeds
from run_multisatellite_static_positioning import training_beam_seeds,evaluate_after_freeze
from honeywell_nav.frames import geodetic_to_ecef,ned_to_ecef
from honeywell_nav.coarse_initialization import clock_covariance
from honeywell_nav.observability import analyze


def clean_baseline(fit,old):
    row=dict(old)
    for k in ['common_offset_at_train_center_hz','common_drift_hz_per_s','satellite_intercepts_hz','model']:row.pop(k,None)
    row=fit.describe(row);exact_check(fit,row);return row


def geometry(fit,row,t_nom,rf):
    p=parameters(row);_,hr,_,_,_=fit.model.predict(fit.t,p,exact=True);eps=.02
    ht=(fit.model.predict(fit.t,p+[0,0,0,eps],exact=True)[0]-fit.model.predict(fit.t,p-[0,0,0,eps],exact=True)[0])/(2*eps)
    nt=fit.whitened_design;tr=fit.train
    h=solve_triangular(fit.chol,hr[tr],lower=True);clock=solve_triangular(fit.chol,ht[tr],lower=True)
    def project(x,n):return x-n@np.linalg.lstsq(n,x,rcond=None)[0]
    hp=project(h,nt);ct=project(clock,nt);nuisance=np.column_stack((nt,clock));posfree=project(h,nuisance)
    local=ned_to_ecef(*np.deg2rad(p[:2]));budget=[]
    for fixed_height in [False,True]:
        a=hp@local[:,:2] if fixed_height else hp
        sv=np.linalg.svd(a,compute_uv=False);rank=int(sum(sv>sv[0]*1e-10))
        dx=-np.linalg.lstsq(a,ct,rcond=None)[0]
        ned=np.r_[dx,0] if fixed_height else local.T@dx
        gain=float(np.linalg.norm(ned[:2]));budget.append(dict(height_independently_fixed_hypothesis=fixed_height,
            position_rank=rank,dimension=a.shape[1],horizontal_UTC_bias_gain_m_per_s=gain,
            local_UTC_error_allocating_500m_s=None if rank<a.shape[1] or gain<=0 else 500/gain,
            warning='Local single-error bias allocation, not sufficient accuracy specification or confidence bound'))
    jac=np.column_stack((hr,ht,fit.design));scales=np.r_[[1000]*3,1,[10]*len(fit.ids),[.1]*(fit.design.shape[1]-len(fit.ids))]
    report=analyze([jac[tr]],[np.eye(len(scales))],[np.eye(sum(tr))],scales,relative_tolerance=1e-7)
    # Joint timing and frequency effect for a 1ppm error about nominal sample rate.
    ppm_derivative=-ht*t_nom*1e-6-(rf-TUNER)*1e-6
    augmented=np.column_stack((jac,ppm_derivative))
    vals=np.linalg.svd(augmented[tr]*np.r_[scales,10],compute_uv=False)
    svfree=np.linalg.svd(posfree*1000,compute_uv=False)
    return dict(model=fit.mode,scaled_singular_values=report.singular_values.tolist(),rank_at_1e7=report.rank,dimension=len(scales),
        position_nuisance_projected_Hz_per_km=svfree.tolist(),time_fixed_position_Hz_per_km=np.linalg.svd(hp*1000,compute_uv=False).tolist(),
        sample_clock_augmented_singular_values_10ppm_scale=vals.tolist(),UTC_500m_bias_allocations=budget,
        worst_direction_500m_residual_norm_Hz=float(.5*svfree[-1]),
        warning='Unit-Hz objective; no calibrated position confidence region, sample-rate estimate or 500m certification',position_covariance=None)


def run(args):
    out=args.output;out.mkdir(parents=True,exist_ok=False)
    old=json.loads((ROOT/'docs/stage96_multisatellite_release/blind_results.json').read_text())
    coords=[json.loads(s) for s in (ROOT/'docs/stage96_identity_release/coordinate_records.jsonl').read_text().splitlines()]
    timing=json.loads((ROOT/'docs/stage97_timing/timing_models.json').read_text())
    save(out/'policy.json',dict(primary_models=['M0 per-satellite constants','M1 constants + common linear drift','M2 per-satellite constants and linear trends'],
        primary_selection='Minimum training BIC among successful visible fits; holdouts never select/tune model',
        baseline_M0_M1='Reuse immutable Stage9.6 194-start fits; replay exact orbit predictions. No need to rerun unchanged optimization.',
        M2_starts='144 deterministic globe/time plus 50 training-beam/time starts, same as Stage9.6',
        primary_height='No surveyed height; broad -1000 to10000m terrestrial envelope, not a measured prior',
        primary_UTC='Free +/-60s per session; no measured UTC calibration',primary_frequency_covariance='Identity numerical weights, not calibrated physical R',
        split='Same first floor(2N/3) observations train; last remainder held out',nonlinear_temperature_model='NOT_RUN: no SDR temperature/reference data',
        receiver_reference_read='Only after both new blind results and all diagnostics are frozen',production_admitted=0))
    blind={};plotdata={};model_rows=[]
    for session in SOURCES:
        folder=out/session;folder.mkdir();rows,t,rf,train=data(session);m=model(session,rows);y=rf-F0
        estimates={};fits={}
        for mode,key in [('M0','constant_frequency'),('M1','primary')]:
            f=FrequencyFit(m,t,y,train,mode=mode);row=clean_baseline(f,old[session][key]);row['scenario']=mode+'_unconstrained'
            row['optimization_source']='Frozen Stage9.6 multistart replay';estimates[mode]=row;fits[mode]=f
        shift=timing[session]['models'][0]['shift_s'];extra,info=training_beam_seeds(coords,session,max(t[train]),dict(shift_s=shift))
        seeds=list(global_seeds(48))+extra;f=FrequencyFit(m,t,y,train,mode='M2');print(session,'new M2 global fit',flush=True)
        checkpoint=None if args.resume is None else args.resume/session/'M2_multistart.csv'
        if checkpoint is not None and checkpoint.exists():
            trials=read_fit_checkpoint(checkpoint)
            if len(trials)!=len(seeds) or any(r['model']!='M2' for r in trials):raise ValueError('incompatible completed-fit checkpoint')
            trials=[f.describe(r) for r in trials]
            save(folder/'checkpoint_provenance.json',dict(path=str(checkpoint),sha256=digest(checkpoint),predictions_and_penalties_replayed=True))
        else:trials=search(f,seeds)
        table(folder/'M2_multistart.csv',trials);row=best(trials);exact_check(f,row);row['scenario']='M2_unconstrained';estimates['M2']=row;fits['M2']=f
        eligible=[r for r in estimates.values() if r['success'] and r.get('physical_visibility_satisfied',True) and r['BIC'] is not None]
        primary=dict(min(eligible,key=lambda r:r['BIC']));mode=primary['model'];f=fits[mode]
        print(session,'training BIC selects',mode,'train/holdout',primary['exact_train_rms_hz'],primary['exact_heldout_rms_hz'],flush=True)
        for name,r in estimates.items():model_rows.append(dict(session=session,model=name,train_RMS_hz=r['exact_train_rms_hz'],heldout_RMS_hz=r['exact_heldout_rms_hz'],k=r['free_parameter_count'],BIC=r['BIC'],AICc=r['AICc'],selected_by_training_BIC=name==mode))
        initial=[parameters(primary),parameters(estimates['M0']),parameters(estimates['M1']),parameters(estimates['M2'])]
        initial.extend([extra[len(extra)//2]] if extra else [])
        diagnostics=[];g={key:geometry(ff,estimates[key],t,rf) for key,ff in fits.items()}
        def execute(label,*,fixed=None,ppm=0,alternative_rf=None,covariance=None):
            tp,fp=correct_sample_clock(t,rf if alternative_rf is None else alternative_rf,ppm)
            ff=FrequencyFit(m,tp,fp-F0,train,mode=mode,fixed=fixed,covariance=covariance)
            rr=best(search(ff,initial));exact_check(ff,rr);rr.update(scenario=label,assumed_sample_rate_error_ppm=ppm,
                independent_timing_calibration=False,independent_height_calibration=False)
            diagnostics.append(rr);return rr,ff
        # Model-family rows are included for post-freeze scoring, never tuning.
        diagnostics.extend(dict(r,scenario=key+'_model_family') for key,r in estimates.items())
        for dt in [-1,-.1,0,.1,1]:execute('coordinate_UTC_fixed_delta_'+str(dt),fixed={3:shift+dt})
        for h in [0,.25,.5]:execute('hypothetical_ellipsoid_height_'+str(h*1000),fixed={2:h})
        conditional,cf=execute('conditional_coordinate_time_and_250m_height',fixed={2:.25,3:shift})
        g['conditional_time_height']=geometry(cf,conditional,t,rf)
        local_steps=[];r0=geodetic_to_ecef(*np.deg2rad(parameters(conditional)[:2]),conditional['altitude_m']);ned=ned_to_ecef(*np.deg2rad(parameters(conditional)[:2]))
        for dt in [-.1,-.05,-.01,.01,.05,.1]:
            rr,ff=execute('local_UTC_250m_delta_'+str(dt),fixed={2:.25,3:shift+dt})
            r1=geodetic_to_ecef(*np.deg2rad(parameters(rr)[:2]),rr['altitude_m']);displacement=ned.T@(r1-r0)
            local_steps.append(dict(UTC_perturbation_s=dt,horizontal_candidate_displacement_m=float(np.linalg.norm(displacement[:2])),reference_receiver_used=False))
        for ppm in [-100,-10,10,100]:execute('coupled_sample_clock_'+str(ppm)+'ppm',ppm=ppm)
        alt=estimator_alternatives(session,rows);table(folder/'estimator_diagnostics.csv',alt)
        for kind,key in [('ML','ML_minus_phase_hz'),('autocorrelation','autocorrelation_minus_phase_hz')]:
            execute('alternative_frequency_estimator_'+kind,alternative_rf=rf+np.array([a[key] for a in alt]))
        for q in [.1,1]:
            covariance=np.eye(len(t))*100+F0**2*clock_covariance(t,t,(q/F0)**2,0)
            execute('hypothetical_common_frequency_RW_'+str(q)+'Hz_per_sqrt_s',covariance=covariance)
        table_union(folder/'sensitivity.csv',diagnostics);save(folder/'observability_and_timing_budget.json',g);table(folder/'local_timing_perturbations.csv',local_steps)
        pred=m.predict(t,parameters(primary),exact=True)[0];total,_,_=f.linear_fit(pred)
        table(folder/'primary_residuals.csv',[dict(observation_id=r['observation_id'],internal_id=int(sid),nominal_sample_index=r['integration_epoch_complex_sample'],
            nominal_relative_s=float(tt),split='train' if tr else 'heldout',observed_offset_hz=float(zz),prediction_hz=float(pp),residual_hz=float(zz-pp),navigation_admitted=False)
            for r,sid,tt,tr,zz,pp in zip(rows,m.internal_ids,t,train,y,total)])
        blind[session]=dict(primary=primary,constant_frequency=estimates['M0'],models=estimates,sensitivity=diagnostics,
            observability=g,conditional_height_time_local_steps=local_steps,training_count=int(sum(train)),heldout_count=int(sum(~train)),
            source_sha256=digest(SOURCES[session]),primary_model_selection='Training BIC only',calibrated_position_covariance=None,production_admitted=0)
        plotdata[session]=(t,y,total,train)
    table(out/'frequency_model_comparison.csv',model_rows)
    save(out/'blind_results.json',blind);frozen=digest(out/'blind_results.json')
    evaluation=evaluate_after_freeze(blind);save(out/'evaluation.json',evaluation)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,1,figsize=(11,8),layout='constrained')
    for ax,(session,(t,y,p,tr)) in zip(axes,plotdata.items()):
        for mask,label in [(tr,'train'),(~tr,'chronological heldout')]:ax.scatter(t[mask],(y-p)[mask],s=16,label=label)
        ax.set(title=session+' '+blind[session]['primary']['model']+' selected on training BIC',xlabel='Nominal sample seconds',ylabel='Frequency residual Hz');ax.legend();ax.grid(alpha=.2)
    fig.savefig(out/'frequency_residuals.png',dpi=150);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(12,4),layout='constrained')
    for ax,session in zip(axes,blind):
        for name in ['M0','M1','M2']:
            values=blind[session]['observability'][name]['position_nuisance_projected_Hz_per_km'];ax.semilogy(range(1,len(values)+1),np.maximum(values,1e-15),'o-',label=name)
        ax.set(title=session,xlabel='Position singular index',ylabel='Nuisance-projected sensitivity Hz/km');ax.legend();ax.grid(alpha=.2)
    fig.savefig(out/'clock_model_observability.png',dpi=150);plt.close(fig)
    if digest(out/'blind_results.json')!=frozen:raise RuntimeError('blind results altered after reference evaluation')
    save(out/'summary.json',dict(status='COMPLETED',assessment='500M_REQUIREMENT_NOT_DEMONSTRATED',frozen_blind_sha256=frozen,
        sessions={s:dict(selected_model=b['primary']['model'],primary=b['primary'],nominal_reference_comparison=evaluation[s]['scores'][0]) for s,b in blind.items()},
        position_covariance=None,production_admitted=0,script_sha256=digest(Path(__file__)),helper_sha256=digest(ROOT/'tools/stage97_common.py')))
    print(json.dumps({s:evaluation[s]['scores'][0] for s in evaluation},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--resume',type=Path,help='Optional completed M2 multistart checkpoint directory; predictions are re-evaluated')
    run(p.parse_args())
