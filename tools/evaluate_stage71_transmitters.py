"""Retain extra high-transmitter-uncertainty cases, including all refusals."""
import json
from pathlib import Path
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav.simulation.config import Parameters,OFFSETS_M
from honeywell_nav.simulation.truth import trajectory_inputs,synthetic_world,ORIGIN,NED
from honeywell_nav.simulation.coarse_cases import batch_inputs
from analyze_stage71_consistency import geometry


def main():
    p=Parameters();g=geometry();rows=[]
    for kind in ['stationary','moving']:
        ins=trajectory_inputs(p,kind,g)
        for seed in [7007,*range(712000,712030)]:
            if kind=='stationary' and seed!=7007:continue
            world=synthetic_world(p,ins,g,seed=seed,profile='transmitter_uncertainty')
            for offset in (OFFSETS_M if seed==7007 else [20000]):
                problem=batch_inputs(p,g,world,ORIGIN+NED@np.array([.6,.8,0])*offset,ins.velocity[0]+NED@np.array([.2,-.1,-.1]))
                s=problem.solve(multistart=True)
                rows.append({'trajectory':kind,'seed':seed,'offset_m':offset,'candidate':s,
                    'scoring_ONLY_position_error_m':float(np.linalg.norm(ins.position[350]-s['mean'][:3]))})
    def encode(x):
        if isinstance(x,np.ndarray):return x.tolist()
        if isinstance(x,np.generic):return x.item()
        raise TypeError(type(x).__name__)
    with (ROOT/'docs/stage71_v1/transmitter_uncertainty_cases.json').open('x',encoding='utf-8') as f:json.dump(rows,f,indent=2,default=encode,allow_nan=False)
    print('high-TX trials',len(rows),'accepted',sum(r['candidate']['accepted'] for r in rows),flush=True)


if __name__=='__main__':main()
