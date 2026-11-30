"""Post-freeze Stage9.7 estimator, correlation, carrier and sensitivity diagnostics."""
import argparse
from stage97_common import *

def run(out):
    out.mkdir(parents=True,exist_ok=False)
    base=ROOT/'docs/stage97_static_release';blind=json.loads((base/'blind_results.json').read_text())
    frozen=digest(base/'blind_results.json');report={};sensitivity=[];corr=[];carrier=[]
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,2,figsize=(12,8),layout='constrained')
    for index,(session,b) in enumerate(blind.items()):
        rows,t,rf,tr=data(session);m=model(session,rows);alt=estimator_alternatives(session,rows)
        table(out/(session+'_estimator.csv'),alt)
        fields=['conditional_phase_sigma_hz','ML_minus_phase_hz','autocorrelation_minus_phase_hz','maximum_trim_difference_hz']
        stats={k:dict(median=float(np.median([a[k] for a in alt])),maximum_absolute=float(np.max(np.abs([a[k] for a in alt])))) for k in fields}
        primary=b['primary'];ff=FrequencyFit(m,t,rf-F0,tr,mode=primary['model']);pred=m.predict(t,parameters(primary),exact=True)[0]
        total,_,_=ff.linear_fit(pred);res=rf-F0-total
        for sid in sorted(set(m.internal_ids)):
            mask=m.internal_ids==sid;v=res[mask];times=t[mask]
            corr.append(dict(session=session,satellite_id=int(sid),n=len(v),successive_residual_correlation=None if len(v)<4 else float(np.corrcoef(v[:-1],v[1:])[0,1]),median_gap_s=float(np.median(np.diff(times))) if len(v)>1 else None,interpretation='Irregular packet order; fitted residuals are dependent, not calibrated noise'))
        pairs=[(i,j) for i in range(len(t)) for j in range(i+1,len(t)) if m.internal_ids[i]!=m.internal_ids[j] and abs(t[i]-t[j])<=5]
        cross=None if len(pairs)<4 else float(np.corrcoef([res[i] for i,j in pairs],[res[j] for i,j in pairs])[0,1])
        # Perturb only physical transmit carrier in signed Doppler scaling and
        # subtract its nominal frequency; no reclassification of decoded bits.
        for delta in [-41666.6666667,41666.6666667]:
            g=pred*(F0+delta)/F0
            y=rf-F0-delta;cf=np.linalg.lstsq(ff.design[tr],(y-g)[tr],rcond=None)[0];e=y-g-ff.design@cf
            carrier.append(dict(session=session,assumed_carrier_change_hz=delta,geometric_Doppler_change_max_hz=float(max(abs(g-pred))),train_RMS_hz=float(np.sqrt(np.mean(e[tr]**2))),heldout_RMS_hz=float(np.sqrt(np.mean(e[~tr]**2))),position_refitted=False,channel_identity_reassigned=False))
        for r in b['sensitivity']:
            sensitivity.append(dict(session=session,scenario=r['scenario'],latitude_deg=r['latitude_deg'],longitude_deg=r['longitude_deg'],altitude_m=r['altitude_m'],lag_s=r['lag_s'],train_RMS_hz=r['exact_train_rms_hz'],heldout_RMS_hz=r['exact_heldout_rms_hz']))
        report[session]=dict(estimator=stats,cross_satellite_pairs_within_5s=len(pairs),cross_satellite_descriptive_correlation=cross,total_frequency_covariance=None,independent_receiver_or_transmitter_calibration=False)
        ax=axes[index,0]
        ax.scatter(t,[a['ML_minus_phase_hz'] for a in alt],label='ML - phase');ax.scatter(t,[a['autocorrelation_minus_phase_hz'] for a in alt],label='AC - phase');ax.set(title=session,xlabel='Nominal seconds',ylabel='Estimator difference Hz');ax.legend()
        ax=axes[index,1]
        for name in ['M0','M1','M2']:
            r=b['models'][name];f=FrequencyFit(m,t,rf-F0,tr,mode=name);g=m.predict(t,parameters(r),exact=True)[0];p,_,_=f.linear_fit(g)
            ax.plot(t,rf-F0-p,'.-',label=name)
        ax.axvline((t[tr][-1]+t[~tr][0])/2,color='k',linestyle='--');ax.set(xlabel='Nominal seconds',ylabel='Residual Hz');ax.legend()
    fig.savefig(out/'frequency_diagnostics.png',dpi=150);plt.close(fig)
    table(out/'residual_correlations.csv',corr);table(out/'carrier_sensitivity.csv',carrier);table(out/'position_sensitivity.csv',sensitivity)
    fig,axes=plt.subplots(2,1,figsize=(12,9),layout='constrained')
    for ax,session in zip(axes,blind):
        r=[v for v in sensitivity if v['session']==session];ax.bar(range(len(r)),[v['heldout_RMS_hz'] for v in r]);ax.set_xticks(range(len(r)),[v['scenario'] for v in r],rotation=90,fontsize=6);ax.set(title=session,ylabel='Chronological heldout RMS Hz')
    fig.savefig(out/'constraint_sensitivity.png',dpi=150);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(12,5),layout='constrained')
    for ax,session in zip(axes,blind):
        r=[v for v in sensitivity if v['session']==session]
        dots=ax.scatter([v['longitude_deg'] for v in r],[v['latitude_deg'] for v in r],c=[v['altitude_m'] for v in r],cmap='viridis')
        p=blind[session]['primary'];ax.scatter([p['longitude_deg']],[p['latitude_deg']],marker='x',s=90,color='red',label='Primary')
        ax.set(title=session+' conditional candidates',xlabel='Longitude deg',ylabel='Latitude deg');ax.legend();fig.colorbar(dots,ax=ax,label='Candidate ellipsoid height m')
    fig.savefig(out/'position_sensitivity.png',dpi=150);plt.close(fig)
    save(out/'summary.json',dict(sessions=report,blind_sha256_before=frozen,blind_sha256_after=digest(base/'blind_results.json'),thermal_model='NOT_RUN: no concurrent SDR temperature/reference data',channel_model='Decoded nominal channel preserved; +/-one-channel carrier perturbation diagnostic only',production_admitted=0))
    assert frozen==digest(base/'blind_results.json')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);run(p.parse_args().output)
