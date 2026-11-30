"""Postprocess completed Stage 7 runs, without running or changing filter states."""

import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from scipy.stats import chi2


def summarize(directory):
    path=Path(directory)
    results=[json.loads(p.read_text()) for p in sorted(path.glob('[0-9][0-9]_*.json'))]
    if len(results)!=52:raise ValueError('full predefined matrix requires 52 run files')
    derived=[]
    for r in results:
        s=dict(r['summary']);h=r['history']
        terminal=[x for x in h if x['time_s']>=180-30]
        s['terminal_30s_position_500m_met']=bool(s['duration_completed_s']==180 and terminal and all(x['position_error_m']<500 for x in terminal))
        s['terminal_30s_position_100m_velocity_1mps_met']=bool(s['duration_completed_s']==180 and terminal and all(x['position_error_m']<100 and x['velocity_error_mps']<1 for x in terminal))
        s['final_to_initial_horizontal_ratio']=s['final_horizontal_error_m']/s['initial_horizontal_error_m']
        s['growing_error_diagnostic']=s['final_position_error_m']>max(500,2*s['initial_horizontal_error_m'])
        s['NIS_all_attempts']={}
        for sensor in ['magnetic','pressure','doppler']:
            observations=[x for x in r['innovations'] if x['sensor']==sensor]
            if observations:
                s['NIS_all_attempts'][sensor]={'attempts':len(observations),'accepted':sum(x['accepted'] for x in observations),
                    'mean_NIS_per_dof':float(sum(x['nis'] for x in observations)/sum(x['dof'] for x in observations)),
                    'fraction_in_pointwise_95_chi_square_interval':float(np.mean([
                        chi2.ppf(.025,x['dof'])<=x['nis']<=chi2.ppf(.975,x['dof']) for x in observations]))}
        s['post30s_NEES17_mean']=float(np.mean([x['nees_17'] for x in h if x['time_s']>=30])) if h[-1]['time_s']>=30 else None
        derived.append(s)
    sections=[]
    sections.append('## Numerical results from the complete matrix\n')
    sections.append('Primary baseline: seed 7007; terminal success requires 3D error <500 m throughout the final 30 s. Values below are synthetic results, not measured UAV accuracy.\n')
    sections.append('| Trajectory | Initial horizontal error [m] | IMU final 3D [m] | Mag/baro final 3D [m] | Full final 3D [m] | Full final speed error [m/s] | Full final heading error [deg] | Full terminal target |\n|---|---:|---:|---:|---:|---:|---:|---|')
    for kind in ['stationary','moving']:
        for offset in [100,500,1000,5000,20000]:
            cases={s['configuration']:s for s in derived if s['trajectory']==kind and s['profile']=='baseline' and s['seed']==7007 and s['initial_horizontal_error_m']==offset and not s['mesh_refinement']}
            a,b,c=[cases[x] for x in ['imu','mag_baro','full']]
            sections.append(f'| {kind} | {offset} | {a["final_position_error_m"]:.2f} | {b["final_position_error_m"]:.2f} | {c["final_position_error_m"]:.2f} | {c["final_velocity_error_mps"]:.3f} | {c["final_heading_error_deg"]:.3f} | {"yes" if c["terminal_30s_position_500m_met"] else "no"} |')
    sections.append('\n### Full-fusion stress and convergence results\n\nAll rows below use the fixed 500 m initialization and seed 7007. A dash means the criterion was never sustained for 30 s during this run, not an inferred infinite convergence time.\n')
    sections.append('| Trajectory | Profile | Final 3D [m] | Speed error [m/s] | Heading error [deg] | <500m entry sustained 30s [s] | <100m and <1m/s entry sustained 30s [s] | Final-30s <500m | RF accepted/rejected/missing epochs |\n|---|---|---:|---:|---:|---:|---:|---|---|')
    for s in derived:
        if s['configuration']!='full' or s['seed']!=7007 or s['initial_horizontal_error_m']!=500 or s['mesh_refinement']:continue
        counts=s['counts'];fmt=lambda x:'—' if x is None else f'{x:g}'
        sections.append(f'| {s["trajectory"]} | {s["profile"]} | {s["final_position_error_m"]:.2f} | {s["final_velocity_error_mps"]:.3f} | {s["final_heading_error_deg"]:.3f} | {fmt(s["position_500m_sustained30s_entry_s"])} | {fmt(s["position_100m_velocity_1mps_sustained30s_entry_s"])} | {"yes" if s["terminal_30s_position_500m_met"] else "no"} | {counts.get("doppler:accepted",0)}/{counts.get("doppler:nis_rejected",0)}/{counts.get("doppler:missing",0)} |')
    sections.append('\n### Fixed-offset five-seed diagnostics\n\nSeeds 7007–7011; full fusion, 500 m initialization. Time samples are correlated and initialization is conditional, so these are descriptive diagnostics rather than a formal Monte Carlo covariance-consistency claim.\n')
    ensemble={}
    for kind in ['stationary','moving']:
        cases=[s for s in derived if s['trajectory']==kind and s['profile']=='baseline' and s['configuration']=='full' and s['initial_horizontal_error_m']==500 and not s['mesh_refinement']]
        ensemble[kind]={key:{'mean':float(np.mean([x[key] for x in cases])),'min':float(min(x[key] for x in cases)),'max':float(max(x[key] for x in cases))}
            for key in ['final_position_error_m','final_nees_17','post30s_NEES17_mean','time_fraction_horizontal_in_95_ellipse']}
        sections.append(f'- {kind}: final 3D error mean/range {ensemble[kind]["final_position_error_m"]["mean"]:.2f} / {ensemble[kind]["final_position_error_m"]["min"]:.2f}–{ensemble[kind]["final_position_error_m"]["max"]:.2f} m; final NEES17 mean/range {ensemble[kind]["final_nees_17"]["mean"]:.2f} / {ensemble[kind]["final_nees_17"]["min"]:.2f}–{ensemble[kind]["final_nees_17"]["max"]:.2f}.')
    sections.append('\n### Local observability and covariance diagnostics\n')
    sections.append('| Trajectory | Profile | Augmented dimension | Rank at relative thresholds 1e-5 / 1e-7 / 1e-9 | Final horizontal 95% ellipse major [m] | Final NEES17 |\n|---|---|---:|---|---:|---:|')
    for s in derived:
        if s['configuration']=='full' and s['seed']==7007 and s['initial_horizontal_error_m']==500 and not s['mesh_refinement']:
            obs=s['observability'];rank=obs.get('ranks_by_relative_threshold',{})
            sections.append(f'| {s["trajectory"]} | {s["profile"]} | {obs.get("dimension","—")} | {rank.get("1e-05","—")} / {rank.get("1e-07","—")} / {rank.get("1e-09","—")} | {s["final_horizontal_95_ellipse_major_m"]:.2f} | {s["final_nees_17"]:.2f} |')
    sections.append('\n### Innovation statistics before NIS gating\n\nMean NIS is divided by measurement dimension, using all computed innovations including rejected ones. Magnitude-invalid magnetic samples are counted separately in run files. Pointwise coverage is descriptive; samples are correlated.\n')
    sections.append('| Trajectory | Profile | Sensor | Accepted / numerical attempts | Mean NIS per DOF | Fraction in pointwise 95% chi-square interval |\n|---|---|---|---|---:|---:|')
    for s in derived:
        if s['configuration']!='full' or s['seed']!=7007 or s['initial_horizontal_error_m']!=500 or s['mesh_refinement'] or s['profile'] not in ['baseline','imu_mismatch']:continue
        for sensor,v in s['NIS_all_attempts'].items():
            sections.append(f'| {s["trajectory"]} | {s["profile"]} | {sensor} | {v["accepted"]}/{v["attempts"]} | {v["mean_NIS_per_dof"]:.3f} | {v["fraction_in_pointwise_95_chi_square_interval"]:.3f} |')
    sections.append('\n### Configuration comparison at 500 m initialization\n')
    sections.append('| Trajectory | Configuration | Final speed error [m/s] | Final heading error [deg] | Final NEES15 |\n|---|---|---:|---:|---:|')
    for s in derived:
        if s['profile']=='baseline' and s['seed']==7007 and s['initial_horizontal_error_m']==500 and not s['mesh_refinement']:
            sections.append(f'| {s["trajectory"]} | {s["configuration"]} | {s["final_velocity_error_mps"]:.3f} | {s["final_heading_error_deg"]:.3f} | {s["final_nees_15"]:.2f} |')
    sections.append('\n### Full-fusion convergence across initialization errors\n')
    sections.append('| Trajectory | Initial horizontal error [m] | First <500 m entry sustained 30s [s] | First <100 m and <1 m/s entry sustained 30s [s] |\n|---|---:|---:|---:|')
    for s in derived:
        if s['profile']=='baseline' and s['seed']==7007 and s['configuration']=='full' and not s['mesh_refinement']:
            fmt=lambda x:'—' if x is None else f'{x:g}'
            sections.append(f'| {s["trajectory"]} | {s["initial_horizontal_error_m"]} | {fmt(s["position_500m_sustained30s_entry_s"])} | {fmt(s["position_100m_velocity_1mps_sustained30s_entry_s"])} |')
    sections.append('\n### Integration substep check\n')
    mesh=[]
    for kind in ['stationary','moving']:
        cases=[r for r in results if r['summary']['trajectory']==kind and r['summary']['profile']=='baseline' and r['summary']['configuration']=='full' and r['summary']['initial_horizontal_error_m']==500 and r['summary']['seed']==7007]
        a=next(x for x in cases if not x['summary']['mesh_refinement']);b=next(x for x in cases if x['summary']['mesh_refinement'])
        distance=float(np.linalg.norm(np.array(a['history'][-1]['position_estimate_ned_m'])-np.array(b['history'][-1]['position_estimate_ned_m'])))
        mesh.append({'trajectory':kind,'final_estimate_position_difference_m':distance})
        sections.append(f'- {kind}, unchanged 0.1 s averaged measurements, 0.1 versus 0.05 s numerical substeps: final position estimates differ by {distance:.6g} m.')
    sections.append('\n### Receiver oscillator estimates\n\nBaseline seed 7007, full fusion, 500 m initialization. Values are dimensionless fractional offset scaled by 1e9, and fractional drift per second scaled by 1e12. They do not calibrate an actual RF receiver.\n')
    sections.append('| Trajectory | Final offset error ×1e9 | Marginal offset sigma ×1e9 | Final drift error ×1e12 [s⁻¹] |\n|---|---:|---:|---:|')
    for r in results:
        s=r['summary']
        if s['profile']=='baseline' and s['seed']==7007 and s['configuration']=='full' and s['initial_horizontal_error_m']==500 and not s['mesh_refinement']:
            h=r['history'][-1]
            sections.append(f'| {s["trajectory"]} | {h["clock_offset_error"]*1e9:.4f} | {h["clock_offset_sigma"]*1e9:.4f} | {h["clock_drift_error_per_s"]*1e12:.4f} |')
    failures=[s['run_id']+': '+s['failure'] for s in derived if s['failure']]
    sections.append('\nNumerical/structural termination failures: '+('none.' if not failures else '; '.join(failures))+ '\n')
    (path/'RESULTS.md').write_text('\n'.join(sections)+'\n',encoding='utf-8')
    (path/'derived_metrics.json').write_text(json.dumps({'runs':derived,'five_seed_descriptive':ensemble,'mesh':mesh},indent=2,allow_nan=False)+'\n',encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,2,figsize=(12,7),layout='constrained')
    for row,kind in enumerate(['stationary','moving']):
        for r in results:
            s=r['summary']
            if s['trajectory']!=kind or s['seed']!=7007 or s['initial_horizontal_error_m']!=500 or s['mesh_refinement']:continue
            h=r['history'];times=[x['time_s'] for x in h]
            if s['profile']=='baseline':axes[row,0].semilogy(times,[x['nees_15'] for x in h],label=s['configuration'])
            if s['configuration']=='full' and s['profile'] in ['baseline','imu_mismatch','poor_geometry']:
                axes[row,1].semilogy(times,[x['nees_17'] for x in h],label=s['profile'])
        for col,dimension in enumerate([15,17]):
            axes[row,col].axhspan(chi2.ppf(.025,dimension),chi2.ppf(.975,dimension),alpha=.15,color='gray')
            axes[row,col].set(xlabel='Time [s]',ylabel=f'NEES{dimension}',title=kind+(' configurations' if col==0 else ' full-fusion stress'))
            axes[row,col].legend(fontsize=8);axes[row,col].grid(alpha=.2)
    fig.suptitle('Consistency failures retained: fixed initial errors; pointwise chi-square shading is descriptive')
    fig.savefig(path/'consistency_failures.png',dpi=160);plt.close(fig)
    fig,axes=plt.subplots(2,2,figsize=(12,7),layout='constrained')
    for row,kind in enumerate(['stationary','moving']):
        cases=[r for r in results if r['summary']['trajectory']==kind and r['summary']['profile']=='baseline'
            and r['summary']['configuration']=='full' and r['summary']['initial_horizontal_error_m']==500 and not r['summary']['mesh_refinement']]
        for r in cases:
            h=[x for x in r['history'] if x['time_s']>=5];t=[x['time_s'] for x in h]
            axes[row,0].plot(t,np.array([x['clock_offset_error'] for x in h])*1e9,lw=.8,alpha=.7)
            axes[row,1].plot(t,np.array([x['clock_drift_error_per_s'] for x in h])*1e12,lw=.8,alpha=.7)
            if r['summary']['seed']==7007:
                sigma=np.array([x['clock_offset_sigma'] for x in h])*1e9
                axes[row,0].fill_between(t,-1.96*sigma,1.96*sigma,alpha=.12,color='gray',label='seed7007 ±1.96 offset sigma')
        axes[row,0].set(title=kind+' receiver offset after 5 s',xlabel='Time [s]',ylabel='Fractional error ×1e9');axes[row,0].legend(fontsize=8)
        axes[row,1].set(title=kind+' receiver drift after 5 s',xlabel='Time [s]',ylabel='Fractional drift error ×1e12 [1/s]')
        for ax in axes[row]:ax.grid(alpha=.2)
    fig.suptitle('Synthetic receiver oscillator: five baseline seeds; full initial transients retained in main histories/clock plot')
    fig.savefig(path/'receiver_clock_detail.png',dpi=160);plt.close(fig)
    print('Summarized 52 synthetic runs; structural failures',len(failures))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('directory',type=Path);summarize(p.parse_args().directory)
