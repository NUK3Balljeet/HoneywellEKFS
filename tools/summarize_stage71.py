"""Render retained trials without removing refusals or scoring to tune gates."""
import json
from pathlib import Path
import sys
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.stats import binomtest

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'docs/stage71_v1'


def read(name):return json.loads((OUT/name).read_text())


def main():
    plt.rcParams.update({'font.size':10,'figure.dpi':140,'axes.grid':True,'grid.alpha':.25})
    iso=read('isolations_summary.json');groups=['position','velocity','attitude','accelerometer_bias','gyroscope_bias']
    fig,ax=plt.subplots(figsize=(10,4.5));bottom=np.zeros(10)
    for name in groups:
        values=[x['decomposition']['additive_Shapley_conditional_allocations'][name] for x in iso]
        ax.bar(np.arange(10),values,bottom=bottom,label=name.replace('_',' '));bottom+=values
    ax.set_xticks(range(10),['stationary','moving','IMU only','mag only','baro only','zero attitude','small attitude','yaw only','tilt only','half step'],rotation=35,ha='right')
    ax.set_ylabel('Additive conditional NEES15 allocation');ax.set_title('Synthetic isolation trials: correlated bias/attitude/velocity directions dominate')
    ax.legend(ncol=3,fontsize=8);fig.tight_layout();fig.savefig(OUT/'nees_isolations.png');plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(11,4))
    for i,label in [(0,'mag + baro'),(2,'IMU only'),(5,'zero initial attitude error'),(7,'yaw error only')]:
        history=read(f'isolation_{i:02d}.json')['history'];t=[x['time_s'] for x in history]
        axes[0].plot(t,[x['nees_15'] for x in history],label=label)
        axes[1].plot(t,np.array([x['position_error_m'] for x in history])/1000,label=label)
    axes[0].set_ylabel('NEES15');axes[1].set_ylabel('Position error (km)')
    for ax in axes:ax.set_xlabel('Time (s)')
    axes[0].legend(fontsize=8);fig.suptitle('Same synthetic seed, unchanged covariance/noise/gates');fig.tight_layout();fig.savefig(OUT/'isolation_histories.png');plt.close(fig)
    mc=read('consistency_mc_summary.json');labels=list(mc)
    fig,axes=plt.subplots(1,2,figsize=(11,4))
    axes[0].bar(range(4),[mc[k]['mean_nees15'] for k in labels]);axes[0].axhspan(13.52005,16.55571,color='green',alpha=.2,label='95% mean-NEES reference');axes[0].set_ylabel('Mean NEES15 (50 prior-sampled trials)');axes[0].legend(fontsize=8)
    for j,key in enumerate(['horizontal_in_95_ellipse','vertical_in_95_interval']):
        vals=np.array([mc[k]['coverage'][key]['fraction'] for k in labels]);interval=np.array([mc[k]['coverage'][key]['exact_95_interval'] for k in labels]);axes[1].errorbar(np.arange(4)+.12*(2*j-1),vals,yerr=np.array([vals-interval[:,0],interval[:,1]-vals]),fmt='o',capsize=3,label=key.split('_')[0])
    axes[1].axhline(.95,color='k',ls='--');axes[1].set_ylim(.65,1.02);axes[1].set_ylabel('95% position coverage');axes[1].set_title('Exact binomial 95% confidence intervals');axes[1].legend()
    for ax in axes:ax.set_xticks(range(4),[k.replace('_',' ') for k in labels],rotation=25,ha='right')
    fig.tight_layout();fig.savefig(OUT/'consistency_mc.png');plt.close(fig)
    matrix=read('initialization_matrix.json');old=json.loads((ROOT/'docs/navigation_validation_v2/summary.json').read_text())['runs']
    fig,axes=plt.subplots(1,2,figsize=(11,4),sharey=True)
    for ax,kind in zip(axes,['stationary','moving']):
        base=[r for r in old if r['configuration']=='full' and r['trajectory']==kind and r['profile']=='baseline' and r['seed']==7007 and not r.get('mesh_refinement')]
        base=sorted(base,key=lambda r:r['initial_horizontal_error_m']);ax.loglog([r['initial_horizontal_error_m'] for r in base],[r['final_position_error_m'] for r in base],'o--',label='original fixed-prior EKF')
        new=[r for r in matrix if r['trajectory']==kind and r['profile']=='baseline']
        ax.loglog([r['offset_m'] for r in new],[r['handoff_result']['final_position_error_m'] for r in new],'s-',label='coarse MAP + same EKF');ax.axhline(500,color='gray',ls=':');ax.set_title(kind);ax.set_xlabel('Initial horizontal offset (m)')
    axes[0].set_ylabel('Final synthetic position error (m)');axes[0].legend(fontsize=8);fig.tight_layout();fig.savefig(OUT/'initialization_comparison.png');plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(11,4))
    allmc=read('coarse_mc_all.json');stats={}
    for i,profile in enumerate(['baseline','clock_uncertainty','poor_geometry','imu_mismatch']):
        selected=[r for r in allmc if r['profile']==profile];accepted=[r for r in selected if r['accepted']]
        stats[profile]={'trials':len(selected),'accepted':len(accepted),'rejections':{},'accepted_coverage':{}}
        for r in selected:stats[profile]['rejections'][r['reason']]=stats[profile]['rejections'].get(r['reason'],0)+1
        for key in ['horizontal_95_coverage','vertical_95_coverage']:
            if accepted:
                count=sum(r[key] for r in accepted);ci=binomtest(count,len(accepted)).proportion_ci(.95,method='exact')
                stats[profile]['accepted_coverage'][key]={'count':count,'n':len(accepted),'fraction':count/len(accepted),'exact_95_interval':[ci.low,ci.high]}
        errors=np.array([r['position_error_m'] for r in selected]);radii=np.array([r['candidate']['horizontal_95_major_m'] for r in selected])
        axes[0].scatter(np.full(len(selected),i),errors,s=18,label=profile.replace('_',' '));axes[1].scatter(np.full(len(selected),i),radii,s=18)
        stats[profile]['candidate_error_median_max_m']=[float(np.median(errors)),float(max(errors))]
        if accepted:
            clock=np.array([r['clock_offset_error']/r['clock_offset_sigma'] for r in accepted]);stats[profile]['accepted_clock_normalized_error_rms']=float(np.sqrt(np.mean(clock**2)))
    for ax in axes:ax.set_xticks(range(4),['baseline','clock uncertain','poor geometry','IMU mismatch'],rotation=20);ax.set_yscale('log')
    axes[0].set_ylabel('Candidate position error (m); includes refusals');axes[1].set_ylabel('Horizontal 95% major radius (m)');axes[1].axhline(500,color='k',ls='--');fig.suptitle('30 independent synthetic trials per profile; every candidate retained');fig.tight_layout();fig.savefig(OUT/'coarse_mc.png');plt.close(fig)
    perf=read('orbit_performance.json');fig,ax=plt.subplots(figsize=(7,4))
    for j,key in enumerate(['original','shared']):ax.scatter(np.arange(20),perf['new_epoch_ms'][key]['samples'],label=key,s=25)
    ax.set_xlabel('Paired new-epoch sample');ax.set_ylabel('Five-satellite exact propagation (ms)');ax.legend();fig.tight_layout();fig.savefig(OUT/'orbit_performance.png');plt.close(fig)
    if (OUT/'handoff_mc_summary.json').exists():
        hmc=read('handoff_mc_summary.json');good=[r for r in hmc if r['accepted'] and r['summary']['failure'] is None]
        stats['handoff_conditional_mc']={'trials':len(hmc),'coarse_accepted':sum(r['accepted'] for r in hmc),'completed':len(good),
            'mean_final_nees15':float(np.mean([r['final']['nees_15'] for r in good])),
            'mean_final_nees17':float(np.mean([r['final']['nees_17'] for r in good])),
            'final_position_error_m_median_max':[float(np.median([r['final']['position_error_m'] for r in good])),float(max(r['final']['position_error_m'] for r in good))],
            'horizontal_coverage_count':sum(r['final']['horizontal_in_95_ellipse'] for r in good),
            'vertical_coverage_count':sum(r['final']['vertical_in_95_interval'] for r in good)}
        stats['handoff_conditional_mc']['NIS_per_dof']={}
        for sensor in ['magnetic','pressure','doppler']:
            observations=[]
            for r in good:observations += [x for x in read(f'handoff_mc_{r["seed"]:02d}.json')['innovations'] if x['sensor']==sensor]
            stats['handoff_conditional_mc']['NIS_per_dof'][sensor]={'all_valid_mean':float(sum(x['nis'] for x in observations)/sum(x['dof'] for x in observations)),
                'rejected':sum(not x['accepted'] for x in observations),'valid_count':len(observations)}
    if (OUT/'transmitter_uncertainty_cases.json').exists():
        tx=read('transmitter_uncertainty_cases.json');stats['transmitter_uncertainty']={'trials':len(tx),'accepted':sum(r['candidate']['accepted'] for r in tx),
            'minimum_horizontal_95_major_m':min(r['candidate']['horizontal_95_major_m'] for r in tx)}
    # Derived figures/statistics may be regenerated. Original trial files use x.
    with (OUT/'statistical_summary.json').open('w',encoding='utf-8') as f:json.dump(stats,f,indent=2,allow_nan=False)
    print(json.dumps(stats,indent=2))


if __name__=='__main__':main()
