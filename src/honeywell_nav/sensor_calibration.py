"""Evidence-gated calibration analysis; no real hardware defaults or values.

Fits are candidates for independent holdout verification, never admission.
Inputs must already have verified units and represent one fixed configuration.
"""
import numpy as np
from scipy.optimize import least_squares
from scipy.linalg import block_diag
from scipy.stats import chi2
from .sensor_measurements.common import evidence,finite
from .recorded_sensors import _rotation

def vectors(value,minimum=3):
    a=np.array(value,float,copy=True)
    if a.ndim!=2 or a.shape[1]!=3 or len(a)<minimum or not np.all(np.isfinite(a)):raise ValueError('finite Nx3 verified measurements required')
    return a

def characterize_gyro(samples_radps,times_s,*,block_samples,provenance,independent_rest_evidence,
                      rotation_eb=None,earth_rate_e_radps=None):
    evidence(provenance,'gyro unit/configuration provenance');evidence(independent_rest_evidence,'independent rest evidence')
    a=vectors(samples_radps);t=np.asarray(times_s,float)
    if t.shape!=(len(a),) or not np.all(np.isfinite(t)) or np.any(np.diff(t)<=0):raise ValueError('monotonic observed sample times required')
    if not isinstance(block_samples,int) or block_samples<2 or len(a)//block_samples<4:raise ValueError('at least four complete blocks required')
    blocks=a[:len(a)//block_samples*block_samples].reshape(-1,block_samples,3).mean(axis=1)
    result=dict(observed_mean_radps=a.mean(axis=0),sample_covariance_rad2ps2=np.cov(a,rowvar=False),
        block_mean_covariance_rad2ps2=np.cov(blocks,rowvar=False),
        candidate_mean_covariance_rad2ps2=np.cov(blocks,rowvar=False)/len(blocks),
        blocks=len(blocks),bias_identified=False,provenance=provenance,
        limitation='Block independence is NOT established by partitioning; not a white-noise density or certified confidence interval')
    if rotation_eb is not None and earth_rate_e_radps is not None:
        omega=np.asarray(earth_rate_e_radps,float)
        if omega.shape!=(3,) or not np.all(np.isfinite(omega)):raise ValueError('finite Earth rate required')
        result.update(conditional_bias_radps=a.mean(axis=0)-_rotation(rotation_eb).T@omega,bias_identified=True,
            limitation='Conditional on independent pose/rest/scale; reference and mounting uncertainty must be propagated externally')
    return result

def affine_accelerometer(measured_mps2,known_force_sensor_mps2,*,sigma_mps2,provenance,
                         holdout_measured_mps2,holdout_known_mps2):
    """Known-pose affine calibration. Unknown poses require Stage-7.2 sphere fit.

    measured = D true + b. Six independent poses minimum; external force/angle
    reference errors must be negligible or included in the supplied uncertainty.
    """
    evidence(provenance,'known-pose reference provenance')
    z=vectors(measured_mps2,6);truth=vectors(known_force_sensor_mps2,6)
    if z.shape!=truth.shape:raise ValueError('pose/reference dimensions differ')
    sigma=finite(sigma_mps2,'pose mean uncertainty',positive=True)
    h=np.column_stack((truth,np.ones(len(truth))))
    s=np.linalg.svd(h/np.linalg.norm(h,axis=0),compute_uv=False)
    if s[-1]<s[0]*.1:raise ValueError('insufficient pose diversity')
    params=np.linalg.lstsq(h,z,rcond=None)[0];d=params[:3].T;b=params[3]
    if np.linalg.det(d)<=0 or np.linalg.cond(d)>100:raise ValueError('nonphysical/ill-conditioned calibration')
    residual=(h@params-z)/sigma;stat=float(np.sum(residual**2));dof=3*len(z)-12
    hz=vectors(holdout_measured_mps2,3);ht=vectors(holdout_known_mps2,3)
    if hz.shape!=ht.shape:raise ValueError('holdout dimensions differ')
    hh=np.column_stack((ht,np.ones(len(ht))))
    parameter_covariance=sigma**2*np.linalg.inv(h.T@h)
    # Parameter error is shared across every holdout point, not white noise.
    hold_cov=np.eye(len(ht))*sigma**2+hh@parameter_covariance@hh.T
    hold_error=hz-hh@params
    hold_score=float(sum(hold_error[:,k]@np.linalg.solve(hold_cov,hold_error[:,k]) for k in range(3)))
    return dict(accepted=bool(stat<=chi2.ppf(.99,dof) and hold_score<=chi2.ppf(.99,3*len(ht))),
        distortion=d,offset_mps2=b,correction=np.linalg.inv(d),parameter_covariance_per_axis=parameter_covariance,
        fit_statistic=stat,fit_dof=dof,holdout_statistic=hold_score,holdout_dof=3*len(ht),
        provenance=provenance,navigation_admitted=False)

def magnetic_ellipsoid(field_sensor_t,*,field_norm_t,sigma_t,holdout_sensor_t,provenance):
    """Hard iron + SPD soft-iron candidate, requiring independent field norm.

    Unknown mounting rotation remains unidentifiable from a sphere/ellipsoid.
    Independent, isotropic supplied sample noise and negligible norm-reference
    error assumed for the local covariance. Never apply this across modes.
    """
    evidence(provenance,'magnetic reference and configuration provenance')
    magnitude=finite(field_norm_t,'independent magnetic field magnitude',positive=True)
    sigma=finite(sigma_t,'independent magnetic sample sigma',positive=True)/magnitude
    z=vectors(field_sensor_t,30)/magnitude;hold=vectors(holdout_sensor_t,10)/magnitude
    def unpack(x):
        lower=np.array([[np.exp(x[3]),0,0],[x[6],np.exp(x[4]),0],[x[7],x[8],np.exp(x[5])]])
        return x[:3],lower
    def residual(x,data):
        b,l=unpack(x);delta=data-b;length=np.linalg.norm(delta@l,axis=1)
        if np.any(length<=1e-12):raise ValueError('magnetic sample coincides with fitted center')
        # Propagate isotropic native sensor noise through the radial equation;
        # soft-iron correction makes the radial variance direction dependent.
        radial=(delta@(l@l.T))/length[:,None]
        scale=np.linalg.norm(radial,axis=1)
        return (length-1)/(sigma*scale)
    initial=np.zeros(9);initial[:3]=z.mean(axis=0)
    fit=least_squares(lambda x:residual(x,z),initial,max_nfev=500)
    _,sv,vt=np.linalg.svd(fit.jac,full_matrices=False)
    if not fit.success or sv[-1]<sv[0]*1e-4:raise ValueError('magnetic fit lacks rank/diversity')
    b,l=unpack(fit.x);a=l@l.T;lam,v=np.linalg.eigh(a);correction=(v*np.sqrt(lam))@v.T
    direction=(z-b)@correction.T;direction/=np.linalg.norm(direction,axis=1)[:,None]
    if np.any(direction.min(axis=0)>-.2) or np.any(direction.max(axis=0)<.2):raise ValueError('magnetic orientation coverage insufficient')
    covariance=(vt.T/sv)@(vt.T/sv).T
    eps=1e-5;j=np.column_stack([(residual(fit.x+np.eye(9)[k]*eps,hold)-residual(fit.x-np.eye(9)[k]*eps,hold))/(2*eps) for k in range(9)])
    r=residual(fit.x,hold);score=float(r@np.linalg.solve(np.eye(len(hold))+j@covariance@j.T,r))
    stat=float(2*fit.cost);dof=len(z)-9
    return dict(accepted=bool(stat<=chi2.ppf(.99,dof) and score<=chi2.ppf(.99,len(hold))),
        hard_iron_t=b*magnitude,soft_iron=correction,optimizer_covariance=covariance,
        fit_statistic=stat,fit_dof=dof,holdout_statistic=score,holdout_dof=len(hold),
        mounting_identified=False,navigation_admitted=False,provenance=provenance)

def verify_mounting(sensor_vectors,known_body_vectors,*,maximum_rms_angle_rad,provenance):
    evidence(provenance,'independent body-axis references')
    a=vectors(sensor_vectors);b=vectors(known_body_vectors)
    if a.shape!=b.shape or np.any(np.linalg.norm(a,axis=1)==0) or np.any(np.linalg.norm(b,axis=1)==0):raise ValueError('nonzero paired references required')
    a/=np.linalg.norm(a,axis=1)[:,None];b/=np.linalg.norm(b,axis=1)[:,None]
    if np.linalg.svd(a,compute_uv=False)[1]<.1:raise ValueError('at least two independent directions required')
    u,s,vt=np.linalg.svd(b.T@a);rotation=u@np.diag([1,1,np.linalg.det(u@vt)])@vt
    angle=np.arccos(np.clip(np.sum((a@rotation.T)*b,axis=1),-1,1));rms=float(np.sqrt(np.mean(angle**2)))
    return dict(accepted=rms<=finite(maximum_rms_angle_rad,'mounting tolerance',positive=True),
        sensor_to_body=rotation,rms_angle_rad=rms,provenance=provenance,navigation_admitted=False)

def pressure_characterization(pressure_pa,conversion_ids,*,block_samples,independent_rest_evidence,
                              independent_reference_variance_pa2,provenance):
    evidence(provenance,'pressure freshness/reference provenance');evidence(independent_rest_evidence,'independent rest evidence')
    p=np.asarray(pressure_pa,float);ids=tuple(conversion_ids)
    if p.ndim!=1 or len(p)!=len(ids) or len(set(ids))!=len(ids) or np.any(~np.isfinite(p)) or np.any(p<=0):raise ValueError('distinct fresh positive pressure conversions required')
    if not isinstance(block_samples,int) or block_samples<2 or len(p)//block_samples<4:raise ValueError('four or more complete blocks required')
    blocks=p[:len(p)//block_samples*block_samples].reshape(-1,block_samples).mean(axis=1)
    variance=float(np.var(blocks,ddof=1)/len(blocks))+finite(independent_reference_variance_pa2,'independent reference variance',nonnegative=True)
    return dict(mean_pa=float(np.mean(p)),sample_sd_pa=float(np.std(p,ddof=1)),
        lag1_correlation=None if np.std(p)==0 else float(np.corrcoef(p[:-1],p[1:])[0,1]),
        candidate_baseline_variance_pa2=variance,blocks=len(blocks),navigation_admitted=False,
        limitation='Shared baseline and block dependence require validation; not white per-update R',provenance=provenance)

def temperature_model(temperature_c,reference_biases,*,provenance,minimum_span_c):
    evidence(provenance,'independent temperature and stationary-bias reference provenance')
    t=np.asarray(temperature_c,float);bias=vectors(reference_biases,5)
    if t.shape!=(len(bias),) or not np.all(np.isfinite(t)) or np.ptp(t)<finite(minimum_span_c,'temperature span',positive=True):raise ValueError('insufficient verified temperature coverage')
    center=float(np.mean(t));h=np.column_stack((np.ones(len(t)),t-center));coef=np.linalg.lstsq(h,bias,rcond=None)[0]
    residual=bias-h@coef
    return dict(reference_temperature_c=center,bias_at_reference=coef[0],slope_per_c=coef[1],
        residual_covariance=np.cov(residual,rowvar=False),valid_temperature_range_c=[float(min(t)),float(max(t))],
        provenance=provenance,navigation_admitted=False,limitation='Candidate linear model; verify independent holdout temperatures and hysteresis, no extrapolation')

def allan_deviation(samples,times_s,*,cluster_sizes,maximum_relative_jitter,provenance):
    """Overlapping Allan deviation only for verified nearly uniform epochs.

    No automatic noise-density/bias-instability fit or confidence certification.
    Gaps/irregular sampling are refused instead of silently resampled.
    """
    evidence(provenance,'verified conversion times and SI units')
    a=vectors(samples,20);t=np.asarray(times_s,float)
    if t.shape!=(len(a),) or np.any(~np.isfinite(t)) or np.any(np.diff(t)<=0):raise ValueError('valid increasing epochs required')
    dt=np.diff(t);step=float(np.median(dt));tolerance=finite(maximum_relative_jitter,'jitter tolerance',positive=True)
    if np.max(np.abs(dt-step))/step>tolerance:raise ValueError('irregular/gapped epochs cannot enter uniform Allan analysis')
    cumulative=np.vstack((np.zeros((1,3)),np.cumsum(a,axis=0)));rows=[]
    for m in cluster_sizes:
        if not isinstance(m,int) or m<1 or 3*m>len(a):raise ValueError('cluster size must leave at least three intervals')
        means=(cumulative[m:]-cumulative[:-m])/m;delta=means[m:]-means[:-m]
        rows.append(dict(tau_s=m*step,deviation=np.sqrt(.5*np.mean(delta**2,axis=0)),overlapping_pairs=len(delta)))
    return dict(points=rows,provenance=provenance,navigation_admitted=False,
                limitation='Overlapping estimates are correlated; finite duration, quantization, thermal drift and model selection remain explicit')
