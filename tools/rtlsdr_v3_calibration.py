"""Offline RTL-SDR reference calibration; never imports a device driver.

Reference CSV: relative_s,nominal_if_hz,reference_rf_hz,sigma_hz,split.
Manifest documents source traceability, target raw hash and applicable interval.
Fits reference_rf-center = k*nominal_IF + LO_offset + LO_drift*(t-t0).
One RF tone cannot identify independent sample scaling and LO offset.
"""
import argparse
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from stage97_common import *

def fit_reference(rows,manifest):
    if manifest.get('independent_reference') is not True or not manifest.get('reference_evidence'):
        raise ValueError('independent RF reference evidence required')
    if manifest.get('sample_continuity_verified') is not True:
        raise ValueError('sample continuity must be independently checked for calibration')
    if len(manifest.get('capture_sha256',''))!=64:raise ValueError('raw capture SHA256 required')
    if any(r['split'] not in ('train','validation') for r in rows):raise ValueError('explicit train/validation split required')
    tr=np.array([r['split']=='train' for r in rows]);t=np.array([float(r['relative_s']) for r in rows])
    x=np.array([float(r['nominal_if_hz']) for r in rows]);y=np.array([float(r['reference_rf_hz']) for r in rows])-float(manifest['center_hz'])
    sigma=np.array([float(r['sigma_hz']) for r in rows])
    if not np.all(np.isfinite(np.r_[t,x,y,sigma])) or np.any(sigma<=0):raise ValueError('finite data and positive total sigma required')
    if sum(tr)<4 or sum(~tr)<2:raise ValueError('training and independent validation observations required')
    if max(t[tr])>=min(t[~tr]):raise ValueError('validation must follow all training epochs')
    t0=float(t[tr].mean());design=np.column_stack((x/1e6,np.ones(len(t)),t-t0))
    covariance=manifest.get('measurement_covariance_hz2')
    c=np.diag(sigma**2) if covariance is None else checked_covariance(covariance,len(rows))
    chol=np.linalg.cholesky(c[np.ix_(tr,tr)]);a=solve_triangular(chol,design[tr],lower=True);v=solve_triangular(chol,y[tr],lower=True)
    if np.linalg.matrix_rank(a)<3:raise ValueError('reference design cannot separate Fs, LO and drift; use distinct simultaneous tones')
    coef=np.linalg.lstsq(a,v,rcond=None)[0];cov=np.linalg.inv(a.T@a);scale=np.diag([1e-6,1,1]);coef[0]/=1e6;cov=scale@cov@scale
    if coef[0]<=0:raise ValueError('nonphysical sample rate')
    predicted=coef[0]*x+coef[1]+coef[2]*(t-t0);e=y-predicted
    return dict(schema='RTL_REFERENCE_V1',independent_reference=True,reference_evidence=manifest['reference_evidence'],
        capture_sha256=manifest['capture_sha256'],center_hz=float(manifest['center_hz']),nominal_fs_hz=float(manifest['nominal_fs_hz']),
        time_center_relative_s=t0,sample_scale=float(coef[0]),sample_rate_error_ppm=float((coef[0]-1)*1e6),
        effective_LO_offset_hz=float(coef[1]),effective_LO_drift_hz_per_nominal_s=float(coef[2]),
        parameter_covariance=cov.tolist(),applicable_relative_s=[float(min(t)),float(max(t))],
        train_RMS_hz=float(np.sqrt(np.mean(e[tr]**2))),validation_RMS_hz=float(np.sqrt(np.mean(e[~tr]**2))),
        validation_count=int(sum(~tr)),calibration_uncertainty='Conditional on declared total covariance/traceability; source systematic errors must be included',
        validated_for_navigation=False,UTC_anchor=None,residuals_hz=e.tolist())

def apply_reference(t,rf,calibration,capture_sha256):
    if calibration.get('schema')!='RTL_REFERENCE_V1' or calibration.get('independent_reference') is not True:raise ValueError('independent calibration required')
    if capture_sha256!=calibration['capture_sha256']:raise ValueError('calibration is not bound to this capture')
    t=np.asarray(t,dtype=float);rf=np.asarray(rf,dtype=float)
    low,high=calibration['applicable_relative_s']
    if np.any(t<low) or np.any(t>high):raise ValueError('calibration extrapolation prohibited')
    k=calibration['sample_scale'];dt=t-calibration['time_center_relative_s'];x=rf-calibration['center_hz']
    corrected=calibration['center_hz']+k*x+calibration['effective_LO_offset_hz']+calibration['effective_LO_drift_hz_per_nominal_s']*dt
    j=np.column_stack((x,np.ones(len(t)),dt));common=j@np.asarray(calibration['parameter_covariance'])@j.T
    return t/k,corrected,common

def fit_anchors(sample_indices,elapsed_reference_s,sigma_s,fs):
    """Fit elapsed reference time=offset+scale*n/Fs; UTC origin kept external.

    Calibrated marker latency and absolute origin are required separately.
    Returns diagnostics; cannot promote host callback time into hardware UTC.
    """
    x=np.asarray(sample_indices,dtype=float)/fs;y=np.asarray(elapsed_reference_s,dtype=float);s=np.asarray(sigma_s,dtype=float)
    if len(x)<3 or np.any(s<=0) or not np.all(np.isfinite(np.r_[x,y,s])):raise ValueError('three finite anchors with positive uncertainty required')
    a=np.column_stack((np.ones(len(x)),x));w=a/s[:,None]
    if np.linalg.matrix_rank(w)!=2:raise ValueError('anchor rank deficiency')
    p=np.linalg.lstsq(w,y/s,rcond=None)[0]
    if p[1]<=0:raise ValueError('nonpositive clock rate')
    return dict(offset_s=float(p[0]),actual_fs_hz=float(fs/p[1]),conditional_covariance=np.linalg.inv(w.T@w).tolist(),
        residual_s=(y-a@p).tolist(),independent_UTC_verified=False)

def joint_calibration_covariance(t,rf,calibration):
    """Shared calibration contribution for [elapsed times, RF frequencies].

    Excludes IQ estimator noise, UTC origin/marker uncertainty and model error.
    """
    t=np.asarray(t,dtype=float);rf=np.asarray(rf,dtype=float);k=calibration['sample_scale']
    time=np.column_stack((-t/k**2,np.zeros(len(t)),np.zeros(len(t))))
    frequency=np.column_stack((rf-calibration['center_hz'],np.ones(len(t)),t-calibration['time_center_relative_s']))
    j=np.vstack((time,frequency));return j@np.asarray(calibration['parameter_covariance'])@j.T

def extract_tones(args):
    from scipy.signal import butter,sosfiltfilt
    from extract_independent_iridium import phase_fit
    spec=json.loads(args.spec.read_text());fs=float(spec['nominal_fs_hz']);window=int(spec['window_samples']);rows=[]
    with args.iq.open('rb') as f:
        for n in spec['start_complex_samples']:
            f.seek(2*int(n));raw=f.read(2*window)
            if len(raw)!=2*window:raise ValueError('incomplete tone window')
            b=np.frombuffer(raw,dtype=np.uint8).astype(float);z=(b[::2]-127.5)+1j*(b[1::2]-127.5);tt=np.arange(window)/fs
            spectrum=np.abs(np.fft.fft(z));freq=np.fft.fftfreq(window,1/fs)
            for rf in spec['reference_rf_hz']:
                nominal=float(rf)-spec['center_hz'];mask=abs(freq-nominal)<spec.get('search_hz',10000)
                if not np.any(mask):raise ValueError('reference outside search band')
                coarse=freq[np.flatnonzero(mask)[np.argmax(spectrum[mask])]]
                mixed=z*np.exp(-2j*np.pi*coarse*tt);filtered=sosfiltfilt(butter(4,2000,fs=fs,output='sos'),mixed)
                trim=int(.01*fs)
                if window<=2*trim+100:raise ValueError('tone window too short')
                fit=phase_fit(filtered[trim:-trim],fs)
                rows.append(dict(relative_s=(n+(window-1)/2)/fs,nominal_if_hz=float(coarse+fit['frequency_hz']),reference_rf_hz=rf,
                    conditional_estimator_sigma_hz=fit['conditional_sigma_hz'],sigma_hz='',split='UNASSIGNED'))
    table(args.output,rows)

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    q=sub.add_parser('fit');q.add_argument('--observations',type=Path,required=True);q.add_argument('--manifest',type=Path,required=True);q.add_argument('--output',type=Path,required=True)
    q=sub.add_parser('tones');q.add_argument('--iq',type=Path,required=True);q.add_argument('--spec',type=Path,required=True);q.add_argument('--output',type=Path,required=True)
    q=sub.add_parser('anchors');q.add_argument('--spec',type=Path,required=True);q.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if args.output.exists():raise FileExistsError(args.output)
    if args.command=='tones':extract_tones(args)
    elif args.command=='anchors':
        spec=json.loads(args.spec.read_text());result=fit_anchors(spec['sample_indices'],spec['elapsed_reference_s'],spec['sigma_s'],spec['nominal_fs_hz'])
        result.update(input_sha256=digest(args.spec),absolute_UTC_origin=spec.get('absolute_UTC_origin'),warning='Latency and absolute UTC traceability must be established separately; never use host callback times as calibrated RF markers')
        save(args.output,result)
    else:
        with args.observations.open(newline='') as f:rows=list(csv.DictReader(f))
        result=fit_reference(rows,json.loads(args.manifest.read_text()));result.update(input_sha256=digest(args.observations),manifest_sha256=digest(args.manifest));save(args.output,result)

if __name__=='__main__':main()
