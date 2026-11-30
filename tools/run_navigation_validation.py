"""Reproduce Stage 7 synthetic-only matrix. New output directory required.

For repeatable small-matrix timings set OPENBLAS_NUM_THREADS=1, OMP_NUM_THREADS=1
before launching Python. No wall-clock acquisition latency is simulated/measured.
"""

import argparse
import csv
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
from time import perf_counter

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.stats import chi2

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav.simulation.config import Parameters,OFFSETS_M,CONFIGURATIONS,PROFILES
from honeywell_nav.simulation.orbits import prepare_geometry
from honeywell_nav.simulation.truth import trajectory_inputs,synthetic_world
from honeywell_nav.simulation.experiment import run
from honeywell_nav.recorded_iridium.provenance import load_snapshot,file_fingerprint


def save(path,data):
    with path.open('x',encoding='utf-8') as f:json.dump(data,f,indent=2,sort_keys=True,allow_nan=False);f.write('\n')


def plots(results,out):
    plt.rcParams.update({'font.size':10,'axes.grid':True,'grid.alpha':.2})
    colors={'imu':'tab:gray','mag_baro':'tab:orange','full':'tab:blue'}
    fig,axes=plt.subplots(2,5,figsize=(17,7),layout='constrained',sharex=True)
    for row,kind in enumerate(['stationary','moving']):
        for col,offset in enumerate(OFFSETS_M):
            for result in results:
                s=result['summary']
                if s['trajectory']!=kind or s['profile']!='baseline' or s['seed']!=7007 or s['initial_horizontal_error_m']!=offset or s.get('mesh_refinement'):continue
                h=result['history'];axes[row,col].semilogy([x['time_s'] for x in h],np.maximum(1e-3,[x['position_error_m'] for x in h]),label=s['configuration'],color=colors[s['configuration']])
            axes[row,col].axhline(500,color='k',ls=':',lw=.7)
            axes[row,col].set(title=f'{kind}: initial {offset:g} m',xlabel='Time [s]',ylabel='3D position error [m]')
    axes[0,0].legend(fontsize=8)
    fig.suptitle('Synthetic measurements, November SGP4 geometry — fixed priors/no tuning; dotted line 500 m')
    fig.savefig(out/'initialization_matrix.png',dpi=160);plt.close(fig)

    fig,axes=plt.subplots(2,3,figsize=(14,8),layout='constrained')
    for row,kind in enumerate(['stationary','moving']):
        case=next(r for r in results if r['summary']['trajectory']==kind and r['summary']['configuration']=='full' and r['summary']['initial_horizontal_error_m']==500 and r['summary']['profile']=='baseline' and r['summary']['seed']==7007 and not r['summary'].get('mesh_refinement'))
        h=case['history'];times=[x['time_s'] for x in h]
        truth=np.array([x['position_truth_ned_m'] for x in h]);est=np.array([x['position_estimate_ned_m'] for x in h])
        axes[row,0].plot(truth[:,1],truth[:,0],label='analytic truth');axes[row,0].plot(est[:,1],est[:,0],label='estimate');axes[row,0].set(xlabel='East [m]',ylabel='North [m]',title=kind+' horizontal trajectory');axes[row,0].legend(fontsize=8)
        axes[row,1].plot(times,[x['horizontal_error_m'] for x in h],label='horizontal error')
        axes[row,1].plot(times,[x['horizontal_95_ellipse_major_m'] for x in h],'--',label='95% ellipse major semi-axis')
        axes[row,1].set(title=kind+' position uncertainty',xlabel='Time [s]',ylabel='Meters');axes[row,1].legend(fontsize=8)
        axes[row,2].plot(times,[x['heading_error_deg'] for x in h],label='heading error')
        sigma=np.array([x['heading_sigma_deg'] for x in h]);axes[row,2].fill_between(times,-1.96*sigma,1.96*sigma,alpha=.2,label='±1.96 marginal sigma')
        axes[row,2].set(title=kind+' heading',xlabel='Time [s]',ylabel='Degrees');axes[row,2].legend(fontsize=8)
    fig.suptitle('Representative full-fusion runs: 500 m initialization; ALL IMU, magnetic, pressure and RF values synthetic')
    fig.savefig(out/'trajectory_uncertainty_heading.png',dpi=160);plt.close(fig)

    fig,axes=plt.subplots(2,3,figsize=(14,8),layout='constrained')
    for row,kind in enumerate(['stationary','moving']):
        for r in results:
            s=r['summary']
            if s['trajectory']!=kind or s['configuration']!='full' or s['initial_horizontal_error_m']!=500 or s['seed']!=7007 or s.get('mesh_refinement'):continue
            h=r['history'];axes[row,0].semilogy([x['time_s'] for x in h],np.maximum(1e-3,[x['position_error_m'] for x in h]),label=s['profile'])
            if s['profile'] in ['baseline','dropout','poor_geometry']:
                axes[row,1].step([x['time_s'] for x in r['rf_geometry']],[x['links'] for x in r['rf_geometry']],where='post',label=s['profile'])
            if s['profile']=='baseline':
                singular=s['observability'].get('scaled_singular_values',[]);axes[row,2].semilogy(range(1,len(singular)+1),np.maximum(1e-20,singular),'o-')
                axes[row,2].set(title=kind+' augmented local observability',xlabel='Singular-value index',ylabel='Scaled/whitened singular value')
        axes[row,0].axhline(500,color='k',ls=':');axes[row,0].set(title=kind+' predefined stress profiles',xlabel='Time [s]',ylabel='3D position error [m]');axes[row,0].legend(fontsize=7)
        axes[row,1].set(title=kind+' acquired link counts',xlabel='Time [s]',ylabel='Available links');axes[row,1].legend(fontsize=8)
    fig.suptitle('Synthetic stress/geometry diagnostics; observability includes persistent nuisance columns')
    fig.savefig(out/'stress_geometry_observability.png',dpi=160);plt.close(fig)

    fig,axes=plt.subplots(2,3,figsize=(14,8),layout='constrained')
    for row,kind in enumerate(['stationary','moving']):
        cases=[r for r in results if r['summary']['trajectory']==kind and r['summary']['configuration']=='full' and r['summary']['profile']=='baseline' and r['summary']['initial_horizontal_error_m']==500 and not r['summary'].get('mesh_refinement')]
        for r in cases:
            h=r['history'];axes[row,0].plot([x['time_s'] for x in h],[x['nees_17']/17 for x in h],alpha=.6,lw=.8)
            axes[row,2].plot([x['time_s'] for x in h],np.array([x['clock_offset_error'] for x in h])*1e9,alpha=.6,lw=.8)
        axes[row,0].axhspan(chi2.ppf(.025,17)/17,chi2.ppf(.975,17)/17,alpha=.15,color='k')
        axes[row,0].set(title=kind+' NEES/17, five seeds',xlabel='Time [s]',ylabel='Normalized NEES')
        for sensor in ['magnetic','pressure','doppler']:
            values=[x['nis']/x['dof'] for r in cases for x in r['innovations'] if x['sensor']==sensor]
            axes[row,1].hist(np.log10(np.maximum(values,1e-8)),bins=40,histtype='step',label=sensor)
        axes[row,1].set(title=kind+' all attempted innovations',xlabel='log10(NIS / measurement dimension)',ylabel='Count');axes[row,1].legend(fontsize=8)
        axes[row,2].set(title=kind+' receiver frequency offset error',xlabel='Time [s]',ylabel='Fractional error × 1e9')
    fig.suptitle('Descriptive NIS/NEES; fixed initial position errors, correlated time samples and gating preclude a formal consistency claim')
    fig.savefig(out/'nees_nis_clock.png',dpi=160);plt.close(fig)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--geometry-cache',type=Path,help='Reuse an exact-epoch NPZ produced by this script; metadata are verified')
    args=parser.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
    p=Parameters()
    save(out/'parameters.json',{'parameters':asdict(p),'epoch_utc':'2026-11-14T12:00:00Z',
        'profiles':PROFILES,'initial_offsets_m':OFFSETS_M,'configurations':CONFIGURATIONS,'main_seed':7007,
        'all_measurements_synthetic':True,'filter_uses_ground_truth':False,
        'clock_and_tx_priors':'profile-dependent declared synthetic priors; position prior fixed for ALL offsets',
        'geometry_cache_sha256':hashlib.sha256(args.geometry_cache.read_bytes()).hexdigest() if args.geometry_cache else None,
        'python':platform.python_version(),'BLAS_environment':{x:os.environ.get(x) for x in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']},
        'code_sha256':{str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest()
            for f in [Path(__file__),*sorted((ROOT/'src/honeywell_nav/simulation').glob('*.py'))]}})
    print('Preparing exact-epoch archived November geometry...',flush=True);start=perf_counter()
    if args.geometry_cache:
        with np.load(args.geometry_cache,allow_pickle=False) as archive:
            geometry={key:archive[key].item() if archive[key].shape==() else archive[key].copy() for key in archive.files}
        expected=np.arange(round(p.duration_s*p.doppler_hz)+1)/p.doppler_hz
        if geometry['epoch_utc']!='2026-11-14T12:00:00Z' or not np.array_equal(geometry['times_s'],expected):
            raise ValueError('geometry cache epoch/grid mismatch')
        for file,key in [('finals2000A.all','eop_sha256'),('Leap_Second.dat','leap_sha256')]:
            if geometry[key]!=hashlib.sha256((ROOT/'tests/data/orbits'/file).read_bytes()).hexdigest():raise ValueError('geometry cache provenance mismatch')
        from honeywell_nav.orbits.tle import load_tles
        available={r.norad_id:r.sha256 for file in ['iridium_next.tle','orbcomm.tle']
            for r in load_tles(ROOT/'tests/data/orbits'/file,source='cache validation against original archive')}
        if any(available.get(int(n))!=digest for n,digest in zip(geometry['norad_ids'],geometry['tle_sha256'])):raise ValueError('geometry cache element mismatch')
    else:geometry=prepare_geometry(p,ROOT/'tests/data/orbits')
    np.savez_compressed(out/'november_geometry.npz',**geometry)
    geometry_s=perf_counter()-start;print(f'Geometry ready: pool={geometry["norad_ids"].tolist()}, {geometry_s:.2f}s',flush=True)
    inputs={kind:trajectory_inputs(p,kind,geometry) for kind in ['stationary','moving']}
    results=[];counter=0
    def execute(world,configuration,offset,mesh=False):
        nonlocal counter
        counter+=1;start=perf_counter()
        result=run(p,geometry,world,configuration=configuration,initial_horizontal_error_m=offset,
            max_step_s=.05 if mesh else None)
        result['summary']['mesh_refinement']=mesh;result['summary']['run_wall_compute_s']=perf_counter()-start
        key=f'{counter:02d}_{world["inputs"].kind}_{world["profile"]}_{configuration}_{offset}m_seed{world["seed"]}'+('_mesh' if mesh else '')
        result['summary']['run_id']=key;save(out/(key+'.json'),result);results.append(result)
        s=result['summary'];print(f'{key}: final3D={s["final_position_error_m"]:.2f}m, v={s["final_velocity_error_mps"]:.3f}m/s, failure={s["failure"]}, compute={s["run_wall_compute_s"]:.2f}s',flush=True)
    for kind in inputs:
        world=synthetic_world(p,inputs[kind],geometry,seed=7007,profile='baseline')
        for offset in OFFSETS_M:
            for configuration in CONFIGURATIONS:execute(world,configuration,offset)
        for profile in PROFILES[1:]:
            execute(synthetic_world(p,inputs[kind],geometry,seed=7007,profile=profile),'full',500)
        for seed in [7008,7009,7010,7011]:
            execute(synthetic_world(p,inputs[kind],geometry,seed=seed,profile='baseline'),'full',500)
        execute(world,'full',500,mesh=True)
    save(out/'summary.json',{'geometry_precompute_s':geometry_s,'runs':[r['summary'] for r in results],
        'physical_acquisition_to_output_latency_measured':False,'historical_October_observations_used':False})
    columns=['run_id','trajectory','profile','configuration','initial_horizontal_error_m','seed','mesh_refinement',
        'final_position_error_m','final_horizontal_error_m','final_velocity_error_mps','final_heading_error_deg',
        'position_500m_sustained30s_entry_s','position_100m_velocity_1mps_sustained30s_entry_s',
        'final_nees_17','final_horizontal_95_ellipse_major_m','failure']
    with (out/'summary.csv').open('x',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=columns,extrasaction='ignore');writer.writeheader();writer.writerows(r['summary'] for r in results)
    plots(results,out)
    original=load_snapshot(next((ROOT/'docs/real_iridium_v2').glob('manifest-*.json')))
    checked={key:file_fingerprint(ROOT/item['path']) for key,item in original['files'].items()}
    assert checked==original['files'];save(out/'raw_preservation.json',{'all_hashes_match_Stage55':True,'files':checked})
    print(f'Completed {len(results)} runs. Raw source hashes preserved.',flush=True)


if __name__=='__main__':main()
