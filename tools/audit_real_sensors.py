"""Read-only audit of ALL Honeywell CSVs; no sensor/serial imports or RF.

Statistics/plots of unverified native fields are diagnostics, never admitted
measurements. Report and plots distinguish source-backed units from hypotheses.
"""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav.recorded_sensors import load_csv,integer,historical_blockers,sha256


def values(rec,keys):
    data=[]
    for row in rec.rows:
        try:data.append([float(row[k]) for k in keys])
        except (KeyError,ValueError):data.append([np.nan]*len(keys))
    return np.array(data,float).reshape((-1,len(keys)))


def stats(a):
    a=np.asarray(a,float);a=a[np.isfinite(a)]
    if not len(a):return dict(finite=0)
    return dict(finite=len(a),mean=float(np.mean(a)),sample_sd=float(np.std(a,ddof=1)) if len(a)>1 else None,
                minimum=float(min(a)),maximum=float(max(a)),unique=len(np.unique(a)))


def runs(mask,times):
    output=[];start=0
    for i in range(1,len(mask)+1):
        if i==len(mask) or mask[i]!=mask[start]:
            output.append(dict(first_line=start+2,last_line=i+1,candidate=bool(mask[start]),
                first_tick=float(times[start]),last_tick=float(times[i-1]),rows=i-start))
            start=i
    return output


def assess(rec):
    result=dict(path=str(Path(rec.path).relative_to(ROOT)),sha256=rec.sha256,schema=rec.schema,
        rows=len(rec.rows),columns=list(rec.header),malformed_lines=list(rec.malformed_lines),
        initialization_admitted=False,replay_status='refused',missing_evidence=historical_blockers(rec))
    if rec.schema=='summary':
        result['summary_metrics']=[dict(row) for row in rec.rows];return result
    if not rec.rows or rec.schema not in ('legacy23','v5_static39'):return result
    v5=rec.schema=='v5_static39';timekey='t_us' if v5 else 'time_ms';scale=1e-6 if v5 else .001
    ticks=[];bad=[]
    for line,row in enumerate(rec.rows,2):
        try:
            t=integer(row[timekey])
            if not 0<=t<2**32:raise ValueError('outside uint32')
            ticks.append(t)
        except ValueError:
            ticks.append(np.nan);bad.append(line)
    ticks=np.array(ticks);dt=np.diff(ticks)*scale
    finite_dt=dt[np.isfinite(dt)]
    gap_threshold=.08 if v5 else .25 # DIAGNOSTIC thresholds, not accepted filter settings.
    result['timing']=dict(source=timekey,interpretation='consumer-declared microseconds' if v5 else 'saved V3 milliseconds; file/build binding unverified',
        span_s=float((ticks[-1]-ticks[0])*scale),endpoint_rate_hz=float((len(ticks)-1)/((ticks[-1]-ticks[0])*scale)),
        dt_s=stats(finite_dt),median_dt_s=float(np.median(finite_dt)),invalid_tick_lines=bad,
        nonincreasing_lines=(np.where(dt<=0)[0]+3).tolist(),diagnostic_gap_threshold_s=gap_threshold,
        diagnostic_gap_lines=(np.where(dt>gap_threshold)[0]+3).tolist(),
        interval_anomalies=[dict(line=int(i+3),previous_tick=float(ticks[i]),tick=float(ticks[i+1]),dt_s=float(dt[i]))
                           for i in np.where((dt<=0)|(dt>gap_threshold))[0]])
    result['field_statistics']={k:stats(values(rec,[k])[:,0]) for k in rec.header
        if k not in ('host_utc','quality_flags')}
    channels=dict(accel=('ax','ay','az'),gyro=('gx','gy','gz'),magnetic=('mx','my','mz'),
        linear=('linx','liny','linz') if v5 else ('linear_x','linear_y','linear_z'),
        euler=('heading_deg','roll_deg','pitch_deg'))
    if v5:channels.update(gravity=('gravx','gravy','gravz'),quaternion=('qw','qx','qy','qz'))
    result['vectors']={}
    for name,keys in channels.items():
        a=values(rec,keys)
        result['vectors'][name]=dict(norm=stats(np.linalg.norm(a,axis=1)),
            unique_vectors=len(np.unique(a,axis=0)),adjacent_equal_vectors=int(np.sum(np.all(a[1:]==a[:-1],axis=1))))
        if name in ('accel','gyro','magnetic'):
            result['vectors'][name]['sample_covariance_native']=np.cov(a,rowvar=False).tolist()
            ac=[]
            for k in range(a.shape[1]):
                ac.append(float(np.corrcoef(a[:-1,k],a[1:,k])[0,1]) if np.std(a[:,k])>0 else None)
            result['vectors'][name]['lag1_correlation']=ac
    a=values(rec,channels['accel']);g=values(rec,channels['gyro']);linear=values(rec,channels['linear'])
    mask=(np.abs(np.linalg.norm(a,axis=1)-9.80665)<=1.2)&(np.linalg.norm(g,axis=1)<=3)&(np.linalg.norm(linear,axis=1)<=1.5)
    result['motion_diagnostics']=dict(candidate_rows=int(np.sum(mask)),other_rows=int(np.sum(~mask)),
        interpretation='UNVERIFIED motion-only thresholds from old logger, NOT independent rest evidence; gyro deg/s assumed',
        runs=runs(mask,ticks))
    pressure=values(rec,['pressure_hpa'])[:,0];temp=values(rec,['temperature_c'])[:,0]
    invalid=(pressure<300)|(pressure>1100)|(temp< -40)|(temp>85)|~np.isfinite(pressure)|~np.isfinite(temp)
    result['barometer']=dict(UI_bound_invalid_lines=(np.where(invalid)[0]+2).tolist(),
        adjacent_equal_pressure=int(np.sum(pressure[1:]==pressure[:-1])),
        comment='UI validity checks are diagnostic only; repeated values do not prove caching or freshness')
    if v5:
        seq=values(rec,['seq'])[:,0];fresh=values(rec,['baro_new'])[:,0]
        result['sequence']=dict(first=int(seq[0]),last=int(seq[-1]),gap_lines=(np.where(np.diff(seq)>1)[0]+3).tolist(),
            nonincreasing_lines=(np.where(np.diff(seq)<=0)[0]+3).tolist())
        result['barometer'].update(declared_new_rows=int(np.sum(fresh==1)),declared_cached_rows=int(np.sum(fresh==0)),
            changed_while_declared_cached=int(np.sum((fresh[1:]==0)&(pressure[1:]!=pressure[:-1]))),
            unchanged_while_declared_new=int(np.sum((fresh[1:]==1)&(pressure[1:]==pressure[:-1]))))
        host=np.array([datetime.fromisoformat(r['host_utc']).timestamp() for r in rec.rows]);hd=np.diff(host)
        result['receipt_timing']=dict(first=rec.rows[0]['host_utc'],last=rec.rows[-1]['host_utc'],dt_s=stats(hd),
            median_dt_s=float(np.median(hd)),span_s=float(host[-1]-host[0]),
            differential_span_minus_device_s=float((host[-1]-host[0])-(ticks[-1]-ticks[0])*scale),
            acquisition_UTC_established=False)
        result['quality_flag_counts']=dict(Counter(row['quality_flags'] for row in rec.rows))
        gravity=values(rec,channels['gravity'])
        result['raw_linear_diagnostic']=dict(
            raw_minus_gravity_minus_linear_rms_native=float(np.sqrt(np.mean((a-gravity-linear)**2))),
            interpretation='algebraic relationship only; fused gravity is not independent truth')
        result['gyro_by_calibration_status']={str(status):dict(rows=int(np.sum(values(rec,['cal_gyro'])[:,0]==status)),
            native_axis_means=np.mean(g[values(rec,['cal_gyro'])[:,0]==status],axis=0).tolist())
            for status in sorted(set(values(rec,['cal_gyro'])[:,0]))}
    return result


def plot(rec,output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from honeywell_nav.sensor_measurements.barometric import PressureAltitudeLaw
    v5=rec.schema=='v5_static39'
    ticks=values(rec,['t_us' if v5 else 'time_ms'])[:,0]
    t=(ticks-ticks[0])*(1e-6 if v5 else .001)
    fig,axes=plt.subplots(3,2,figsize=(12,10),layout='constrained')
    fig.suptitle('Real V5 telemetry diagnostics — units inferred from consumer, NOT navigation input')
    for k in ('ax','ay','az'):axes[0,0].plot(t,values(rec,[k])[:,0],label=k,lw=.7)
    axes[0,0].set(ylabel='Recorded acceleration (nominal m/s²)',title='Specific-force candidate; definition unverified');axes[0,0].legend(ncol=3)
    for k in ('gx','gy','gz'):axes[0,1].plot(t,values(rec,[k])[:,0],label=k,lw=.7)
    axes[0,1].set(ylabel='Recorded gyro (nominal deg/s)',title='Scatter ≠ bias or calibrated noise density');axes[0,1].legend(ncol=3)
    for k in ('mx','my','mz'):axes[1,0].plot(t,values(rec,[k])[:,0],label=k,lw=.7)
    axes[1,0].set(ylabel='Recorded magnetic field (nominal µT)',title='Calibration sys/accel/mag remain 0');axes[1,0].legend(ncol=3)
    pressure=values(rec,['pressure_hpa'])[:,0]
    axes[1,1].plot(t,pressure,lw=.8);axes[1,1].set(ylabel='Recorded pressure (nominal hPa)',title='baro_new is an unverified producer flag')
    axes[2,0].plot(t[1:],np.diff(t)*1000,lw=.8);axes[2,0].set(ylabel='Device-labelled interval (ms)',title='No missing epochs interpolated')
    for k in ('heading_deg','roll_deg','pitch_deg'):axes[2,1].plot(t,values(rec,[k])[:,0],label=k)
    axes[2,1].set(ylabel='Fused Euler output (degrees)',title='All three frozen at recorded precision');axes[2,1].legend()
    for ax in axes.flat:ax.set_xlabel('Device-labelled elapsed time (s)');ax.grid(alpha=.2)
    fig.savefig(output/'real_static_diagnostics.png',dpi=150);plt.close(fig)
    # Relative pressure plot uses an observed pressure baseline for visualization
    # ONLY. No synthetic p0, datum, sigma or EKF update is inserted.
    dp=pressure-pressure[0]
    fig,ax=plt.subplots(figsize=(10,3.5),layout='constrained')
    ax.plot(t,dp,lw=.8);ax.set(xlabel='Device-labelled elapsed time (s)',ylabel='Pressure − first observed value (hPa)',
        title='Real pressure change — descriptive baseline; no height accuracy or independent uncertainty')
    ax.grid(alpha=.2);fig.savefig(output/'real_pressure_change.png',dpi=150);plt.close(fig)
    fig,axes=plt.subplots(2,2,figsize=(10,6),layout='constrained')
    fig.suptitle('Real-data ES-EKF replay refused — no initialized state or manufactured uncertainty')
    for ax,title,reason in zip(axes.flat,['Navigation state','Inertial biases','Innovations','State uncertainty'],[
        'No verified attitude / ECEF prior / acquisition times','Single-pose accelerometer bias is unidentifiable',
        'No calibrated fresh magnetic / pressure measurements admitted','No defensible prior or calibrated noise model']):
        ax.set_title(title);ax.text(.5,.5,'NOT AVAILABLE\n'+reason,ha='center',va='center',transform=ax.transAxes,wrap=True,fontsize=9)
        ax.set_xticks([]);ax.set_yticks([])
    fig.savefig(output/'real_replay_status.png',dpi=150);plt.close(fig)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',default='docs/stage8_audit_v1')
    args=parser.parse_args();out=Path(args.output);out.mkdir(parents=True,exist_ok=False)
    records=[load_csv(p) for p in sorted(ROOT.glob('Honeywell*.csv'))]
    assessment=[assess(r) for r in records]
    groups={}
    for r in records:groups.setdefault(r.sha256,[]).append(Path(r.path).name)
    result=dict(all_sensor_CSVs=assessment,duplicate_files=[v for v in groups.values() if len(v)>1],
        independently_calibrated_datasets=0,real_navigation_states_produced=0,
        raw_files_modified=False,synthetic_satellite_measurements_used=False)
    with (out/'assessment.json').open('x',encoding='utf-8') as f:json.dump(result,f,indent=2,allow_nan=False)
    with (out/'initialization_refusals.json').open('x') as f:
        json.dump([dict(path=r['path'],status='refused_before_Stage72_numeric_fit',reasons=r['missing_evidence']) for r in assessment],f,indent=2)
    plot(next(r for r in records if Path(r.path).name.startswith('Honeywell_Static_RAW_')),out)
    for r in assessment:
        tm=r.get('timing',{});print(r['path'],r['rows'],round(tm.get('endpoint_rate_hz',0),4),'Hz',r['replay_status'],flush=True)


if __name__=='__main__':main()
