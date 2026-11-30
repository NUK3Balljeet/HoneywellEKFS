"""Stage 7.1 preserved-baseline replay, isolation and prior-sampled Monte Carlo."""

from dataclasses import asdict,replace
import json
from pathlib import Path
import sys
import numpy as np
from scipy.stats import chi2,binomtest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav.simulation.config import Parameters
from honeywell_nav.simulation.truth import trajectory_inputs,synthetic_world,NED,ideal_imu,trajectory
from honeywell_nav.simulation.experiment import run
from honeywell_nav.simulation.consistency import decompose,nonlinear_force_moments

OUT=ROOT/'docs/stage71_v1';OUT.mkdir(parents=True,exist_ok=True)


def save(name,data):
    with (OUT/name).open('x',encoding='utf-8') as f:json.dump(data,f,indent=2,allow_nan=False);f.write('\n')


def geometry(duration=180):
    with np.load(ROOT/'docs/navigation_validation_v2/november_geometry.npz',allow_pickle=False) as a:
        g={k:a[k].item() if a[k].shape==() else a[k].copy() for k in a.files}
    mask=g['times_s']<=duration
    for k in ['times_s','position_m','velocity_mps','position_plus_m','position_minus_m']:g[k]=g[k][mask]
    return g


def main():
    p=Parameters();g=geometry();results=[]
    cases=[('stationary','mag_baro',(2,-1,10),None,.1),('moving','mag_baro',(2,-1,10),None,.1),
        ('stationary','imu',(2,-1,10),None,.1),('stationary','mag_baro',(2,-1,10),['magnetic'],.1),
        ('stationary','mag_baro',(2,-1,10),['pressure'],.1),
        ('stationary','mag_baro',(0,0,0),None,.1),('stationary','mag_baro',(.2,-.1,1),None,.1),
        ('stationary','mag_baro',(0,0,10),None,.1),('stationary','mag_baro',(2,-1,0),None,.1),
        ('stationary','mag_baro',(2,-1,10),None,.05)]
    inputs={kind:trajectory_inputs(p,kind,g) for kind in ['stationary','moving']}
    for i,(kind,config,angle,sensors,step) in enumerate(cases):
        w=synthetic_world(p,inputs[kind],g,seed=7007,profile='baseline')
        r=run(p,g,w,configuration=config,initial_horizontal_error_m=500,diagnostics=True,
            initial_attitude_error_deg=angle,enabled_sensors=sensors,max_step_s=step)
        last=r['history'][-1];r['decomposition']=decompose(last['error_vector'],last['covariance'])
        r['isolation']={'attitude_error_deg':angle,'sensors':sensors,'max_step_s':step}
        if i in (0,1):
            old=next((ROOT/'docs/navigation_validation_v2').glob('*'+kind+'_baseline_mag_baro_500m_seed7007.json'))
            reference=json.loads(old.read_text())['summary']
            r['baseline_replay_difference_nees15']=r['summary']['final_nees_15']-reference['final_nees_15']
        save(f'isolation_{i:02d}.json',r);results.append({**r['summary'],'decomposition':r['decomposition'],'isolation':r['isolation']})
        print('isolation',i,kind,config,angle,sensors,'NEES15',r['summary']['final_nees_15'],flush=True)
    save('isolations_summary.json',results)

    # Independently sampled prior errors; no fixed Stage 7 perturbation masquerades as a Gaussian MC population.
    short=Parameters(duration_s=30);gs=geometry(30);ins=trajectory_inputs(short,'stationary',gs);trials=[]
    for label,config,angles,profile in [('broad_mag_baro','mag_baro',[5,5,20],'baseline'),
        ('narrow_mag_baro','mag_baro',[.5,.5,2],'baseline'),('broad_imu','imu',[5,5,20],'baseline'),
        ('narrow_imu_mismatch','mag_baro',[.5,.5,2],'imu_mismatch')]:
        for seed in range(50):
            w=synthetic_world(short,ins,gs,seed=710000+seed,profile=profile)
            cov=np.diag(np.r_[np.ones(3),np.ones(3)*.5**2,np.deg2rad(angles)**2,np.ones(3)*.03**2,
                np.ones(3)*.0003**2,(2e-7)**2,(1e-9)**2])
            cov[:3,:3]=NED@np.diag([1000**2,1000**2,30**2])@NED.T
            rng=np.random.default_rng(711000+seed);error=np.linalg.cholesky(cov)@rng.normal(size=17)
            r=run(short,gs,w,configuration=config,initial_horizontal_error_m=500,initial_error_vector=error,
                initial_prior_covariance=cov,diagnostics=True)
            last=r['history'][-1]
            trial={'group':label,'seed':seed,'failure':r['summary']['failure'],'final':last,
                'counts':r['summary']['counts'],'decomposition':decompose(last['error_vector'],last['covariance'])}
            trials.append(trial)
            if (seed+1)%10==0:print('MC',label,seed+1,'/50',flush=True)
        save('mc_'+label+'.json',[x for x in trials if x['group']==label])
    summary={}
    for label in sorted({t['group'] for t in trials}):
        selected=[x for x in trials if x['group']==label];good=[x for x in selected if x['failure'] is None]
        values=[x['final']['nees_15'] for x in good]
        coverage={}
        for key in ['horizontal_in_95_ellipse','vertical_in_95_interval']:
            successes=sum(x['final'][key] for x in good);interval=binomtest(successes,len(good)).proportion_ci(.95,method='exact')
            coverage[key]={'fraction':successes/len(good),'count':successes,'n':len(good),'exact_95_interval':[float(interval.low),float(interval.high)]}
        summary[label]={'n':len(selected),'failed':len(selected)-len(good),'mean_nees15':float(np.mean(values)),
            'reference_95_mean_NEES_interval':(chi2.ppf([.025,.975],15*len(good))/len(good)).tolist(),
            'coverage':coverage,'mean_Shapley_allocations':{name:float(np.mean([x['decomposition']['additive_Shapley_conditional_allocations'][name] for x in good]))
                for name in good[0]['decomposition']['marginal_nees']}}
    save('consistency_mc_summary.json',summary)
    accel,_=ideal_imu([0.],'stationary');rotation=trajectory([0.],'stationary')[3][0]
    moments={label:nonlinear_force_moments(accel[0],rotation,np.diag(np.deg2rad(angles)**2),samples=100000)
             for label,angles in [('broad',[5,5,20]),('narrow',[.5,.5,2])]}
    save('nonlinear_force_moments.json',moments)
    print('Consistency analysis complete',flush=True)


if __name__=='__main__':main()
