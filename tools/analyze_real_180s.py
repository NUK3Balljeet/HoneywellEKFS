"""Reproducible Stage 8.3 descriptive analysis; no hardware or EKF access."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
from scipy import signal
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from analyze_v3_diagnostic import analyze


def metrics(t, y):
    t=np.asarray(t,float);y=np.asarray(y,float)
    valid=np.isfinite(t)&np.isfinite(y);t=t[valid];y=y[valid]
    if len(t)<2 or np.any(np.diff(t)<=0):raise ValueError('Metrics require finite increasing times')
    slope,intercept=np.polyfit(t-t[0],y,1)
    residual=y-(intercept+slope*(t-t[0]))
    std=np.std(y,ddof=1)
    return dict(n=len(y),mean=float(np.mean(y)),std=float(std),variance=float(std**2),
                minimum=float(min(y)),maximum=float(max(y)),slope_per_min=float(slope*60),
                last30_minus_first30=float(np.mean(y[t>=t[-1]-30])-np.mean(y[t<=t[0]+30])),
                detrended_std=float(np.std(residual,ddof=1)),
                outliers_over_4std=int(np.sum(np.abs(y-np.mean(y))>4*std)) if std else 0,
                unique_values=int(len(np.unique(y))))


def acf(y,maxlag=80):
    y=np.asarray(y,float);y=y-np.mean(y)
    if not np.dot(y,y):return None
    return np.correlate(y,y,'full')[len(y)-1:len(y)+maxlag]/np.dot(y,y)


def spectral_allowed(t):
    dt=np.diff(np.asarray(t,float))
    return bool(len(dt)>=255 and np.all(np.isfinite(dt)) and min(dt)>0 and
                max(np.abs(dt-np.median(dt)))/np.median(dt)<=0.025)


def run(source,out):
    source=Path(source);out=Path(out);out.mkdir(exist_ok=False,parents=True)
    original=source.read_bytes();baseline=analyze(source,'stationary')
    a=np.genfromtxt(source,delimiter=',',names=True)
    t=(a['time_ms']-a['time_ms'][0])/1000
    if len(a)<2 or np.any(np.diff(t)<=0) or baseline['malformed_csv_lines']:
        raise ValueError('Discontinuous/malformed recording requires explicit segmentation')
    series={k:a[k] for k in a.dtype.names if k!='time_ms'}
    for name,keys in [('accel_norm',['ax','ay','az']),('gyro_norm',['gx','gy','gz']),('mag_norm',['mx','my','mz']),('linear_norm',['linear_x','linear_y','linear_z'])]:
        series[name]=np.linalg.norm(np.column_stack([a[k] for k in keys]),axis=1)
    results={k:metrics(t,v) for k,v in series.items()}
    unit=dict(ax='m/s2',ay='m/s2',az='m/s2',accel_norm='m/s2',gx='deg/s',gy='deg/s',gz='deg/s',gyro_norm='deg/s',mx='uT',my='uT',mz='uT',mag_norm='uT',pressure_hpa='hPa',temperature_c='degC')
    with (out/'sensor_statistics.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['field','nominal_unit']+list(next(iter(results.values()))));w.writeheader()
        for k,v in results.items():w.writerow(dict(field=k,nominal_unit=unit.get(k,'native'),**v))
    def save(name):
        plt.tight_layout();plt.savefig(out/(name+'.png'),dpi=160);plt.close()
    def timeseries(name,groups):
        fig,axs=plt.subplots(len(groups),1,figsize=(11,2.4*len(groups)),squeeze=False)
        for ax,(keys,label) in zip(axs[:,0],groups):
            for k in keys:ax.plot(t,series[k],label=k,linewidth=.7)
            ax.set_ylabel(label);ax.legend(loc='best');ax.grid(alpha=.25)
        axs[-1,0].set_xlabel('Recorded Arduino elapsed time (s); not conversion epochs')
        fig.suptitle(name+' — diagnostic nominal units');save(name)
    timeseries('acceleration',[(['ax','ay','az'],'m/s²'),(['accel_norm','linear_norm'],'m/s²')])
    timeseries('gyroscope',[(['gx','gy','gz'],'deg/s'),(['gyro_norm'],'deg/s')])
    timeseries('magnetic_field',[(['mx','my','mz'],'µT'),(['mag_norm'],'µT')])
    timeseries('pressure_temperature',[(['pressure_hpa'],'hPa'),(['temperature_c'],'°C'),(['relative_alt_m'],'UNVALIDATED m')])
    timeseries('fused_orientation',[(['heading_deg','roll_deg','pitch_deg'],'UNVALIDATED degrees')])
    fig,axs=plt.subplots(2,1,figsize=(11,6));dt=np.diff(t)*1000
    axs[0].plot(t[1:],dt,'.',ms=2);axs[0].set_ylabel('Logged interval ms')
    axs[1].hist(dt,bins=np.arange(min(dt)-.5,max(dt)+1.5,1));axs[1].set_xlabel('Logged interval ms');save('sampling')
    fig,ax=plt.subplots(figsize=(11,4))
    for k in ('cal_sys','cal_gyro','cal_accel','cal_mag'):ax.step(t,a[k],label=k,alpha=.8)
    ax.set_yticks(range(4));ax.set_xlabel('Arduino elapsed s');ax.legend();ax.set_title('Calibration flags (three zero traces overlap)');save('calibration')
    keys=['ax','ay','az','gx','gy','gz','mx','my','mz','pressure_hpa','temperature_c','accel_norm']
    fig,axs=plt.subplots(4,3,figsize=(13,11))
    for ax,k in zip(axs.flat,keys):ax.hist(series[k]-np.mean(series[k]),bins=35);ax.set_title(k+' − mean (nominal units)')
    save('histograms')
    fig,axs=plt.subplots(4,3,figsize=(13,11));acfdata={}
    for ax,k in zip(axs.flat,keys):
        values=acf(series[k]);acfdata[k]=values.tolist() if values is not None else None
        if values is not None:ax.plot(np.arange(len(values)),values)
        ax.set_title(k);ax.set_xlabel('logged sample lag (not sensor epochs)');ax.set_ylim(-1,1)
    save('autocorrelation')
    # Exploratory approximate-uniform Welch PSD only; no interpolation or noise-density fitting.
    allowed=spectral_allowed(t);psd={}
    if allowed:
        fig,axs=plt.subplots(4,3,figsize=(13,11));fs=1/np.mean(np.diff(t))
        for ax,k in zip(axs.flat,keys):
            f,p=signal.welch(series[k],fs=fs,nperseg=256,detrend='linear')
            ax.semilogy(f[1:],p[1:]);ax.set_title(k);ax.set_xlabel('nominal Hz');ax.set_ylabel('nominal units²/Hz')
            psd[k]=dict(frequency_hz=f.tolist(),density=p.tolist())
        fig.suptitle('Exploratory logged-output Welch PSD; unverified clock/freshness; no EKF density');save('psd_exploratory')
    block=[]
    for start in np.arange(0,t[-1],30):
        mask=(t>=start)&(t<start+30)
        block.append(dict(start_s=float(start),end_s=float(min(start+30,t[-1])),rows=int(sum(mask)),
                          values={k:dict(mean=float(np.mean(v[mask])),std=float(np.std(v[mask],ddof=1))) for k,v in series.items()}))
    fig,axs=plt.subplots(4,1,figsize=(11,10))
    for ax,k in zip(axs,['accel_norm','gyro_norm','mag_norm','pressure_hpa']):
        ax.errorbar([b['start_s'] for b in block],[b['values'][k]['mean'] for b in block],yerr=[b['values'][k]['std'] for b in block],fmt='o-');ax.set_ylabel(k+' mean ± sample SD');ax.grid(alpha=.3)
    axs[-1].set_xlabel('30 s block start; last block shorter');save('stability')
    mag=np.column_stack([a[k] for k in ['mx','my','mz']]);ref=np.mean(mag,axis=0);norm=np.linalg.norm(mag,axis=1)
    direction=np.degrees(np.arccos(np.clip(mag@ref/(norm*np.linalg.norm(ref)),-1,1)))
    candidate=(np.abs(series['accel_norm']-9.80665)<=1.2)&(series['gyro_norm']<=3)&(series['linear_norm']<=1.5)
    fig,axs=plt.subplots(2,1,figsize=(11,6))
    axs[0].plot(t,direction,linewidth=.7);axs[0].set_ylabel('Mag direction from mean (°)')
    axs[1].step(t,candidate.astype(int));axs[1].set_ylabel('Heuristic rest candidate');axs[1].set_yticks([0,1]);axs[1].set_xlabel('Arduino elapsed s; NOT independent rest evidence')
    save('direction_and_candidates')
    runs=[];start=0
    for i in range(1,len(candidate)+1):
        if i==len(candidate) or candidate[i]!=candidate[start]:
            runs.append(dict(candidate=bool(candidate[start]),first_sample=start,last_sample=i-1,start_s=float(t[start]),end_s=float(t[i-1]),rows=i-start));start=i
    # Invert the logged firmware formula to diagnose its implied baseline; not a calibration.
    inferred=a['pressure_hpa']/(1-a['relative_alt_m']/44330)**(1/.1903)
    phi=np.deg2rad(45);g=9.780327*(1+.0053024*np.sin(phi)**2-.0000058*np.sin(2*phi)**2)
    stat=source.stat()
    summary=dict(source=str(source.resolve()),sha256=hashlib.sha256(original).hexdigest(),bytes=len(original),
                 first_Arduino_ms=float(a['time_ms'][0]),last_Arduino_ms=float(a['time_ms'][-1]),duration_s=float(t[-1]),
                 creation_utc=datetime.fromtimestamp(stat.st_ctime,timezone.utc).isoformat(),
                 last_write_utc=datetime.fromtimestamp(stat.st_mtime,timezone.utc).isoformat(),
                 baseline=baseline,statistics=results,blocks=block,acf=acfdata,psd=psd,
                 psd_exploratory_allowed=allowed,allan_computed=False,allan_reason='Per-sensor conversion identity/freshness and physical epochs unverified.',
                 gravity_assumption=dict(latitude_deg=45,elevation_m=None,sea_level_reference_m_s2=float(g),norm_difference_m_s2=float(results['accel_norm']['mean']-g)),
                 magnetic_direction_from_mean_deg=metrics(t,direction),
                 candidate_rule='Existing Stage8 diagnostic heuristic only: |norm(accel)-9.80665|<=1.2, norm(gyro)<=3 deg/s, norm(linear)<=1.5',
                 candidate_runs=runs,inferred_firmware_pressure_reference_hpa=metrics(t,inferred),
                 navigation_admitted=False,physical_verification=False)
    (out/'analysis.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
    (out/'reproduce.txt').write_text(f'python tools/analyze_real_180s.py "{source}" --output NEW_DIRECTORY\nNo serial access. See report for dependency environment.\n')
    if source.read_bytes()!=original:raise RuntimeError('Source changed during analysis')
    manifest={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir() if p.is_file()}
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps({k:summary[k] for k in ['bytes','duration_s','psd_exploratory_allowed','gravity_assumption','inferred_firmware_pressure_reference_hpa']},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('csv');parser.add_argument('--output',required=True)
    args=parser.parse_args();run(args.csv,args.output)
