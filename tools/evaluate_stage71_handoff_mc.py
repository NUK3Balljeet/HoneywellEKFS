"""Conditional end-to-end MC following accepted coarse trials; retain failures.

Reuse archived fit outputs, not training observations. This ensemble retains
the fixed initial velocity/attitude errors of Stage 7; it is NOT a prior-drawn
test of chi-square NEES calibration. See the separate prior-sampled experiment.
"""
import json
from pathlib import Path
import sys
import numpy as np

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav.simulation.config import Parameters,profile_values
from honeywell_nav.simulation.truth import trajectory_inputs,synthetic_world,ORIGIN,NED
from honeywell_nav.simulation.coarse_cases import gyro_pose_at,make_handoff
from honeywell_nav.simulation.experiment import run
from analyze_stage71_consistency import geometry
from evaluate_stage71_initialization import initial_pose


def main():
    out=ROOT/'docs/stage71_v1';p=Parameters();g=geometry();ins=trajectory_inputs(p,'moving',g);rows=[]
    for trial in json.loads((out/'coarse_mc_baseline.json').read_text()):
        row={'seed':trial['seed'],'accepted':trial['accepted'],'coarse_reason':trial['reason']}
        if trial['accepted']:
            solution=trial['candidate'];solution['mean']=np.asarray(solution['mean']);solution['covariance']=np.asarray(solution['covariance'])
            world=synthetic_world(p,ins,g,seed=712000+trial['seed'],profile='baseline')
            velocity=ins.velocity[0]+NED@np.array([.2,-.1,-.1])
            state,cov=initial_pose(p,ins,ORIGIN,velocity,profile_values(p,'baseline'))
            pose,pcov=gyro_pose_at(p,world,state,cov,35)
            result=run(p,g,world,configuration='full',initial_horizontal_error_m=20000,
                handoff=make_handoff(solution,pose,pcov),diagnostics=True)
            with (out/f'handoff_mc_{trial["seed"]:02d}.json').open('x',encoding='utf-8') as f:json.dump(result,f,allow_nan=False)
            row.update(summary=result['summary'],final=result['history'][-1])
        rows.append(row);print('handoff MC',trial['seed'],row['accepted'],flush=True)
    with (out/'handoff_mc_summary.json').open('x',encoding='utf-8') as f:json.dump(rows,f,indent=2,allow_nan=False)


if __name__=='__main__':main()
