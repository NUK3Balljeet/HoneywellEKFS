"""Stage9.7 offline helpers; existing navigation/EKF modules are read-only."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
for n in ('src','.audit_dependencies','tools'):sys.path.insert(0,str(ROOT/n))
import json
import numpy as np
from scipy.linalg import solve_triangular
from honeywell_nav.covariance import checked_covariance
from run_multisatellite_static_positioning import MultiFit,MultiPass
from assess_multisatellite_recovery import strict
from audit_multisatellite_archive import save,table
from run_real_static_positioning import parameters,exact_check
from match_iridium_constellation import digest
import csv
import ast

FS=2400000.;TUNER=1625800000.;F0=1626000000+6.5e6/24
TLE=Path('C:/Users/vardh/Downloads/iridium_constellation_oct29_31_2026.txt')
SOURCES={'five_minute':ROOT/'docs/independent_iridium/assessment_v3/frequency_observations.jsonl',
         'ten_minute':ROOT/'docs/stage96/ten_minute_recovery/frequency_observations.jsonl'}
FULL={'five_minute':ROOT/'docs/independent_iridium/run_v2/observations.jsonl',
      'ten_minute':ROOT/'docs/stage96/ten_minute_recovery/observations.jsonl'}


def table_union(path,rows):
    columns=list(dict.fromkeys(k for row in rows for k in row))
    with Path(path).open('x',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=columns);writer.writeheader();writer.writerows(rows)


def read_fit_checkpoint(path):
    def value(s):
        if s=='':return None
        try:return ast.literal_eval(s)
        except (ValueError,SyntaxError):return s
    with Path(path).open(newline='') as f:return [{k:value(v) for k,v in r.items()} for r in csv.DictReader(f)]


def data(session):
    rows=sorted([json.loads(s) for s in SOURCES[session].read_text().splitlines() if strict(json.loads(s))],key=lambda r:r['relative_time_hypothesis_s'])
    n=np.array([r['integration_epoch_complex_sample'] for r in rows]);t=n/FS
    if not np.allclose(t,[r['relative_time_hypothesis_s'] for r in rows],rtol=0,atol=1e-10):raise ValueError('sample-index/nominal-time mismatch')
    rf=np.array([r['received_rf_hypothesis_hz'] for r in rows]);train=np.arange(len(rows))<2*len(rows)//3
    return rows,t,rf,train


def correct_sample_clock(t_nom,rf_nom,ppm):
    """Fs_actual=Fs_nom*(1+ppm*1e-6), assuming declared tuner nominal.

    Tuner LO error is a separate unknown, absorbed by free RX/TX intercepts.
    This is a scenario correction, not an estimate of actual hardware Fs.
    """
    rate=1+float(ppm)*1e-6
    if rate<=0:raise ValueError('positive sample-clock rate required')
    return np.asarray(t_nom)/rate,TUNER+rate*(np.asarray(rf_nom)-TUNER)


def complexity(rss,n,k):
    if rss<=0 or n<=k+1:return dict(BIC=None,AICc=None,interpretation='insufficient residual degrees of freedom')
    loss=n*np.log(rss/n)
    return dict(BIC=float(loss+k*np.log(n)),AICc=float(loss+2*k+2*k*(k+1)/(n-k-1)),
        interpretation='Training-only iid-Gaussian diagnostic with unknown common variance; correlated errors/bounds violate formal evidence assumptions')


class FrequencyFit(MultiFit):
    def __init__(self,model,t,y,train,*,mode='M1',fixed=None,covariance=None):
        if mode not in ('M0','M1','M2'):raise ValueError('predeclared M0/M1/M2 required')
        self.mode=mode
        super().__init__(model,t,y,train,drift=mode!='M0',fixed=fixed)
        tx=np.column_stack([(model.internal_ids==sid).astype(float) for sid in self.ids])
        if mode=='M0':self.design=tx
        elif mode=='M1':self.design=np.column_stack((tx,t-self.center))
        else:self.design=np.hstack((tx,tx*(t-self.center)[:,None]))
        self.design_fit=self.design
        if covariance is not None:
            c=checked_covariance(covariance,len(t));self.chol=np.linalg.cholesky(c[np.ix_(train,train)])
        self.whitened_design=solve_triangular(self.chol,self.design[train],lower=True)
        if np.linalg.matrix_rank(self.whitened_design)<self.design.shape[1]:raise ValueError('training clock design lacks rank')

    def solve(self,initial):
        row=super().solve(initial)
        for key in ['common_offset_at_train_center_hz','common_drift_hz_per_s','satellite_intercepts_hz']:row.pop(key,None)
        return self.describe(row)

    def describe(self,row):
        row=dict(row);p=parameters(row);pred=self.model.predict(self.t,p)[0];coef=self.coefficients(pred)
        total,_,_=self.linear_fit(pred);res=self.y-total;k=len(self.active)+self.design.shape[1]
        row.update(model=self.mode,receiver_constant_offset_hz=None,receiver_drift_independently_calibrated=False,
            combined_intercepts_hz={str(sid):float(coef[i]) for i,sid in enumerate(self.ids)},
            combined_track_slopes_hz_per_s={str(sid):float(0 if self.mode=='M0' else coef[-1] if self.mode=='M1' else coef[len(self.ids)+i]) for i,sid in enumerate(self.ids)},
            conditional_common_drift_hz_per_s=float(coef[-1]) if self.mode=='M1' else None,
            free_parameter_count=k,training_RSS_hz2=float(res[self.train]@res[self.train]),
            weighted_training_score=float(np.sum(self.residual(p[self.active])**2)),
            **complexity(float(res[self.train]@res[self.train]),int(sum(self.train)),k))
        return row


def best(rows):
    visible=[r for r in rows if r['success'] and r['minimum_train_elevation_deg']>=0]
    candidates=visible or [r for r in rows if r['success']] or rows
    row=dict(min(candidates,key=lambda r:r['weighted_training_score']))
    row.update(physical_visibility_satisfied=bool(visible),navigation_admitted=False)
    return row


def search(fit,seeds):
    result=[]
    for i,p in enumerate(seeds):
        row=fit.solve(p);row['start_index']=i;result.append(row)
        if (i+1)%36==0:print(fit.model.session,fit.mode,i+1,'/',len(seeds),flush=True)
    return result


def model(session,rows):return MultiPass(ROOT/'docs/stage96_constellation',session,rows,TLE)


def estimator_alternatives(session,rows):
    full={r['observation_id']:r for r in [json.loads(s) for s in FULL[session].read_text().splitlines()]}
    result=[]
    for r in rows:
        raw=full[r['observation_id']];phase=raw['phase_fit']['frequency_hz']
        result.append(dict(observation_id=r['observation_id'],internal_id=r['internal_satellite_id'],
            relative_s=r['relative_time_hypothesis_s'],conditional_phase_sigma_hz=raw['phase_fit']['conditional_sigma_hz'],
            phase_rms_rad=raw['phase_fit']['phase_rms_rad'],ML_minus_phase_hz=raw['maximum_likelihood_tone_hz']-phase,
            autocorrelation_minus_phase_hz=raw['autocorrelation_tone_hz']-phase,
            maximum_trim_difference_hz=max(abs(v-phase) for v in raw['alternative_trimmed_estimates_hz']),
            total_frequency_sigma_hz=None))
    return result
