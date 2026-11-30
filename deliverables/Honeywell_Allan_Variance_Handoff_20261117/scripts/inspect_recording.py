"""Read-only V5 handoff quality inspection; does NOT estimate Allan coefficients.

Portable: python inspect_v5_allan_handoff.py --csv recording.csv --output NEW_DIR
Requires numpy and matplotlib. No serial/device imports or interpolation.
"""
import argparse
import csv
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
for p in Path(__file__).resolve().parents:
    if (p/'.audit_dependencies').is_dir():sys.path.insert(0,str(p/'.audit_dependencies'));break
import numpy as np

def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while b:=f.read(8*1024*1024):h.update(b)
    return h.hexdigest()

def inspect(path,out):
    out.mkdir(parents=True,exist_ok=False)
    with path.open(newline='',encoding='utf-8-sig') as f:
        header=next(csv.reader(f))
    if header[0]!='pc_received_utc' or len(set(header))!=len(header):raise ValueError('unexpected V5 header')
    a=np.loadtxt(path,delimiter=',',skiprows=1,usecols=range(1,len(header)),ndmin=2)
    col={name:a[:,i] for i,name in enumerate(header[1:])};n=len(a)
    host=np.empty(n);first_host=None;last_host=None
    with path.open(newline='',encoding='utf-8-sig') as f:
        reader=csv.reader(f);next(reader)
        for i,r in enumerate(reader):
            if len(r)!=len(header):raise ValueError('unexpected CSV width at line '+str(i+2))
            d=datetime.fromisoformat(r[0].replace('Z','+00:00'))
            if d.tzinfo is None:raise ValueError('timezone missing')
            if first_host is None:first_host=d
            host[i]=(d-first_host).total_seconds();last_host=d
    if i+1!=n:raise ValueError('row count mismatch')
    seq=col['seq'].astype(np.int64);ticks=col['t_us'].astype(np.int64);dseq=np.diff(seq);dh=np.diff(host)
    for k in ['seq','t_us','baro_new','cal_sys','cal_gyro','cal_accel','cal_mag','sys_status','self_test','sys_error']:
        if not np.all(np.isfinite(col[k])) or np.any(col[k]!=np.floor(col[k])):raise ValueError('invalid integer field '+k)
    if np.any(ticks<0) or np.any(ticks>=2**32):raise ValueError('invalid uint32 tick')
    unwrapped=np.empty(n,dtype=np.int64);unwrapped[0]=ticks[0];events=[];rolls=0;valid=np.ones(n,dtype=bool)
    for i in range(1,n):
        delta=int(ticks[i]-ticks[i-1]);kind=None
        if delta<0:
            mod=delta+2**32
            if ticks[i-1]>2**32-1000000 and ticks[i]<1000000 and dseq[i-1]>0 and 0<mod<1000000 and abs(mod/1e6-dh[i-1])<1:
                delta=mod;rolls+=1;kind='diagnostic_uint32_rollover'
            else:kind='AMBIGUOUS_clock_discontinuity';valid[i:]=False
        if delta<=0:valid[i:]=False
        unwrapped[i]=unwrapped[i-1]+delta
        if dh[i-1]<=0:kind=(kind+'; ' if kind else '')+'host_clock_nonpositive'
        if kind or dseq[i-1]!=1:
            events.append(dict(csv_line=i+2,row_index=i,kind=kind or 'sequence_discontinuity',previous_seq=int(seq[i-1]),seq=int(seq[i]),sequence_delta=int(dseq[i-1]),previous_raw_t_us=int(ticks[i-1]),raw_t_us=int(ticks[i]),diagnostic_interval_s=delta/1e6,host_interval_s=float(dh[i-1])))
    t=(unwrapped-unwrapped[0])/1e6;dt=np.diff(t);long=dt>.1;phase=(seq[:-1]%25)==1
    def quant(v):return {str(p):float(np.percentile(v,p)) for p in [0,1,50,90,99,100]}
    states={k:{str(int(v)):int(c) for v,c in zip(*np.unique(col[k],return_counts=True))} for k in ['baro_new','cal_sys','cal_gyro','cal_accel','cal_mag','sys_status','self_test','sys_error']}
    stats=[]
    for name,v in col.items():
        finite=v[np.isfinite(v)]
        stats.append(dict(column=name,finite_count=len(finite),nonfinite_count=int(np.sum(~np.isfinite(v))),minimum=float(min(finite)) if len(finite) else None,maximum=float(max(finite)) if len(finite) else None,mean=float(np.mean(finite)) if len(finite) else None,std_sample=float(np.std(finite,ddof=1)) if len(finite)>1 else None))
    def table(p,rows,fields=None):
        with p.open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=fields or list(rows[0]));w.writeheader();w.writerows(rows)
    table(out/'column_statistics.csv',stats)
    table(out/'timing_events.csv',events,['csv_line','row_index','kind','previous_seq','seq','sequence_delta','previous_raw_t_us','raw_t_us','diagnostic_interval_s','host_interval_s'])
    with (out/'timing_sidecar.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['csv_line','row_index','seq','raw_t_us','diagnostic_unwrapped_t_us','diagnostic_elapsed_s','host_elapsed_s','diagnostic_dt_s','sequence_delta','diagnostic_clock_valid','baro_new'])
        for i in range(n):w.writerow([i+2,i,int(seq[i]),int(ticks[i]),int(unwrapped[i]),f'{t[i]:.6f}',f'{host[i]:.3f}','' if i==0 else f'{dt[i-1]:.6f}','' if i==0 else int(dseq[i-1]),int(valid[i]),int(col['baro_new'][i])])
    bins=[]
    for start in np.arange(0,max(t)+1,60):
        mask=(t>=start)&(t<start+60)
        if not sum(mask):continue
        r=dict(start_elapsed_s=float(start),rows=int(sum(mask)))
        for name in ['ax','ay','az','gx','gy','gz','temperature_c','pressure_hpa','roll_deg','pitch_deg','heading_deg']:
            r[name+'_mean']=float(np.mean(col[name][mask]));r[name+'_std']=float(np.std(col[name][mask]))
        bins.append(r)
    table(out/'minute_statistics.csv',bins)
    summary=dict(source_filename=path.name,source_sha256=digest(path),bytes=path.stat().st_size,columns=header,rows=n,
        first_pc_received_utc=first_host.isoformat(),last_pc_received_utc=last_host.isoformat(),host_duration_s=float(host[-1]),
        diagnostic_MCU_duration_s=float(t[-1]),effective_saved_rate_Hz=float((n-1)/t[-1]),target_rate_Hz=25,
        diagnostic_rollovers=rolls,diagnostic_clock_all_valid=bool(np.all(valid)),sequence_first=int(seq[0]),sequence_last=int(seq[-1]),
        absent_sequence_numbers=int(sum(np.maximum(dseq-1,0))),nonpositive_sequence_deltas=int(sum(dseq<=0)),host_nonpositive_intervals=int(sum(dh<=0)),
        MCU_dt_s_percentiles=quant(dt),host_dt_s_percentiles=quant(dh),intervals_over_100ms=int(sum(long)),
        long_intervals_following_status_sequence_phase=int(sum(long&phase)),status_phase_total=int(sum(phase)),
        host_minus_MCU_elapsed_end_s=float(host[-1]-t[-1]),state_counts=states,total_nonfinite_numeric_cells=int(np.sum(~np.isfinite(a))),
        all_four_calibration_levels_3_rows=int(np.sum(np.all(np.column_stack([col[k]==3 for k in ['cal_sys','cal_gyro','cal_accel','cal_mag']]),axis=1))),
        sample_times='MCU loop stamps, not independently verified sensor conversions',stationarity_verified=False,uniform_sampling_verified=False,
        Allan_coefficients_computed=False,production_navigation_admitted=False)
    (out/'quality_summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(3,2,figsize=(13,10),layout='constrained')
    for ax,keys,unit in [(axes[0,0],['ax','ay','az'],'Acceleration m/s²'),(axes[0,1],['gx','gy','gz'],'Angular rate deg/s'),(axes[1,0],['roll_deg','pitch_deg'],'BNO fused angles deg'),(axes[1,1],['temperature_c'],'DPS310 temperature °C'),(axes[2,0],['pressure_hpa'],'Pressure hPa')]:
        for k in keys:ax.plot([r['start_elapsed_s']/3600 for r in bins],[r[k+'_mean'] for r in bins],label=k)
        ax.set(xlabel='Diagnostic MCU elapsed hours',ylabel=unit,title='One-minute means (display only)');ax.legend();ax.grid(alpha=.2)
    axes[2,1].hist(dt*1000,bins=120);axes[2,1].set(xlabel='MCU loop interval ms',ylabel='Saved interval count',title='All saved intervals; no resampling')
    fig.savefig(out/'recording_overview.png',dpi=140);plt.close(fig)
    fig,axes=plt.subplots(2,1,figsize=(12,6),layout='constrained')
    axes[0].plot(t[1:]/3600,dt*1000,',');axes[0].set(xlabel='Diagnostic MCU elapsed hours',ylabel='MCU interval ms',title='Every interval; periodic pauses retained')
    axes[1].plot(t/3600,host-t,linewidth=.6);axes[1].set(xlabel='Diagnostic MCU elapsed hours',ylabel='Host elapsed − MCU elapsed s',title='Clock/delivery diagnostic; not oscillator calibration')
    fig.savefig(out/'timing_diagnostics.png',dpi=140);plt.close(fig)
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--csv',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    r=inspect(p.parse_args().csv,p.parse_args().output);print(json.dumps({k:r[k] for k in ['rows','host_duration_s','diagnostic_rollovers','effective_saved_rate_Hz','absent_sequence_numbers','intervals_over_100ms']},indent=2))
