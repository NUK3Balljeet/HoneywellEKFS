"""Persist explicitly SYNTHETIC CSV protocol fixtures and replay evidence.

No real recording is relabeled, modified, or assigned assumed calibration.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tests'));sys.path.insert(0,str(ROOT/'tools'))
from test_real_sensor_integration import fixture
from replay_real_sensors import run_recording,plot_replay


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',default='docs/stage8_protocol_validation')
    args=parser.parse_args();out=Path(args.output);out.mkdir(parents=True,exist_ok=False)
    summary={}
    for kind in ['external_async','stage72_static']:
        dest=out/kind;dest.mkdir()
        path,c,config,rows,write,save=fixture(dest,n=100,asynchronous=kind=='external_async')
        if kind=='stage72_static':
            initial=config['initialization'];initial.update(method='stage72_static',window_start_s=.04,window_end_s=2.,
                independent_rest_evidence='SYNTHETIC fixture constraint, not real contact evidence',
                policy=dict(minimum_duration_s=1.5,maximum_force_norm_error_mps2=.3,maximum_rate_radps=.003,
                    minimum_field_sine=.1,maximum_attitude_sigma_rad=.14,confidence=.99),
                imu_window_covariance=np.kron(np.eye(50),np.diag([.001**2]*3+[1e-6**2]*3)).tolist())
            save()
        first=run_recording(path,dest/'contract.json',dest/'configuration.json')
        second=run_recording(path,dest/'contract.json',dest/'configuration.json')
        with (dest/'replay.json').open('x') as f:json.dump(first,f,indent=2,allow_nan=False)
        plot_replay(first,dest)
        matrices=[np.array(r['joint_covariance']) for r in first['history']]
        mineig=1.
        for p in matrices:
            scale=np.sqrt(np.diag(p));mineig=min(mineig,float(np.linalg.eigvalsh(p/scale[:,None]/scale[None,:])[0]))
        start=first['history'][0];final=first['history'][-1]
        s=dict(scenario_kind='synthetic_test_fixture',status=first['status'],identical_repeated_results=first==second,
            initial_time_s=start['time_s'],final_time_s=final['time_s'],samples=len(first['history']),
            innovations=len(first['innovations']),minimum_scaled_joint_eigenvalue=mineig,
            maximum_covariance_asymmetry=max(float(np.max(np.abs(p-p.T))) for p in matrices),
            final_displacement_from_seed_m=float(np.linalg.norm(np.array(final['state'][:3])-start['state'][:3])),
            final_speed_mps=float(np.linalg.norm(final['state'][3:6])),
            final_accel_bias_norm_mps2=float(np.linalg.norm(final['state'][10:13])),
            final_gyro_bias_norm_radps=float(np.linalg.norm(final['state'][13:16])),
            accepted_updates=sum(r['accepted'] for r in first['innovations']),RF_used=False)
        summary[kind]=s
        if first['status']!='completed' or first!=second or mineig< -1e-10:raise RuntimeError('protocol validation failed')
        print(kind,s,flush=True)
    with (out/'summary.json').open('x') as f:json.dump(summary,f,indent=2)


if __name__=='__main__':main()
