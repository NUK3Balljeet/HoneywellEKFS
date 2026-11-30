"""Disjoint static acquisition after coarse RF, stationary then moving UAV MC."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
import numpy as np
from scipy.spatial.transform import Rotation
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT/'tools'))
from evaluate_stage72_initialization import fixture, POLICY
from honeywell_nav.attitude_initialization import AttitudeInitializer, apply_to_handoff
from honeywell_nav.simulation.config import Parameters
from honeywell_nav.simulation.truth import trajectory_inputs, synthetic_world, ORIGIN, NED, FIELD_E
from honeywell_nav.simulation.coarse_cases import batch_inputs, make_handoff
from honeywell_nav.simulation.experiment import run
from honeywell_nav.state import OscillatorState
from honeywell_nav.sensor_measurements.common import Acquisition
from honeywell_nav.simulation.consistency import nees
from scipy.stats import chi2
from analyze_stage71_consistency import geometry


def released_inputs(p,g,moving):
    ins=trajectory_inputs(p,'stationary',g)
    if not moving:return ins
    # Analytic acceleration starts after handoff; no artificial velocity jump.
    omega=np.array([0,0,7.292115e-5]);a=NED@np.array([.2,.1,-.02])
    def path(t):
        tau=np.maximum(np.asarray(t)-35,0)
        return ORIGIN+.5*tau[...,None]**2*a
    t=ins.times;tau=np.maximum(t-35,0);r=path(t);v=tau[:,None]*a
    # Exact midpoint held average over 0.1 s, same approximation as baseline.
    tm=(t[:-1]+t[1:])/2;rm=path(tm);vm=np.maximum(tm-35,0)[:,None]*a
    acc=np.where((tm>35)[:,None],a,0)
    gravity=-3.986004418e14*rm/np.linalg.norm(rm,axis=1)[:,None]**3-np.cross(omega,np.cross(omega,rm))
    rot=ins.rotation[0]
    imu=(acc-gravity+2*np.cross(omega,vm))@rot
    rt=g['times_s'];eps=g['range_difference_step_s']
    rates=(np.linalg.norm(g['position_plus_m']-path(rt+eps)[:,None,:],axis=2)-
           np.linalg.norm(g['position_minus_m']-path(rt-eps)[:,None,:],axis=2))/(2*eps)
    return replace(ins,kind='stationary_then_moving',position=r,velocity=v,accel_averaged=imu,rf_range_rates=rates)


def trial(p,g,seed,moving):
    inputs=released_inputs(p,g,moving)
    world=synthetic_world(p,inputs,g,seed=seed,profile='baseline')
    rng=np.random.default_rng(seed+100000)
    # Fixed 20km/velocity offsets: end-to-end results are CONDITIONAL, not a
    # matched coarse-prior NEES test. Static bias draws DO match their prior.
    old_ba=world['ba'][0].copy();old_bg=world['bg'][0].copy()
    ba=rng.normal(size=3)*.03;bg=rng.normal(size=3)*.0003
    world['ba']+=ba-old_ba;world['bg']+=bg-old_bg
    world['imu_a']+=ba-old_ba;world['imu_g']+=bg-old_bg
    problem=batch_inputs(p,g,world,ORIGIN+NED@np.array([12000,16000,0]),NED@np.array([.2,-.1,-.1]))
    coarse=problem.solve(multistart=False)
    row=dict(seed=seed,moving=moving,coarse_accepted=coarse['accepted'],coarse_reason=coarse['reason'])
    if not coarse['accepted']:return row
    s,pc,w,model,m,_,_=fixture(seed,'large')
    k=350;rotation=inputs.rotation[k];q=Rotation.from_matrix(rotation@Rotation.from_rotvec([1.,-.7,.4]).as_matrix()).as_quat()
    pose=OscillatorState(coarse['mean'][:3],coarse['mean'][3:6],np.r_[q[3],q[:3]])
    h=make_handoff(coarse,pose,pc)
    # Disjoint stationary raw samples: no IMU propagation used these samples.
    r=inputs.position[k];omega=np.array([0,0,7.292115e-5])
    gravity=-3.986004418e14*r/np.linalg.norm(r)**3-np.cross(omega,np.cross(omega,r))
    imu_a=np.tile(rotation.T@(-gravity)+world['ba'][k],(21,1))+rng.normal(size=(21,3))*.02
    imu_g=np.tile(rotation.T@omega+world['bg'][k],(21,1))+rng.normal(size=(21,3))*.0002
    w=replace(w,times_s=np.linspace(33,35,21),accelerometer_mps2=imu_a,gyroscope_radps=imu_g)
    model=replace(model,reference=replace(model.reference,valid_to_s=p.duration_s))
    m=model.prepare(h['state'],Acquisition('independent-static-mag',str(seed),'35',35,True),
        rotation.T@FIELD_E+rng.normal(size=3)*.5e-6,np.eye(3)*(.5e-6)**2,unit='T')
    acquired=AttitudeInitializer(POLICY).initialize(h['state'],h['joint_covariance'],w,model,m)
    row.update(attitude_accepted=acquired['accepted'],attitude_reason=acquired['reason'])
    if not acquired['accepted']:return row
    handoff=apply_to_handoff(h,acquired)
    output=run(p,g,world,configuration='full',initial_horizontal_error_m=20000,handoff=handoff,diagnostics=True)
    row.update(summary=output['summary'],initial=output['history'][0],final=output['history'][-1],
        initial_joint_covariance=handoff['joint_covariance'].tolist(), innovations=output['innovations'],
        history=output['history'])
    return row


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',default='docs/stage72_handoff_v1');parser.add_argument('--trials',type=int,default=20)
    args=parser.parse_args();out=Path(args.output);out.mkdir(parents=True,exist_ok=False)
    p=Parameters(duration_s=65);g=geometry(65);summaries={}
    for moving in [False,True]:
        rows=[]
        for k in range(args.trials):
            row=trial(p,g,730000+1000*int(moving)+k,moving);rows.append(row)
            with (out/f'{int(moving)}_{k:02d}.json').open('x') as f:json.dump(row,f,allow_nan=False)
            print('moving',moving,'trial',k,'accepted',row.get('attitude_accepted',False),flush=True)
        accepted=[r for r in rows if r.get('attitude_accepted')]
        good=[r for r in accepted if r['summary']['failure'] is None]
        s=dict(trials=len(rows),coarse_accepted=sum(r['coarse_accepted'] for r in rows),attitude_accepted=len(accepted),numerically_completed=len(good))
        for stage in ['initial','final']:
            for key in ['position_error_m','velocity_error_mps','heading_error_deg','nees_17','horizontal_in_95_ellipse']:
                s[stage+'_mean_'+key]=float(np.mean([r[stage][key] for r in good])) if good else None
            s[stage+'_joint95']=float(np.mean([r[stage]['nees_17']<chi2.ppf(.95,17) for r in good])) if good else None
            s[stage+'_mean_attitude_error_deg']=float(np.mean([np.rad2deg(np.linalg.norm(r[stage]['error_vector'][6:9])) for r in good])) if good else None
            for key,indices in [('accel_bias_error_mps2',slice(9,12)),('gyro_bias_error_radps',slice(12,15))]:
                s[stage+'_mean_'+key]=float(np.mean([np.linalg.norm(r[stage]['error_vector'][indices]) for r in good])) if good else None
        s['sustained_100m_1mps_30s']=sum(r['summary']['position_100m_velocity_1mps_sustained30s_entry_s'] is not None for r in good)
        for kind in ['magnetic','pressure','doppler']:
            innov=[x for r in good for x in r['innovations'] if x['sensor']==kind]
            s[kind+'_mean_nis_per_dof']=float(np.mean([x['nis']/x['dof'] for x in innov])) if innov else None
        summaries['moving' if moving else 'stationary']=s
    with (out/'summary.json').open('x') as f:json.dump(summaries,f,indent=2,allow_nan=False)
    print(json.dumps(summaries,indent=2),flush=True)


if __name__=='__main__':main()
