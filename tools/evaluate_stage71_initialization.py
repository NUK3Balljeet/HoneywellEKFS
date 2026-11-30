"""Fixed-window MAP/multistart matrix; scoring never influences acceptance."""

import json
from pathlib import Path
import sys
from time import perf_counter
import numpy as np
from scipy.spatial.transform import Rotation

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT/'tools'))
from honeywell_nav.simulation.config import Parameters,OFFSETS_M,profile_values
from honeywell_nav.simulation.truth import trajectory_inputs,synthetic_world,ORIGIN,NED
from honeywell_nav.simulation.coarse_cases import batch_inputs,gyro_pose_at,make_handoff
from honeywell_nav.simulation.experiment import run
from honeywell_nav.state import OscillatorState
from analyze_stage71_consistency import geometry,save,OUT


def serial(data):
    if isinstance(data,np.ndarray):return data.tolist()
    if isinstance(data,np.generic):return data.item()
    raise TypeError(type(data).__name__)


def write(name,data):
    with (OUT/name).open('x',encoding='utf-8') as f:json.dump(data,f,indent=2,default=serial,allow_nan=False);f.write('\n')


def initial_pose(p,inputs,position,velocity,knobs):
    q=Rotation.from_matrix(inputs.rotation[0]@Rotation.from_euler('xyz',[2,-1,10],degrees=True).as_matrix()).as_quat()
    state=OscillatorState(position,velocity,np.r_[q[3],q[:3]])
    cov=np.diag(np.r_[np.ones(3)*1000**2,np.ones(3)*.5**2,np.deg2rad([5,5,20])**2,
        np.ones(3)*.03**2,np.ones(3)*.0003**2,knobs['clock_sigma']**2,knobs['clock_drift_sigma']**2])
    return state,cov


def main():
    p=Parameters();g=geometry();matrix=[];counter=0
    for kind in ['stationary','moving']:
        inputs=trajectory_inputs(p,kind,g)
        for profile in ['baseline','poor_geometry','clock_uncertainty']:
            world=synthetic_world(p,inputs,g,seed=7007,profile=profile);knobs=profile_values(p,profile)
            # The same available initial velocity belief as the original fixed-prior run.
            velocity_belief=inputs.velocity[0]+NED@np.array([.2,-.1,-.1])
            pose,cov=initial_pose(p,inputs,ORIGIN,velocity_belief,knobs)
            pose_at,pose_cov=gyro_pose_at(p,world,pose,cov,35)
            for offset in OFFSETS_M:
                counter+=1;belief=ORIGIN+NED@np.array([.6,.8,0])*offset
                problem=batch_inputs(p,g,world,belief,velocity_belief)
                start=perf_counter();single=problem.solve(multistart=False);multi=problem.solve(multistart=True)
                row={'trajectory':kind,'profile':profile,'offset_m':offset,'seed':7007,'single':single,'multi':multi,
                    'coarse_compute_s':perf_counter()-start}
                for name in ['single','multi']:
                    s=row[name]
                    if 'mean' in s:
                        index=round(s['time_s']/p.dt_s);e=inputs.position[index]-s['mean'][:3]
                        s['scoring_ONLY_position_error_m']=float(np.linalg.norm(e))
                        s['scoring_ONLY_velocity_error_mps']=float(np.linalg.norm(inputs.velocity[index]-s['mean'][3:6]))
                if multi['accepted']:
                    handoff=make_handoff(multi,pose_at,pose_cov)
                    result=run(p,g,world,configuration='full',initial_horizontal_error_m=offset,handoff=handoff,diagnostics=True)
                    write(f'handoff_{counter:02d}.json',result);row['handoff_result']=result['summary']
                else:row['handoff_result']=None
                write(f'coarse_{counter:02d}.json',row);matrix.append(row)
                print('coarse',counter,kind,profile,offset,multi['accepted'],multi['reason'],
                    'r95',multi.get('horizontal_95_major_m'),'final',None if row['handoff_result'] is None else row['handoff_result']['final_position_error_m'],flush=True)
    write('initialization_matrix.json',matrix)
    # Independent repeated data/clock/transmitter draws, including explicit failures.
    mc=[]
    for profile in ['baseline','poor_geometry','clock_uncertainty','imu_mismatch']:
        for seed in range(30):
            ins=trajectory_inputs(p,'moving',g)
            world=synthetic_world(p,ins,g,seed=712000+seed,profile=profile)
            belief=ORIGIN+NED@np.array([12000,16000,0]);velocity=ins.velocity[0]+NED@np.array([.2,-.1,-.1])
            problem=batch_inputs(p,g,world,belief,velocity);s=problem.solve(multistart=True)
            row={'profile':profile,'seed':seed,'accepted':s['accepted'],'reason':s['reason'],'candidate':s}
            if 'mean' in s:
                index=round(s['time_s']/p.dt_s);error=ins.position[index]-s['mean'][:3]
                local=NED.T@s['covariance'][:3,:3]@NED;e=NED.T@error
                from scipy.stats import chi2
                row.update(position_error_m=float(np.linalg.norm(error)),
                    horizontal_95_coverage=bool(e[:2]@np.linalg.solve(local[:2,:2],e[:2])<=chi2.ppf(.95,2)),
                    vertical_95_coverage=bool(abs(e[2])<=1.959963984540054*np.sqrt(local[2,2])),
                    clock_offset_error=float(world['y'][index]-s['mean'][6]),
                    clock_offset_sigma=float(np.sqrt(s['covariance'][6,6])))
            mc.append(row)
            if (seed+1)%10==0:print('coarse MC',profile,seed+1,'/30',flush=True)
        write('coarse_mc_'+profile+'.json',[x for x in mc if x['profile']==profile])
    write('coarse_mc_all.json',mc)
    print('Initialization analysis complete',flush=True)


if __name__=='__main__':main()
