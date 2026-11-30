"""Post-freeze plots and explicitly position-conditioned frequency diagnostics."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
for n in ('src','.audit_dependencies','tools'):sys.path.insert(0,str(ROOT/n))
import numpy as np
from scipy.linalg import solve_triangular
from run_multisatellite_static_positioning import MultiPass,MultiFit,choose_record
from assess_multisatellite_recovery import strict
from match_iridium_constellation import digest
from audit_multisatellite_archive import save,table


def run(args):
    out=args.output;out.mkdir(parents=True,exist_ok=False)
    bpath=args.fits/'blind_results.json';frozen=digest(bpath);blind=json.loads(bpath.read_text());evaluation=json.loads((args.fits/'evaluation.json').read_text())
    assoc=json.loads((args.matches/'associations.json').read_text())
    baselines={};table_rows=[]
    for session in ('five_minute','ten_minute'):
        path=ROOT/('docs/independent_iridium/assessment_v3/frequency_observations.jsonl' if session=='five_minute' else 'docs/stage96/ten_minute_recovery/frequency_observations.jsonl')
        rows=sorted([json.loads(s) for s in path.read_text().splitlines() if strict(json.loads(s))],key=lambda r:r['relative_time_hypothesis_s'])
        t=np.array([r['relative_time_hypothesis_s'] for r in rows]);y=np.array([r['received_rf_hypothesis_hz']-(1626000000+6.5e6/24) for r in rows]);train=np.arange(len(t))<2*len(t)//3
        m=MultiPass(args.matches,session,rows,args.tle);f=MultiFit(m,t,y,train)
        reference=evaluation[session];lat=reference['reference_lat_deg'];lon=reference['reference_lon_deg'];lag=blind[session]['coordinate_training_timing']['shift_s']
        rr=[]
        for h in [0,.25]:
            p=np.array([lat,lon,h,lag]);pred=m.predict(t,p,exact=True)[0]
            total,_,_=f.linear_fit(pred);res=y-total;coef=f.coefficients(pred)
            rr.append(dict(scenario='known_location_common_drift_fixed_training_SV_time',height_hypothesis_m=h*1000,
                time_shift_s=lag,train_rms_hz=float(np.sqrt(np.mean(res[train]**2))),heldout_rms_hz=float(np.sqrt(np.mean(res[~train]**2))),
                per_satellite_combined_intercepts_hz=dict(zip(map(str,f.ids),map(float,coef[:len(f.ids)]))),common_drift_hz_per_s=float(coef[-1])))
            tx=np.column_stack([(m.internal_ids==sid).astype(float) for sid in f.ids]);design=np.hstack((tx,tx*(t-f.center)[:,None]))
            weights=solve_triangular(f.chol,design[train],lower=True);residual=solve_triangular(f.chol,(y-pred)[train],lower=True)
            c=np.linalg.lstsq(weights,residual,rcond=None)[0];rv=y-pred-design@c
            rr.append(dict(scenario='known_location_separate_track_drifts_FIXED_time_diagnostic',height_hypothesis_m=h*1000,
                time_shift_s=lag,train_rms_hz=float(np.sqrt(np.mean(rv[train]**2))),heldout_rms_hz=float(np.sqrt(np.mean(rv[~train]**2))),
                combined_track_drifts_hz_per_s=dict(zip(map(str,f.ids),map(float,c[len(f.ids):]))),
                interpretation='Hypothetical per-track slopes; RX and transmitter drifts not separately identified. Not hardware calibration or production model.'))
        fit=MultiFit(m,t,y,train,fixed={0:lat,1:lon,2:0})
        result=choose_record([fit.solve(np.array([lat,lon,0,s])) for s in [-50,0,50,lag]])
        result['scenario']='known_location_free_RF_time_common_drift';rr.append(result)
        baselines[session]=rr
        for sid,a in assoc[session]['tracks'].items():table_rows.append(dict(session=session,internal_id=int(sid),norad_id=a['best_norad_id'],
            position_RMS_km=a['position_RMS_km'],position_max_km=a['max_position_error_km'],second_norad=a['second_best_norad_id'],
            second_RMS_km=a['second_best_RMS_km'],margin_km=a['best_second_margin_km'],
            interval_velocity_RMS_kmps=a['interval_velocity_difference_RMS_km_per_s'],interval_velocity_max_kmps=a['interval_velocity_difference_max_km_per_s'],
            unique_within_supplied_catalog=a['unique_within_supplied_catalog_and_time_envelope']))
    save(out/'known_location_frequency_baselines.json',baselines);table(out/'association_summary.csv',table_rows)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,3,figsize=(14,8),layout='constrained')
    import csv
    with (args.matches/'candidate_rankings.csv').open(newline='') as f:ranks=list(csv.DictReader(f))
    for ax,r in zip(axes.flat,table_rows):
        rr=[q for q in ranks if q['session']==r['session'] and int(q['internal_id'])==r['internal_id']][:3]
        ax.bar(range(3),[float(q['position_RMS_km']) for q in rr]);ax.set_yscale('log')
        ax.set_xticks(range(3),[q['norad_id'] for q in rr]);ax.set(title=r['session']+' ID '+str(r['internal_id']),ylabel='Decoded SV / orbit RMS (km)',xlabel='NORAD candidate')
    axes.flat[-1].set_visible(False);fig.suptitle('Catalog discrimination, each candidate allowed its own +/-60 s shift')
    fig.savefig(out/'catalog_discrimination.png',dpi=150);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(12,4),layout='constrained')
    for ax,session in zip(axes,blind):
        g=blind[session]['observability'];ax.semilogy(range(1,4),g['position_nuisance_projected_Hz_per_km'],'o-',label='all satellites')
        for sid,sv in g['individual_satellite_position_Hz_per_km'].items():ax.semilogy(range(1,len(sv)+1),np.maximum(sv,1e-15),'o--',label='ID '+sid+' alone')
        ax.set(title=session,xlabel='Position singular index',ylabel='Nuisance-projected sensitivity Hz/km');ax.legend()
    fig.suptitle('Model-conditional local geometry; numerical unit-Hz weights, not calibrated uncertainty')
    fig.savefig(out/'position_geometry.png',dpi=150);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(12,5),layout='constrained')
    for ax,session in zip(axes,blind):
        rr=evaluation[session]['scores'];ax.scatter([q['longitude_deg'] for q in rr],[q['latitude_deg'] for q in rr],s=18,label='assumption scenarios')
        p=blind[session]['primary'];ax.scatter([p['longitude_deg']],[p['latitude_deg']],marker='s',s=50,label='primary')
        ax.scatter([evaluation[session]['reference_lon_deg']],[evaluation[session]['reference_lat_deg']],marker='x',s=60,c='red',label='withheld nominal reference')
        ax.set(title=session,xlabel='Longitude deg',ylabel='Latitude deg');ax.legend(fontsize=7)
    fig.suptitle('Reference first used after both blind fits were frozen; heights unknown')
    fig.savefig(out/'position_sensitivity.png',dpi=150);plt.close(fig)
    if digest(bpath)!=frozen:raise RuntimeError('post-freeze diagnostic modified blind fit')
    save(out/'summary.json',dict(phase='Post-freeze diagnostics; no alteration of blind fits',frozen_blind_sha256=frozen,
        catalog_associations='PASS within supplied catalog and timing search',receiver_position_recovery='NOT_DEMONSTRATED',
        calibrated_position_accuracy=None,production_admitted=0,script_sha256=digest(Path(__file__))))
    print(json.dumps(baselines,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--matches',type=Path,default=ROOT/'docs/stage96_constellation')
    p.add_argument('--fits',type=Path,default=ROOT/'docs/stage96_multisatellite_release')
    p.add_argument('--tle',type=Path,default=Path('C:/Users/vardh/Downloads/iridium_constellation_oct29_31_2026.txt'))
    p.add_argument('--output',type=Path,required=True);run(p.parse_args())
