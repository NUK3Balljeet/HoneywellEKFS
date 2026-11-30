"""Stage 8.5 file-only V5 timing/stability diagnostics; never admits or opens hardware."""
import argparse
import csv
from datetime import datetime
import hashlib
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy import signal
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from honeywell_nav.recorded_sensors import V5, integer

HEADER=('pc_received_utc',)+V5+('abs_alt_m','sea_level_hpa')


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def unwrap_observation(raw,seq,host_seconds):
    """Conservative diagnostic-only modulo reconstruction; no adapter clock repair."""
    raw=np.asarray([integer(x) for x in raw],dtype=np.int64)
    seq=np.asarray([integer(x) for x in seq],dtype=np.int64);host=np.asarray(host_seconds,float)
    if len(raw)!=len(seq) or len(raw)!=len(host) or len(raw)<2 or np.any(raw<0) or np.any(raw>=2**32) or np.any(~np.isfinite(host)):raise ValueError('uint32 observations and paired finite sequence/host required')
    if np.any(np.diff(seq)<=0):raise ValueError('Sequence reset/duplicate/out-of-order: segment independently')
    result=raw.copy();rolls=[];offset=0
    for i in range(1,len(raw)):
        delta=int(raw[i]-raw[i-1])
        if delta<0:
            modular=delta+2**32
            if not (raw[i-1]>0xF0000000 and raw[i]<0x0FFFFFFF and 0<modular<1e6 and
                    np.isfinite(host[i]-host[i-1]) and abs((host[i]-host[i-1])-modular*1e-6)<1):
                raise ValueError('Ambiguous reset/wrap: cannot reconstruct diagnostic clock')
            offset+=2**32;rolls.append(i)
        elif delta==0:raise ValueError('Repeated observation timestamp')
        result[i]+=offset
    return result,rolls


def stats(x):
    x=np.asarray(x,float);x=x[np.isfinite(x)]
    if not len(x):return {'n':0}
    return dict(n=len(x),mean=float(np.mean(x)),sd=float(np.std(x,ddof=1)) if len(x)>1 else None,
                minimum=float(min(x)),maximum=float(max(x)),p01=float(np.percentile(x,1)),
                median=float(np.median(x)),p95=float(np.percentile(x,95)),p99=float(np.percentile(x,99)))


def channel_stats(t,x):
    x=np.asarray(x,float);s=stats(x)
    slope,intercept=np.polyfit(t,x,1);s.update(slope_per_hour=float(slope*3600),
        first_last_5min_delta=float(np.mean(x[t>=t[-1]-300])-np.mean(x[t<=300])),
        detrended_sd=float(np.std(x-(intercept+slope*t),ddof=1)),
        unique=int(len(np.unique(x))),lag1=float(np.corrcoef(x[:-1],x[1:])[0,1]) if np.std(x)>1e-12 else None)
    return s


def pressure_flag_checks(p,temp,new):
    p=np.asarray(p,float);temp=np.asarray(temp,float);new=np.asarray(new,int)
    if np.any((new!=0)&(new!=1)):raise ValueError('baro_new must be 0/1')
    same=(p[1:]==p[:-1])&(temp[1:]==temp[:-1]);old=new[1:]==0
    return dict(new_rows=int(sum(new==1)),cached_rows=int(sum(new==0)),
                cached_pairs_changed=int(sum(old&~same)),new_pairs_identical=int(sum((new[1:]==1)&same)),
                new_pressure_identical=int(sum((new[1:]==1)&(p[1:]==p[:-1]))),
                limitation='Numerical repetition is not conversion identity. Availability/read accepted flag lacks checked bus failures, exact epochs or skipped-conversion count.')


def run(source,out,v3):
    source=Path(source);out=Path(out);out.mkdir(exist_ok=False,parents=True)
    with source.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.reader(f);header=next(reader);rows=list(reader)
    if tuple(header)!=HEADER:raise ValueError('Exact extended V5 header required')
    if any(len(r)!=39 for r in rows):raise ValueError('Malformed CSV widths; preserve and investigate')
    columns={k:[r[j] for r in rows] for j,k in enumerate(header)}
    host_text=columns['pc_received_utc'];host_dt=[datetime.fromisoformat(x.replace('Z','+00:00')) for x in host_text]
    if any(x.utcoffset() is None for x in host_dt):raise ValueError('Timezone-aware host receipt required')
    host=np.array([(x-host_dt[0]).total_seconds() for x in host_dt]);a={k:np.array(columns[k],float) for k in header[1:]}
    if any(np.any(~np.isfinite(x)) for x in a.values()):raise ValueError('Nonfinite fields: explicit per-field handling required')
    for k in ['seq','t_us','baro_new','cal_sys','cal_gyro','cal_accel','cal_mag','sys_status','self_test','sys_error']:
        for token in columns[k]:integer(token)
    seq=a['seq'].astype(np.int64);obs,wraps=unwrap_observation(columns['t_us'],columns['seq'],host)
    t=(obs-obs[0])*1e-6;dt=np.diff(t);dh=np.diff(host);dseq=np.diff(seq)
    gaps=[dict(previous_seq=int(seq[i]),next_seq=int(seq[i+1]),missing=list(range(int(seq[i]+1),int(seq[i+1]))),
               previous_host=host_text[i],next_host=host_text[i+1],observation_interval_s=float(dt[i]),host_interval_s=float(dh[i])) for i in np.flatnonzero(dseq!=1)]
    b,intercept=np.polyfit(t,host,1);resid=host-(intercept+b*t);relative=host-t
    long=dt>.1;preseq=seq[:-1];status_expected=preseq%25==1
    timing=dict(rows=len(rows),fields=len(header),host_start=host_text[0],host_end=host_text[-1],host_span_s=float(host[-1]),
        observation_span_s=float(t[-1]),observed_rate_hz=float((len(t)-1)/t[-1]),host_rate_hz=float((len(t)-1)/host[-1]),
        observation_intervals_s=stats(dt),host_intervals_s=stats(dh),host_nonpositive=int(sum(dh<=0)),
        sequence_start=int(seq[0]),sequence_end=int(seq[-1]),gaps=gaps,
        wraps=[dict(index=i,previous_raw_us=int(a['t_us'][i-1]),next_raw_us=int(a['t_us'][i]),
                    previous_seq=int(seq[i-1]),next_seq=int(seq[i]),host=host_text[i],elapsed_s=float(t[i]),modular_interval_s=float(dt[i-1])) for i in wraps],
        long_intervals=int(sum(long)),long_matching_status_calls=int(sum(long&status_expected)),
        expected_status_calls=int(sum(status_expected)),status_call_missing_intervals=int(sum(status_expected&~long)),
        fitted_host_seconds_per_observation_second=float(b),relative_clock_fit_ppm=float((b-1)*1e6),
        host_minus_observation_elapsed_change_s=float(relative[-1]),host_minus_affine_observation_residual_s=stats(resid),
        clock_residual_status_rows_s=stats(resid[seq%25==1]),clock_residual_other_rows_s=stats(resid[seq%25!=1]),
        latency_interpretation='Only relative host/observation clock trend and residual jitter; physical acquisition-to-host delay and clock origin/scale are not identifiable separately.')
    series={k:v for k,v in a.items() if k not in ['seq','t_us']}
    for name,keys in [('accel_norm',['ax','ay','az']),('gyro_norm',['gx','gy','gz']),('mag_norm',['mx','my','mz']),('linear_norm',['linx','liny','linz'])]:
        series[name]=np.linalg.norm(np.column_stack([a[k] for k in keys]),axis=1)
    results={k:channel_stats(t,x) for k,x in series.items()}
    with (out/'sensor_statistics.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['field']+list(next(iter(results.values()))));w.writeheader()
        for k,s in results.items():w.writerow(dict(field=k,**s))
    # No sensor-value resampling: aligned blocks and correlations are descriptive.
    keys=['ax','ay','az','gx','gy','gz','mx','my','mz','accel_norm','gyro_norm','mag_norm','pressure_hpa','temperature_c']
    blocks=[]
    for start in np.arange(0,t[-1],60):
        mask=(t>=start)&(t<start+60)
        blocks.append(dict(start_s=float(start),rows=int(sum(mask)),mean={k:float(np.mean(series[k][mask])) for k in keys},sd={k:float(np.std(series[k][mask],ddof=1)) for k in keys}))
    temp=a['temperature_c'];thermal={}
    bt=np.array([x['mean']['temperature_c'] for x in blocks])
    for k in keys:
        x=series[k];bm=np.array([v['mean'][k] for v in blocks]);slope=np.polyfit(temp,x,1)[0]
        # Remove linear time trend from both for one confounding diagnostic, not causal thermal fit.
        tr=temp-np.polyval(np.polyfit(t,temp,1),t);xr=x-np.polyval(np.polyfit(t,x,1),t)
        thermal[k]=dict(raw_temperature_correlation=float(np.corrcoef(temp,x)[0,1]),
            time_detrended_temperature_correlation=float(np.corrcoef(tr,xr)[0,1]),
            apparent_slope_per_C=float(slope),minute_block_correlation=float(np.corrcoef(bt,bm)[0,1]))
    correlation=np.corrcoef(np.column_stack([series[k] for k in keys]),rowvar=False)
    repeated={}
    for group,kk in [('accel',['ax','ay','az']),('gyro',['gx','gy','gz']),('mag',['mx','my','mz']),('quat',['qw','qx','qy','qz']),('euler',['heading_deg','roll_deg','pitch_deg'])]:
        v=np.column_stack([a[k] for k in kk]);repeated[group]=int(sum(np.all(v[1:]==v[:-1],axis=1)))
    pressure=pressure_flag_checks(a['pressure_hpa'],temp,a['baro_new']);new=a['baro_new']==1
    pressure.update(new_observed_update_rate_hz=float(sum(new)/t[-1]),new_interval_s=stats(np.diff(t[new])),new_only=channel_stats(t[new],a['pressure_hpa'][new]),
        reference_unique=np.unique(a['reference_hpa']).tolist(),sea_level_unique=np.unique(a['sea_level_hpa']).tolist(),
        invalid_current_rows=int(sum((a['pressure_hpa']<300)|(a['pressure_hpa']>1100)|(temp<-40)|(temp>85))))
    q=np.column_stack([a[k] for k in ['qw','qx','qy','qz']]);qn=np.linalg.norm(q,axis=1);qnorm=q/qn[:,None]
    angles=2*np.degrees(np.arccos(np.clip(abs(qnorm@qnorm[0]),0,1)))
    fused=dict(quaternion_norm=stats(qn),angle_from_first_deg=stats(angles),repeated=repeated,
               limitation='Normalization only for diagnostic relative angle; no independent truth, frame validation or fusion input.')
    transient=[]
    for k in ['ax','ay','az','gx','gy','gz']:
        x=a[k];mask=np.abs(x-np.mean(x))>6*np.std(x,ddof=1)
        transient.append(dict(field=k,descriptive_six_sd_count=int(sum(mask)),
            examples=[dict(seq=int(seq[i]),host_utc=host_text[i],elapsed_s=float(t[i]),value=float(x[i])) for i in np.flatnonzero(mask)[:20]]))
    intervals=dt[dseq==1];jitter=float(max(abs(intervals-np.median(intervals)))/np.median(intervals))
    eligibility=dict(allan_computed=False,uniform_allan_eligible=False,maximum_relative_loop_jitter=jitter,
        reason='Periodic ~232 ms observation intervals, missing sequences and unverified per-sensor conversion freshness; no interpolation or physical Allan/noise-density inference.',
        prediction_experiment='PREPARED_NOT_RUN: missing mounting, timing and independent state/prior; see separate plan')
    v3a=np.genfromtxt(v3,delimiter=',',names=True);comparison={}
    v3t=(v3a['time_ms']-v3a['time_ms'][0])/1000
    for k in ['ax','ay','az','gx','gy','gz','mx','my','mz','pressure_hpa','temperature_c']:
        old=np.asarray(v3a[k]);comparison[k]=dict(V3_mean=float(np.mean(old)),V3_sd=float(np.std(old,ddof=1)),V5_mean=results[k]['mean'],V5_sd=results[k]['sd'],SD_ratio_V5_over_V3=float(results[k]['sd']/np.std(old,ddof=1)))
    oldnorm=np.linalg.norm(np.column_stack([v3a[k] for k in ['ax','ay','az']]),axis=1)
    g=9.8061998770458
    comparison['accel_norm']=dict(V3_mean=float(np.mean(oldnorm)),V3_sd=float(np.std(oldnorm,ddof=1)),V5_mean=results['accel_norm']['mean'],V5_sd=results['accel_norm']['sd'],
        preliminary_gravity_45N_sealevel=g,V3_norm_minus_reference=float(np.mean(oldnorm)-g),V5_norm_minus_reference=float(results['accel_norm']['mean']-g),
        interpretation='Approximate site/height and independent force unverified; closer magnitude is not isolated causal improvement or calibration accuracy.')
    summary=dict(source=str(source.resolve()),sha256=sha(source),bytes=source.stat().st_size,timing=timing,statistics=results,
        nonfinite_fields={k:int(sum(~np.isfinite(x))) for k,x in a.items()},pressure=pressure,fused=fused,blocks=blocks,descriptive_transients=transient,
        correlations=dict(fields=keys,matrix=correlation.tolist()),temperature_associations=thermal,eligibility=eligibility,V3_comparison=comparison,
        V3_source_sha256=sha(v3),navigation_admitted=False,physical_verification=False)
    with (out/'timing_sidecar.csv').open('w',newline='') as f:
        w=csv.writer(f);w.writerow(['original_seq','original_t_us','original_pc_received_utc','diagnostic_unwrapped_loop_us','diagnostic_elapsed_loop_s','host_elapsed_s','relative_clock_residual_s'])
        for i in range(len(t)):w.writerow([columns['seq'][i],columns['t_us'][i],host_text[i],int(obs[i]),t[i],host[i],resid[i]])
    def save(name):plt.tight_layout();plt.savefig(out/(name+'.png'),dpi=155);plt.close()
    def plot_groups(name,groups):
        fig,axs=plt.subplots(len(groups),1,figsize=(12,2.6*len(groups)),squeeze=False)
        stride=max(1,len(t)//20000)
        for ax,(kk,label) in zip(axs[:,0],groups):
            for k in kk:ax.plot(t[::stride]/60,series[k][::stride],label=k,lw=.6)
            ax.set_ylabel(label);ax.legend();ax.grid(alpha=.2)
        axs[-1,0].set_xlabel('Diagnostic unwrapped loop minutes; no conversion epochs');fig.suptitle(name+' — display decimation only; statistics use all rows');save(name)
    plot_groups('inertial',[(['ax','ay','az'],'nominal m/s²'),(['accel_norm','linear_norm'],'nominal m/s²'),(['gx','gy','gz'],'nominal deg/s')])
    plot_groups('magnetic',[(['mx','my','mz'],'nominal µT'),(['mag_norm'],'nominal µT')])
    plot_groups('barometer',[(['pressure_hpa','reference_hpa'],'hPa'),(['temperature_c'],'DPS °C'),(['relative_alt_m','abs_alt_m'],'UNVALIDATED m')])
    plot_groups('fusion',[(['qw','qx','qy','qz'],'rounded quaternion'),(['heading_deg','roll_deg','pitch_deg'],'UNVALIDATED degrees')])
    # Plot EVERY timing point: a regular display stride can alias the every-25-row stall away.
    fig,axs=plt.subplots(3,1,figsize=(12,9));axs[0].plot(t[1:]/60,dt*1000,'.',ms=.5);axs[0].set_ylabel('All loop intervals ms')
    axs[1].hist(dt*1000,bins=100);axs[1].set_xlabel('All loop intervals ms');axs[1].set_yscale('log')
    axs[2].plot(t/60,resid*1000,'.',ms=.5);axs[2].set_ylabel('All relative clock residuals ms');axs[2].set_xlabel('Loop minutes; NOT absolute latency');save('timing')
    fig,axs=plt.subplots(2,1,figsize=(12,7))
    axs[0].plot(t/60,relative,lw=.3);axs[0].set_ylabel('Host − loop elapsed seconds');axs[0].set_xlabel('Loop elapsed minutes; origins differ')
    for mask,label in [(seq%25==1,'status-call rows'),(seq%25!=1,'other rows')]:axs[1].hist(resid[mask]*1000,bins=100,alpha=.6,label=label)
    axs[1].set_yscale('log');axs[1].set_xlabel('Relative affine-clock residual ms, NOT absolute latency');axs[1].legend();save('receipt_jitter')
    fig,axs=plt.subplots(4,1,figsize=(12,10))
    for ax,k in zip(axs,['accel_norm','gyro_norm','mag_norm','pressure_hpa']):
        ax.errorbar([x['start_s']/60 for x in blocks],[x['mean'][k] for x in blocks],yerr=[x['sd'][k] for x in blocks],fmt='.-',lw=.6);ax.set_ylabel(k+' mean ± SD')
    axs[-1].set_xlabel('One-minute block start; last shorter');save('stability')
    fig,axs=plt.subplots(3,3,figsize=(12,9))
    for ax,k in zip(axs.flat,['ax','ay','az','gx','gy','gz','mx','my','mz']):ax.hist(a[k],bins=35);ax.set_title(k+' (nominal units)')
    save('histograms')
    fig,axs=plt.subplots(3,3,figsize=(12,9))
    for ax,k in zip(axs.flat,['ax','ay','az','gx','gy','gz','mx','my','mz']):
        v=signal.detrend(a[k]);c=signal.correlate(v,v,mode='full',method='fft')[len(v)-1:len(v)+99];c=c/c[0];ax.plot(np.arange(len(c)),c);ax.set_title(k);ax.set_xlabel('logged sample lag (irregular time)')
    save('sample_index_acf')
    fig,ax=plt.subplots(figsize=(11,9));im=ax.imshow(correlation,vmin=-1,vmax=1,cmap='coolwarm');ax.set_xticks(range(len(keys)),keys,rotation=90);ax.set_yticks(range(len(keys)),keys);fig.colorbar(im,ax=ax);ax.set_title('Descriptive correlations; temperature/time/common processing confounded');save('correlations')
    fig,axs=plt.subplots(2,2,figsize=(11,8))
    for ax,k in zip(axs.flat,['accel_norm','gyro_norm','mag_norm','pressure_hpa']):
        ax.scatter(bt,[x['mean'][k] for x in blocks],c=[x['start_s']/60 for x in blocks],s=10,cmap='viridis');ax.set_xlabel('One-minute DPS temperature °C');ax.set_ylabel(k);ax.set_title('Color order tracks time; not thermal calibration')
    save('temperature_associations')
    (out/'analysis.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
    print(json.dumps(dict(rows=len(t),timing=timing,pressure=pressure,eligibility=eligibility),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('csv');p.add_argument('--output',required=True);p.add_argument('--v3',required=True)
    args=p.parse_args();run(args.csv,args.output,args.v3)
