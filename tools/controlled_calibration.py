"""Stage 8.4 file-only diagnostics/candidate diagonal calibration. No admission."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import numpy as np
from analyze_v3_diagnostic import COLUMNS, analyze


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def discover(root):
    # Inventory only: never select a file by recency or invent a capture name.
    result=[]
    for p in sorted(Path(root).rglob('HoneywellDashboard_*.csv')):
        with p.open(encoding='utf-8-sig',newline='') as f:
            header=next(csv.reader(f),None)
        result.append(dict(path=str(p.resolve()),bytes=p.stat().st_size,sha256=sha(p),V3_header=header==COLUMNS))
    return result


def load_capture(record, base):
    path=Path(base)/record['csv']
    if sha(path)!=record['sha256']:raise ValueError('CSV hash mismatch')
    audit=analyze(path,'unspecified')
    if audit['malformed_csv_lines'] or audit['nonfinite_fields']['time_ms'] or audit['timing']['nonpositive_adjacent_indices']:
        raise ValueError('Malformed or discontinuous capture; explicit segmentation required')
    data=np.genfromtxt(path,delimiter=',',names=True)
    data=np.atleast_1d(data)
    start=float(record['start_ms']);end=float(record['end_ms'])
    if not np.isfinite(start+end) or start>=end:raise ValueError('Explicit increasing recorded time selection required')
    if start<data['time_ms'][0] or end>data['time_ms'][-1]:raise ValueError('Selection outside actual recorded bounds')
    selected=data[(data['time_ms']>=start)&(data['time_ms']<=end)]
    if len(selected)<20:raise ValueError('At least 20 samples in selected hold required')
    for key in ['pose','role','physical_mounting','operator_rest_observation','start_wall_time','stop_wall_time','configuration']:
        if not str(record.get(key,'')).strip():raise ValueError('Missing operator evidence: '+key)
    return selected,audit


def block_summary(data, keys, seconds=5):
    t=(data['time_ms']-data['time_ms'][0])/1000
    v=np.column_stack([data[k] for k in keys])
    if not np.all(np.isfinite(v)):raise ValueError('Nonfinite selected sensor values')
    n=int(t[-1]//seconds);blocks=[]
    for i in range(n):
        hold=v[(t>=i*seconds)&(t<(i+1)*seconds)]
        if len(hold):blocks.append(hold.mean(axis=0))
    if len(blocks)<4:raise ValueError('Four complete five-second blocks required')
    return dict(mean=v.mean(axis=0),sample_sd=v.std(axis=0,ddof=1),
                block_mean_variance=np.var(blocks,axis=0,ddof=1),blocks=len(blocks),
                limitation='Block scatter is not divided by N; block independence and physical freshness unverified.')


def diagonal_candidate(means, variances, gravity, gravity_sd):
    if not np.isfinite(gravity+gravity_sd) or gravity<=0 or gravity_sd<0:raise ValueError('Explicit gravity and uncertainty required')
    offset=[];scale=[];cov=[]
    for axis,label in enumerate('XYZ'):
        plus=np.asarray(means['+'+label]);minus=np.asarray(means['-'+label])
        vp=np.asarray(variances['+'+label]);vm=np.asarray(variances['-'+label])
        b=(plus[axis]+minus[axis])/2;s=(plus[axis]-minus[axis])/(2*gravity)
        if not np.isfinite(s) or s<=0 or s<.5 or s>1.5:raise ValueError('Pose signs/scale inconsistent; do not force fit')
        offset.append(b);scale.append(s)
        cov.append([[float((vp[axis]+vm[axis])/4),float((vp[axis]-vm[axis])/(4*gravity))],
                    [float((vp[axis]-vm[axis])/(4*gravity)),float((vp[axis]+vm[axis])/(4*gravity**2)+s*s*gravity_sd**2/gravity**2)]])
    return dict(offset_nominal_mps2=offset,measured_per_true_scale=scale,
                correction_diagonal=(1/np.asarray(scale)).tolist(),conditional_covariance_b_scale=cov,
                shared_scale_covariance_from_gravity=(np.outer(scale,scale)*(gravity_sd/gravity)**2).tolist(),
                limitation='Conditional sensitivity only. Alignment/rest/systematic/internal-calibration uncertainty absent; not certified CI, full affine fit, mounting estimate or EKF covariance.',navigation_admitted=False)


def accel_manifest(path):
    path=Path(path);request=json.loads(path.read_text(encoding='utf-8'));means={};variances={};summaries=[];holdouts=[]
    selections={};configurations=set()
    for record in request['captures']:
        data,audit=load_capture(record,path.parent)
        key=(record['sha256'],record['start_ms'],record['end_ms'])
        for (digest,start,end),role in selections.items():
            if digest==key[0] and max(start,key[1])<=min(end,key[2]):raise ValueError('Overlapping/reused fit or holdout samples')
        selections[key]=record['role'];configurations.add(record['configuration'])
        s=block_summary(data,['ax','ay','az']);summaries.append(dict(pose=record['pose'],role=record['role'],csv=record['csv'],summary=s,audit=audit))
        if record['role']=='fit':
            if record['pose'] in means:raise ValueError('Use one fit capture per labelled pose; repeats must be holdout')
            means[record['pose']]=s['mean'];variances[record['pose']]=s['block_mean_variance']
        elif record['role']=='holdout':holdouts.append((record,s))
        else:raise ValueError('Role must be fit or holdout')
    if len(configurations)!=1:raise ValueError('Do not pool different configurations')
    if set(means)!={s+a for s in ['+','-'] for a in 'XYZ'}:raise ValueError('Exactly six independently labelled fit poses required')
    if len(holdouts)<3:raise ValueError('At least three independent holdout captures required')
    result=diagonal_candidate(means,variances,float(request['gravity_mps2']),float(request['gravity_sd_mps2']))
    b=np.array(result['offset_nominal_mps2']);scale=np.array(result['measured_per_true_scale']);g=request['gravity_mps2'];hold=[]
    for record,s in holdouts:
        corrected=(s['mean']-b)/scale
        entry=dict(pose=record['pose'],corrected_mean=corrected,norm_residual=float(np.linalg.norm(corrected)-g))
        if record.get('known_force_mps2') is not None:
            if not record.get('independent_orientation_evidence'):raise ValueError('Known force requires independent orientation evidence')
            force=np.array(record['known_force_mps2'],float)
            if force.shape!=(3,) or not np.all(np.isfinite(force)):raise ValueError('Finite independent known force vector required')
            entry['vector_residual']=corrected-force
        hold.append(entry)
    return dict(candidate=result,holdout=hold,selection_audits=summaries,request_sha256=sha(path),diagnostic_only=True,
                navigation_admitted=False,physical_verification=False,gravity_evidence=request.get('gravity_evidence','UNVERIFIED'))


def gyro_capture(path,axis,start_ms=None,end_ms=None):
    a=np.atleast_1d(np.genfromtxt(path,delimiter=',',names=True));audit=analyze(path,'motion')
    if audit['malformed_csv_lines'] or audit['timing']['nonpositive_adjacent_indices']:raise ValueError('Invalid timing/rows')
    if (start_ms is None)!=(end_ms is None):raise ValueError('Both explicit phase endpoints required')
    if start_ms is not None:
        if not np.isfinite(start_ms+end_ms) or start_ms>=end_ms or start_ms<a['time_ms'][0] or end_ms>a['time_ms'][-1]:raise ValueError('Phase endpoints outside recorded range')
        a=a[(a['time_ms']>=start_ms)&(a['time_ms']<=end_ms)]
    t=a['time_ms']/1000
    v=np.column_stack([a[k] for k in ['gx','gy','gz']])
    if len(t)<2 or not np.all(np.isfinite(t)) or not np.all(np.isfinite(v)):raise ValueError('Finite gyro/time required')
    integral=np.sum(.5*(v[1:]+v[:-1])*np.diff(t)[:,None],axis=0)
    return dict(source_sha256=sha(path),axis_label=axis,integrated_logged_deg=integral,axis_min=v.min(axis=0),axis_max=v.max(axis=0),
                selected_recorded_start_ms=float(a['time_ms'][0]),selected_recorded_end_ms=float(a['time_ms'][-1]),
                fused_ranges={k:float(np.ptp(a[k])) for k in ['heading_deg','roll_deg','pitch_deg']},audit=audit,
                limitation='Selected-phase (or whole-file) trapezoid of loop-time-labelled nominal deg/s; offset/clock/latency/mounting uncorrected. Phase labels and independently measured rotations required; fused range is not truth.',navigation_admitted=False)


def magnetic_manifest(path):
    # Reuse the existing evidence-gated ellipsoid implementation, never an EKF path.
    from honeywell_nav.sensor_calibration import magnetic_ellipsoid
    path=Path(path);request=json.loads(path.read_text(encoding='utf-8'))
    reference=request['independent_reference'];refpath=path.parent/reference['path']
    if sha(refpath)!=reference['sha256'] or not reference.get('description','').strip():raise ValueError('Hash-bound magnetic reference evidence required')
    train=[];hold=[];selections=[];configs=set()
    for record in request['captures']:
        data,_=load_capture(record,path.parent)
        current=(record['sha256'],record['start_ms'],record['end_ms'])
        if any(d==current[0] and max(s,current[1])<=min(e,current[2]) for d,s,e in selections):raise ValueError('Fit/holdout overlap or reuse')
        selections.append(current);configs.add(record['configuration'])
        v=np.column_stack([data[k] for k in ['mx','my','mz']])*1e-6
        if record['role']=='fit':train.append(v)
        elif record['role']=='holdout':hold.append(v)
        else:raise ValueError('Role must be fit or holdout')
    if not train or not hold or len(configs)!=1:raise ValueError('Separate fit/holdout in one configuration required')
    z=np.concatenate(train);h=np.concatenate(hold)
    norm=float(request['field_norm_ut'])*1e-6;sigma=float(request['sigma_ut'])*1e-6
    sd=float(request['field_norm_sd_ut'])
    if not np.isfinite(sd) or sd<0:raise ValueError('Field-reference uncertainty required')
    result=magnetic_ellipsoid(z,field_norm_t=norm,sigma_t=sigma,holdout_sensor_t=h,
        provenance='Operator-supplied reference '+sha(refpath)+'; physical validity not certified by this tool')
    result['numerical_fit_accepted_conditional']=result.pop('accepted')
    corrected=(h-result['hard_iron_t'])@result['soft_iron'].T
    result.update(holdout_before_norm_ut=np.linalg.norm(h,axis=1)*1e6,
                  holdout_after_norm_ut=np.linalg.norm(corrected,axis=1)*1e6,
                  independent_field_norm_sd_ut=sd,physical_verification=False,diagnostic_only=True,
                  request_sha256=sha(path),limitation='Local optimizer covariance assumes supplied isotropic independent sigma and fixed field norm. Reference uncertainty, time correlation, mounting, internal corrections and environmental changes remain shared unresolved terms; no heading accuracy or admission.')
    return result


def serializable(x):
    if isinstance(x,np.ndarray):return x.tolist()
    if isinstance(x,dict):return {k:serializable(v) for k,v in x.items()}
    if isinstance(x,list):return [serializable(v) for v in x]
    if isinstance(x,np.generic):return x.item()
    return x


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    d=sub.add_parser('discover');d.add_argument('--root',default='.');d.add_argument('--output',required=True)
    a=sub.add_parser('accel');a.add_argument('manifest');a.add_argument('--output',required=True)
    m=sub.add_parser('mag');m.add_argument('manifest');m.add_argument('--output',required=True)
    g=sub.add_parser('gyro');g.add_argument('csv');g.add_argument('--axis',required=True,choices=['X','Y','Z','unknown']);g.add_argument('--output',required=True)
    g.add_argument('--start-ms',type=float);g.add_argument('--end-ms',type=float)
    args=p.parse_args()
    result=discover(args.root) if args.action=='discover' else accel_manifest(args.manifest) if args.action=='accel' else magnetic_manifest(args.manifest) if args.action=='mag' else gyro_capture(args.csv,args.axis,args.start_ms,args.end_ms)
    with Path(args.output).open('x',encoding='utf-8') as f:json.dump(serializable(result),f,indent=2,allow_nan=False)


if __name__=='__main__':main()
